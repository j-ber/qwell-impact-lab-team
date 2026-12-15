"""Identity vault: the only place a volunteer's real identity is stored.

Decision (option A, pseudonymous): legal name, email, phone and ZIP live here
and nowhere else. Every other module works with `vol_ref` and a chosen name.

Rules this module enforces
- Only `intake` writes identities. Reads that reveal identity require an
  allowed actor and a reason, and every one is written to `access_log`.
- Contact routes are matched by HMAC digest, so dedupe never compares raw
  emails or phone numbers outside this file.
- Agent, digest and outbox-drafting code must not import this module.
  tests/test_intake.py checks that boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app import config

# Who may reveal an identity, and why. Anything else raises.
REVEAL_ACTORS = {
    "ops_lead": "General Operations Lead placing or supporting a volunteer",
    "outbox_resolver": "Swap vol_ref for an address after a person approves a draft",
    "agreement_esign": "Record the legal name on the signed agreement",
    "preference_check": "Look up current contact preferences by address; the address is never returned",
}

_REF_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L, U

SCHEMA = """
CREATE TABLE IF NOT EXISTS identities (
    vol_ref      TEXT PRIMARY KEY,
    chosen_name  TEXT NOT NULL,
    signup_last_name TEXT,          -- as typed on the form; not a legal name
    email        TEXT,
    phone        TEXT,
    zip          TEXT,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_digests (
    kind    TEXT NOT NULL CHECK (kind IN ('email', 'phone')),
    digest  TEXT NOT NULL,
    vol_ref TEXT NOT NULL REFERENCES identities(vol_ref),
    PRIMARY KEY (kind, digest)
);
CREATE TABLE IF NOT EXISTS external_ids (
    vol_ref     TEXT NOT NULL REFERENCES identities(vol_ref),
    system      TEXT NOT NULL,      -- signup, volunteer, donor, person
    external_id TEXT NOT NULL,
    linked_by   TEXT NOT NULL,      -- how the link was made: email_digest, story_profile, form
    PRIMARY KEY (system, external_id)
);
CREATE TABLE IF NOT EXISTS agreements (
    vol_ref    TEXT NOT NULL REFERENCES identities(vol_ref),
    legal_name TEXT NOT NULL,
    version    TEXT NOT NULL,
    signed_on  TEXT NOT NULL,
    PRIMARY KEY (vol_ref, version)
);
CREATE TABLE IF NOT EXISTS access_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    at      TEXT NOT NULL,
    actor   TEXT NOT NULL,
    action  TEXT NOT NULL,
    vol_ref TEXT,
    reason  TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class ContactRoute:
    vol_ref: str
    chosen_name: str
    email: str | None
    phone: str | None


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 10 else digits


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Vault:
    def __init__(self, path: Path | None = None, key: bytes | None = None):
        self.path = Path(path or config.VAULT_DB)
        config.ensure_local_dir(self.path.parent)
        self._key = key or config.dedupe_key(self.path.parent)
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        os.chmod(self.path, 0o600)

    # ---- hashing -------------------------------------------------------
    def digest(self, kind: str, value: str) -> str | None:
        norm = normalize_email(value) if kind == "email" else normalize_phone(value)
        if not norm:
            return None
        return hmac.new(self._key, f"{kind}:{norm}".encode(), hashlib.sha256).hexdigest()

    # ---- writes (intake only) -----------------------------------------
    def new_vol_ref(self) -> str:
        while True:
            ref = "V-" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(6))
            if not self.db.execute("SELECT 1 FROM identities WHERE vol_ref=?", (ref,)).fetchone():
                return ref

    def find_matches(self, email: str, phone: str) -> dict[str, str]:
        """Return {'email': vol_ref, 'phone': vol_ref} for any digest already on file."""
        found = {}
        for kind, value in (("email", email), ("phone", phone)):
            d = self.digest(kind, value) if value else None
            if d:
                row = self.db.execute(
                    "SELECT vol_ref FROM contact_digests WHERE kind=? AND digest=?", (kind, d)
                ).fetchone()
                if row:
                    found[kind] = row[0]
        return found

    def create_identity(self, chosen_name: str, last_name: str, email: str, phone: str, zip_code: str) -> str:
        ref = self.new_vol_ref()
        self.db.execute(
            "INSERT INTO identities VALUES (?,?,?,?,?,?,?)",
            (ref, chosen_name, last_name or None, email or None, phone or None, zip_code or None, _now()),
        )
        self.add_contact_digests(ref, email, phone)
        self._log("intake", "create_identity", ref, "new signup")
        return ref

    def add_contact_digests(self, vol_ref: str, email: str, phone: str) -> None:
        for kind, value in (("email", email), ("phone", phone)):
            d = self.digest(kind, value) if value else None
            if d:
                self.db.execute(
                    "INSERT OR IGNORE INTO contact_digests VALUES (?,?,?)", (kind, d, vol_ref)
                )

    def link_external_id(self, vol_ref: str, system: str, external_id: str, linked_by: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO external_ids VALUES (?,?,?,?)",
            (vol_ref, system, external_id, linked_by),
        )

    def record_agreement(self, vol_ref: str, legal_name: str, version: str, signed_on: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO agreements VALUES (?,?,?,?)",
            (vol_ref, legal_name.strip(), version, signed_on),
        )
        self._log("agreement_esign", "record_agreement", vol_ref, f"agreement {version}")

    # ---- reads that do not reveal identity -----------------------------
    def vol_ref_for(self, system: str, external_id: str) -> str | None:
        row = self.db.execute(
            "SELECT vol_ref FROM external_ids WHERE system=? AND external_id=?", (system, external_id)
        ).fetchone()
        return row[0] if row else None

    def external_ids(self, vol_ref: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for system, ext in self.db.execute(
            "SELECT system, external_id FROM external_ids WHERE vol_ref=? ORDER BY system, external_id",
            (vol_ref,),
        ):
            out.setdefault(system, []).append(ext)
        return out

    # ---- reads that reveal identity (logged) ---------------------------
    def resolve_contact(self, vol_ref: str, actor: str, reason: str) -> ContactRoute:
        self._check_actor(actor, reason)
        row = self.db.execute(
            "SELECT vol_ref, chosen_name, email, phone FROM identities WHERE vol_ref=?", (vol_ref,)
        ).fetchone()
        if not row:
            raise KeyError(vol_ref)
        self._log(actor, "resolve_contact", vol_ref, reason)
        self.db.commit()
        return ContactRoute(*row)

    def access_log(self) -> list[tuple]:
        return self.db.execute("SELECT at, actor, action, vol_ref, reason FROM access_log ORDER BY id").fetchall()

    # ---- internals -----------------------------------------------------
    def _check_actor(self, actor: str, reason: str) -> None:
        if actor not in REVEAL_ACTORS:
            self._log(actor, "denied", None, reason or "no reason")
            self.db.commit()
            raise PermissionError(f"{actor!r} may not read identities")
        if not reason or not reason.strip():
            raise PermissionError("a reason is required to read an identity")

    def _log(self, actor: str, action: str, vol_ref: str | None, reason: str) -> None:
        self.db.execute(
            "INSERT INTO access_log (at, actor, action, vol_ref, reason) VALUES (?,?,?,?,?)",
            (_now(), actor, action, vol_ref, reason),
        )

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def close(self) -> None:
        self.db.close()
