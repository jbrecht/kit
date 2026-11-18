#!/usr/bin/env bash
# Offline tests for plugins/kit/hooks/load-extension.sh: which extension root
# it resolves, and what it prints. Builds a scratch repo with a worktree, each
# holding its own extensions, and feeds the hook SubagentStart input the way
# Claude Code does. The run exits 1 if any case fails.
#
#   tests/hooks/run.sh [--keep] [path/to/load-extension.sh]
#
# Runs the hook with the bash running this script, so `/bin/bash tests/hooks/run.sh`
# tests macOS's bash 3.2. --keep leaves the work directory.
set -u

here=$(cd "$(dirname "$0")" && pwd)
keep=0 HOOK=""
for a in "$@"; do
  case $a in
    --keep) keep=1 ;;
    -*) echo "usage: run.sh [--keep] [path/to/load-extension.sh]" >&2; exit 2 ;;
    *) HOOK=$a ;;
  esac
done
HOOK=${HOOK:-$here/../../plugins/kit/hooks/load-extension.sh}
[[ -r $HOOK ]] || { echo "run.sh: can't read $HOOK" >&2; exit 2; }
for c in git jq; do command -v "$c" >/dev/null || { echo "run.sh: needs $c" >&2; exit 2; }; done

WD=$(mktemp -d "${TMPDIR:-/tmp}/hook-tests.XXXXXX")
WD=$(cd "$WD" && pwd -P)
if [[ $keep -eq 1 ]]; then trap 'echo "kept $WD"' EXIT; else trap 'rm -rf "$WD"' EXIT; fi
# The "outside git" cases must hold even when a repo encloses $TMPDIR.
export GIT_CEILING_DIRECTORIES=$WD
echo "bash $BASH_VERSION ($BASH)"
echo "hook: $HOOK"

# main: a repo whose committed extension says "main"; wt: its worktree, whose
# copy says "worktree"; plain: a directory outside git with its own copy.
ext() { mkdir -p "$1/.claude/kit/agents" && printf '%s\n' "$2" > "$1/.claude/kit/agents/$3.md"; }
MAIN=$WD/main WT=$WD/wt PLAIN=$WD/plain
git init -q "$MAIN"
ext "$MAIN" "Marker: main probe" probe
ext "$MAIN" "Marker: main reviewer" code-reviewer
mkdir -p "$MAIN/src/deep"
git -C "$MAIN" add -A
git -C "$MAIN" -c user.name=t -c user.email=t@example.com commit -qm init
git -C "$MAIN" worktree add -q -b wt "$WT"
ext "$WT" "Marker: worktree probe" probe
ext "$PLAIN" "Marker: plain probe" probe
mkdir -p "$WD/empty"

# A bin holding jq and cat but no git, for the "git missing" case.
NOGIT=$WD/nogit-bin
mkdir -p "$NOGIT"
ln -s "$(command -v jq)" "$NOGIT/jq"
ln -s "$(command -v cat)" "$NOGIT/cat"

fails=0 n=0
# raw <agent_type> <cwd> [CLAUDE_PROJECT_DIR] [PATH]: prints the hook's stdout as it is.
# An empty <cwd> leaves cwd out of the input. The hook runs from the main checkout,
# so a hook that reads its own working directory instead of the input's gets main's copy.
raw() {
  local input
  input=$(jq -nc --arg t "$1" --arg c "$2" '{hook_event_name:"SubagentStart",agent_type:$t,agent_id:"a1",session_id:"s"} + (if $c == "" then {} else {cwd:$c} end)')
  if [[ -n ${3-} ]]; then
    (cd "$MAIN" && printf '%s' "$input" | env CLAUDE_PROJECT_DIR="$3" PATH="${4:-$PATH}" "$BASH" "$HOOK")
  else
    (cd "$MAIN" && printf '%s' "$input" | env -u CLAUDE_PROJECT_DIR PATH="${4:-$PATH}" "$BASH" "$HOOK")
  fi
}
# run: the same, printing only the additionalContext.
run() { raw "$@" | jq -r '.hookSpecificOutput.additionalContext'; }
# check <name> <output> <expected substring>...; an empty expectation means no output.
check() {
  local name=$1 out=$2 ok=1 want; shift 2
  n=$((n + 1))
  for want in "$@"; do
    if [[ -z $want ]]; then [[ -z $out ]] || ok=0
    else [[ $out == *"$want"* ]] || ok=0
    fi
  done
  if [[ $ok -eq 1 ]]; then echo "ok   $name"
  else
    fails=$((fails + 1))
    echo "FAIL $name"
    printf '     expected: %s\n' "$@"
    printf '     got: %s\n' "${out:-<nothing>}"
  fi
}

check "main checkout, no CLAUDE_PROJECT_DIR" \
  "$(run kit:probe "$MAIN")" "Marker: main probe" "in $MAIN."
check "main checkout, CLAUDE_PROJECT_DIR set" \
  "$(run kit:probe "$MAIN" "$MAIN")" "Marker: main probe" "in $MAIN."
check "session started in the worktree" \
  "$(run kit:probe "$WT" "$WT")" "Marker: worktree probe" "in $WT."
check "entered the worktree mid-session (CLAUDE_PROJECT_DIR on main)" \
  "$(run kit:probe "$WT" "$MAIN")" "Marker: worktree probe" "in $WT."
check "subdirectory of the main checkout" \
  "$(run kit:probe "$MAIN/src/deep" "$MAIN/src/deep")" "Marker: main probe" "in $MAIN."
check "outside git, CLAUDE_PROJECT_DIR set" \
  "$(run kit:probe "$WD/empty" "$PLAIN")" "Marker: plain probe" "in $PLAIN."
check "outside git, no CLAUDE_PROJECT_DIR" \
  "$(run kit:probe "$PLAIN")" "Marker: plain probe" "in $PLAIN."
check "git missing: falls back to CLAUDE_PROJECT_DIR" \
  "$(run kit:probe "$WT" "$MAIN" "$NOGIT")" "Marker: main probe" "in $MAIN."
check "other agent, extension present" \
  "$(run kit:code-reviewer "$MAIN")" "# Repo extension for kit:code-reviewer" "Marker: main reviewer"
check "other agent, no extension: prints nothing" \
  "$(raw kit:qa-engineer "$MAIN")" ""
check "probe, no extension: names the root" \
  "$(run kit:probe "$WD/empty")" "kit hook: extension root $WD/empty; no .claude/kit/agents/probe.md there."
check "agent outside kit: prints nothing" \
  "$(raw Explore "$MAIN")" ""
check "name with a path in it: prints nothing" \
  "$(raw "kit:../probe" "$MAIN")" ""
check "no cwd in the input: falls back to CLAUDE_PROJECT_DIR" \
  "$(run kit:probe "" "$PLAIN")" "Marker: plain probe" "in $PLAIN."

echo "$((n - fails))/$n passed"
[[ $fails -eq 0 ]]
