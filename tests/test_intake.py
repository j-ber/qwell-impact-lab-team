"""Intake + vault checks against the pack's planted Track 1 cases.

    python -m unittest tests.test_intake -v      (or: python -m pytest -q tests/test_intake.py)
"""
from __future__ import annotations

import ast
import os
import stat
import tempfile
import unittest
from pathlib import Path

from app import config
from app.intake import IntakeError, check_columns, ingest_signup, load
from app.ops_store import OpsStore
from app.redact import redact
from app.triage import triage
from app.vault import Vault

APP_DIR = Path(__file__).resolve().parent.parent / "app"


class PlantedCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.vault = Vault(d / "vault.db", key=b"test-key")
        cls.ops = OpsStore(d / "ops.db")
        cls.summary = load(config.SIGNUPS_CSV, cls.vault, cls.ops)

    @classmethod
    def tearDownClass(cls):
        cls.vault.close()
        cls.ops.close()
        cls.tmp.cleanup()

    def ref(self, su):
        return self.ops.vol_ref_for_signup(su)

    def flags(self, su):
        return {r["flag"] for r in self.ops.db.execute("SELECT flag FROM flags WHERE source_ref=?", (su,))}

    def test_counts(self):
        self.assertEqual(self.summary["signups_read"], 70)
        self.assertEqual(self.summary["people"], 69, "70 signups, one person signed up twice")

    def test_no_identity_leaks_into_ops(self):
        self.assertEqual(self.summary["leaks"], [])

    def test_ops_schema_has_no_identity_columns(self):
        for table in ("volunteers", "signups", "flags", "purpose_overrides"):
            cols = {r[1] for r in self.ops.db.execute(f"PRAGMA table_info({table})")}
            self.assertFalse(cols & {"email", "phone", "zip", "last_name", "legal_name", "member_ref"}, table)

    def test_same_person_twice_is_one_vol_ref(self):
        self.assertEqual(self.ref("SU-0009"), self.ref("SU-0038"))
        self.assertIn("duplicate_linked", self.flags("SU-0038"))

    def test_paused_until_january(self):
        o = self.ops.purpose_overrides(self.ref("SU-0023"))["volunteer_asks"]
        self.assertEqual((o["status"], o["until"]), ("paused", "2027-01-01"))

    def test_free_text_opt_out_beats_donor_file(self):
        ref = self.ref("SU-0024")
        self.assertEqual(self.ops.purpose_overrides(ref)["fundraising_appeals"]["status"], "opted_out")
        self.assertEqual(self.ops.volunteer(ref)["also_donor"], 1)
        self.assertEqual(self.vault.external_ids(ref)["donor"], ["D0076"])

    def test_business_goes_to_cro(self):
        self.assertEqual(self.ops.volunteer(self.ref("SU-0044"))["pipeline"], "handoff_cro")

    def test_accommodation_needs_a_person(self):
        self.assertEqual(self.ops.volunteer(self.ref("SU-0031"))["needs_person"], 1)

    def test_offering_asl_is_a_skill_not_a_need(self):
        self.assertNotIn("accommodation", self.flags("SU-0048"))

    def test_remote_only(self):
        self.assertEqual(self.ops.volunteer(self.ref("SU-0042"))["remote_only"], 1)

    def test_spanish_reply(self):
        self.assertEqual(self.ops.volunteer(self.ref("SU-0047"))["language"], "es")

    def test_alex_linked_to_story_ids(self):
        ids = self.vault.external_ids(self.ref("SU-ALEX"))
        self.assertEqual(ids["donor"], ["D-ALEX"])
        self.assertEqual(ids["person"], ["P-ALEX"])
        self.assertEqual(ids["volunteer"], ["V-ALEX"])

    def test_donors_never_linked_by_name(self):
        # donors.csv has many people named Alex; only digest or story links are allowed.
        methods = {r[0] for r in self.vault.db.execute("SELECT DISTINCT linked_by FROM external_ids WHERE system='donor'")}
        self.assertLessEqual(methods, {"email_digest", "story_profile"})
        self.assertEqual(self.summary["donor_links"], 2)

    def test_reload_is_idempotent(self):
        again = load(config.SIGNUPS_CSV, self.vault, self.ops)
        self.assertEqual(again["people"], 69)
        self.assertEqual(again["results"], {"already_loaded": 70})


