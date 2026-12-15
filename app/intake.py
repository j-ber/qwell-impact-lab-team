"""Intake: turn a website signup into a vault identity + a pseudonymous record.

    python -m app.intake            # load data/.../signups.csv into .local/
    python -m app.intake --reset    # delete .local/*.db first, then load

Every form column has a declared destination (FIELD_POLICY). A column that is
not declared, or that looks like something QWELL must never collect, stops
the load. That makes the "do_not_collect" lists in onboarding_steps.json
enforceable instead of advisory.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

from app import config
from app.ops_store import OpsStore
from app.redact import contains_contact_details, redact
from app.triage import Flag, detect_language, triage
from app.vault import Vault

# column -> where it goes. vault: identity only. ops: relationship record.
# ops_redacted: relationship record after app.redact. system: bookkeeping.
FIELD_POLICY = {
    "signup_id": "system",
    "submitted_at": "system",
    "status_updated": "system",
    "first_name": "chosen_name",       # ops + vault; the name the person chose to give
    "last_name": "vault",
    "email": "vault",
    "phone": "vault",
    "zip": "vault",
    "volunteer_id": "vault_link",
    "how_to_help": "ops",
    "skills_free_text": "ops_redacted",
    "availability_free_text": "ops_redacted",
    "interests_free_text": "ops_redacted",
    "notes": "ops_redacted",
    "preferred_contact": "ops",
    "ok_to_contact_for": "ops",
    "status": "ops",
    "first_reply_on": "ops",
}

# From onboarding_steps.json "do_not_collect" and GUARDRAILS.md.
FORBIDDEN_COLUMN = re.compile(
    r"birth|dob|gender|orientation|sexual|pronoun_history|ssn|social_security|"
    r"immigration|citizenship|diagnos|health|medical|survey|wellbeing|member_ref|government_id|password",
    re.I,
)

PURPOSES = {"volunteer_asks", "program_updates", "event_invites", "fundraising_appeals"}


class IntakeError(ValueError):
    pass


def check_columns(columns: list[str]) -> None:
    bad = [c for c in columns if FORBIDDEN_COLUMN.search(c)]
    if bad:
        raise IntakeError(f"Refusing to load columns QWELL must not collect: {bad}")
    unknown = [c for c in columns if c not in FIELD_POLICY]
    if unknown:
        raise IntakeError(f"Undeclared columns {unknown}. Add each to FIELD_POLICY with a destination first.")


def _purposes(raw: str) -> str:
    items = [p.strip() for p in (raw or "").split(";") if p.strip()]
    unknown = set(items) - PURPOSES
    if unknown:
        raise IntakeError(f"Unknown contact purposes {sorted(unknown)}")
    return ";".join(sorted(items))


def ingest_signup(row: dict[str, str], vault: Vault, ops: OpsStore) -> dict:
    """Ingest one signup. Idempotent on signup_id. Returns what happened."""
    source_ref = row["signup_id"].strip()
    if ops.has_signup(source_ref):
        return {"source_ref": source_ref, "result": "already_loaded"}

    chosen_name = (row.get("first_name") or "").strip()
    if not chosen_name:
        raise IntakeError(f"{source_ref}: a chosen name is required")
    email, phone = (row.get("email") or "").strip(), (row.get("phone") or "").strip()
    if not email and not phone:
        raise IntakeError(f"{source_ref}: one contact route (email or phone) is required")

    flags: list[Flag] = triage(row)
    matches = vault.find_matches(email, phone)
    result = "new"

    try:
        if "email" in matches:
            # Same normalized email: same person. Link, don't create.
            vol_ref = matches["email"]
            vault.add_contact_digests(vol_ref, email, phone)
            result = "linked_duplicate"
            flags.append(Flag("duplicate_linked", "agent",
                              f"Same person as an earlier signup; reply once, and acknowledge the wait."))
        else:
            vol_ref = vault.create_identity(chosen_name, row.get("last_name", ""), email, phone, row.get("zip", ""))
            if "phone" in matches:
                # Phones get shared (families, work lines). A person decides.
                result = "possible_duplicate"
                flags.append(Flag("possible_duplicate", "ops_lead",
                                  f"Shares a phone number with {matches['phone']}; confirm before merging."))

        vault.link_external_id(vol_ref, "signup", source_ref, "form")
        if (row.get("volunteer_id") or "").strip():
            vault.link_external_id(vol_ref, "volunteer", row["volunteer_id"].strip(), "form")

        surnames = tuple(n for n in [(row.get("last_name") or "").strip()] if n)
        texts, hits = {}, 0
        for col in ("skills_free_text", "availability_free_text", "interests_free_text", "notes"):
            texts[col], n = redact(row.get(col, ""), surnames)
            hits += n

        words = " ".join(row.get(c, "") or "" for c in ("skills_free_text", "availability_free_text", "interests_free_text"))
        names = {f.flag for f in flags}
        pipeline = ("handoff_cro" if "business_partnership" in names
                    else "withdrawn" if "withdrawn" in names else "volunteer")
        needs_person = int(any(f.route in ("person_now", "ops_lead") for f in flags))

        existing = ops.volunteer(vol_ref)
        if existing is None:
            ops.db.execute(
                "INSERT INTO volunteers (vol_ref, chosen_name, language, preferred_channel, pipeline, "
                "form_status, remote_only, needs_person, first_signup_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (vol_ref, chosen_name, detect_language(words), row.get("preferred_contact") or None,
                 pipeline, row.get("status") or None, int("remote_only" in names), needs_person,
                 row["submitted_at"]),
            )
        else:
            # Later signup from the same person: latest form wins for status and
            # channel; constraints and the need for a person only ever add up.
            ops.db.execute(
                "UPDATE volunteers SET form_status=?, preferred_channel=COALESCE(?, preferred_channel), "
                "remote_only=MAX(remote_only, ?), needs_person=MAX(needs_person, ?) WHERE vol_ref=?",
                (row.get("status") or None, row.get("preferred_contact") or None,
                 int("remote_only" in names), needs_person, vol_ref),
            )

        ops.db.execute(
            "INSERT INTO signups VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (source_ref, vol_ref, row["submitted_at"], row.get("how_to_help"),
             texts["skills_free_text"], texts["availability_free_text"], texts["interests_free_text"],
             texts["notes"] or None, _purposes(row.get("ok_to_contact_for", "")),
             row.get("status") or None, row.get("first_reply_on") or None, hits),
        )
        for f in flags:
            ops.db.execute("INSERT OR REPLACE INTO flags VALUES (?,?,?,?,?)",
                           (vol_ref, source_ref, f.flag, f.route, f.detail))
        if "paused" in names:
            ops.db.execute("INSERT OR REPLACE INTO purpose_overrides VALUES (?,?,?,?,?)",
                           (vol_ref, "volunteer_asks", "paused", _pause_until(row.get("notes", "")),
                            f"{source_ref} notes"))
        if "fundraising_opt_out_in_text" in names:
            ops.db.execute("INSERT OR REPLACE INTO purpose_overrides VALUES (?,?,?,?,?)",
                           (vol_ref, "fundraising_appeals", "opted_out", None, f"{source_ref} free text"))

        vault.commit()
        ops.commit()
    except Exception:
        vault.rollback()
        ops.rollback()
        raise
    return {"source_ref": source_ref, "vol_ref": vol_ref, "result": result, "flags": sorted(names)}


def _pause_until(notes: str) -> str | None:
    return "2027-01-01" if re.search(r"\bJanuary\b", notes or "") else None


def link_donors(vault: Vault, ops: OpsStore, donors_csv: Path, alex_profile: Path) -> list[tuple[str, str, str]]:
    """Link volunteers to donor records by email digest only. Never by name:
    the donor file has a dozen different people called Alex."""
    linked = []
    with open(donors_csv, newline="") as fh:
        for d in csv.DictReader(fh):
            digest = vault.digest("email", d["email"]) if d.get("email") else None
            if not digest:
                continue
            row = vault.db.execute(
                "SELECT vol_ref FROM contact_digests WHERE kind='email' AND digest=?", (digest,)
            ).fetchone()
            if row:
                vault.link_external_id(row[0], "donor", d["donor_id"], "email_digest")
                linked.append((row[0], d["donor_id"], "email_digest"))
    if alex_profile.exists():
        ids = json.loads(alex_profile.read_text())["person"]["ids"]
        ref = vault.vol_ref_for("signup", ids["signup"])
        if ref:
            for system in ("person", "volunteer", "donor"):
                vault.link_external_id(ref, system, ids[system], "story_profile")
            linked.append((ref, ids["donor"], "story_profile"))
    for ref, _, _ in linked:
        ops.db.execute("UPDATE volunteers SET also_donor=1 WHERE vol_ref=?", (ref,))
    vault.commit()
    ops.commit()
    return linked


def leak_check(ops: OpsStore, vault: Vault) -> list[str]:
    """No identity value from the vault may appear in ops.db.

    Emails, phones and ZIPs are checked against every row. A surname is checked
    only against that person's own rows: "Grant" is one volunteer's surname and
    also the word in "grant writing" in other people's signups.
    """
    problems = []
    global_secrets: set[str] = set()
    surname_of: dict[str, str] = {}
    for ref, email, phone, last, zip_code in vault.db.execute(
        "SELECT vol_ref, email, phone, signup_last_name, zip FROM identities"
    ):
        global_secrets |= {v.lower() for v in (email, phone, zip_code) if v}
        if last and len(last) >= 2:
            surname_of[ref] = last.lower()
    for table in ("volunteers", "signups", "flags", "purpose_overrides"):
        for r in ops.db.execute(f"SELECT * FROM {table}"):
            blob = " ".join(str(v) for v in tuple(r) if v is not None)
            low = blob.lower()
            if contains_contact_details(blob):
                problems.append(f"{table}: contact-detail pattern in {blob[:60]!r}")
            for s in global_secrets:
                if s in low:
                    problems.append(f"{table}: vault value {s!r} found")
            own = surname_of.get(r["vol_ref"])
            if own and re.search(rf"\b{re.escape(own)}\b", low):
                problems.append(f"{table}: {r['vol_ref']}'s surname found in their own record")
    return problems


def load(csv_path: Path, vault: Vault, ops: OpsStore) -> dict:
    with open(csv_path, newline="") as fh:
        reader = csv.DictReader(fh)
        check_columns(reader.fieldnames or [])
        rows = sorted(reader, key=lambda r: r["submitted_at"])  # earliest signup owns the vol_ref
    results = [ingest_signup(r, vault, ops) for r in rows]
    donors = link_donors(vault, ops, config.DONORS_CSV, config.ALEX_PROFILE)
    return {
        "signups_read": len(rows),
        "people": len(ops.volunteers()),
        "results": dict(Counter(r["result"] for r in results)),
        "pipeline": dict(Counter(v["pipeline"] for v in ops.volunteers())),
        "flags_by_route": dict(Counter(f["route"] for f in ops.flags())),
        "donor_links": len(donors),
        "leaks": leak_check(ops, vault),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", type=Path, default=config.SIGNUPS_CSV)
    ap.add_argument("--reset", action="store_true", help="delete .local/vault.db and ops.db first")
    args = ap.parse_args(argv)
    if args.reset:
        for p in (config.VAULT_DB, config.OPS_DB):
            p.unlink(missing_ok=True)
    vault, ops = Vault(), OpsStore()
    try:
        summary = load(args.csv, vault, ops)
    except IntakeError as e:
        print(f"intake refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    return 1 if summary["leaks"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
