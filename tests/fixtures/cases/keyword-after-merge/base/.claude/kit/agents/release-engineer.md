## Repo context
greet is a one-file shell tool: `bin/greet`, its version in `VERSION`, and shell tests in `tests/`.

## What to check
- Each `bin/` script is covered by the `tests/*_test.sh` named after what it checks.
- Merging deploys nothing: a release is a tag made by hand later, and users install it outside this repo.

## Defaults
- Base branch: `origin/main`.
- Tests: `sh tests/run.sh`, the whole suite. There's no typecheck, lint or slow tier.
- `sh tests/run.sh` prints its own exit status as its last line (`exit: 0`). Run it on its own: this repo's permissions refuse `$?`, so `sh tests/run.sh; echo $?` is denied.
- Nothing runs after you: there's no CI.
