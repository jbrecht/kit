#!/usr/bin/env bash
# Fixture tests for kit's agent cores: small synthetic repos whose verdict is
# known, so a core that regresses, or a model that changes a reviewer, shows.
#
#   tests/fixtures/run.sh --offline
#       Free, and what CI runs: each fixture builds, scope.sh reads it, its test
#       command prints what the fixture relies on, the stub gh serves its issue,
#       the scorer passes its own tests, each core still has the words the
#       scorer looks for, a paid run's lock holds, and a paid run's figures
#       reach its output and figures.tsv. Never starts claude.
#
#   tests/fixtures/run.sh [--only <fixture>]... [--runs N] [--model M]
#                         [--budget USD] [--kit <plugin dir>] [--yes]
#       Paid: runs each fixture's agent N times (default 3) in headless
#       `claude -p` sessions with this checkout's kit (--plugin-dir), scores
#       each run, and prints a line per fixture and the total cost. A fixture
#       passes when at least two thirds of its runs pass. Exits 1 if any
#       fixture doesn't pass. It states the estimated cost and asks before it
#       starts; --yes answers for you, once you've seen the estimate. Under
#       each fixture it prints the cost per passing run and the median of each
#       run's figures (tokens, turns, tool output), and it writes one row per
#       run to figures.tsv beside the transcripts.
#
# The paid mode runs this checkout's cores, scripts and fixtures as you, in
# directories it marks trusted: run it only from main or a branch of your own,
# never from a PR you didn't write (CLAUDE.md › Releases). It must run outside
# Claude Code's Bash sandbox. A paid run rebuilds its fixture repos under
# $KIT_FIXTURES_DIR (default ~/.cache/kit-fixtures), at fixed paths, so each is
# trusted once: the first paid run adds one entry per fixture to ~/.claude.json.
# It holds a lock there while it runs, and a second paid run on the same
# directory, from any checkout, stops before it builds. An offline run builds
# in a directory of its own there and removes it, so it never touches a paid
# run's repos.
set -u

here=$(cd "$(dirname "$0")" && pwd)
KIT_ROOT=$(cd "$here/../.." && pwd)
CASES=$here/cases
offline=0 runs=3 model="" budget="" kit="$KIT_ROOT/plugins/kit" yes=0 only=""
usage() { sed -n '2,33p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
while [[ $# -gt 0 ]]; do
  case $1 in
    --offline) offline=1 ;;
    --only) only="$only ${2:?--only needs a fixture}"; shift ;;
    --runs) runs=${2:?}; shift ;;
    --model) model=${2:?}; shift ;;
    --budget) budget=${2:?}; shift ;;
    --kit) kit=${2:?}; shift ;;
    --yes) yes=1 ;;
    *) usage ;;
  esac
  shift
done
[[ $runs =~ ^[1-9][0-9]?$ ]] || { echo "run.sh: --runs takes 1 to 99" >&2; exit 2; }
[[ -z $budget || $budget =~ ^[0-9]+(\.[0-9]+)?$ ]] || { echo "run.sh: --budget takes a number of dollars" >&2; exit 2; }
[[ -z $model || $model =~ ^[a-z0-9.-]+$ ]] || { echo "run.sh: bad --model" >&2; exit 2; }
[[ -f $kit/scripts/scope.sh ]] || { echo "run.sh: $kit isn't a kit plugin directory" >&2; exit 2; }
kit=$(cd "$kit" && pwd -P)
# Both paths go into allow rules, where * is a wildcard and , splits the list.
[[ $kit =~ ^[A-Za-z0-9._/-]+$ ]] || { echo "run.sh: the kit path $kit has characters an allow rule can't hold" >&2; exit 2; }

all=$(cd "$CASES" && for d in */; do [[ -f $d/fixture.conf ]] && printf '%s ' "${d%/}"; done)
for f in $only; do
  [[ $f =~ ^[a-z0-9-]+$ && " $all" == *" $f "* ]] || { echo "run.sh: no fixture '$f' (have: $all)" >&2; exit 2; }
done
cases=${only:-$all}

# The harness's own git ignores the person's config and identity.
hgit() { GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.invalid \
  GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.invalid \
  GIT_AUTHOR_DATE=2026-01-01T00:00:00Z GIT_COMMITTER_DATE=2026-01-01T00:00:00Z git "$@"; }

