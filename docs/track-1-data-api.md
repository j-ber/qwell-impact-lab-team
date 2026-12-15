# Track 1 data API: how teammates and agents get volunteer data

Owner: Person 1 (intake & vault). Point your coding agent at this file.

## Start it

```bash
python mock-api/server.py          # terminal 1: mock GREATER API on :8787
python3 -m app.api --reload        # terminal 2: this API on :8788 (rebuilds .local/ from signups.csv)
curl -s http://127.0.0.1:8788/     # lists every route
```

## The one rule

You get people as **`vol_ref`** (e.g. `V-G4WD94`) plus a **chosen name**. You never get an email, phone, ZIP or last name, and you don't need them:
- to check whether you may contact someone, call `contact-check`
- to send, call `POST /outbox/approved`, and the API resolves the address inside the vault

Do not import `app/vault.py` or open `.local/vault.db`. A test fails if you do.

## Routes

| Route | Use it for |
|---|---|
| `GET /summary` | Counts by pipeline, flags by route, people needing a person |
| `GET /volunteers` | Everyone. Filters: `?pipeline=volunteer\|handoff_cro\|withdrawn` `?language=es` `?needs_person=1` `?remote_only=1` `?also_donor=1` |
| `GET /volunteers/{vol_ref}` | Full record: redacted signups, flags, purpose overrides |
| `GET /volunteers/{vol_ref}/agent-context` | **What to send to Claude.** Minimum data plus `agent_may_draft` and `why_not` |
| `GET /volunteers/{vol_ref}/contact-check?purpose=` | `allowed` / `hold_for_person` / `blocked`, with reasons |
| `GET /signups/{SU-id}` | Map a mock-API `person_ref` (e.g. `SU-ALEX`) to its `vol_ref` |
| `GET /flags?route=` | Queues: `person_now`, `ops_lead`, `cro`, `preference_gate`, `agent` |
| `GET /audit` | Every vault access: actor, vol_ref, reason |
| `POST /intake` | Add one signup (same columns as `signups.csv`). Refuses forbidden fields (422) |
| `POST /outbox/approved` | `{vol_ref, purpose, subject, body, approved_by}` → mock outbox. The response shows `to: vol_ref` |

Purposes: `volunteer_asks`, `program_updates`, `event_invites`, `fundraising_appeals` (`direct_reply` for outbox only).

## Recipes by teammate

**Matching agent (Person 3)**
```bash
ALEX=$(curl -s :8788/signups/SU-ALEX | python3 -c "import json,sys;print(json.load(sys.stdin)['vol_ref'])")
curl -s :8788/volunteers/$ALEX/agent-context                 # → prompt input
curl -s ":8788/volunteers/$ALEX/contact-check?purpose=volunteer_asks"
curl -s ":8787/org/opportunities?remote=1&max_minutes=40"   # openings come from the mock
```
Alex's drop to ~15 min/week is in the mock: `GET :8787/test-inbox` after `POST :8787/clock/advance {"to":"availability_drop"}`.

**Digest (Person 4)**: `GET /summary`, `GET /flags?route=ops_lead`, `GET /flags?route=person_now`, `GET /volunteers?needs_person=1`. Activation counts still come from `GET :8787/org/activation?as_of=2026-12-13`. Join on `source_ref` = `person_ref`.

**Guardrails / outbox (Person 5)**: always call `POST /outbox/approved`, never `:8787/outbox` directly with an address. `approved_by` must name a person; a value containing "agent", "claude", "bot" or "auto" is refused (403).

## What the decisions mean

- **blocked**: do not draft. Example: Alex `fundraising_appeals` after Dec 8, `SU-0023` volunteer asks until January, `SU-0024` donation emails (their own words override the donor file), withdrawn people, `SU-0044` (handed to the CRO).
- **hold_for_person**: a person reviews first. Accommodation (`SU-0031`), crisis, complaints, data requests, possible duplicates, or the mock API is down (fails closed).
- **allowed**: draft, then a person approves.

## Security properties (tested in `tests/test_api.py`)

- Binds to 127.0.0.1 and refuses non-local `Host` headers. No CORS.
- An identity guard checks every response and returns 500 rather than send a vault email or phone.
- GET routes open `ops.db` read-only. Request bodies are capped at 64 KB and must be JSON objects.
- Vault reads need a named actor and a reason, and each is logged (`GET /audit`).

## Known limits (prototype, synthetic data)

- No login. Anyone on this machine can call the API. January: auth + roles (needs Juan's approval).
- The vault is not encrypted at rest; it relies on file mode 600. January: encryption + key management.
- `source_ref` (SU-xxxx) is exposed so teammates can join to the mock API. In the pack, `signups.csv` still holds raw identity for those IDs, so the raw CSVs must not be given to an agent either.
- Triage is keyword rules: conservative but not complete. A person reads every new signup's flags.
