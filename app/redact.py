"""Remove contact details and surnames from free text before it is stored in
the relationship record or sent to a model. Runs locally; no model involved.

Redaction is a safety net, not the boundary. The boundary is that the vault
fields never reach ops.db at all.
"""
from __future__ import annotations

import re

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("[email]", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("[link]", re.compile(r"\b(?:https?://|www\.)\S+", re.I)),
    ("[ssn]", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("[phone]", re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")),
    ("[address]", re.compile(
        r"\b\d{1,5}\s+(?:[A-Z][\w.]*\s+){1,3}"
        r"(?:St|Street|Ave|Avenue|Blvd|Rd|Road|Dr|Drive|Ln|Lane|Way|Ct|Court|Pkwy|Hwy)\b\.?",
    )),
    ("[zip]", re.compile(r"\b7[3-9]\d{3}(?:-\d{4})?\b")),  # Texas ZIP ranges
]


def redact(text: str, surnames: tuple[str, ...] = ()) -> tuple[str, int]:
    """Return (redacted_text, number_of_spans_removed)."""
    if not text:
        return text, 0
    hits = 0
    for label, pattern in _PATTERNS:
        text, n = pattern.subn(label, text)
        hits += n
    for name in surnames:
        name = name.strip()
        if len(name) >= 2:
            text, n = re.subn(rf"\b{re.escape(name)}\b", "[surname]", text, flags=re.I)
            hits += n
    return text, hits


def contains_contact_details(text: str) -> bool:
    """True if any contact-detail pattern is still present. Used by the leak test."""
    return any(p.search(text or "") for label, p in _PATTERNS if label in {"[email]", "[phone]", "[ssn]"})