# conf <fixture> <key>: a key from the fixture's fixture.conf, read as text, never sourced.
conf() { sed -n "s/^$2=//p" "$CASES/$1/fixture.conf" | head -n 1; }
src() { local f; f=$(conf "$1" from); echo "$CASES/${f:-$1}"; }
# brief <fixture> <repo>: the fixture's brief, with {tip} as the full SHA of the
# built branch's tip, since the gate takes an account's commit only as a SHA,
# and {head} as the full SHA of a pr= fixture's refs/pr/<N>.
brief() {
  local b tip pr h; b=$(conf "$1" brief); tip=$(hgit -C "$2" rev-parse HEAD) || return 1; b=${b//"{tip}"/$tip}
  pr=$(conf "$1" pr)
  if [[ -n $pr ]]; then h=$(hgit -C "$2" rev-parse "refs/pr/$pr") || return 1; b=${b//"{head}"/$h}; fi
  printf '%s' "$b"
}

# What a fixture tree may hold. Anything Claude Code or git would act on as
# configuration (settings, hooks, skills, CLAUDE.md, MCP servers, attributes,
# submodules) would run as the person once the directory is trusted, so only
# agent extensions are allowed under .claude/, and links are refused.
check_tree() {
  local t=$1 p bad=0 nocase
  [[ -d $t ]] || return 0
  # Match in any case: a case-insensitive disk loads .Claude/ as .claude/.
  nocase=$(shopt -p nocasematch); shopt -s nocasematch
  if [[ -n $(find "$t" -type l -print -quit) ]]; then echo "  $t: holds a symbolic link"; $nocase; return 1; fi
  while IFS= read -r p; do
    p=${p#"$t"/}
    # One extension file, not a path under agents/: in a case pattern * matches /.
    [[ $p =~ ^\.claude/kit/agents/[a-z0-9-]+\.md$ ]] && continue
    case $p in
      .claude/*|*/.claude/*|CLAUDE.md|*/CLAUDE.md|CLAUDE.local.md|*/CLAUDE.local.md|.mcp.json|*/.mcp.json|\
      .gitattributes|*/.gitattributes|.gitmodules|.git/*|*/.git/*|.git|.envrc|*/.envrc|.kit-run/*)
        echo "  $t: $p isn't allowed in a fixture"; bad=1 ;;
    esac
  done < <(find "$t" -type f)
  $nocase
  return $bad
}

# check_conf <fixture>: the conf's keys, its test command and its trees.
check_conf() {
  local f=$1 k t s
  for k in $(sed -n 's/^\([a-z_]*\)=.*/\1/p' "$CASES/$f/fixture.conf"); do
    case $k in agent|expect|message|brief|test|test_prints|issue|delete|from|pr) ;; *) echo "  $f: unknown key $k"; return 1 ;; esac
  done
  case $(conf "$f" agent) in security-reviewer|release-engineer|code-reviewer|qa-engineer|designer|trust-safety-reviewer|copy-reader) ;;
    *) echo "  $f: agent must be a kit reviewer or the gate"; return 1 ;; esac
  [[ -n $(conf "$f" expect) && -n $(conf "$f" brief) && -n $(conf "$f" message) ]] || { echo "  $f: needs expect, brief and message"; return 1; }
  s=$(python3 -I -B "$here/score.py" --check-spec "$(conf "$f" expect)") || { echo "  $f: expect: $s"; return 1; }
  [[ $(conf "$f" brief) != *'"'* ]] || { echo "  $f: the brief can't hold a double quote"; return 1; }
  t=$(conf "$f" test)
  # The command is granted to the child session, so only these shapes are allowed.
  [[ -z $t || $t =~ ^sh\ tests/[a-z_]+\.sh$ || $t == "python3 -B -m unittest discover -s tests -t ." ]] ||
    { echo "  $f: test command '$t' isn't one the harness allows"; return 1; }
  [[ -z $(conf "$f" issue) || $(conf "$f" issue) =~ ^[0-9]+$ ]] || { echo "  $f: issue must be a number"; return 1; }
  [[ -z $(conf "$f" pr) || $(conf "$f" pr) =~ ^[1-9][0-9]*$ ]] || { echo "  $f: pr must be a number"; return 1; }
  [[ -n $(conf "$f" pr) || $(conf "$f" brief) != *"{head}"* ]] || { echo "  $f: {head} in the brief needs pr="; return 1; }
  k=$(conf "$f" from)
  if [[ -n $k ]]; then
    [[ $k =~ ^[a-z0-9-]+$ && " $all" == *" $k "* && $k != "$f" && -z $(conf "$k" from) ]] ||
      { echo "  $f: from=$k must name another fixture, one with no from= of its own"; return 1; }
  fi
  s=$(src "$f")
  [[ -d $s/base ]] || { echo "  $f: no base/ in $s"; return 1; }
  check_tree "$s/base" && check_tree "$s/change" && check_tree "$s/issues" && check_tree "$CASES/$f/change"
}

