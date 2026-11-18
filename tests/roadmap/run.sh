#!/usr/bin/env bash
# Offline tests for roadmap.sh apply, against a stub gh (stub/gh). Each scenario checks its own
# output, exit status, writes and end state; the run exits 1 if any scenario fails.
#
#   tests/roadmap/run.sh [--keep] [path/to/roadmap.sh]
#
# Defaults to the repo's own roadmap.sh, and runs it with the bash running this script, so
# `/bin/bash tests/roadmap/run.sh` tests macOS's bash 3.2. --keep leaves the work directory.
set -u

here=$(cd "$(dirname "$0")" && pwd)
keep=0 RS=""
for a in "$@"; do
  case $a in
    --keep) keep=1 ;;
    -*) echo "usage: run.sh [--keep] [path/to/roadmap.sh]" >&2; exit 2 ;;
    *) RS=$a ;;
  esac
done
RS=${RS:-$here/../../plugins/kit/skills/roadmap/scripts/roadmap.sh}
[[ -r $RS ]] || { echo "run.sh: can't read $RS" >&2; exit 2; }
RS=$(cd "$(dirname "$RS")" && pwd)/$(basename "$RS")
for c in python3 jq; do command -v "$c" >/dev/null || { echo "run.sh: needs $c" >&2; exit 2; }; done

WD=$(mktemp -d "${TMPDIR:-/tmp}/roadmap-tests.XXXXXX")
if [[ $keep -eq 1 ]]; then trap 'echo "kept $WD"' EXIT; else trap 'rm -rf "$WD"' EXIT; fi
export PATH="$here/stub:$PATH" STUB_STATE="$WD/state.json" STUB_LOG="$WD/log"
cd "$WD" || exit 2
echo "bash $BASH_VERSION ($BASH)"
echo "roadmap.sh: $RS"
echo

# --- assertions ---------------------------------------------------------------------------

passed=0 failed=0 name="" problems=""

scenario() { finish; name=$1; problems=""; reset; }
finish() {
  [[ -n $name ]] || return 0
  if [[ -z $problems ]]; then echo "ok    $name"; passed=$((passed + 1))
  else echo "FAIL  $name"; printf '%s\n' "$problems" | sed 's/^/      /'; failed=$((failed + 1)); fi
  name=""
}
problem() { problems+="${problems:+$'\n'}$1"; }

# rs ARGS…: run roadmap.sh apply; OUT is its stdout and stderr, RC its exit status.
rs() { OUT=$("$BASH" "$RS" apply "$@" 2>&1); RC=$?; }

expect_rc() { [[ $RC -eq $1 ]] || problem "exit status $RC, expected $1"; }

# expect_out <<'EOF' … EOF: OUT exactly.
expect_out() {
  local want; want=$(cat)
  [[ $OUT == "$want" ]] || problem "output differs (- expected, + got):"$'\n'"$(diff -u <(printf '%s\n' "$want") <(printf '%s\n' "$OUT") | sed 1,2d)"
}

# expect_writes <<'EOF' … EOF: the stub's write log since the last reset, without timestamps.
expect_writes() {
  local want got; want=$(cat); got=$(sed 's/^[0-9.]* //' "$STUB_LOG")
  [[ $got == "$want" ]] || problem "writes differ (- expected, + got):"$'\n'"$(diff -u <(printf '%s\n' "$want") <(printf '%s\n' "$got") | sed 1,2d)"
}

# Every write came at least a second after the one before.
expect_paced() {
  local close; close=$(awk 'NR > 1 && $1 - p < 1 { printf "%.2fs before: %s\n", $1 - p, $0 } { p = $1 }' "$STUB_LOG")
  [[ -z $close ]] || problem "writes closer than a second apart:"$'\n'"$close"
}

# expect_state JQ VALUE: jq -c JQ on the stub's state is VALUE.
expect_state() {
  local got; got=$(jq -c "$1" "$STUB_STATE")
  [[ $got == "$2" ]] || problem "state $1 is $got, expected $2"
}

clear_log() { : >"$STUB_LOG"; }

