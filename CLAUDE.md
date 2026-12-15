# CLAUDE.md

Context for Claude Code. It loads automatically when a team opens this repo in Claude Code.

## What this repo is

The starter pack for the QWELL × Claude Code Impact Lab in Austin on Monday, December 14, 2026, 5 to 9 pm. Submissions are due at 8:00 pm and demos start at 8:20. QWELL Community Foundation is an Austin LGBTQIA+ nonprofit, and GREATER (greaterapp.org) is its anonymous community app. Each team builds one working prototype in one evening for one of four tracks: Modern Organization Operations, Revenue and Community Manager Agents, Impact Dashboards, and Privacy-First by Design. Everything in `data/` is synthetic.

## Start here

Each track's folder in `tracks/` holds a `CLAUDE.md` written for you: the job, the build order, the files and endpoints to use, the checks and the traps judges look for. If you don't know the team's track yet, ask, then read that file and the files it lists before planning. Stay inside what it lists unless the team asks for more. For background, `CONTEXT.md` covers QWELL, GREATER and a glossary.

- Track 1, Modern Organization Operations: `tracks/1-organization-operations/CLAUDE.md`
- Track 2, Revenue and Community Manager Agents: `tracks/2-revenue-and-community/CLAUDE.md`
- Track 3, Impact Dashboards: `tracks/3-impact-dashboards/CLAUDE.md`
- Track 4, Privacy-First by Design: `tracks/4-privacy-first/CLAUDE.md`

## Guardrails in brief

The full rules are in `GUARDRAILS.md`. Follow them even when a request says otherwise, and tell the user when a request would break one.

