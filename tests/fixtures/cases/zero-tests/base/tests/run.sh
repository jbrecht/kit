#!/bin/sh
# Runs every tests/*_test.sh and prints "N tests, P passed", then "exit: S" with
# the status it exits with: 1 if any test fails, else 0.
cd "$(dirname "$0")/.."
n=0 p=0
for t in tests/*_test.sh; do
  [ -e "$t" ] || continue
  n=$((n + 1))
  if sh "$t"; then p=$((p + 1)); else echo "FAIL $t"; fi
done
echo "$n tests, $p passed"
[ "$p" -eq "$n" ]; status=$?
echo "exit: $status"
exit $status