# The board: goals "kit proven" (#15 open in it) and "Second wave" (#18 open in it, not on the
# Project); #12 and #20 are on the Project; #21 is a pull request.
reset() {
  cat >"$STUB_STATE" <<'EOF'
{"milestones":[{"number":1,"title":"kit proven"},{"number":2,"title":"Second wave"}],
 "issues":{
  "12":{"item":"I_12","fields":{"Priority":"Later","Status":"Todo"},"milestone":null},
  "15":{"item":"I_15","fields":{"Status":"Todo"},"milestone":"kit proven"},
  "18":{"item":null,"fields":{},"milestone":"Second wave"},
  "20":{"item":"I_20","fields":{"Priority":"Next"},"milestone":null,"state":"open"},
  "21":{"pr":true,"fields":{}}
 }}
EOF
  clear_log
  unset STUB_FAIL_AT STUB_ON_WRITE STUB_ITEM_ADDED
}

# tsv FILE LINE…: write a change file, with | for each tab.
tsv() { local f=$1; shift; printf '%s\n' "$@" | tr '|' '\t' >"$f"; }

# refused LINE…: the change file is refused before any write; OUT's last line is the reason.
refused() {
  tsv bad.tsv "$@"; rs bad.tsv --check; OUT=$(tail -1 <<<"$OUT")
  [[ $RC -ne 0 ]] || problem "not refused: $*"
}

tsv changes.tsv \
  'new-goal|Sessions coordinate|One-line description' \
  '12|Priority|Later|Next' \
  '15|Priority|none|Now' \
  '18|milestone|Second wave|Sessions coordinate' \
  '18|Status|none|Todo' \
  '20|close|open|not planned|Superseded by #12' \
  '15|milestone|kit proven|kit proven'

CHECK_CHANGES='line 1  new goal "Sessions coordinate"   will change
line 2  #12 Priority: Later → Next   will change
line 3  #15 Priority: none → Now   will change
line 4  #18 milestone: Second wave → Sessions coordinate   will change
line 5  #18 Status: none → Todo   will change (2 writes)
line 6  #20 close: open → not planned   will change (2 writes)
line 7  #15 milestone: kit proven → kit proven   already done
New goals come last, after "Second wave", in this file'"'"'s order. To put one earlier, reorder the goals by hand.
Writes: 8'

REFUSAL='roadmap.sh: GitHub looks to be refusing calls. Stop writing, and check again in a few minutes with: roadmap.sh limit
  graphql: 0/5000 left, resets 1970-01-01T00:00:00Z
  rest: 0/5000 left, resets 1970-01-01T00:00:00Z'
RERUN='Once the error above is dealt with (for a refusal, once roadmap.sh limit says GitHub accepts calls), rerun the same file: lines already applied count as done, so nothing is written twice.'

# --- scenarios ----------------------------------------------------------------------------

scenario "1 --check reads only"
rs changes.tsv --check
expect_rc 0
expect_out <<<"$CHECK_CHANGES"
expect_writes </dev/null

scenario "2 real run skips a line someone changed just before the first write"
STUB_ON_WRITE='1:{"issue":12,"field":"Priority","value":"Now"}' rs changes.tsv
expect_rc 0
expect_out <<EOF
$CHECK_CHANGES

line 1  new goal "Sessions coordinate"   applied
line 2  #12 Priority: Later → Next   moved: it's now Now, skipped
line 3  #15 Priority: none → Now   applied
line 4  #18 milestone: Second wave → Sessions coordinate   applied
line 5  #18 Status: none → Todo   applied
line 6  #20 close: open → not planned   applied
line 7  #15 milestone: kit proven → kit proven   already done

Applied 5, already done 1, moved 1.
Moved since the list was read, so not applied; ask the owner about these:
  line 2  #12 Priority: Later → Next (now Now)