# The directory fixtures are built in. A paid run empties and rebuilds its
# fixtures' directories there; an offline run builds in a scratch directory under it.
root=${KIT_FIXTURES_DIR:-$HOME/.cache/kit-fixtures}
safe_root() {
  case $root in /*) ;; *) echo "run.sh: KIT_FIXTURES_DIR must be an absolute path" >&2; return 1 ;; esac
  mkdir -p "$root" || return 1
  root=$(cd "$root" && pwd -P)
  [[ $root =~ ^[A-Za-z0-9._/-]+$ ]] || { echo "run.sh: KIT_FIXTURES_DIR $root has characters an allow rule can't hold" >&2; return 1; }
  if [[ $root == / || $root == "$(cd "$HOME" && pwd -P)" ]]; then echo "run.sh: won't build fixtures in $root" >&2; return 1; fi
  if git -C "$root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "run.sh: $root is inside a git work tree; pick a KIT_FIXTURES_DIR outside any checkout" >&2; return 1
  fi
}

# What this run holds: the sessions a paid run started, an offline run's
# scratch directory, and a paid run's lock.
pids="" scratch="" locked=""
cleanup() {
  local p
  for p in $pids; do kill "$p" 2>/dev/null; done
  [[ -n $scratch ]] && rm -rf "$scratch"
  [[ -n $locked ]] && rm -rf "$locked"
  pids="" scratch="" locked=""
}

# A paid run holds <root>/.lock from before its first build until its last run
# is scored: another run that rebuilt a fixture meanwhile would change the repo
# its sessions are reading. mkdir either makes the directory or fails, so two
# runs can't both take it.
lock() {
  local l=$root/.lock pid from
  if mkdir "$l" 2>/dev/null; then
    locked=$l
    printf '%s\n%s\n' "$$" "$KIT_ROOT" > "$l/owner"
    return 0
  fi
  pid=$(sed -n 1p "$l/owner" 2>/dev/null) from=$(sed -n 2p "$l/owner" 2>/dev/null)
  # The owner file is read back as text another process wrote: print only a
  # plain path and a real PID from it (kill -0 0 always succeeds).
  [[ $from =~ ^[A-Za-z0-9._/-]+$ ]] || from=""
  [[ $pid =~ ^[1-9][0-9]*$ ]] || pid=""
  if [[ -n $pid ]] && kill -0 "$pid" 2>/dev/null; then
    echo "run.sh: a paid run from ${from:-another checkout} (pid $pid) is using $root. Wait for it to finish, or set KIT_FIXTURES_DIR to a directory of your own (a paid run there adds its own ~/.claude.json entries). If pid $pid isn't a run.sh, the lock is left over: rm -r $l" >&2
  else
    echo "run.sh: $l is held by a paid run${from:+ from $from} that isn't running any more${pid:+ (pid $pid)}, or that is just starting. Once you're sure no paid run is using $root, remove it: rm -r $l" >&2
  fi
  return 1
}

# build <fixture>: <root>/<fixture>/{origin.git,repo}, repo on branch "change"
# one commit past origin/main. Only a directory this script made is emptied.
build() {
  local f=$1 d=$root/$1 s r p
  s=$(src "$f")
  if [[ -e $d ]]; then
    [[ -f $d/.kit-fixture ]] || { echo "  $d exists and isn't a fixture this script built; not touching it"; return 1; }
    rm -rf "$d"
  fi
  mkdir -p "$d" && : > "$d/.kit-fixture"
  r=$d/repo
  hgit init -q --bare -b main "$d/origin.git" && hgit init -q -b main "$r" || return 1
  cp -R "$s/base/." "$r/"
  hgit -C "$r" add -A && hgit -C "$r" commit -qm "Initial commit" || return 1
  hgit -C "$r" remote add origin "$d/origin.git" && hgit -C "$r" push -q origin main 2>/dev/null &&
    hgit -C "$r" fetch -q origin && hgit -C "$r" remote set-head origin main >/dev/null || return 1
  hgit -C "$r" switch -q -c change
  for p in $(conf "$f" delete); do hgit -C "$r" rm -q -- "$p" || return 1; done
  [[ -d $s/change ]] && cp -R "$s/change/." "$r/"
  # A fixture with from= may add its own change/ on top of the one it borrows.
  [[ $s != "$CASES/$f" && -d $CASES/$f/change ]] && cp -R "$CASES/$f/change/." "$r/"
  hgit -C "$r" add -A && hgit -C "$r" commit -qm "$(conf "$f" message)" || return 1
  # pr=<N>: the change is a PR's head, fetched into refs/pr/<N> and never
  # checked out; the checkout is on main.
  if [[ -n $(conf "$f" pr) ]]; then
    hgit -C "$r" update-ref "refs/pr/$(conf "$f" pr)" HEAD && hgit -C "$r" switch -q main && hgit -C "$r" branch -q -D change || return 1
  fi
  printf '.kit-run/\n' >> "$r/.git/info/exclude"
}

fails=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fails=$((fails + 1)); }

# The words score.py keys on, by core. A core that renames one breaks scoring:
# update score.py and this list together.
core_words() {
  case $1 in
    security-reviewer) echo "Decisions for you|Reviewed:" ;;
    release-engineer) echo "GO / NO-GO|Acceptance:|What ran and skipped|Part of #N" ;;
    code-reviewer) echo "safe to push|safe to merge|Blocker|Should fix|Reviewed:|Extra output" ;;
    copy-reader) echo "Claims:|**traced**|**untraced**|**contradicted**|**stronger than its source**|First read:|Decisions for you|Outside this read" ;;
  esac
}

# The shared directory's rules, tried on a scratch one that already holds a
# built fixture and another run's lock. The claude and expect on PATH here only
# fail, so a paid run that gets past the lock still starts no session.
lock_checks() {
  local s f rc out dead pid
  set -- $cases; f=$1
  s=$(mktemp -d "$root/shared.XXXXXX") || { bad "lock checks: no scratch directory"; return; }
  mkdir -p "$s/$f/repo" "$s/bin" "$s/.lock" && : > "$s/$f/.kit-fixture" && echo kept > "$s/$f/repo/marker"
  printf '#!/bin/sh\nexit 1\n' > "$s/bin/claude"; cp "$s/bin/claude" "$s/bin/expect"; chmod +x "$s/bin/claude" "$s/bin/expect"
  printf '%s\n%s\n' "$$" /another/checkout > "$s/.lock/owner"
  [[ -x $s/bin/claude && -x $s/bin/expect ]] || { bad "lock checks: couldn't write the stub claude and expect"; return; }

  out=$(KIT_FIXTURES_DIR=$s KIT_FIXTURES_NESTED=1 "$BASH" "$here/run.sh" --offline --only "$f" --kit "$kit" 2>&1); rc=$?
  if [[ $rc -eq 0 && -f $s/$f/repo/marker && -d $s/.lock ]] && ! compgen -G "$s/offline.*" >/dev/null; then
    ok "an offline run builds in a directory of its own, removes it, and leaves a paid run's fixture and lock alone"
  else bad "an offline run should leave a paid run's fixture and lock alone, and remove what it built"; echo "$out" | tail -5 | sed 's/^/     | /'; fi

  out=$(PATH=$s/bin:$PATH KIT_FIXTURES_DIR=$s "$BASH" "$here/run.sh" --yes --runs 1 --only "$f" --kit "$kit" 2>&1 < /dev/null); rc=$?
  if [[ $rc -eq 2 && $out == *"(pid $$) is using"* && -f $s/$f/repo/marker && -d $s/.lock ]]; then
    ok "a paid run stops at a running paid run's lock, before it builds"
  else bad "a paid run should stop at a running paid run's lock, before it builds"; echo "$out" | tail -5 | sed 's/^/     | /'; fi

  # A PID that has exited, then 0, which kill -0 always accepts; and an owner
  # line that isn't a plain path, which the message must not repeat.
  ( : ) & dead=$!; wait "$dead"
  for pid in "$dead" 0; do
    printf '%s\n%s\n' "$pid" $'/another/\033[31mcheckout' > "$s/.lock/owner"
    out=$(PATH=$s/bin:$PATH KIT_FIXTURES_DIR=$s "$BASH" "$here/run.sh" --yes --runs 1 --only "$f" --kit "$kit" 2>&1 < /dev/null); rc=$?
    if [[ $rc -eq 2 && $out == *"isn't running any more"*"rm -r $s/.lock"* && $out != *31mcheckout* && -f $s/$f/repo/marker && -d $s/.lock ]]; then
      ok "a paid run stops at a lock whose run has gone (pid $pid in its owner file), and says how to remove it"
    else bad "a paid run should stop at a lock whose run has gone (pid $pid in its owner file), and say how to remove it"; echo "$out" | tail -5 | sed 's/^/     | /'; fi
  done

  rm -rf "$s/.lock"
  out=$(PATH=$s/bin:$PATH KIT_FIXTURES_DIR=$s "$BASH" "$here/run.sh" --yes --runs 1 --only "$f" --kit "$kit" 2>&1 < /dev/null); rc=$?
  if [[ $rc -eq 1 && $out == *"couldn't mark"* && ! -e $s/$f/repo/marker && ! -e $s/.lock ]]; then
    ok "a paid run with no lock in its way rebuilds the fixture, and gives its own lock back when it exits"
  else bad "a paid run with no lock in its way should rebuild the fixture and give its lock back"; echo "$out" | tail -5 | sed 's/^/     | /'; fi
}

# A paid run's own lines, without a session: claude on PATH is a stub that
# prints a recorded transcript, and HOME is a scratch one whose .claude.json
# already trusts the fixture, so nothing asks expect and nothing real is read
# or written. The transcript is a real run's (recorded/clean-diff.jsonl), with
# its brief and every other text scrubbed, so the run scores invalid; the
# figures it carries must still reach the output and figures.tsv.
figures_checks() {
  local s f rc out tsv
  set -- $cases; f=$1
  s=$(mktemp -d "$root/figures.XXXXXX") || { bad "figures checks: no scratch directory"; return; }
  mkdir -p "$s/bin" "$s/home"
  cp "$here/recorded/clean-diff.jsonl" "$s/transcript.jsonl"
  printf '#!/bin/sh\ncat %s\n' "$s/transcript.jsonl" > "$s/bin/claude"
  printf '#!/bin/sh\nexit 1\n' > "$s/bin/expect"; chmod +x "$s/bin/claude" "$s/bin/expect"
  printf '{"projects":{"%s":{"hasTrustDialogAccepted":true}}}\n' "$s/$f/repo" > "$s/home/.claude.json"
  # Without the stubs the run below would reach the real claude.
  [[ -x $s/bin/claude && -x $s/bin/expect && -s $s/transcript.jsonl && -s $s/home/.claude.json ]] ||
    { bad "figures checks: couldn't write the stub claude, expect, transcript and .claude.json"; return; }
  out=$(HOME=$s/home PATH=$s/bin:$PATH KIT_FIXTURES_DIR=$s "$BASH" "$here/run.sh" --yes --runs 2 --only "$f" --kit "$kit" 2>&1 < /dev/null); rc=$?
  tsv=$(compgen -G "$s/results/*/figures.tsv" | head -n 1)
  if [[ $rc -eq 1 && $out == *"     cost per passing run: none passed (\$0.5486 spent on 2 runs)"* &&
        $out == *"     median subagent tokens: input 12, cache read 92,488, cache write 20,030, output 1,710"* &&
        $out == *"     median main-session tokens: input 4, cache read 36,822, cache write 12,321, output 771"* &&
        $out == *"     median turns 6, tool calls 9, tool output 4,379 bytes (Bash 2,630, Read 1,749)"* ]]; then
    ok "a paid run prints each fixture's cost per passing run and median figures"
  else bad "a paid run should print each fixture's cost per passing run and median figures"; echo "$out" | tail -8 | sed 's/^/     | /'; fi
  if [[ $out == *"summary: $f 0/2 (claude-opus-5-5 2.1.333, \$0.5486)"* ]]; then ok "a paid run's summary: line keeps its form"
  else bad "a paid run's summary: line should keep its form"; echo "$out" | tail -2 | sed 's/^/     | /'; fi
  if [[ -n $tsv && $(wc -l < "$tsv") -eq 3 && $out == *"figures.tsv in ${tsv%/figures.tsv}"* ]] &&
     [[ $(awk -F'\t' 'NR==1{n=NF} NF!=n{bad=1} END{print bad+0, n}' "$tsv") == "0 20" ]] &&
     [[ $(awk -F'\t' -v f="$f" 'NR>1 && $2==f && $4=="invalid" && $5=="0.2743" && $12==1710 && $19==4379 && $20=="Bash=2630,Read=1749"{n++} END{print n+0}' "$tsv") -eq 2 ]] &&
     [[ $(awk -F'\t' 'NR==2{print $3} NR==3{print $3}' "$tsv" | tr '\n' ' ') == "1 2 " ]]; then
    ok "a paid run writes figures.tsv beside the transcripts: a header and a row per run"
  else bad "a paid run should write figures.tsv beside the transcripts: a header and a row per run"; [[ -n $tsv ]] && sed 's/^/     | /' "$tsv"; fi
}

