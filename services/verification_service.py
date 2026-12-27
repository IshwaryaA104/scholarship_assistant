"""
services/verification_service.py - Honest abstraction for external verification APIs.

CRITICAL COMPLIANCE:
- NEVER simulates fake Aadhaar OTP authentication.
- NEVER claims an external issuer API works when it is not connected and authorized.
- Clearly exposes integration status to both student and admin screens.
"""
from flask import current_app
from models import aadhaar_model

AADHAAR_DISCLAIMER = (
    "Aadhaar OTP authentication requires an authorized UIDAI-compliant AUA/KUA integration "
    "or licensed authentication provider. This application never collects or stores Aadhaar "
    "numbers or OTPs. Note: Aadhaar authentication only supports identity authentication as "
    "permitted by the authorized service — it does not confirm whether a person is alive."
)

ISSUER_API_DISCLAIMER = (
    "Direct issuer verification for Community, Income, Bonafide, and Disability certificates "
    "requires authorized API access from the respective state e-governance portal or institution. "
    "Until integrated, certificates are reviewed manually by an administrator."
)

AADHAAR_STATUS_META = {
    "not_started": {"label": "Not started", "tone": "muted"},
    "pending_provider": {"label": "Verification pending (requires authorized provider)", "tone": "warning"},
    "verified": {"label": "Verified by authorized provider", "tone": "success"},
    "failed": {"label": "Verification failed", "tone": "danger"},
}


def aadhaar_integration_status():
    enabled = bool(current_app.config.get("AADHAAR_PROVIDER_ENABLED", False))
    name = current_app.config.get("AADHAAR_PROVIDER_NAME")
    url = current_app.config.get("AADHAAR_PROVIDER_API_URL")
    key = current_app.config.get("AADHAAR_PROVIDER_API_KEY")
    configured = enabled and bool(name and url and key)
    return {
        "enabled": configured,
        "provider_name": name if configured else None,
        "status_text": (
            f"Configured provider: {name}"
            if configured
            else "No authorized UIDAI-compliant provider integrated"
        ),
        "disclaimer": AADHAAR_DISCLAIMER,
    }


def issuer_api_status():
    enabled = bool(current_app.config.get("ISSUER_API_ENABLED", False))
    url = current_app.config.get("ISSUER_API_URL")
    key = current_app.config.get("ISSUER_API_KEY")
    configured = enabled and bool(url and key)
    return {
        "enabled": configured,
        "status_text": (
            "Authorized issuer API configured"
            if configured
            else "Issuer API not connected — admin manual verification active"
        ),
        "disclaimer": ISSUER_API_DISCLAIMER,
    }


def get_student_aadhaar_status(user_id):
    row = aadhaar_model.get_status(user_id)
    meta = AADHAAR_STATUS_META.get(row["status"], AADHAAR_STATUS_META["not_started"])
    row["label"] = meta["label"]
    row["tone"] = meta["tone"]
    row["integration"] = aadhaar_integration_status()
    return row


def request_aadhaar_verification(user_id):
    """Record a verification-pending workflow status.

    NEVER generates fake OTPs or marks Aadhaar as verified.
    """
    integ = aadhaar_integration_status()
    if not integ["enabled"]:
        aadhaar_model.set_status(
            user_id,
            status="pending_provider",
            provider_name=None,
            provider_reference=None,
        )
        return (
            False,
            "Aadhaar OTP authentication is unavailable because no authorized UIDAI-compliant "
            "provider is configured. Your status is set to 'Verification pending'.",
        )

    # Placeholder for real authorized provider call when credentials & SDK are approved.
    aadhaar_model.set_status(
        user_id,
        status="pending_provider",
        provider_name=integ["provider_name"],
        provider_reference=None,
    )
    return (
        False,
        f"Provider '{integ['provider_name']}' is configured in settings, but the live API "
        "adapter must be connected and tested against official provider documentation. "
        "Status remains 'Verification pending'.",
    )


def check_certificate_with_issuer_api(doc_row):
    """Hook for future authorized issuer API integration.

    Returns dict with connected=False unless an authorized API adapter is implemented.
    """
    integ = issuer_api_status()
    if not integ["enabled"]:
        return {
            "connected": False,
            "verified": False,
            "message": "No authorized issuer API is configured. Please use manual admin verification.",
        }
    return {
        "connected": False,
        "verified": False,
        "message": (
            "Issuer API credentials are present, but no issuer-specific adapter is connected. "
            "Please review manually."
        ),
    }