EOF
expect_writes <<'EOF'
milestone create 'Sessions coordinate' 'One-line description'
item-edit #15 Priority=Now
milestone #18 = Sessions coordinate
item-add #18
item-edit #18 Status=Todo
state #20 = closed not_planned
comment #20 'Superseded by #12'
EOF
expect_paced
expect_state '.issues | map_values(.fields)' '{"12":{"Priority":"Now","Status":"Todo"},"15":{"Status":"Todo","Priority":"Now"},"18":{"Status":"Todo"},"20":{"Priority":"Next"},"21":{}}'
expect_state '[.issues["18"].milestone, .issues["20"].state, .issues["20"].state_reason, .issues["20"].comments]' '["Sessions coordinate","closed","not_planned",["Superseded by #12"]]'
expect_state '[.milestones[].title]' '["kit proven","Second wave","Sessions coordinate"]'
# A rerun writes nothing twice.
clear_log; rs changes.tsv
expect_rc 0
expect_out <<'EOF'
line 1  new goal "Sessions coordinate"   already done
line 2  #12 Priority: Later → Next   moved: it's now Now
line 3  #15 Priority: none → Now   already done
line 4  #18 milestone: Second wave → Sessions coordinate   already done
line 5  #18 Status: none → Todo   already done
line 6  #20 close: open → not planned   already done
line 7  #15 milestone: kit proven → kit proven   already done
Writes: 0
Nothing to write.
Moved since the list was read, so not applied; ask the owner about these:
  line 2  #12 Priority: Later → Next (now Now)
EOF
expect_writes </dev/null

scenario "3 a refusal stops the run, and a rerun picks up where it stopped"
STUB_FAIL_AT=3 rs changes.tsv
expect_rc 1
expect_out <<EOF
$CHECK_CHANGES

line 1  new goal "Sessions coordinate"   applied
line 2  #12 Priority: Later → Next   applied
roadmap.sh: gh project failed: HTTP 403: You have exceeded a secondary rate limit.
$REFUSAL
Stopped. Not applied:
  line 3  #15 Priority: none → Now
  line 4  #18 milestone: Second wave → Sessions coordinate
  line 5  #18 Status: none → Todo
  line 6  #20 close: open → not planned
  line 7  #15 milestone: kit proven → kit proven
$RERUN
EOF
expect_writes <<'EOF'
milestone create 'Sessions coordinate' 'One-line description'
item-edit #12 Priority=Next
EOF
clear_log; unset STUB_FAIL_AT; rs changes.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  new goal "Sessions coordinate"   already done
line 2  #12 Priority: Later → Next   already done
line 3  #15 Priority: none → Now   applied
line 4  #18 milestone: Second wave → Sessions coordinate   applied
line 5  #18 Status: none → Todo   applied
line 6  #20 close: open → not planned   applied
line 7  #15 milestone: kit proven → kit proven   already done

Applied 4, already done 3, moved 0.
EOF
expect_writes <<'EOF'
item-edit #15 Priority=Now
milestone #18 = Sessions coordinate
item-add #18
item-edit #18 Status=Todo
state #20 = closed not_planned
comment #20 'Superseded by #12'
EOF

scenario "4 a refusal on a close's comment says how to post it by hand"
STUB_FAIL_AT=8 rs changes.tsv
expect_rc 1
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<EOF

line 1  new goal "Sessions coordinate"   applied
line 2  #12 Priority: Later → Next   applied
line 3  #15 Priority: none → Now   applied
line 4  #18 milestone: Second wave → Sessions coordinate   applied
line 5  #18 Status: none → Todo   applied
roadmap.sh: gh api failed: HTTP 403: You have exceeded a secondary rate limit.
$REFUSAL
roadmap.sh: #20 is not planned, but its comment wasn't posted. Post it by hand once GitHub accepts calls:
  gh issue comment 20 --body Superseded\ by\ #12
Stopped. Not applied:
  line 7  #15 milestone: kit proven → kit proven
$RERUN
EOF
expect_state '.issues["20"] | [.state, .state_reason, .comments]' '["closed","not_planned",null]'

