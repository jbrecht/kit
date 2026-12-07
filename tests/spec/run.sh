#!/usr/bin/env bash
# Offline tests for plugins/kit/scripts/spec.py: lint, refs, stamp, diff, merge
# and gate against the fixture repo in tests/spec/fixture, failure cases
# included. Exits 1 if any test fails.
#
#   tests/spec/run.sh
#
# Runs the script with $PYTHON, or python3: PYTHON=/usr/bin/python3 tests a
# Mac's own Python (3.9), which the script must keep working on.
set -u
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
for c in git "$py"; do command -v "$c" >/dev/null || { echo "run.sh: needs $c" >&2; exit 2; }; done
"$py" -I -B "$here/spec_test.py"
