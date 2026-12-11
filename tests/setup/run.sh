#!/usr/bin/env bash
# Offline tests for plugins/kit/scripts/setup-check.py: each status on fixture
# repos with a stub gh serving recorded responses, opt-outs, hostile checkouts,
# --fast, and that a run writes nothing. Exits 1 if any test fails.
#
#   tests/setup/run.sh                      every test, in a pool of processes, one per CPU
#   tests/setup/run.sh --jobs 4             every test, in a pool of 4 (--jobs 1: one at a time)
#   tests/setup/run.sh Statuses.test_done   the tests named, one at a time
#
# Runs the tests with $PYTHON, or python3: PYTHON=/usr/bin/python3 tests a
# Mac's own Python (3.9), which the script must keep working on.
set -u
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
for c in git "$py"; do command -v "$c" >/dev/null || { echo "run.sh: needs $c" >&2; exit 2; }; done
"$py" -I -B "$here/setup_test.py" "$@"