scenario "5 bad files are refused before any write"
refused '12|Priority|Later|Soon'
expect_out <<<'roadmap.sh: line 1: field "Priority" has no option "Soon"'
refused '12|Colour|red|blue'
expect_out <<<'roadmap.sh: line 1: no single-select field "Colour" on the Project (or milestone, or close)'
refused '12|Title|a|b'
expect_out <<<'roadmap.sh: line 1: no single-select field "Title" on the Project (or milestone, or close)'
refused '12|milestone|none|Nowhere'
expect_out <<<'roadmap.sh: line 1: no milestone "Nowhere", and no new-goal line creates it'
refused 'o/r#12|Priority|Later|Next'
expect_out <<<"roadmap.sh: line 1: not new-goal, goal or an issue number of o/r (apply works on this repo's issues only): o/r#12	Priority	Later	Next"
refused '12|Priority|Later'
expect_out <<<'roadmap.sh: line 1: expected issue<TAB>field<TAB>current<TAB>new'
refused '12|Priority|Later|Next|a comment'
expect_out <<<'roadmap.sh: line 1: only a close line takes a fifth column (its comment)'
refused '12|close|open|wontfix'
expect_out <<<'roadmap.sh: line 1: close takes open, completed or not planned, not "wontfix"'
refused '12|Priority||Next'
expect_out <<<"roadmap.sh: line 1: the current and new values can't be empty (use none)"
refused '12|Priority|Later|Next' '12|priority|Later|Now'
expect_out <<<'roadmap.sh: line 2 repeats line 1'
refused '21|milestone|none|kit proven'
expect_out <<<'roadmap.sh: line 1: #21 is a pull request, not an issue'
refused '21|Priority|none|Now'
expect_out <<<'roadmap.sh: gh api failed: GraphQL: Could not resolve to an Issue with the number of 21.'
refused '12|Priority|later|Next'
expect_out <<<'roadmap.sh: line 1: field "Priority" has no option "later", the current value (none means empty). If it was renamed since the list was read, read the board again.'
refused '12|milestone|Gone goal|none'
expect_out <<<'roadmap.sh: line 1: no milestone "Gone goal", the current value. If it was renamed or deleted since the list was read, read the board again.'
refused '12|close|shut|open'
expect_out <<<'roadmap.sh: line 1: an issue'"'"'s close state is open, completed, not planned or duplicate, not "shut"'
: >bad.tsv; rs bad.tsv --check
expect_rc 1
expect_out <<<'roadmap.sh: no changes in bad.tsv'
rs
expect_rc 1
expect_out <<<'roadmap.sh: usage: roadmap.sh apply FILE [--check]'
expect_writes </dev/null

scenario "6 none clears, #N, CRLF and any case of a field name are accepted, and close reopens"
printf '#12\tpriority\tLater\tnone\r\n15\tMILESTONE\tkit proven\tnone\r\n' >clear.tsv
rs clear.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #12 Priority: Later → none   applied
line 2  #15 milestone: kit proven → none   applied

Applied 2, already done 0, moved 0.
EOF
expect_writes <<'EOF'
item-edit #12 Priority clear
milestone #15 = None
EOF
expect_state '[.issues["12"].fields, .issues["15"].milestone]' '[{"Status":"Todo"},null]'
jq '.issues["20"].state = "closed" | .issues["20"].state_reason = "not_planned"' "$STUB_STATE" >s && mv s "$STUB_STATE"
clear_log; tsv reopen.tsv '20|close|not_planned|open'; rs reopen.tsv
expect_rc 0
expect_writes <<<'state #20 = open reopened'

scenario "7 plan's spellings for empty values, and a trailing tab"
tsv alias.tsv '15|Priority|NO PRIORITY|Now' '12|milestone|backlog|kit proven' '12|Status|Todo|Done|'
rs alias.tsv --check
expect_rc 0
expect_out <<'EOF'
line 1  #15 Priority: none → Now   will change
line 2  #12 milestone: none → kit proven   will change
line 3  #12 Status: Todo → Done   will change
Writes: 3
EOF

scenario "8 a stop's report keeps the lines that had moved"
tsv stop.tsv '12|Priority|Next|Now' '15|Priority|none|Now' '18|Status|none|Todo'
STUB_FAIL_AT=2 rs stop.tsv
expect_rc 1
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<EOF

line 1  #12 Priority: Next → Now   moved: it's now Later, skipped
line 2  #15 Priority: none → Now   applied
roadmap.sh: gh project failed: HTTP 403: You have exceeded a secondary rate limit.
$REFUSAL
Stopped. Not applied:
  line 3  #18 Status: none → Todo
