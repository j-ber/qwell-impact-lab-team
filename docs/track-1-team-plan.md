# Track 1 team plan: pseudonymous volunteer onboarding → Alex's weeks → Clayton's digest

Written 6:40 pm, Dec 14. Submissions close **8:00**. Demos at 8:20.
Source of truth: `tracks/1-organization-operations/{README,BRIEF,CLAUDE}.md`, `GUARDRAILS.md`, `data/org-ops/volunteer-journey/`.

## Decision: option A, pseudonymous (Juan, 6:45 pm Dec 14)

- The legal name is collected **only** at the agreement step and stored **only** in `vault.db`, next to the e-sign record.
- Every other surface (agent prompts, outbox drafts, digest, workspace invite, CSV exports) uses the chosen name and `vol_ref`.
- Clayton's digest shows `vol_ref` + chosen name. If he needs to reach someone, he asks the ops lead, who opens the vault.
- The demo shows that `app/agent.py` and `app/digest.py` never import `app/vault.py`.

### Background: why there was a choice

"Anonymous volunteer" collides with onboarding step 2: the agreement/NDA asks for **legal name as signed**.

| Option | What it means | Trade-off |
|---|---|---|
| **A. Pseudonymous (recommended)** | Volunteer is known by a chosen name + random `vol_ref` everywhere. Legal name, email and phone live only in a locked identity vault the ops lead can open. | Keeps the NDA valid. Agent, digest and workspace never see identity. |
| B. Fully anonymous | Click-through agreement with chosen name only. No legal name stored. | Simplest privacy story. QWELL must accept an NDA without a legal name. |

Either way a volunteer needs **one contact route** (email or phone). Anonymous means "nobody but the ops lead can tie this person to a real identity", not "unreachable".

## The architecture (prototype scale, all local, synthetic data)

```
 signup form ──► intake ──┬─► IDENTITY VAULT (vault.db)      ops lead only
                          │     legal name*, email, phone, e-sign record,
                          │     vol_ref ↔ donor_id crosswalk
                          │
                          └─► RELATIONSHIP RECORD (ops.db)   agent + digest
                                vol_ref, chosen name, language, skills /
                                availability / interests (redacted text),
                                accommodations they chose to share,
                                contact purposes, assignments, check-ins

 gift notice ──► GIFT LEDGER (gifts.csv / ledger table)       finance
                  date, donor label, amount, purpose, source ref, approved_by

 Claude ◄── only the redacted relationship record. Never vault, never member_ref,
            never survey answers.
 Outbox ◄── drafts addressed to vol_ref; resolved to an address only at
            person-approved send time (mock: POST /outbox, never delivered).
```
*only under option A.

### Seven controls that make it "secure" tonight

1. **Two stores, two files.** `vault.db` and `ops.db`. Agent code imports only the ops store.
2. **Random `vol_ref`** (e.g. `V-7F3K9Q`), never derived from email or name.
3. **Dedupe without exposing identity.** HMAC of lowercased email and digits-only phone, key from env `DEDUPE_KEY`. Catches `SU-0009` = `SU-0038`.
4. **Redact before Claude.** Strip emails, phones, street addresses and surnames from free text before any model call.
5. **Pre-model triage.** Crisis words, complaints, business partnership (`SU-0044` → CRO), accommodation (`SU-0031`), data requests → a person, with the GUARDRAILS resources. The agent never counsels.
6. **Preference gate on every draft.** Check `GET /contact-preferences` per purpose before drafting. `SU-0023` paused volunteer asks, Alex paused fundraising Dec 8, `SU-0024` no extra donation emails.
7. **Research stays out.** No survey field exists in either store. Alex's Dec 10 survey mention is not recorded.

### Signup fields (minimum, from `onboarding_steps.json`)

Collect: chosen name · one contact route · "Are you 18 or older?" · how you want to help · skills / availability / interests in your own words · language · which contact purposes are OK.
Never collect: gender identity or orientation · health beyond a chosen accommodation · immigration status · date of birth · anything from GREATER or the survey · SSN or ID scans.

## Who does what (5 people, one writer per file)

