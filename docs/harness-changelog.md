# Harness changelog

## 2026-12-14 — Add a local verification gate

- Trigger: the pack had useful independent validators but no single command or saved receipt for the full local check set. The published data generator promises repeatable output, which the original checker did not verify.
- Change: add `./scripts/verify.sh`, per-check logs and a JSON summary under `.evidence/run.*`, repo-specific agent instructions, and a harness map. Add a disposable-copy check that compares generated non-answer-key files with the checkout and a second generation. Set CSV line endings explicitly in the three generators that previously used Python's CRLF default.
- Validation: the baseline data checker, four track fixture checkers, scorer self-tests, and mock API smoke suite passed before the wrapper was added. The unified gate and a corrupted-data negative probe are run after implementation and their results are reported with the handoff.
- Required cases: no existing case changed. One required check was added: regeneration under the active interpreter must match the checked-in non-answer-key files and a second run. No checker behavior, data values, planted case, or challenge brief was modified.
- Removal condition: remove or revise the wrapper if it becomes slower or less reliable than the underlying checks, or when the pack adopts a maintained test runner.