class VaultAccess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.vault, self.ops = Vault(d / "vault.db", key=b"k"), OpsStore(d / "ops.db")
        row = {"signup_id": "SU-T1", "submitted_at": "2026-12-14T18:00:00-06:00", "first_name": "Sam",
               "last_name": "Testperson", "email": "Sam@Example.org", "phone": "512-555-0100", "zip": "78702",
               "how_to_help": "Volunteer", "skills_free_text": "Editing. Email me at sam@example.org",
               "availability_free_text": "", "interests_free_text": "", "notes": "", "preferred_contact": "email",
               "ok_to_contact_for": "volunteer_asks", "status": "new", "volunteer_id": "", "first_reply_on": ""}
        self.ref = ingest_signup(row, self.vault, self.ops)["vol_ref"]

    def tearDown(self):
        self.vault.close(); self.ops.close(); self.tmp.cleanup()

    def test_vault_file_is_owner_only(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.vault.path).st_mode), 0o600)

    def test_unknown_actor_is_refused_and_logged(self):
        with self.assertRaises(PermissionError):
            self.vault.resolve_contact(self.ref, "matching_agent", "draft an offer")
        self.assertEqual(self.vault.access_log()[-1][2], "denied")

    def test_reason_is_required(self):
        with self.assertRaises(PermissionError):
            self.vault.resolve_contact(self.ref, "ops_lead", "  ")

    def test_allowed_actor_is_logged(self):
        route = self.vault.resolve_contact(self.ref, "outbox_resolver", "approved welcome draft")
        self.assertEqual(route.email, "Sam@Example.org")
        self.assertEqual(self.vault.access_log()[-1][1:3], ("outbox_resolver", "resolve_contact"))

    def test_free_text_contact_details_redacted(self):
        text = self.ops.signups_for(self.ref)[0]["skills_text"]
        self.assertNotIn("@", text)
        self.assertIn("[email]", text)

    def test_vol_ref_is_not_derived_from_identity(self):
        self.assertRegex(self.ref, r"^V-[2-9A-Z]{6}$")
        self.assertNotIn("SAM", self.ref)


class Policy(unittest.TestCase):
    def test_forbidden_columns_refused(self):
        for col in ("date_of_birth", "gender_identity", "ssn", "survey_answer", "member_ref"):
            with self.assertRaises(IntakeError, msg=col):
                check_columns(["signup_id", col])

    def test_undeclared_column_refused(self):
        with self.assertRaises(IntakeError):
            check_columns(["signup_id", "favourite_colour"])

    def test_crisis_goes_to_a_person_now(self):
        flags = triage({"skills_free_text": "Honestly some days I don't want to be here anymore."})
        crisis = [f for f in flags if f.flag == "crisis"]
        self.assertEqual(crisis[0].route, "person_now")
        self.assertIn("988", crisis[0].detail)

    def test_redact_phone_and_surname(self):
        out, n = redact("Call Rivera at (512) 555-0172", ("Rivera",))
        self.assertEqual(out, "Call [surname] at [phone]")
        self.assertEqual(n, 2)


class ImportBoundary(unittest.TestCase):
    """Only intake may import the vault. Agent, digest, outbox and gift code
    must work from ops.db alone. This keeps that true as teammates add files."""

    ALLOWED = {"intake.py", "vault.py", "api.py"}  # api.py: the only network gate; never returns identity

    def test_only_intake_imports_vault(self):
        offenders = []
        for f in APP_DIR.glob("*.py"):
            if f.name in self.ALLOWED:
                continue
            tree = ast.parse(f.read_text())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
                if any(n.endswith("vault") or "vault.db" in n for n in names):
                    offenders.append(f.name)
            if "vault.db" in f.read_text() and f.name != "config.py":
                offenders.append(f.name)
        self.assertEqual(sorted(set(offenders)), [])


if __name__ == "__main__":
    unittest.main()
