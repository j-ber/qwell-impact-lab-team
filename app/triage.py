"""Rule-based triage that runs on every signup BEFORE any model sees it.

Rules are deliberately simple and conservative: a false alarm costs the ops
lead one glance, a miss can cost a person. Anything routed to `person_now`
or `ops_lead` blocks automatic drafting until a person clears it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CRISIS_RESOURCES = (
    "988 Suicide & Crisis Lifeline: call or text 988 (US). "
    "The Trevor Project: 1-866-488-7386, or text START to 678-678. "
    "Trans Lifeline: 877-565-8860. In immediate danger: 911."
)

# flag -> route. Routes: person_now (drop everything), ops_lead (a person decides
# before the agent drafts), cro (leave the volunteer pipeline), preference_gate
# (outbox must honor it), agent (the matching agent uses it as a constraint).
FLAGS = {
    "crisis": "person_now",
    "complaint": "ops_lead",
    "data_request": "ops_lead",
    "accommodation": "ops_lead",
    "business_partnership": "cro",
    "paused": "preference_gate",
    "withdrawn": "preference_gate",
    "fundraising_opt_out_in_text": "preference_gate",
    "remote_only": "agent",
    "reply_in_language": "agent",
    "possible_duplicate": "ops_lead",
    "duplicate_linked": "agent",
}

_CRISIS = re.compile(
    r"suicid|kill (?:my|him|her|them)sel|end (?:it|my life)|self[- ]harm|hurt(?:ing)? myself|"
    r"don'?t want to (?:be here|live)|no reason to live|not safe at home|unsafe at home",
    re.I,
)
_COMPLAINT = re.compile(r"\bcomplain|treated (?:me )?(?:badly|poorly)|\brude\b|disrespect|harass", re.I)
_DATA_REQUEST = re.compile(r"delete my|remove my (?:info|data|account)|my (?:personal )?data|what do you (?:know|have) about me", re.I)
_ACCOMMODATION = re.compile(
    # "I can help with ASL" is a skill, not a need: only flag a stated need.
    r"wheelchair|step[- ]free|accessib|disabilit|mobility|seated task|hard of hearing|\bdeaf\b|hearing aid|"
    r"need(?:s)? (?:an? )?(?:ASL|interpreter|captions)|service animal|can'?t (?:stand|climb|walk)",
    re.I,
)
_BUSINESS = re.compile(r"\bI own\b|\bmy (?:shop|store|business|cafe|café|restaurant|bar)\b|partnering|partner with", re.I)
_REMOTE_ONLY = re.compile(
    r"\bonly\b[^.]{0,40}\b(?:online|remote(?:ly)?|from home|virtual)\b|"
    r"can'?t do in[- ]person|no in[- ]person|remote only",
    re.I,
)
_FUNDRAISING_OPT_OUT = re.compile(
    r"(?:don'?t|do not|no|stop)\s+(?:send(?:ing)?\s+(?:me\s+)?)?(?:any\s+|extra\s+|more\s+)*"
    r"(?:donation|fundrais\w*|giving|appeal)",
    re.I,
)
_SPANISH_MARKERS = re.compile(
    r"\b(?:hablo|puedo|los|las|por|para|que|con|una|del|español|sábados?|mañana|ayudar|familias)\b", re.I
)


@dataclass(frozen=True)
class Flag:
    flag: str
    route: str
    detail: str


def detect_language(text: str) -> str:
    return "es" if len(_SPANISH_MARKERS.findall(text or "")) >= 3 else "en"


def triage(row: dict[str, str]) -> list[Flag]:
    """Flags for one signup row (raw form text; nothing leaves this machine)."""
    words = " ".join(
        row.get(k, "") or ""
        for k in ("skills_free_text", "availability_free_text", "interests_free_text", "notes")
    )
    out: list[Flag] = []

    def add(flag: str, detail: str) -> None:
        out.append(Flag(flag, FLAGS[flag], detail))

    if _CRISIS.search(words):
        add("crisis", "Possible crisis wording. A person responds now with: " + CRISIS_RESOURCES)
    if _COMPLAINT.search(words):
        add("complaint", "Mentions a complaint. A person replies.")
    if _DATA_REQUEST.search(words):
        add("data_request", "Asks about their own data. A person replies.")
    if _ACCOMMODATION.search(words):
        add("accommodation", "Shared an access need. A person confirms the site before any offer.")
    if "Partner my business" in (row.get("how_to_help") or "") or _BUSINESS.search(words):
        add("business_partnership", "Business partnership enquiry. Hand to the CRO, not volunteer placement.")
    if _REMOTE_ONLY.search(words):
        add("remote_only", "Offer remote tasks only.")
    if _FUNDRAISING_OPT_OUT.search(words):
        add("fundraising_opt_out_in_text", "Asked in their own words for no donation emails. Treat fundraising_appeals as opted out.")
    lang = detect_language(words)
    if lang != "en":
        add("reply_in_language", f"Wrote in '{lang}'. Reply in '{lang}'.")
    status = (row.get("status") or "").strip()
    if status == "paused":
        add("paused", (row.get("notes") or "Paused on the form.").strip())
    elif status == "withdrawn":
        add("withdrawn", "Withdrawn. No messages.")
    return out