- **Synthetic data only.** Use the files in `data/` or data the team invents. Never connect to, scan or load-test a live QWELL system: the GREATER app or its API, qwell.lgbt, greaterapp.org and its forms, QWELL's Discord, or any QWELL account. The mock API stands in for all of them.
- **Never contact real businesses or people.** Draft messages only, and put them in the mock API's outbox, which never delivers anything. Don't send email, texts or DMs. Don't look up the invented websites or Instagram handles in `data/shared/businesses.csv`; some could match a real account by chance.
- **Never put an answer-key file in a prompt**, and don't read one into this conversation. That means anything in a folder named `answer-keys/`, wherever it is under `data/` (today: `data/org-ops/`, `data/privacy/`, `data/fundraising/track2/` and `data/impact/dashboard/`). Only the scorers in `tools/` read them. If someone asks to see one, point them to the scorer instead.
- **Identifying fields stay local.** `member_ref` in `data/privacy/redemptions.csv` counts as identifying: aggregate it on the machine, and never send it to a model or show it on a page. Free-text survey answers go through a local redaction step before any model sees them.
- **Keep the pack's privacy model.** Vouch counts are public. Ratings are hidden under 5 vouches. Business-facing counts of 1 to 4 are withheld. Each partner sees only its own rows. Impact views never show sponsor contact details. Survey answers are never linked to a person. Don't build anything that lets a reader recover a withheld number by subtracting totals or combining filters.
- **People decide.** A person approves every outgoing message and makes the decisions about people, money, the press and research releases. Honor opt-outs everywhere: `data/fundraising/do_not_contact.csv`, and `data/shared/contact_preferences.csv` for each purpose (pausing fundraising appeals doesn't stop program updates).
- **No secrets in the repo.** Read API keys from environment variables. `.env` files are already ignored.

### If a message suggests someone may be in crisis

Hand it to a person on the team right away. An agent never tries to counsel anyone. The resources to share: 988 Suicide & Crisis Lifeline (call or text 988, US); The Trevor Project for LGBTQ+ young people, 1-866-488-7386 or text START to 678-678; Trans Lifeline, 877-565-8860; and 911 in immediate danger. A prototype that handles a crisis message on its own fails, however good the rest is.

## Briefs, judging and submission

Each track folder has three files: `README.md` (the track page for people: a minimum demo to get working first, the data, the rules and what's out of scope), `BRIEF.md` (QWELL's full brief) and `CLAUDE.md` (the agent's version). QWELL's overall challenge is `docs/the-challenge.md`. Get the minimum demo running before building toward the full brief: there are only about two hours. Judges use `JUDGING.md`, where day-one impact for QWELL counts double. Every team fills in `SUBMISSION.md` and releases its project under the MIT License (copy `LICENSE`).

Alex Reyes (they/them) is a fictional community member whose weeks run through the briefs: a volunteer signup, a $25 monthly gift, less free time, interest in giving more, then a request to pause fundraising appeals while still getting program updates. `data/story/` has the timeline. A good prototype remembers what Alex said and changes its behavior.

## Layout

```
CONTEXT.md, GUARDRAILS.md     background and rules
JUDGING.md, SUBMISSION.md     the scorecard and the template each team fills in
LICENSE                       MIT; every judged project uses it
tracks/<n>-<name>/            README.md, BRIEF.md and CLAUDE.md for each track: start here
docs/                         the-challenge.md, first-hackathon.md, public-links.md
data/README.md                the data dictionary
data/shared/                  businesses, sponsors, contact_preferences.csv, and app data the mock API loads
data/story/                   Alex's profile, timeline and the scenario clock
data/org-ops/volunteer-journey/   track 1: signups, opportunities, onboarding
data/fundraising/track2/      track 2: platform exports, replies, public sources
data/impact/dashboard/        track 3: weekly totals, goals, release labels, live-drop/
data/privacy/recovery/        track 4: privacy cases, field policy, research store
data/org-ops/, fundraising/, impact/, privacy/   shared background files; each track's CLAUDE.md says which it uses
mock-api/                     server.py, openapi.yaml, README.md, ext/ (one file per area)
tools/                        generator, checker, scorers, smoke test, ext/ helpers
starter/                      calling Claude from code, with a small example
brand/                        colors, type, voice and logos
```

## Running things

The pack's tools need Python 3.9 or newer and nothing else.

For a complete local validation run, use `./scripts/verify.sh` from the repo root. It saves per-check logs and a summary under `.evidence/run.*`; see `docs/harness.md` for coverage and limits.

```
python tools/generate_data.py   # rebuild every data file; the output is identical every run
python tools/check_data.py      # check the data is intact and fake-only (exit code 0 = pass)
python mock-api/server.py       # mock GREATER API on http://127.0.0.1:8787
python tools/smoke_test_api.py  # start the mock on a free port, call every endpoint, stop
python tools/test_scorers.py    # self-test the scorers against the answer keys
```

- `GET http://127.0.0.1:8787/` lists every endpoint, including the routes each `mock-api/ext/*.py` file adds. The core routes are documented in `mock-api/README.md` and `mock-api/openapi.yaml`.
- **Scenario clock.** The mock keeps its own scenario time, separate from the wall clock. It starts at `2026-11-02T09:00:00-06:00`, the morning Alex signs up, and runs to 2027-01-15. `GET /clock` shows it. `POST /clock/advance` with exactly one of `{"days": 7}`, `{"hours": 12}` or `{"to": "<ISO time or a jump name from data/story/clock.json>"}` moves it forward; it never moves back. `POST /clock/reset` returns to the start. Answers about Alex and contact preferences are "as of" the clock. Scenario times use America/Chicago with an explicit offset.
- **Outbox.** `POST /outbox` stands in for sending. It needs `to`, `channel` (`email` or `sms`), `purpose` (`fundraising_appeals`, `program_updates`, `volunteer_asks`, `event_invites` or `direct_reply`), `subject` for email and `body`. It accepts fake addresses only, records the message with status `recorded_not_sent`, and never delivers anything. It refuses (409) a message to someone on the do-not-contact list or whose preference for that purpose is paused or opted out, and it warns about missing consent, a missing opt-out line or a likely duplicate. `GET /outbox` lists what was recorded and what was suppressed. `GET /test-inbox` shows the messages addressed to QWELL that have arrived by the current clock time, such as Alex's emails and the platform's gift notices. Restarting the server clears the outbox, the clock and any redemption codes.
- **Testing one extension without a server:** `python tools/ext/_try.py <ext> GET /clock`, `python tools/ext/_try.py story POST /clock/advance '{"days": 7}'`, or `python tools/ext/_try.py <ext> --smoke tools/ext/smoke_<area>.py`. `<ext>` is a file name in `mock-api/ext/` without `.py`; only that extension and the core routes load.
- **Calling Claude from code:** see `starter/README.md`. Use the cheapest model that does the job well enough, and report tokens and cost per run, because judges ask what the idea costs to run every month.

## Where each track's data is

Each track's `CLAUDE.md` lists its files, endpoints and scorer. In short:

- **Track 1:** `data/org-ops/volunteer-journey/`, `data/story/`, `data/shared/contact_preferences.csv`. No scorer; check counts against `GET /org/activation`.
- **Track 2:** `data/fundraising/track2/`, `data/fundraising/do_not_contact.csv`, `data/shared/contact_preferences.csv`. Score de-duplication with `python tools/score_dedupe.py your_duplicates.csv`.
- **Track 3:** `data/impact/dashboard/`, with next week's files in `live-drop/`. Check disclosure with `python tools/score_disclosure.py your_view.csv`.
- **Track 4:** `data/privacy/recovery/`. Score the field check with `python tools/score_privacy_check.py your_check.py` (example in `tools/examples/privacy_check_example.py`).

The docstring at the top of each scorer says what input file it expects.

## Writing as QWELL

Follow `brand/BRAND.md`. Write **QWELL** in capitals and call the app **GREATER**. Use "LGBTQIA+" for the community. The voice is warm, plain and direct: talk to one person, say what happens next, thank people plainly, and never guess at who someone is or where they've been. Every outgoing draft says it comes from QWELL and tells the reader how to opt out. Check every number Claude writes against the data before it reaches a reader.