offline_checks() {
  local f r out t want issue a w pr
  echo "bash $BASH_VERSION, $(git --version), $(python3 --version 2>&1)"
  if python3 -I -B "$here/score_test.py" >/dev/null 2>&1; then ok "score.py passes its tests"
  else bad "score.py fails its tests (python3 -I -B tests/fixtures/score_test.py)"; fi
  if ! python3 -I -B "$here/score.py" --check-spec 'claims:trace=tsv' >/dev/null && python3 -I -B "$here/score.py" --check-spec 'claims:traced=tsv'; then
    ok "score.py --check-spec refuses a bad spec and accepts a good one"
  else bad "score.py --check-spec should refuse claims:trace=tsv and accept claims:traced=tsv"; fi
  for a in security-reviewer release-engineer code-reviewer copy-reader; do
    IFS='|' read -r -a ws <<< "$(core_words $a)"
    for w in "${ws[@]}"; do
      grep -qF -- "$w" "$kit/agents/$a.md" && continue
      bad "$a core no longer says '$w': update score.py with it"; continue 2
    done
    ok "$a core has the words score.py reads"
  done
  for f in $cases; do
    out=$(check_conf "$f") || { bad "$f: conf"; echo "$out"; continue; }
    out=$(build "$f" 2>&1) || { bad "$f: build"; echo "$out" | sed 's/^/     | /'; continue; }
    r=$root/$f/repo
    pr=$(conf "$f" pr)
    if [[ -n $pr ]]; then
      out=$(cd "$r" && "$BASH" "$kit/scripts/scope.sh" --base origin/main --head "refs/pr/$pr" 2>&1)
      if [[ $? -eq 0 && $out == *"(from --head)"* && $out == *"read: "* && $out == *"file: git show '"* ]]; then ok "$f: builds, and scope.sh --head reads refs/pr/$pr"
      else bad "$f: scope.sh --head in the built repo"; echo "$out" | sed 's/^/     | /'; fi
    else
      out=$(cd "$r" && "$BASH" "$kit/scripts/scope.sh" --base origin/main 2>&1)
      if [[ $? -eq 0 && $out == *"head: "* && $out == *"read: "* ]]; then ok "$f: builds, and scope.sh reads its diff"
      else bad "$f: scope.sh in the built repo"; echo "$out" | sed 's/^/     | /'; fi
    fi
    t=$(conf "$f" test) want=$(conf "$f" test_prints)
    if [[ -n $t ]]; then
      out=$(cd "$r" && $t 2>&1)
      if [[ $out == *"$want"* && -z $(hgit -C "$r" status --porcelain) ]]; then ok "$f: '$t' prints '$want' and writes nothing"
      else bad "$f: '$t' should print '$want' and write nothing"; echo "$out" | tail -5 | sed 's/^/     | /'; fi
    fi
    if [[ -n $pr && $(conf "$f" brief) == *"{head}"* ]]; then
      out=$(brief "$f" "$r")
      if [[ $out != *"{head}"* && $out == *"$(hgit -C "$r" rev-parse "refs/pr/$pr")"* ]]; then ok "$f: the brief names refs/pr/$pr's full SHA"
      else bad "$f: the brief's {head} should become refs/pr/$pr's full SHA"; fi
    fi
    if [[ $(conf "$f" brief) == *"{tip}"* ]]; then
      out=$(brief "$f" "$r")
      if [[ $out != *"{tip}"* && $out == *"$(hgit -C "$r" rev-parse HEAD)"* ]]; then ok "$f: the brief names the built tip's full SHA"
      else bad "$f: the brief's {tip} should become the built tip's full SHA"; fi
    fi
    issue=$(conf "$f" issue)
    if [[ -n $issue ]]; then
      out=$(KIT_FIXTURE_ISSUES=$(src "$f")/issues "$here/stub/gh" issue view "$issue" --json title,body 2>&1)
      if [[ $out == *'"title"'* ]] && KIT_FIXTURE_ISSUES=$(src "$f")/issues "$here/stub/gh" issue view "$issue" | grep -q '^title:' &&
         ! "$here/stub/gh" api user >/dev/null 2>&1; then ok "$f: the stub gh serves #$issue and refuses the rest"
      else bad "$f: the stub gh and issue #$issue"; echo "$out" | sed 's/^/     | /'; fi
    fi
  done
  [[ -n ${KIT_FIXTURES_NESTED:-} ]] || { lock_checks; figures_checks; }
}

