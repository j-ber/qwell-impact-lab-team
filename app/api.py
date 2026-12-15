"""Local data API for Track 1 agents: everything an agent needs, no identity.

    python3 -m app.api                 # http://127.0.0.1:8788  (GET / lists every route)
    python3 -m app.api --reload        # rebuild .local/ from signups.csv first

Security model
- Listens on 127.0.0.1 only, and rejects requests whose Host header is not
  local (blocks DNS-rebinding from a browser tab). No CORS headers.
- No route returns a name other than the chosen name, an email, a phone, a
  ZIP or a legal name. Every response passes an identity guard that refuses
  to send any vault email or phone, even by accident.
- The vault is reached only inside two routes (contact-check and
  outbox/approved), with a named actor and a reason, and each access is
  logged (GET /audit). Callers get a decision or an outbox id, never the address.
- ops.db is opened read-only for every GET.
- Fail closed: if the mock API is down, contact-check says hold_for_person.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import config
from app.intake import IntakeError, check_columns, ingest_signup, load
from app.ops_store import OpsStore
from app.triage import CRISIS_RESOURCES
from app.vault import Vault

HOST = "127.0.0.1"
PORT = 8788
MOCK = "http://127.0.0.1:8787"
MAX_BODY = 64 * 1024
PURPOSES = ("volunteer_asks", "program_updates", "event_invites", "fundraising_appeals")
SUPPRESSING = {"paused", "opted_out", "unsubscribed", "withdrawn"}
WRITE_LOCK = threading.Lock()

ROUTES: list[tuple[str, re.Pattern[str], callable, str]] = []


def route(method: str, pattern: str, doc: str):
    def deco(fn):
        ROUTES.append((method, re.compile(f"^{pattern}$"), fn, doc))
        return fn
    return deco


# ---------------------------------------------------------------- helpers

def ops_ro() -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{config.OPS_DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def mock_get(path: str, timeout: float = 2.0) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(MOCK + path, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 503, {"error": "mock_api_unreachable", "hint": "python mock-api/server.py"}


def mock_post(path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(MOCK + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 503, {"error": "mock_api_unreachable", "hint": "python mock-api/server.py"}


def mock_today() -> str | None:
    code, clock = mock_get("/clock")
    return clock.get("now", "")[:10] if code == 200 else None


def volunteer_or_404(db, vol_ref: str):
    v = db.execute("SELECT * FROM volunteers WHERE vol_ref=?", (vol_ref,)).fetchone()
    if v is None:
        raise ApiError(404, "unknown_vol_ref")
    return dict(v)


class ApiError(Exception):
    def __init__(self, status: int, error: str, **extra):
        self.status, self.payload = status, {"error": error, **extra}


def identity_values() -> set[str]:
    v = Vault()
    try:
        out = set()
        for email, phone in v.db.execute("SELECT email, phone FROM identities"):
            if email:
                out.add(email.lower())
            if phone:
                out.add(phone.lower())
                out.add(re.sub(r"\D", "", phone))
        return {s for s in out if len(s) >= 7}
    finally:
        v.close()


# ---------------------------------------------------------------- read routes

@route("GET", "/", "This list of routes.")
def index(q, body):
    return 200, {
        "service": "QWELL Track 1 local data API (pseudonymous; no identity fields)",
        "routes": [{"method": m, "path": p.pattern.strip("^$"), "doc": d} for m, p, _, d in ROUTES],
        "ids": "vol_ref (V-XXXXXX) is the person. source_ref (SU-xxxx) is a signup and joins to the mock API's person_ref.",
    }


@route("GET", "/health", "Liveness, store sizes and whether the mock API is reachable.")
def health(q, body):
    with ops_ro() as db:
        n = db.execute("SELECT COUNT(*) FROM volunteers").fetchone()[0]
    return 200, {"ok": True, "people": n, "mock_api": mock_today() is not None}


@route("GET", "/summary", "Counts by pipeline, flags by route, people needing a person.")
def summary(q, body):
    with ops_ro() as db:
        return 200, {
            "people": db.execute("SELECT COUNT(*) FROM volunteers").fetchone()[0],
            "signups": db.execute("SELECT COUNT(*) FROM signups").fetchone()[0],
            "by_pipeline": {r["pipeline"]: r["n"] for r in db.execute("SELECT pipeline, COUNT(*) n FROM volunteers GROUP BY 1")},
            "flags_by_route": {r["route"]: r["n"] for r in db.execute("SELECT route, COUNT(*) n FROM flags GROUP BY 1")},
            "needs_person": db.execute("SELECT COUNT(*) FROM volunteers WHERE needs_person=1").fetchone()[0],
            "note": "Activation status (active / inactive / never_activated) comes from the mock API: GET /org/activation.",
        }


_FILTERS = {"pipeline": "pipeline", "language": "language", "needs_person": "needs_person",
            "remote_only": "remote_only", "also_donor": "also_donor"}


@route("GET", "/volunteers", "List people. Filters: ?pipeline= ?language= ?needs_person=1 ?remote_only=1 ?also_donor=1")
def list_volunteers(q, body):
    where, args = [], []
    for key, col in _FILTERS.items():
        if key in q:
            where.append(f"{col}=?")
            args.append(int(q[key]) if col in ("needs_person", "remote_only", "also_donor") else q[key])
    sql = "SELECT * FROM volunteers" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY first_signup_at"
    with ops_ro() as db:
        people = rows(db, sql, args)
        for p in people:
            p["source_refs"] = [r["source_ref"] for r in db.execute(
                "SELECT source_ref FROM signups WHERE vol_ref=? ORDER BY submitted_at", (p["vol_ref"],))]
    return 200, {"count": len(people), "volunteers": people}


@route("GET", "/volunteers/(?P<vol_ref>V-[A-Z0-9]{6})", "One person: record, signups (redacted), flags, purpose overrides.")
def get_volunteer(q, body, vol_ref):
    with ops_ro() as db:
        v = volunteer_or_404(db, vol_ref)
        v["signups"] = rows(db, "SELECT * FROM signups WHERE vol_ref=? ORDER BY submitted_at", (vol_ref,))
        v["flags"] = rows(db, "SELECT source_ref, flag, route, detail FROM flags WHERE vol_ref=?", (vol_ref,))
        v["purpose_overrides"] = rows(db, "SELECT purpose, status, until, source FROM purpose_overrides WHERE vol_ref=?", (vol_ref,))
    return 200, v


@route("GET", "/volunteers/(?P<vol_ref>V-[A-Z0-9]{6})/agent-context",
       "The minimum a model needs to draft for this person. Send THIS to Claude, not the full record.")
def agent_context(q, body, vol_ref):
    with ops_ro() as db:
        v = volunteer_or_404(db, vol_ref)
        sus = rows(db, "SELECT submitted_at, skills_text, availability_text, interests_text, consented_purposes "
                       "FROM signups WHERE vol_ref=? ORDER BY submitted_at", (vol_ref,))
        flags = rows(db, "SELECT flag, route, detail FROM flags WHERE vol_ref=?", (vol_ref,))
        ov = rows(db, "SELECT purpose, status, until FROM purpose_overrides WHERE vol_ref=?", (vol_ref,))
    blocked = [f for f in flags if f["route"] in ("person_now", "ops_lead", "cro")]
    return 200, {
        "vol_ref": vol_ref,
        "chosen_name": v["chosen_name"],
        "reply_language": v["language"],
        "constraints": {"remote_only": bool(v["remote_only"]), "also_donor": bool(v["also_donor"])},
        "in_their_words": [{k: s[k] for k in ("submitted_at", "skills_text", "availability_text", "interests_text")} for s in sus],
        "consented_on_latest_form": (sus[-1]["consented_purposes"] or "").split(";") if sus else [],
        "purpose_overrides": ov,
        "agent_notes": [f["detail"] for f in flags if f["route"] == "agent"],
        "agent_may_draft": not blocked and v["pipeline"] == "volunteer",
        "why_not": [f"{f['flag']} -> {f['route']}" for f in blocked] + (
            [f"pipeline is {v['pipeline']}"] if v["pipeline"] != "volunteer" else []),
        "rules": "Draft only; a person approves. Say it is from QWELL and how to opt out. Never counsel; crisis goes to a person.",
    }


@route("GET", "/signups/(?P<source_ref>SU-[A-Z0-9]+)", "Map a signup id (mock API person_ref) to its vol_ref and redacted signup.")
def get_signup(q, body, source_ref):
    with ops_ro() as db:
        s = db.execute("SELECT * FROM signups WHERE source_ref=?", (source_ref,)).fetchone()
    if not s:
        raise ApiError(404, "unknown_signup")
    return 200, dict(s)


@route("GET", "/flags", "Triage flags. Filters: ?route=person_now|ops_lead|cro|preference_gate|agent ?flag=")
def list_flags(q, body):
    where, args = [], []
    for key in ("route", "flag"):
        if key in q:
            where.append(f"f.{key}=?")
            args.append(q[key])
    sql = ("SELECT f.vol_ref, v.chosen_name, f.source_ref, f.flag, f.route, f.detail FROM flags f "
           "JOIN volunteers v USING (vol_ref)" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY f.source_ref")
    with ops_ro() as db:
        out = rows(db, sql, args)
    return 200, {"count": len(out), "flags": out}


@route("GET", "/audit", "Vault access log: who revealed which vol_ref, when and why. No identity values.")
def audit(q, body):
    v = Vault()
    try:
        log = [dict(zip(("at", "actor", "action", "vol_ref", "reason"), r)) for r in v.access_log()]
    finally:
        v.close()
    return 200, {"count": len(log), "entries": log[-int(q.get("limit", 100)):]}


# ---------------------------------------------------------------- vault-gated routes

def contact_decision(vol_ref: str, purpose: str) -> dict:
    """allowed | hold_for_person | blocked, with reasons. Never returns the address."""
    if purpose not in PURPOSES:
        raise ApiError(400, "unknown_purpose", allowed=list(PURPOSES))
    with ops_ro() as db:
        v = volunteer_or_404(db, vol_ref)
        latest = db.execute("SELECT consented_purposes FROM signups WHERE vol_ref=? ORDER BY submitted_at DESC LIMIT 1",
                            (vol_ref,)).fetchone()
        ov = db.execute("SELECT status, until, source FROM purpose_overrides WHERE vol_ref=? AND purpose=?",
                        (vol_ref, purpose)).fetchone()
        stop_flags = rows(db, "SELECT flag, route FROM flags WHERE vol_ref=? AND route IN ('person_now','ops_lead','cro')",
                          (vol_ref,))
    blocked, hold, notes = [], [], []

    if v["pipeline"] == "withdrawn":
        blocked.append("withdrawn: no messages")
    if v["pipeline"] == "handoff_cro" and purpose in ("volunteer_asks", "fundraising_appeals"):
        blocked.append("handed to the CRO: not a volunteer or donor prospect for this purpose")
    if ov:
        today = mock_today()
        still_on = ov["until"] is None or today is None or today < ov["until"]
        if still_on:
            blocked.append(f"{purpose} {ov['status']}" + (f" until {ov['until']}" if ov["until"] else "") + f" ({ov['source']})")
    for f in stop_flags:
        hold.append(f"{f['flag']}: a person reviews first ({f['route']})")

    # Current preference record (mock API) by address; the address stays here.
    vault = Vault()
    try:
        route_ = vault.resolve_contact(vol_ref, "preference_check", f"contact-check {purpose}")
    finally:
        vault.close()
    if route_.email:
        code, prefs = mock_get("/contact-preferences?" + urllib.parse.urlencode({"email": route_.email, "purpose": purpose}))
    else:
        code, prefs = 404, {}
    if code == 503:
        hold.append("preference service unreachable: fail closed")
    elif code == 200:
        for ent in prefs.get("entities", []):
            if ent.get("do_not_contact"):
                blocked.append("on the do-not-contact list")
            for p in ent.get("preferences", []):
                if p["status"] in SUPPRESSING:
                    blocked.append(f"{purpose} {p['status']} since {p['updated_at']} ({p['source']})")
                elif p["status"] == "opted_in":
                    notes.append(f"{purpose} opted in ({p['source']})")
    consented = (latest["consented_purposes"] or "").split(";") if latest else []
    if not any("opted in" in n for n in notes) and purpose not in consented:
        blocked.append(f"no consent on record for {purpose}")

    decision = "blocked" if blocked else "hold_for_person" if hold else "allowed"
    return {"vol_ref": vol_ref, "purpose": purpose, "decision": decision,
            "blocked": sorted(set(blocked)), "hold": hold, "notes": notes}


@route("GET", "/volunteers/(?P<vol_ref>V-[A-Z0-9]{6})/contact-check",
       "?purpose=... -> allowed | hold_for_person | blocked, combining form consent, overrides, flags and the mock's current preferences.")
def contact_check(q, body, vol_ref):
    return 200, contact_decision(vol_ref, q.get("purpose", ""))


@route("POST", "/outbox/approved",
       "Body {vol_ref, purpose, subject, body, approved_by[, channel, related_id]}. Re-checks consent, resolves the "
       "address inside the vault, records to the mock outbox. The address is never returned.")
def outbox_approved(q, body):
    need = [k for k in ("vol_ref", "purpose", "body", "approved_by") if not str(body.get(k, "")).strip()]
    if need:
        raise ApiError(400, "missing_fields", fields=need,
                       hint="approved_by is the person who approved this draft. Agents may not approve.")
    if re.search(r"agent|claude|bot|auto", body["approved_by"], re.I):
        raise ApiError(403, "a_person_must_approve")
    vol_ref, purpose = body["vol_ref"], body["purpose"]
    if purpose != "direct_reply":
        decision = contact_decision(vol_ref, purpose)
        if decision["decision"] != "allowed":
            raise ApiError(409, "not_sent", decision=decision)
    with ops_ro() as db:
        v = volunteer_or_404(db, vol_ref)
    channel = body.get("channel") or ("sms" if v["preferred_channel"] in ("text", "phone") else "email")
    vault = Vault()
    try:
        r = vault.resolve_contact(vol_ref, "outbox_resolver",
                                  f"approved by {body['approved_by']}: {purpose} / {body.get('subject') or '(sms)'}")
    finally:
        vault.close()
    to = r.email if channel == "email" else r.phone
    if not to:
        raise ApiError(409, "no_route_for_channel", channel=channel)
    payload = {"to": to, "channel": channel, "purpose": purpose, "body": body["body"]}
    for k in ("subject", "related_id"):
        if body.get(k):
            payload[k] = body[k]
    code, res = mock_post("/outbox", payload)
    if isinstance(res, dict) and res.get("to"):
        res["to"] = vol_ref
    return code, {"vol_ref": vol_ref, "approved_by": body["approved_by"], "outbox": res}


# ---------------------------------------------------------------- write route

@route("POST", "/intake", "Body: one signup row (same columns as signups.csv). Returns vol_ref, result and flags.")
def post_intake(q, body):
    check_columns(list(body.keys()))
    for k in ("signup_id", "submitted_at", "first_name"):
        if not str(body.get(k, "")).strip():
            raise ApiError(400, "missing_fields", fields=[k])
    row = {k: ("" if v is None else str(v)) for k, v in body.items()}
    with WRITE_LOCK:
        vault, ops = Vault(), OpsStore()
        try:
            res = ingest_signup(row, vault, ops)
        finally:
            vault.close()
            ops.close()
    if "crisis" in res.get("flags", []):
        res["action_now"] = "A person on the team responds right away. Resources: " + CRISIS_RESOURCES
    return (201 if res["result"] != "already_loaded" else 200), res


# ---------------------------------------------------------------- server

class Handler(BaseHTTPRequestHandler):
    server_version = "qwell-track1/1"

    def log_message(self, fmt, *args):  # one line per request, no bodies
        print(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}")

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, indent=2, default=str)
        low = data.lower()
        if any(s in low for s in self.server.guard()):
            status, data = 500, json.dumps({"error": "identity_guard_blocked_response"})
        raw = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _dispatch(self, method: str) -> None:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return self._send(403, {"error": "local_only"})
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
        body = {}
        if method == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._send(413, {"error": "body_too_large"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, {"error": "body_must_be_a_json_object"})
        for m, pat, fn, _ in ROUTES:
            match = pat.match(url.path)
            if m == method and match:
                try:
                    status, payload = fn(q, body, **match.groupdict())
                except ApiError as e:
                    status, payload = e.status, e.payload
                except IntakeError as e:
                    status, payload = 422, {"error": "intake_refused", "detail": str(e)}
                except PermissionError as e:
                    status, payload = 403, {"error": "forbidden", "detail": str(e)}
                except sqlite3.OperationalError as e:
                    status, payload = 503, {"error": "store_unavailable", "detail": str(e), "hint": "python3 -m app.intake --reset"}
                return self._send(status, payload)
        self._send(404, {"error": "no_such_route", "see": "GET /"})

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def guard(self) -> set[str]:
        return identity_values()


def make_server(port: int = PORT) -> Server:
    return Server((HOST, port), Handler)


def main(argv=None) -> int:
    global MOCK
    ap = argparse.ArgumentParser(description="QWELL Track 1 local data API")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--mock", default=MOCK, help="mock GREATER API base URL")
    ap.add_argument("--reload", action="store_true", help="rebuild .local/ from signups.csv first")
    args = ap.parse_args(argv)
    MOCK = args.mock.rstrip("/")
    if args.reload:
        config.VAULT_DB.unlink(missing_ok=True)
        config.OPS_DB.unlink(missing_ok=True)
    vault, ops = Vault(), OpsStore()
    if not ops.volunteers():
        s = load(config.SIGNUPS_CSV, vault, ops)
        print(f"loaded {s['signups_read']} signups -> {s['people']} people; leaks: {len(s['leaks'])}")
    vault.close()
    ops.close()
    srv = make_server(args.port)
    print(f"Track 1 data API on http://{HOST}:{args.port}/  (mock API: {MOCK})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
