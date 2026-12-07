#!/usr/bin/env bash
# Offline tests for tools/agent-costs.py: builds a scratch repo with a worktree
# and sample session transcripts (tests/costs/samples.py), runs the script on
# them, and checks its figures, its stages, what it reports as not counted, and
# that no transcript text reaches its output. Exits 1 if any test fails.
#
#   tests/costs/run.sh
#
# Runs the script with $PYTHON, or python3: PYTHON=/usr/bin/python3 tests a
# Mac's own Python (3.9), which the script must keep working on.
set -u
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
for c in git "$py"; do command -v "$c" >/dev/null || { echo "run.sh: needs $c" >&2; exit 2; }; done
"$py" -I -B "$here/agent_costs_test.py"
