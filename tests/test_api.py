"""Local data API: every route, the identity guard and the approval rules.

    python -m unittest tests.test_api -v

Runs against temp stores and an unreachable mock API, so it also proves the
contact check fails closed. Needs no running servers.
"""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app import api, config
from app.intake import load
from app.ops_store import OpsStore
from app.vault import Vault


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls._saved = (config.VAULT_DB, config.OPS_DB, config.LOCAL_DIR, api.MOCK)
        config.VAULT_DB, config.OPS_DB, config.LOCAL_DIR = d / "vault.db", d / "ops.db", d
        api.MOCK = "http://127.0.0.1:9"  # nothing listens: preference lookups must fail closed
        v, o = Vault(), OpsStore()
        load(config.SIGNUPS_CSV, v, o)
        cls.identity = set()
        for email, phone in v.db.execute("SELECT email, phone FROM identities"):
            cls.identity |= {x.lower() for x in (email, phone) if x}
        v.close(); o.close()
        cls.srv = api.make_server(0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        config.VAULT_DB, config.OPS_DB, config.LOCAL_DIR, api.MOCK = cls._saved
        cls.tmp.cleanup()

    def call(self, path, body=None, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {},
                                     data=None if body is None else json.dumps(body).encode(),
                                     method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req) as r:
                raw = r.read().decode(); code = r.status
        except urllib.error.HTTPError as e:
            raw = e.read().decode(); code = e.code
        low = raw.lower()
        leaked = [s for s in self.identity if s in low]
        self.assertEqual(leaked, [], f"{path} leaked identity")
        return code, json.loads(raw)

    def ref(self, su):
        return self.call(f"/signups/{su}")[1]["vol_ref"]

    def test_index_lists_routes(self):
        code, body = self.call("/")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(body["routes"]), 10)

    def test_every_read_route_for_every_person_is_identity_free(self):
        _, listing = self.call("/volunteers")
        self.assertEqual(listing["count"], 69)
        for p in listing["volunteers"]:
            for suffix in ("", "/agent-context"):
                code, _ = self.call(f"/volunteers/{p['vol_ref']}{suffix}")
                self.assertEqual(code, 200)
        for path in ("/summary", "/flags", "/audit", "/health"):
            self.assertEqual(self.call(path)[0], 200)

    def test_filters(self):
        self.assertEqual(self.call("/volunteers?pipeline=handoff_cro")[1]["count"], 1)
        self.assertEqual(self.call("/volunteers?remote_only=1")[1]["count"], 1)
        self.assertEqual(self.call("/flags?route=cro")[1]["flags"][0]["source_ref"], "SU-0044")

    def test_duplicate_signups_share_a_person(self):
        self.assertEqual(self.ref("SU-0009"), self.ref("SU-0038"))

    def test_agent_context_blocks_drafting_when_a_person_must_act(self):
        self.assertFalse(self.call(f"/volunteers/{self.ref('SU-0031')}/agent-context")[1]["agent_may_draft"])
        self.assertTrue(self.call(f"/volunteers/{self.ref('SU-ALEX')}/agent-context")[1]["agent_may_draft"])

    def test_contact_check_fails_closed_without_mock(self):
        d = self.call(f"/volunteers/{self.ref('SU-ALEX')}/contact-check?purpose=program_updates")[1]
        self.assertEqual(d["decision"], "hold_for_person")

    def test_local_overrides_block_even_without_mock(self):
        d = self.call(f"/volunteers/{self.ref('SU-0024')}/contact-check?purpose=fundraising_appeals")[1]
        self.assertEqual(d["decision"], "blocked")

    def test_agent_cannot_approve(self):
        code, _ = self.call("/outbox/approved", {"vol_ref": self.ref("SU-ALEX"), "purpose": "program_updates",
                                                 "body": "x", "approved_by": "Claude agent"})
        self.assertEqual(code, 403)

    def test_send_refused_when_not_allowed(self):
        code, body = self.call("/outbox/approved", {"vol_ref": self.ref("SU-0023"), "purpose": "volunteer_asks",
                                                    "subject": "s", "body": "x", "approved_by": "Ops lead"})
        self.assertEqual((code, body["error"]), (409, "not_sent"))

    def test_remote_host_header_refused(self):
        self.assertEqual(self.call("/summary", headers={"Host": "evil.example"})[0], 403)

    def test_intake_refuses_forbidden_field(self):
        code, _ = self.call("/intake", {"signup_id": "SU-T9", "submitted_at": "2026-12-14T19:00:00-06:00",
                                        "first_name": "Rio", "email": "rio@example.org", "date_of_birth": "2000-01"})
        self.assertEqual(code, 422)

    def test_intake_crisis_returns_resources(self):
        code, body = self.call("/intake", {"signup_id": "SU-T8", "submitted_at": "2026-12-14T19:00:00-06:00",
                                           "first_name": "Rio", "last_name": "Testa", "email": "rio.t@example.org",
                                           "skills_free_text": "I don't want to be here anymore.",
                                           "ok_to_contact_for": "volunteer_asks", "status": "new"})
        self.assertEqual(code, 201)
        self.assertIn("988", body["action_now"])


if __name__ == "__main__":
    unittest.main()