| # | Owner | Builds | Files they own |
|---|---|---|---|
| 1 | **Intake & vault** | Signup intake, vault/ops split, `vol_ref`, HMAC dedupe, redaction, triage router | `app/intake.py`, `app/vault.py`, `app/redact.py` |
| 2 | **Gift record (minimum demo)** | Paste notice → editable row beside source → approve → CSV + thank-you; duplicate flag; then Alex's `DEMO-AX-1201` dupe from the export | `app/gifts.py`, gift page |
| 3 | **Matching agent** | Alex's first task with a reason; read `AX-08` at `availability_drop` and re-plan to ~15 min; follow-up, completion, thanks, next step via `POST /org/assignments` | `app/agent.py`, prompts |
| 4 | **Clayton's digest** | Active / inactive / never-activated counts matching `GET /org/activation`; exceptions list; time to first useful action; leadership minutes per 10 signups | `app/digest.py`, digest page |
| 5 | **Guardrails, demo, submission** | Preference gate + outbox wrapper; planted-case checklist test; `SUBMISSION.md`, MIT `LICENSE`, demo script, cost per run | `app/outbox.py`, `tests/test_track1.py`, `SUBMISSION.md` |

Stack: Python, the pack's mock API on `:8787`, SQLite, one HTML page per view. Claude key from `ANTHROPIC_API_KEY` env only.

## Phases

### Phase 0 · 6:45 → 6:55 · Setup (everyone)
1. Pick option A or B above.
2. Everyone: `python tools/check_data.py` then `python mock-api/server.py`.
3. Person 1 pushes the empty `app/` skeleton and the `vol_ref` schema to `main`. Everyone branches from it.

**Done when:** everyone can `curl -s http://127.0.0.1:8787/org/signups/SU-ALEX`.

### Phase 1 · 6:55 → 7:25 · Minimum demo + foundations
- P2: Juniper Circle notice → row → approve → CSV ($250, one thank-you), second paste flagged. **This is the must-have.**
- P1: intake writes SU-ALEX into both stores; dedupe test on SU-0009/SU-0038.
- P3: first-task offer for Alex with a one-sentence reason (editing, ~40 min/week).
- P4: digest counts for 2026-12-13 match the API (14 active, 2 inactive, 65 never activated, 1 paused, 2 withdrawn).
- P5: outbox wrapper that refuses paused purposes; LICENSE copied; SUBMISSION.md started.

**7:25 checkpoint:** minimum demo runs end to end on one laptop. If not, P1 and P3 stop and help P2.

### Phase 2 · 7:25 → 7:45 · Full brief
- P3: advance clock to `availability_drop`, plan changes to ~15 min; follow-up at the agreed time; completion + thanks + next step.
- P4: exceptions: 6 never-replied Sep–Oct signups, `SU-0022`/`SU-0043` no follow-up, `SU-0045` no workspace invite, agreements unsigned ≥ 12 days. Each says where Clayton should step in.
- P1: triage routes `SU-0044` → CRO, `SU-0031` → person, `SU-0047` replies in Spanish, `SU-0042` gets remote-only offers.
- P5: test that Alex gets no fundraising draft after Dec 8 and no duplicate volunteer+donor message; note tokens and cost per run.
- P2: Alex's `DEMO-AX-1201` counted once from the ActBlue export.

### Phase 3 · 7:45 → 8:00 · Freeze and submit
1. 7:45 feature freeze. Merge to `main`, `POST /clock/reset`, run the demo once from a clean start.
2. P5 finishes `SUBMISSION.md`: demo steps, how to run and pause, cost after credits, which decisions stay with a person, January measure.
3. Push. Submit the repo link before 8:00.

### Phase 4 · January · Real infrastructure (needs Juan's approval: security/auth)
- Real auth for the ops lead (passkey or SSO), role-based access: ops lead (vault + record), agent (record only), finance (ledger only), Clayton (digest).
- Encrypt the vault at rest; keys in a secrets manager; access log on every vault open.
- E-sign provider choice that supports the chosen option (A or B).
- Retention: delete vault rows for withdrawn volunteers after N days.
- Measure: share completing a first task within 7 days, repeat contributions, unassigned signups, lead interventions.

## Demo script (3 minutes)

1. Paste the Juniper Circle notice → approve → export. Paste again → duplicate flagged, total still $250.
2. Show Alex's record: chosen name + `vol_ref` only. Show the vault is a separate file the agent can't read.
3. First offer with reason → advance to `availability_drop` → plan changes → follow-up → next step.
4. Try to draft a fundraising email to Alex after Dec 8 → refused. Program update → allowed.
5. Clayton's digest: counts match the API, exceptions say where to step in.
