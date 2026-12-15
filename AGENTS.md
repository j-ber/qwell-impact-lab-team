# Agent instructions

## Start here

- Product goal, examples and track scope — `README.md`, `docs/the-challenge.md`, and the selected track's `README.md` and `BRIEF.md`.
- Agent-specific track workflow — the selected track's `CLAUDE.md`.
- Safety and privacy constraints — `GUARDRAILS.md` and the root `CLAUDE.md`.
- Data meanings — `data/README.md` and the selected track's data README.
- Harness and required checks — `docs/harness.md`.

## Boundaries

- Use only the fictional fixtures in `data/`. Do not connect to, scan, or load-test QWELL, GREATER, or any real person's or business's account.
- Never contact anyone or send messages. The mock API's outbox records drafts and does not deliver them.
- Do not open answer-key files directly or reveal their contents in a prompt or conversation. Use the provided scorer and checker commands to evaluate candidate outputs.
- Keep the privacy guarantees in `GUARDRAILS.md`: honor contact preferences, keep survey responses separate from identities, withhold small counts, and do not expose `member_ref` or sponsor contact details.
- Keep secrets out of the repo. Do not add remote inference or live-service dependencies to the pack.
- Preserve the challenge briefs, track criteria, planted cases, and existing check expectations. If a requested change conflicts with them, explain the conflict before changing scope.
- Do not add runtime or development dependencies without an explicit need; the pack's tools are designed for Python 3.9+ and the standard library.
- Do not deploy or publish changes. Keep work local unless Juan explicitly asks to publish.

## Run and report

- Run the complete local gate with `./scripts/verify.sh` from the repository root.
- The command prints an `.evidence/run.*` path with per-check logs and a JSON summary.
- Match acceptance criteria to a running check or clearly mark them open. The local gate validates this pack and its mock API; it does not certify prototypes built by participants or replace human review of usability, privacy, or QWELL's real-world requirements.
- Report changes to required cases or checks separately. No check expectation changes without explicit approval.
