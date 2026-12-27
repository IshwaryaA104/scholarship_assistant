"""
services/ocr_service.py - Safe file validation and optional OCR document-type check.

IMPORTANT DESIGN PRINCIPLES:
1. Automated OCR checks are NOT official or issuer verification.
   This service NEVER marks a document as 'verified'.
2. Raw OCR text is NEVER stored in the database (identity documents are sensitive).
   Only non-sensitive structured flags (`ocr_findings` JSON) are returned.
3. For Aadhaar uploads, the service checks whether a masked copy reminder is needed
   without storing any Aadhaar digits.
4. Degrades honestly when Tesseract / Pillow / pypdf are not installed.
"""
import hashlib
import os
import re

from flask import current_app

# Magic byte signatures for allowed file formats
MAGIC_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
}

MIME_BY_EXT = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}

# Keyword rules for automated document-type identification
TYPE_KEYWORDS = {
    "aadhaar": (
        "unique identification", "uidai", "aadhaar", "aadhar", "government of india",
        "enrolment", "vid:", "my aadhaar",
    ),
    "income_cert": (
        "income certificate", "annual income", "family income", "revenue department",
        "tahsildar", "tahsil", "rs.", "rupees", "income",
    ),
    "community_cert": (
        "community certificate", "caste certificate", "scheduled caste", "scheduled tribe",
        "other backward", "backward class", "most backward", "bc", "mbc", "obc", "community",
    ),
    "bonafide": (
        "bonafide", "bona fide", "study certificate", "certify that", "bonafide student",
        "currently studying", "principal", "enrolled", "academic year",
    ),
    "marksheet": (
        "marksheet", "mark sheet", "grade sheet", "statement of marks", "semester",
        "cgpa", "sgpa", "gpa", "controller of examinations", "register number", "result",
    ),
    "bank_passbook": (
        "passbook", "ifsc", "account number", "a/c no", "branch", "micr", "savings account",
    ),
    "disability_cert": (
        "disability certificate", "udid", "medical board", "person with disability",
        "benchmark disability", "percentage of disability",
    ),
    "first_grad_cert": (
        "first graduate", "first generation graduate", "no graduate in the family",
    ),
    "fee_receipt": (
        "fee receipt", "tuition fee", "receipt no", "amount paid", "payment receipt",
    ),
}

# Unmasked 12-digit Aadhaar-like pattern (checked in memory only, never stored)
_UNMASKED_AADHAAR_RE = re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")


def allowed_extension(filename):
    if not filename or "." not in filename:
        return None
    ext = filename.rsplit(".", 1)[1].lower().strip()
    allowed = current_app.config.get("ALLOWED_EXTENSIONS", {"pdf", "png", "jpg", "jpeg"})
    return ext if ext in allowed else None


def validate_file_content(file_bytes, ext):
    """Check magic bytes match the claimed extension. Returns (ok, error_message)."""
    if not file_bytes:
        return False, "The uploaded file is empty."
    signatures = MAGIC_SIGNATURES.get(ext)
    if not signatures:
        return False, "Unsupported file format."
    if not any(file_bytes.startswith(sig) for sig in signatures):
        return False, f"File contents do not match a valid {ext.upper()} file."
    return True, None


def compute_sha256(file_bytes):
    return hashlib.sha256(file_bytes).hexdigest()


def mime_for_extension(ext):
    return MIME_BY_EXT.get(ext, "application/octet-stream")


def _extract_text_from_pdf(filepath):
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "pdf_library_unavailable"

    try:
        reader = PdfReader(filepath)
        parts = []
        for page in reader.pages[:3]:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts).strip()
        return text, "pypdf"
    except Exception:
        return None, "pdf_read_error"


def _extract_text_from_image(filepath):
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return None, "ocr_library_unavailable"

    tesseract_cmd = current_app.config.get("TESSERACT_CMD")
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    try:
        with Image.open(filepath) as img:
            text = pytesseract.image_to_string(img) or ""
        return text.strip(), "tesseract"
    except Exception:
        return None, "tesseract_unavailable"


def _score_doc_types(text_lower):
    scores = {}
    matched = {}
    for code, keywords in TYPE_KEYWORDS.items():
        hits = [kw for kw in keywords if kw in text_lower]
        if hits:
            scores[code] = len(hits)
            matched[code] = hits[:5]
    return scores, matched


def ocr_status_info():
    """Honest runtime status of local OCR capability (for UI/admin info)."""
    info = {
        "ocr_enabled": bool(current_app.config.get("OCR_ENABLED", True)),
        "pypdf_installed": False,
        "pytesseract_installed": False,
        "pillow_installed": False,
        "tesseract_binary": False,
    }
    try:
        import pypdf  # noqa: F401
        info["pypdf_installed"] = True
    except ImportError:
        pass
    try:
        from PIL import Image  # noqa: F401
        info["pillow_installed"] = True
    except ImportError:
        pass
    try:
        import pytesseract
        info["pytesseract_installed"] = True
        cmd = current_app.config.get("TESSERACT_CMD")
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        try:
            pytesseract.get_tesseract_version()
            info["tesseract_binary"] = True
        except Exception:
            info["tesseract_binary"] = False
    except ImportError:
        pass
    return info


