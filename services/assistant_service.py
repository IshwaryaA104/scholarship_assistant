"""
services/assistant_service.py - Module 8: offline AI Scholarship Assistant.

Rule-based: detects the intent of a question from keywords, then answers using
the student's own data from the eligibility, document, readiness and deadline
services. No external API, no data leaves the application.

answer(user_id, question) returns:
    {"intent": str, "title": str, "lines": [str], "links": [dict], "suggestions": [str]}
Each link is {"label", "endpoint", "params"} so the page can call url_for().
"""
import re

from models import profile_model
from services import eligibility_service as es
from services import document_service as ds
from services import readiness_service as rs
from services import deadline_service as dl

SUGGESTIONS = [
    "Which scholarships am I eligible for?",
    "What documents am I missing?",
    "Which deadlines are close?",
    "How ready am I?",
    "What should I do next?",
    "Is my profile complete?",
]

STOPWORDS = {"scholarship", "scholarships", "award", "grant", "scheme", "sample",
             "assistance", "support", "example", "closed", "the", "for", "and"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _clean_name(name):
    return re.sub(r"^\s*sample\s*[-:]\s*", "", name or "", flags=re.I).strip()


def _words(text):
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def _has(q, *stems):
    return any(s in q for s in stems)


def _days_text(days):
    if days is None:
        return "no deadline listed"
    if days < 0:
        return "closed"
    if days == 0:
        return "closes today"
    return f"{days} day{'' if days == 1 else 's'} left"


def _reply(intent, title, lines, links=None, suggestions=None):
    return {
        "intent": intent,
        "title": title,
        "lines": lines,
        "links": links or [],
        "suggestions": suggestions or [],
    }


def _link(label, endpoint, **params):
    return {"label": label, "endpoint": endpoint, "params": params}


def _find_scholarships(question, scholarships):
    """Scholarships whose name matches the question. Returns the best ones (may be several on a tie)."""
    q_text = (question or "").lower()
    q_words = _words(question)
    best_score, best = 0, []
    for s in scholarships:
        name = _clean_name(s["name"]).lower()
        if name and name in q_text:
            score = 100
        else:
            sig = [w for w in _words(name) if w not in STOPWORDS and len(w) > 2]
            score = sum(1 for w in sig if w in q_words)
        if score > best_score:
            best_score, best = score, [s]
        elif score == best_score and score > 0:
            best.append(s)
    return best


# ---------------------------------------------------------------------------
# Intent handlers
# ---------------------------------------------------------------------------
def _help():
    return _reply(
        "help", "How can I help?",
        ["I can answer questions about your eligibility, documents, deadlines and readiness, "
         "using the details in your profile and checklist.",
         "You can also name a scholarship, for example: \"Tell me about the Merit Excellence scholarship\"."],
        suggestions=SUGGESTIONS)


def _eligibility(user_id, question):
    recs = [r for r in es.recommend_for_user(user_id) if not r["is_closed"]]
    q = question.lower()
    asking_why = _has(q, "why", "not eligible", "ineligible", "cannot", "can't", "reject")

    eligible = [r for r in recs if r["status"] == "eligible"]
    needs = [r for r in recs if r["status"] == "needs_info"]
    not_el = [r for r in recs if r["status"] == "not_eligible"]
    links = [_link("Open recommendations", "recommendations.index")]

    if not recs:
        return _reply(
            "eligibility",
            "No verified scholarships available",
            ["Verified scholarship records have not been added yet. An administrator can add official schemes from https://scholarships.gov.in/."],
            links,
            SUGGESTIONS[1:4],
        )
    if asking_why:
        if not not_el:
            return _reply("eligibility", "No blocked scholarships",
                          ["Good news: none of the open scholarships has a mandatory condition that you fail."],
                          links, SUGGESTIONS[:3])
        lines = [f"You don't meet a mandatory condition for {len(not_el)} open scholarship(s):"]
        for r in not_el[:5]:
            lines.append(f"• {_clean_name(r['scholarship']['name'])}: {r['summary']}")
        lines.append("Documents can't change this, so consider the scholarships you do qualify for.")
        return _reply("eligibility", "Why you're not eligible", lines, links, SUGGESTIONS[:3])

    lines = []
    if eligible:
        lines.append(f"You meet all mandatory conditions for {len(eligible)} open scholarship(s):")
        for r in eligible[:5]:
            lines.append(f"• {_clean_name(r['scholarship']['name'])} "
                         f"(match {r['match_score']}%, {_days_text(r['days_left'])})")
    else:
        lines.append("You don't fully qualify for any open scholarship yet.")
    if needs:
        lines.append(f"{len(needs)} more need extra profile information before they can be checked:")
        for r in needs[:3]:
            lines.append(f"• {_clean_name(r['scholarship']['name'])}")
        links.append(_link("Update my profile", "profile.edit_profile"))
    if not_el:
        lines.append(f"You don't qualify for {len(not_el)} (ask me \"why am I not eligible?\").")
    lines.append(es.DISCLAIMER)
    return _reply("eligibility", "Your eligibility", lines, links, SUGGESTIONS[1:4])


def _documents(user_id):
    summary = ds.summary(user_id)
    docs = ds.list_documents(user_id)
    unverified = [d for d in docs if d["status"] != "verified"]
    links = [_link("Open my documents", "documents.index")]

    if not unverified:
        return _reply("documents", "Documents",
                      [f"All {summary['total']} documents are verified. Nice work!"],
                      links, SUGGESTIONS[2:5])
    unverified.sort(key=lambda d: (
        0 if d["status"] == "rejected" else 1 if d["status"] == "missing" else 2,
        -d["needed_by"],
    ))
    lines = [
        f"Verified: {summary['verified']} of {summary['total']} · "
        f"Pending: {summary['pending']} · Rejected: {summary['rejected']} · "
        f"Missing: {summary['missing']}."
    ]
    for d in unverified[:6]:
        label = d["status_label"]
        extra = f" (Reason: {d['rejection_reason']})" if d["status"] == "rejected" and d.get("rejection_reason") else ""
        lines.append(f"• {d['name']}: {label}{extra}")
    return _reply("documents", "Your document verification status", lines, links, SUGGESTIONS[2:5])


def _deadlines(user_id):
    items = dl.build_deadlines(user_id)
    open_items = [i for i in items if i["urgency"] in ("urgent", "soon", "later") and not i["is_applied"]]
    links = [_link("Open deadline tracker", "deadlines.index")]
    if not open_items:
        return _reply("deadlines", "Deadlines",
                      ["No open deadlines are left, or you've applied to everything."],
                      links, SUGGESTIONS[:3])
    urgent = [i for i in open_items if i["urgency"] == "urgent"]
    lines = []
    if urgent:
        lines.append(f"{len(urgent)} deadline(s) within 7 days:")
        for i in urgent:
            lines.append(f"• {_clean_name(i['scholarship']['name'])}: {_days_text(i['days_left'])} "
                         f"(closes {i['scholarship']['closes_on']}, your status: {i['status_label']})")
    lines.append("Next deadlines:")
    for i in open_items[:5]:
        lines.append(f"• {_clean_name(i['scholarship']['name'])}: {_days_text(i['days_left'])}")
    lines.append("Always confirm the date on the official scholarship portal (https://scholarships.gov.in/).")
    return _reply("deadlines", "Upcoming deadlines", lines, links, SUGGESTIONS[:2] + SUGGESTIONS[3:4])


def _readiness(user_id):
    ov = rs.overview(user_id)
    links = [_link("Open readiness analyzer", "readiness.index")]
    if not ov["count"]:
        return _reply("readiness", "Readiness", ["There are no open scholarships to analyze right now."],
                      links, SUGGESTIONS[:3])
    best = ov["best"]
    lines = [f"Across {ov['count']} open scholarship(s), your average readiness is {ov['average']}%. "
             f"{ov['ready']} are fully ready.",
             f"Your best match is {_clean_name(best['scholarship']['name'])} at {best['score']}% "
             f"({best['level']})."]
    if best["actions"]:
        lines.append(f"Top step for it: {best['actions'][0]['title']}.")
    links.append(_link("See the best match plan", "readiness.detail",
                       scholarship_id=best["scholarship"]["id"]))
    return _reply("readiness", "Your readiness", lines, links, ["What should I do next?"] + SUGGESTIONS[1:3])


def _next_steps(user_id):
    ov = rs.overview(user_id)
    if not ov["best"]:
        return _help()
    best = ov["best"]
    lines = [f"Focus on {_clean_name(best['scholarship']['name'])} "
             f"(readiness {best['score']}%, {_days_text(best['days_left'])}). Your next steps:"]
    for a in best["actions"][:4]:
        lines.append(f"• [{a['priority'].title()}] {a['title']}")
    if not best["actions"]:
        lines.append("Nothing is left to fix. Check the official website and apply before the deadline.")
    links = [_link("Open full action plan", "readiness.detail", scholarship_id=best["scholarship"]["id"])]
    return _reply("next", "What to do next", lines, links, SUGGESTIONS[1:3])


def _profile(user_id):
    profile = profile_model.get_profile(user_id)
    pct, missing = profile_model.profile_completeness(profile)
    links = [_link("Edit my profile", "profile.edit_profile")]
    if profile is None:
        return _reply("profile", "Profile",
                      ["You haven't created your profile yet. It's needed to check eligibility."],
                      [_link("Create my profile", "profile.edit_profile")], SUGGESTIONS[:2])
    if not missing:
        return _reply("profile", "Profile", ["Your profile is 100% complete."], links, SUGGESTIONS[:3])
    names = [es.FIELD_LABELS.get(m, m.replace("_", " ").title()) for m in missing]
    return _reply("profile", "Profile",
                  [f"Your profile is {pct:g}% complete.",
                   "Still missing: " + ", ".join(names) + ".",
                   "Income, category and similar details are optional, but some scholarships "
                   "can't be checked without them."],
                  links, SUGGESTIONS[:3])


def _scholarship_answer(user_id, s, question):
    q = question.lower()
    name = _clean_name(s["name"])
    sid = s["id"]
    a = rs.analyze_scholarship(user_id, sid)
    if a is None:
        return _help()
    elig = a["eligibility"]
    links = [_link("Eligibility analysis", "recommendations.detail", scholarship_id=sid),
             _link("Readiness plan", "readiness.detail", scholarship_id=sid)]

    if _has(q, "document", "paper", "certificate"):
        docs = a["documents"]
        lines = [f"For {name}, {docs['mandatory_verified']} of {docs['mandatory_total']} mandatory documents are verified."]
        for d in docs["documents"]:
            lines.append(f"• {d['name']}: {d['status_label']} ({'required' if d['mandatory'] else 'optional'})")
        return _reply("scholarship", f"Documents for {name}", lines,
                      [_link("Update my documents", "documents.index")] + links, SUGGESTIONS[:2])

    if _has(q, "deadline", "close", "last date", "due", "when"):
        closes = s["closes_on"] or "not listed"
        return _reply("scholarship", f"Deadline for {name}",
                      [f"It closes on {closes} ({_days_text(a['days_left'])}).",
                       "Confirm the date on the official website."],
                      [_link("Deadline tracker", "deadlines.index")] + links, SUGGESTIONS[:2])

    amount = f"₹{int(s['amount']):,}" if s["amount"] else "amount not listed"
    lines = [f"{name} by {s['provider'] or 'an unlisted provider'}: {amount}, {_days_text(a['days_left'])}.",
             f"Eligibility: {elig['status_label']} (match {elig['match_score']}%). {elig['summary']}",
             f"Readiness: {a['score']}% ({a['level']})."]
    for act in a["actions"][:3]:
        lines.append(f"• [{act['priority'].title()}] {act['title']}")
    return _reply("scholarship", name, lines, links, SUGGESTIONS[:3])


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def answer(user_id, question):
    """Answer one question from the student's own data."""
    question = (question or "").strip()[:300]
    if not question:
        return _help()
    q = question.lower()
    tokens = _words(question)

    # A named scholarship gets a focused answer.
    from models import scholarship_model
    matches = _find_scholarships(question, scholarship_model.get_all_scholarships() or [])
    if len(matches) == 1:
        return _scholarship_answer(user_id, matches[0], question)
    if len(matches) > 1:
        names = [_clean_name(m["name"]) for m in matches[:4]]
        return _reply("clarify", "Which scholarship?",
                      ["Your question matches more than one scholarship: " + "; ".join(names) + ".",
                       "Please include more of the name."],
                      suggestions=[f"Tell me about {n}" for n in names[:3]])

    if _has(q, "next", "what should i do", "what do i do", "action", "priority", "start"):
        return _next_steps(user_id)
    if _has(q, "document", "paper", "certificate", "marksheet", "passbook", "aadhaar"):
        return _documents(user_id)
    if _has(q, "deadline", "closing", "closes", "last date", "due", "urgent", "when"):
        return _deadlines(user_id)
    if _has(q, "ready", "readiness", "score", "prepared", "prepare"):
        return _readiness(user_id)
    if _has(q, "eligib", "qualif", "recommend", "match", "which scholarship", "can i apply", "why"):
        return _eligibility(user_id, question)
    if _has(q, "profile", "complete", "details", "information"):
        return _profile(user_id)
    if tokens & {"hi", "hello", "hey", "help", "thanks", "thank"}:
        return _help()

    return _reply("unknown", "I didn't understand that",
                  ["I can answer questions about your eligibility, documents, deadlines, readiness and profile, "
                   "or about a scholarship by name. Try one of the questions below."],
                  suggestions=SUGGESTIONS)