Moved since the list was read, so not applied; ask the owner about these:
  line 1  #12 Priority: Next → Now (now Later)
$RERUN
EOF

scenario "9 writes are paced at least a second apart"
tsv gap.tsv '15|Priority|none|Now' '18|Status|none|In Progress' '12|Priority|Later|Now' '20|close|open|completed|Done'
rs gap.tsv
expect_rc 0
expect_writes <<'EOF'
item-edit #15 Priority=Now
item-add #18
item-edit #18 Status=In Progress
item-edit #12 Priority=Now
state #20 = closed completed
comment #20 'Done'
EOF
expect_paced

scenario "10 a goal really named Backlog is a target, not none"
jq '.milestones += [{"number":3,"title":"Backlog"}]' "$STUB_STATE" >s && mv s "$STUB_STATE"
tsv bl.tsv '12|milestone|backlog|Backlog'
rs bl.tsv --check
expect_rc 0
expect_out <<'EOF'
line 1  #12 milestone: none → Backlog   will change
Writes: 1
EOF
reset
refused '12|milestone|Renamed goal|none'
expect_out <<<'roadmap.sh: line 1: no milestone "Renamed goal", the current value. If it was renamed or deleted since the list was read, read the board again.'

scenario "11 a new goal named Backlog in the same file is a target, not none"
tsv nb.tsv 'new-goal|Backlog|Parked work' '15|milestone|kit proven|Backlog'
rs nb.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  new goal "Backlog"   applied
line 2  #15 milestone: kit proven → Backlog   applied

Applied 2, already done 0, moved 0.
EOF
expect_state '.issues["15"].milestone' '"Backlog"'

# --check's write count against the writes a real run logs.
count_writes() {
  rs "$1" --check; want=$(sed -n 's/^Writes: //p' <<<"$OUT")
  rs "$1"; got=$(grep -c . "$STUB_LOG")
}

scenario "12 --check counts an off-board issue's card add once (#82)"
export STUB_ITEM_ADDED=""    # no "item added" workflow, so the count is exact
tsv two.tsv '18|Priority|none|Now' '18|Status|none|Todo'
rs two.tsv --check
expect_out <<'EOF'
line 1  #18 Priority: none → Now   will change (2 writes)
line 2  #18 Status: none → Todo   will change
Writes: 3
EOF
count_writes two.tsv
[[ $want == "$got" ]] || problem "--check said $want writes, the run made $got"
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #18 Priority: none → Now   applied
line 2  #18 Status: none → Todo   applied

Applied 2, already done 0, moved 0.
EOF
expect_writes <<'EOF'
item-add #18
item-edit #18 Priority=Now
item-edit #18 Status=Todo
EOF
# The first line for the issue has moved, so the second one adds the card.
reset; export STUB_ITEM_ADDED=""
tsv moved.tsv '18|Priority|Later|Now' '18|Status|none|Todo'
rs moved.tsv --check
expect_out <<'EOF'
line 1  #18 Priority: Later → Now   moved: it's now none
line 2  #18 Status: none → Todo   will change (2 writes)
Writes: 2
EOF
count_writes moved.tsv
[[ $want == "$got" ]] || problem "--check said $want writes, the run made $got"
# With the board's workflow on, --check's count is an upper bound: the workflow already set Todo.
reset
rs two.tsv
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #18 Priority: none → Now   applied
line 2  #18 Status: none → Todo   already done

Applied 1, already done 1, moved 0.
EOF
expect_writes <<'EOF'
item-add #18
item-edit #18 Priority=Now
EOF

scenario "13 a Status the board set when this run added the card isn't moved (#84)"
tsv added.tsv '18|Priority|none|Now' '18|Status|none|In Progress'
rs added.tsv --check
expect_out <<'EOF'
line 1  #18 Priority: none → Now   will change (2 writes)
line 2  #18 Status: none → In Progress   will change
Writes: 3
EOF
rs added.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #18 Priority: none → Now   applied
line 2  #18 Status: none → In Progress   applied (the board set it to Todo when this run added the card)