def analyze_document(filepath, ext, expected_code, expected_name, doc_code_to_name=None):
    """Run optional automated OCR check on an uploaded document.

    Returns dict:
        suggested_status: 'pending' | 'rejected'   (NEVER 'verified')
        rejection_reason: str | None
        findings: dict (privacy-safe flags only; NO raw OCR text)
    """
    doc_code_to_name = doc_code_to_name or {}
    base_findings = {
        "check_type": "automated_ocr_check",
        "official_verification": False,
        "expected_code": expected_code,
        "ocr_available": False,
        "engine": None,
        "readability": "not_checked",
        "matches_expected": None,
        "detected_type_code": None,
        "detected_type_name": None,
        "matched_signals_count": 0,
        "masked_aadhaar_warning": False,
        "note": "",
    }

    if not current_app.config.get("OCR_ENABLED", True):
        base_findings["note"] = "Automated OCR check is disabled. Queued for manual admin verification."
        return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}

    # Skip OCR type matching for passport photos
    if expected_code == "photo":
        base_findings["note"] = "Image uploaded. Photo documents require manual admin review."
        return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}

    if ext == "pdf":
        text, engine = _extract_text_from_pdf(filepath)
    else:
        text, engine = _extract_text_from_image(filepath)

    base_findings["engine"] = engine

    if text is None:
        if engine == "pdf_library_unavailable":
            base_findings["note"] = "PDF text reader (pypdf) is not installed. Queued for manual admin verification."
        elif engine == "ocr_library_unavailable":
            base_findings["note"] = "OCR libraries (Pillow/pytesseract) are not installed. Queued for manual admin verification."
        elif engine == "tesseract_unavailable":
            base_findings["note"] = "Tesseract OCR engine is not available on this server. Queued for manual admin verification."
        else:
            base_findings["note"] = "Could not extract text automatically. Queued for manual admin verification."
        return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}

    base_findings["ocr_available"] = True
    text_lower = text.lower()
    cleaned_len = len(re.sub(r"\s+", "", text))
    base_findings["text_length"] = cleaned_len

    # Check if Aadhaar upload appears unmasked (DO NOT save any digits!)
    if expected_code == "aadhaar" and _UNMASKED_AADHAAR_RE.search(text):
        base_findings["masked_aadhaar_warning"] = True

    if cleaned_len < 15:
        base_findings["readability"] = "low"
        if ext == "pdf":
            base_findings["note"] = (
                "No embedded text found (possibly a scanned PDF). Queued for manual admin verification."
            )
            return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}
        reason = (
            "Automated text check: the uploaded image appears unreadable or contains too little text. "
            "Please upload a clearer scan or photo."
        )
        base_findings["note"] = reason
        return {"suggested_status": "rejected", "rejection_reason": reason, "findings": base_findings}

    base_findings["readability"] = "readable"

    if expected_code not in TYPE_KEYWORDS:
        base_findings["note"] = (
            "Text extracted automatically. No keyword rule is configured for this document type; "
            "queued for manual admin verification."
        )
        return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}

    scores, _ = _score_doc_types(text_lower)
    expected_hits = scores.get(expected_code, 0)
    base_findings["matched_signals_count"] = expected_hits

    if scores:
        best_code, best_hits = max(scores.items(), key=lambda kv: kv[1])
        base_findings["detected_type_code"] = best_code
        base_findings["detected_type_name"] = doc_code_to_name.get(best_code, best_code.replace("_", " ").title())
    else:
        best_code, best_hits = None, 0

    if expected_hits >= 1 and (best_code == expected_code or expected_hits >= 2):
        base_findings["matches_expected"] = True
        note = (
            f"Automated text check found {expected_hits} expected indicator(s) for {expected_name}. "
            "Awaiting official issuer or admin verification."
        )
        if base_findings["masked_aadhaar_warning"]:
            note += " Privacy reminder: consider replacing with a masked Aadhaar copy."
        base_findings["note"] = note
        return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}

    # Clear mismatch: zero hits for expected type AND strong hits (>=2) for a different document type
    if expected_hits == 0 and best_code and best_code != expected_code and best_hits >= 2:
        detected_name = base_findings["detected_type_name"]
        base_findings["matches_expected"] = False
        reason = (
            f"Automated text check: uploaded file appears to be '{detected_name}' instead of "
            f"'{expected_name}'. Please upload the correct document. "
            "(If this is an OCR error, re-upload a clearer copy or contact an administrator.)"
        )
        base_findings["note"] = reason
        return {"suggested_status": "rejected", "rejection_reason": reason, "findings": base_findings}

    # Ambiguous result -> manual admin review
    base_findings["matches_expected"] = None
    base_findings["note"] = (
        f"Automated text check was inconclusive for {expected_name}. "
        "Queued for manual admin verification."
    )
    return {"suggested_status": "pending", "rejection_reason": None, "findings": base_findings}
