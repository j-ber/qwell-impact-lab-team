"""Relationship record: what the agent, the digest and the outbox may read.

Shared schema for the whole team. It holds no email, phone, ZIP, last name or
legal name: people are `vol_ref` plus a chosen name. Free text arrives here
already redacted (app.redact). Research and survey data have no table here on
purpose.

Teammates: read with `OpsStore().volunteers()` / `.flags()` or open
.local/ops.db read-only. Person 1 owns this file; ask before changing columns.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS volunteers (
    vol_ref           TEXT PRIMARY KEY,
    chosen_name       TEXT NOT NULL,
    language          TEXT NOT NULL DEFAULT 'en',   -- reply in this language
    preferred_channel TEXT,                          -- email, text, phone
    pipeline          TEXT NOT NULL,                 -- volunteer, handoff_cro, withdrawn
    form_status       TEXT,                          -- latest status on the form
    remote_only       INTEGER NOT NULL DEFAULT 0,
    needs_person      INTEGER NOT NULL DEFAULT 0,    -- a person must act before the agent drafts
    also_donor        INTEGER NOT NULL DEFAULT 0,    -- donor link lives in the vault
    first_signup_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signups (
    source_ref        TEXT PRIMARY KEY,              -- SU-xxxx; joins to /org/activation person_ref
    vol_ref           TEXT NOT NULL REFERENCES volunteers(vol_ref),
    submitted_at      TEXT NOT NULL,
    how_to_help       TEXT,
    skills_text       TEXT,
    availability_text TEXT,
    interests_text    TEXT,
    lead_notes        TEXT,
    consented_purposes TEXT,                         -- ';'-joined, as ticked on the form
    form_status       TEXT,
    first_reply_on    TEXT,
    redactions        INTEGER NOT NULL DEFAULT 0     -- how many spans app.redact removed
);
CREATE TABLE IF NOT EXISTS flags (
    vol_ref    TEXT NOT NULL REFERENCES volunteers(vol_ref),
    source_ref TEXT NOT NULL,
    flag       TEXT NOT NULL,     -- see app.triage.FLAGS
    route      TEXT NOT NULL,     -- person_now, ops_lead, cro, preference_gate, agent
    detail     TEXT NOT NULL,
    PRIMARY KEY (vol_ref, source_ref, flag)
);
CREATE TABLE IF NOT EXISTS purpose_overrides (
    vol_ref TEXT NOT NULL REFERENCES volunteers(vol_ref),
    purpose TEXT NOT NULL,        -- fundraising_appeals, program_updates, volunteer_asks, event_invites
    status  TEXT NOT NULL,        -- opted_out, paused
    until   TEXT,
    source  TEXT NOT NULL,        -- where the person said it
    PRIMARY KEY (vol_ref, purpose)
);
"""


class OpsStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.OPS_DB)
        config.ensure_local_dir(self.path.parent)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def has_signup(self, source_ref: str) -> bool:
        return self.db.execute("SELECT 1 FROM signups WHERE source_ref=?", (source_ref,)).fetchone() is not None

    def volunteers(self, pipeline: str | None = None) -> list[sqlite3.Row]:
        if pipeline:
            return self.db.execute("SELECT * FROM volunteers WHERE pipeline=? ORDER BY first_signup_at", (pipeline,)).fetchall()
        return self.db.execute("SELECT * FROM volunteers ORDER BY first_signup_at").fetchall()

    def volunteer(self, vol_ref: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM volunteers WHERE vol_ref=?", (vol_ref,)).fetchone()

    def vol_ref_for_signup(self, source_ref: str) -> str | None:
        row = self.db.execute("SELECT vol_ref FROM signups WHERE source_ref=?", (source_ref,)).fetchone()
        return row["vol_ref"] if row else None

    def signups_for(self, vol_ref: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM signups WHERE vol_ref=? ORDER BY submitted_at", (vol_ref,)).fetchall()

    def flags(self, route: str | None = None) -> list[sqlite3.Row]:
        if route:
            return self.db.execute("SELECT * FROM flags WHERE route=? ORDER BY source_ref", (route,)).fetchall()
        return self.db.execute("SELECT * FROM flags ORDER BY source_ref").fetchall()

    def purpose_overrides(self, vol_ref: str) -> dict[str, sqlite3.Row]:
        return {r["purpose"]: r for r in self.db.execute("SELECT * FROM purpose_overrides WHERE vol_ref=?", (vol_ref,))}

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def close(self) -> None:
        self.db.close()