Applied 2, already done 0, moved 0.
EOF
expect_writes <<'EOF'
item-add #18
item-edit #18 Priority=Now
item-edit #18 Status=In Progress
EOF
expect_state '.issues["18"].fields' '{"Status":"In Progress","Priority":"Now"}'

scenario "14 a change to a card this run didn't add is still moved"
tsv other.tsv '18|Priority|none|Now' '20|Status|none|In Progress'
STUB_ON_WRITE='2:{"issue":20,"field":"Status","value":"Todo"}' rs other.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #18 Priority: none → Now   applied
line 2  #20 Status: none → In Progress   moved: it's now Todo, skipped

Applied 1, already done 0, moved 1.
Moved since the list was read, so not applied; ask the owner about these:
  line 2  #20 Status: none → In Progress (now Todo)
EOF
expect_state '.issues["20"].fields.Status' '"Todo"'

scenario "15 a stop after adding a card warns that a rerun may show the board's value as moved"
STUB_FAIL_AT=2 rs added.tsv
expect_rc 1
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<EOF

roadmap.sh: gh project failed: HTTP 403: You have exceeded a secondary rate limit.
$REFUSAL
Stopped. Not applied:
  line 1  #18 Priority: none → Now
  line 2  #18 Status: none → In Progress
This run added #18's card, and the board's own workflow may have set a field on it (Status to Todo, say). If a rerun shows a line for #18 as moved to that value, the board moved it, not a person.
$RERUN
EOF
clear_log; unset STUB_FAIL_AT; rs added.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 1  #18 Priority: none → Now   applied
line 2  #18 Status: none → In Progress   moved: it's now Todo, skipped

Applied 1, already done 0, moved 1.
Moved since the list was read, so not applied; ask the owner about these:
  line 2  #18 Status: none → In Progress (now Todo)
EOF

scenario "16 a goal closes after the line that empties it, wherever it is in the file (#90)"
tsv close.tsv 'goal|kit proven|open|closed' '15|milestone|kit proven|Second wave'
rs close.tsv --check
expect_rc 0
expect_out <<'EOF'
line 2  #15 milestone: kit proven → Second wave   will change
line 1  goal "kit proven": open → closed   will change
Writes: 2
EOF
rs close.tsv
expect_rc 0
expect_writes <<'EOF'
milestone #15 = Second wave
goal 'kit proven' state=closed
EOF
expect_paced
expect_state '.milestones[0].state' '"closed"'
clear_log; rs close.tsv
expect_out <<'EOF'
line 2  #15 milestone: kit proven → Second wave   already done
line 1  goal "kit proven": open → closed   already done
Writes: 0
Nothing to write.
EOF
expect_writes </dev/null

scenario "17 a goal with an issue still open in it isn't closed"
tsv held.tsv '12|Priority|Later|Next' 'goal|kit proven|open|closed'
rs held.tsv
expect_rc 0
expect_out <<'EOF'
line 1  #12 Priority: Later → Next   will change
line 2  goal "kit proven": open → closed   will be skipped: #15 would still be open in it
Writes: 1

line 1  #12 Priority: Later → Next   applied
line 2  goal "kit proven": open → closed   skipped: #15 still open in it

