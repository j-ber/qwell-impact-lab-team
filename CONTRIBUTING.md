# Collaborating on the team repo

This is the team's working copy of the QWELL × Claude Code Impact Lab pack. The original starter pack remains available as the `upstream` remote.

## Suggested flow

1. Agree on one challenge track and split the demo into small pieces of work.
2. Keep `main` runnable. Make a short branch for each piece, for example `work/track-2-outbox`.
3. Open a pull request to `main` when the piece is ready. Say which brief criterion it covers and include the check or preview steps used.
4. Run `./scripts/verify.sh` before merging. Review conflicts in shared data and docs with the teammate who owns that area.

## Join the repo

Anyone can view and fork this public repository. To push branches directly, ask the repository owner to add your GitHub username as a collaborator. Forks can contribute through pull requests too.

## Update from the starter pack

Fetch starter changes with `git fetch upstream`. Review the changes and merge only the parts the team wants; keep the team's prototype and submission work on `origin`.

Follow `GUARDRAILS.md`: use fictional fixtures only, do not send messages or contact real people, keep secrets out of Git, and preserve the privacy rules.