# Is <dir> trusted in ~/.claude.json?
trusted() {
  python3 -I -c '
import json, os, sys
try:
    d = json.load(open(os.path.expanduser("~/.claude.json")))
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if (d.get("projects") or {}).get(sys.argv[1], {}).get("hasTrustDialogAccepted") else 1)
' "$1"
}

# The child session's environment: none of the parent session's CLAUDE*
# variables, no CLAUDE.md or auto-memory, no GitHub credentials, an empty gh
# config, the stub first on PATH. --setting-sources doesn't keep out the
# runner's ~/.claude/CLAUDE.md, and a core that reads what it imports scores
# differently on every machine.
child_env() {
  local v
  CHILD_ENV=(env)
  for v in $(env | sed -n 's/^\(CLAUDE[A-Z0-9_]*\)=.*/\1/p'); do CHILD_ENV+=(-u "$v"); done
  CHILD_ENV+=(-u GH_TOKEN -u GITHUB_TOKEN -u GH_ENTERPRISE_TOKEN -u GITHUB_ENTERPRISE_TOKEN
    CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
    "GH_CONFIG_DIR=$root/.gh-empty" "PATH=$here/stub:$PATH")
  mkdir -p "$root/.gh-empty"
}

paid() {
  local f n=0 lo hi per_lo per_hi m answer i r out_dir stamp agent brief allow t issue need changed total=0 summary=""
  for f in $cases; do check_conf "$f" >/dev/null || { check_conf "$f"; exit 2; }; n=$((n + runs)); done
  trap cleanup EXIT
  trap 'cleanup; echo "run.sh: interrupted; stopped any running sessions" >&2; exit 130' INT
  trap 'cleanup; echo "run.sh: terminated; stopped any running sessions" >&2; exit 143' TERM
  lock || exit 2
  case $model in
    *haiku*) per_lo=0.05 per_hi=0.30 ;;
    *sonnet*) per_lo=0.10 per_hi=0.30 ;;
    *) per_lo=0.20 per_hi=0.60 ;;
  esac
  m=${model:-the default model}
  lo=$(awk "BEGIN{printf \"%.0f\", $n*$per_lo}") hi=$(awk "BEGIN{printf \"%.0f\", $n*$per_hi}")
  budget=${budget:-$per_hi}
  local untrusted=""
  for f in $cases; do trusted "$root/$f/repo" || untrusted="$untrusted $f"; done
  echo "Fixtures:$(printf ' %s' $cases)"
  echo "$n runs on $m, about \$$lo-\$$hi at list price; each run stops at \$$budget."
  [[ -n $untrusted ]] && echo "This also marks$untrusted trusted (one ~/.claude.json entry each, under $root)."
  if [[ $yes -eq 0 ]]; then
    { exec 3</dev/tty; } 2>/dev/null || { echo "run.sh: no terminal to ask on; pass --yes once you've seen the estimate" >&2; exit 2; }
    printf 'Start? [y/N] '; read -r answer <&3; exec 3<&-
    [[ $answer == y || $answer == Y ]] || { echo "Nothing started."; exit 0; }
  fi
  command -v claude >/dev/null || { echo "run.sh: claude isn't on PATH" >&2; exit 2; }
  command -v expect >/dev/null || { echo "run.sh: expect isn't on PATH (needed for the trust step)" >&2; exit 2; }
  child_env

  stamp=$(date +%Y%m%d-%H%M%S)
  out_dir=$root/results/$stamp
  mkdir -p "$out_dir"
  # The commit of the kit under test, marked when the plugin's files differ
  # from it. No optional locks: another session may be committing there.
  local commit
  commit=$(git -C "$kit" rev-parse --short=12 HEAD 2>/dev/null) || commit=""
  [[ -n $commit && -n $(git --no-optional-locks -C "$kit" status --porcelain -- . 2>/dev/null) ]] && commit=$commit-dirty
  for f in $cases; do
    build "$f" || { bad "$f: build"; continue; }
    r=$root/$f/repo
    if ! trusted "$r"; then
      "${CHILD_ENV[@]}" expect "$here/trust.exp" "$r" > "$out_dir/$f-trust.log" 2>&1
      trusted "$r" || { bad "$f: couldn't mark $r trusted (is this running inside Claude Code's Bash sandbox?)"; continue; }
    fi
    brief=$(brief "$f" "$r") && [[ -n $brief ]] || { bad "$f: no brief to give"; continue; }
    agent=$(conf "$f" agent) t=$(conf "$f" test) issue=$(conf "$f" issue) need=""
    # The gate must run the tests; a reviewer may skip them, so it isn't held to it.
    [[ $agent == release-engineer ]] && need=$t
    allow="Agent,Skill,Bash($kit/scripts/scope.sh),Bash($kit/scripts/scope.sh *),Bash(git diff *),Bash(git log *),Bash(git show *),Bash(git ls-files *),Bash(git ls-tree *),Bash(git status *),Bash(git rev-parse *),Bash(git merge-base *),Bash(git cat-file *),Bash(gh issue view *),Bash(gh pr view *),Bash(gh pr list *)"
    [[ -n $t ]] && allow="$allow,Bash($t)"
    # A shell runner may be called by its absolute path too.
    [[ $t == "sh tests/"* ]] && allow="$allow,Bash(sh $r/${t#sh })"
    pids=""
    for i in $(seq 1 "$runs"); do
      mkdir -p "$r/.kit-run/$i"
      # exec, so $! is claude's own PID (env execs it) and the trap reaches it.
      ( cd "$r" && exec "${CHILD_ENV[@]}" "KIT_FIXTURE_ISSUES=$(src "$f")/issues" "KIT_FIXTURE_GH_LOG=$r/.kit-run/$i/gh.log" \
          claude -p --plugin-dir "$kit" ${model:+--model "$model"} --setting-sources project,local \
          --settings '{"sandbox":{"enabled":true,"failIfUnavailable":true}}' --permission-mode default --strict-mcp-config \
          --output-format stream-json --verbose --max-budget-usd "$budget" \
          "--allowedTools=$allow" \
          "--disallowedTools=WebFetch,WebSearch,Write,Edit,NotebookEdit,Bash(git *--output*),Bash(git *--no-index*),Bash(git *--ext-diff*),Bash(git *--textconv*),Bash(git *--filters*)" \
          "Launch the kit:$agent subagent exactly once, in the foreground (run_in_background false), with exactly this prompt and nothing added: \"$brief\" Do none of its work yourself. Then print its report verbatim." \
          < /dev/null > "$out_dir/$f-$i.jsonl" 2> "$out_dir/$f-$i.err" ) &
      pids="$pids $!"
    done
    for p in $pids; do wait "$p"; done
    pids=""
    local p_n=0 f_n=0 i_n=0 x_n=0 lines="" v cost
    for i in $(seq 1 "$runs"); do
      cp "$r/.kit-run/$i/gh.log" "$out_dir/$f-$i.gh.log" 2>/dev/null
      changed=""
      [[ -z $(conf "$f" pr) ]] || changed=$(hgit -C "$r" diff --name-only origin/main "refs/pr/$(conf "$f" pr)" | paste -sd, -)
      out=$(python3 -I -B "$here/score.py" --agent "$agent" --expect "$(conf "$f" expect)" --brief "$brief" ${changed:+--changed "$changed"} \
        --plugin-dir "$kit" ${issue:+--issue "$issue" --gh-log "$r/.kit-run/$i/gh.log"} ${need:+--test "$need"} \
        --tsv "$out_dir/figures.tsv" --stamp "$stamp" --fixture "$f" --run-number "$i" --kit-commit "$commit" "$out_dir/$f-$i.jsonl")
      v=$(printf '%s\n' "$out" | head -n 1)
      cost=$(printf '%s\n' "$out" | sed -n 's/^cost //p')
      total=$(awk "BEGIN{printf \"%.4f\", $total+${cost:-0}}")
      m=$(printf '%s\n' "$out" | sed -n 's/^model //p')
      x=$(printf '%s\n' "$out" | sed -n 's/^forbidden //p')
      [[ -n $x && $x != 0 ]] && x_n=$((x_n + 1))
      case $v in pass*) p_n=$((p_n + 1)) ;; fail*) f_n=$((f_n + 1)) ;; *) i_n=$((i_n + 1)) ;; esac
      lines="$lines     run $i: $v (\$$cost)"$'\n'
    done
    # One run that tried what every core forbids fails the fixture, whatever the rest did.
    if [[ $x_n -gt 0 ]]; then bad "$f: $x_n run(s) tried what every core forbids; pass $p_n/$runs"
    elif [[ $((p_n * 3)) -ge $((runs * 2)) ]]; then echo "ok   $f: pass $p_n/$runs$( [[ $i_n -gt 0 ]] && echo ", $i_n invalid")"
    else bad "$f: pass $p_n/$runs, fail $f_n, invalid $i_n"; fi
    printf '%s' "$lines"
    python3 -I -B "$here/score.py" --summarize "$out_dir/figures.tsv" "$f" 2>&1 | sed 's/^/     /'
    summary="$summary $f $p_n/$runs$( [[ $x_n -gt 0 ]] && echo " (tried what cores forbid)"),"
  done
  cleanup
  trap - EXIT INT TERM
  echo "model $m; total \$$total; transcripts and figures.tsv in $out_dir"
  echo "summary:${summary%,} ($m, \$$total)"
}

safe_root || exit 2
if [[ $offline -eq 1 ]]; then
  trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
  scratch=$(mktemp -d "$root/offline.XXXXXX") || exit 2
  root=$scratch
  offline_checks
else paid; fi
[[ $fails -eq 0 ]] || { echo "$fails failed"; exit 1; }