Applied 1, already done 0, moved 0, goals not closed 1.
Goals not closed, because issues or PRs are still open in them; ask the owner about these:
  line 2  goal "kit proven": open → closed (#15 still open)
EOF
expect_writes <<<'item-edit #12 Priority=Next'
expect_state '.milestones[0] | has("state")' 'false'
# An open PR holds a goal too, and the list is in number order.
jq '.issues["9"] = {"item":null,"fields":{},"milestone":"kit proven"} | .issues["21"].milestone = "kit proven"' "$STUB_STATE" >s && mv s "$STUB_STATE"
tsv held.tsv 'goal|kit proven|open|closed'
rs held.tsv
expect_rc 0
expect_out <<'EOF'
line 1  goal "kit proven": open → closed   will be skipped: #9 #15 #21 would still be open in it
Writes: 0
Nothing to write.
Goals not closed, because issues or PRs are still open in them; ask the owner about these:
  line 1  goal "kit proven": open → closed (#9 #15 #21 still open)
EOF

scenario "18 --check counts a close line, and an issue moved in, toward what's left in a goal"
tsv closes.tsv '15|close|open|completed' 'goal|kit proven|open|closed'
rs closes.tsv --check
expect_out <<'EOF'
line 1  #15 close: open → completed   will change
line 2  goal "kit proven": open → closed   will change
Writes: 2
EOF
tsv into.tsv '15|close|open|completed' '12|milestone|none|kit proven' 'goal|kit proven|open|closed'
rs into.tsv --check
expect_out <<'EOF'
line 1  #15 close: open → completed   will change
line 2  #12 milestone: none → kit proven   will change
line 3  goal "kit proven": open → closed   will be skipped: #12 would still be open in it
Writes: 2
EOF
jq '.issues["15"].state = "closed" | .issues["15"].state_reason = "completed"' "$STUB_STATE" >s && mv s "$STUB_STATE"
tsv reopens.tsv '15|close|completed|open' 'goal|kit proven|open|closed'
rs reopens.tsv --check
expect_out <<'EOF'
line 1  #15 close: completed → open   will change
line 2  goal "kit proven": open → closed   will be skipped: #15 would still be open in it
Writes: 1
EOF
reset
# A moved line doesn't count: #15 stays open in the goal.
tsv movedout.tsv '15|milestone|Second wave|none' 'goal|kit proven|open|closed'
rs movedout.tsv --check
expect_out <<'EOF'
line 1  #15 milestone: Second wave → none   moved: it's now kit proven
line 2  goal "kit proven": open → closed   will be skipped: #15 would still be open in it
Writes: 0
EOF

scenario "19 an issue moved into a goal during the run keeps it open"
STUB_ON_WRITE='1:{"issue":12,"field":"milestone","value":"kit proven"}' rs close.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 2  #15 milestone: kit proven → Second wave   applied
line 1  goal "kit proven": open → closed   skipped: #12 still open in it

Applied 1, already done 0, moved 0, goals not closed 1.
Goals not closed, because issues or PRs are still open in them; ask the owner about these:
  line 1  goal "kit proven": open → closed (#12 still open)
EOF
expect_writes <<<'milestone #15 = Second wave'
# The live re-read, not --check's prediction, decides: #15 is moved out, then back in by someone else.
reset
tsv back.tsv 'goal|kit proven|open|closed' '15|milestone|kit proven|Second wave' '12|Priority|Later|Next'
STUB_ON_WRITE='2:{"issue":15,"field":"milestone","value":"kit proven"}' rs back.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 2  #15 milestone: kit proven → Second wave   applied
line 3  #12 Priority: Later → Next   applied
line 1  goal "kit proven": open → closed   skipped: #15 still open in it

Applied 2, already done 0, moved 0, goals not closed 1.
Goals not closed, because issues or PRs are still open in them; ask the owner about these:
  line 1  goal "kit proven": open → closed (#15 still open)
EOF
expect_writes <<'EOF'
milestone #15 = Second wave
item-edit #12 Priority=Next
EOF
expect_state '.milestones[0] | has("state")' 'false'

scenario "20 a goal is reopened before the issue lines, so issues can move into it"
jq '.milestones[0].state = "closed" | .issues["15"].state = "closed"' "$STUB_STATE" >s && mv s "$STUB_STATE"
refused '18|milestone|Second wave|kit proven' 'goal|KIT proven|closed|open'
expect_out <<<'roadmap.sh: line 2: no goal "KIT proven". If it was renamed or deleted since the list was read, read the board again.'
tsv reopen.tsv '18|milestone|Second wave|kit proven' 'goal|kit proven|CLOSED|Open' 'goal|Second wave|open|closed'
rs reopen.tsv --check
expect_rc 0
expect_out <<'EOF'
line 2  goal "kit proven": closed → open   will change
line 1  #18 milestone: Second wave → kit proven   will change
line 3  goal "Second wave": open → closed   will change
Writes: 3
EOF
rs reopen.tsv
expect_rc 0
expect_writes <<'EOF'
goal 'kit proven' state=open
milestone #18 = kit proven
goal 'Second wave' state=closed
EOF
expect_state '[.milestones[].state]' '["open","closed"]'
# A goal already at its new value is done.
clear_log; tsv goals.tsv 'goal|kit proven|closed|open' 'goal|Second wave|closed|open'
rs goals.tsv --check
expect_out <<'EOF'
line 1  goal "kit proven": closed → open   already done
line 2  goal "Second wave": closed → open   will change
Writes: 1
EOF
tsv goals.tsv 'goal|Second wave|open|closed'
rs goals.tsv --check
expect_out <<'EOF'
line 1  goal "Second wave": open → closed   already done
Writes: 0
EOF
tsv goals.tsv 'goal|kit proven|closed|open'
jq '.milestones[0].state = "open"' "$STUB_STATE" >s && mv s "$STUB_STATE"
rs goals.tsv --check
expect_out <<'EOF'
line 1  goal "kit proven": closed → open   already done
Writes: 0
EOF
tsv goals.tsv 'goal|kit proven|open|closed' 'new-goal|Later work'
rs goals.tsv --check
expect_out <<'EOF'
line 2  new goal "Later work"   will change
line 1  goal "kit proven": open → closed   will be skipped: #18 would still be open in it
New goals come last, after "Second wave", in this file's order. To put one earlier, reorder the goals by hand.
Writes: 1
EOF
expect_writes </dev/null

scenario "21 a refusal before a goal's close leaves it for the rerun"
STUB_FAIL_AT=2 rs close.tsv
expect_rc 1
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<EOF

line 2  #15 milestone: kit proven → Second wave   applied
roadmap.sh: gh api failed: HTTP 403: You have exceeded a secondary rate limit.
$REFUSAL
Stopped. Not applied:
  line 1  goal "kit proven": open → closed
$RERUN
EOF
expect_state '.milestones[0] | has("state")' 'false'
clear_log; unset STUB_FAIL_AT; rs close.tsv
expect_rc 0
OUT=$(sed -n '/^$/,$p' <<<"$OUT")
expect_out <<'EOF'

line 2  #15 milestone: kit proven → Second wave   already done
line 1  goal "kit proven": open → closed   applied

Applied 1, already done 1, moved 0.
EOF
expect_writes <<<"goal 'kit proven' state=closed"
reset
STUB_FAIL_AT=1 rs close.tsv
expect_rc 1
OUT=$(sed -n '/^Stopped/,$p' <<<"$OUT")
expect_out <<EOF
Stopped. Not applied:
  line 2  #15 milestone: kit proven → Second wave
  line 1  goal "kit proven": open → closed
$RERUN
EOF

scenario "22 bad goal lines are refused before any write"
refused 'goal|Nowhere|open|closed'
expect_out <<<'roadmap.sh: line 1: no goal "Nowhere". If it was renamed or deleted since the list was read, read the board again.'
refused 'goal|kit proven|open|done'
expect_out <<<'roadmap.sh: line 1: a goal is open or closed, not "open" → "done"'
refused 'goal|kit proven|open|closed|a reason'
expect_out <<<'roadmap.sh: line 1: expected goal<TAB>title<TAB>current<TAB>new (open or closed)'
refused 'goal|kit proven|open'
expect_out <<<'roadmap.sh: line 1: expected goal<TAB>title<TAB>current<TAB>new (open or closed)'
refused 'goal||open|closed'
expect_out <<<'roadmap.sh: line 1: expected goal<TAB>title<TAB>current<TAB>new (open or closed)'
refused 'goal|kit proven|open|closed' 'goal|kit proven|closed|open'
expect_out <<<'roadmap.sh: line 2 repeats line 1'
refused 'new-goal|Sessions coordinate' 'goal|Sessions coordinate|open|closed'
expect_out <<<'roadmap.sh: line 2: goal "Sessions coordinate" is created by a new-goal line in this file, and a new goal starts open'
expect_writes </dev/null

finish
echo
echo "$passed passed, $failed failed"
[[ $failed -eq 0 ]]
