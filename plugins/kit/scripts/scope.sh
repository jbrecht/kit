#!/bin/bash
# scope.sh: what a kit reviewer reads. Prints the commit, the base, the merge
# base, the uncommitted and untracked files, the commits and stat past the
# merge base, warnings, and the exact `read:` commands for the full diffs.
#
#   scope.sh [-C <checkout>] [--base <ref>] [--exclude <path>]...
#   scope.sh --head <commit> [--base <ref>]
#
#   -C         a worktree of the repo the caller is in (the brief names it)
#   --head     a commit to review without checking it out (a PR's head):
#              refs/pr/<N> or a full SHA. The working tree isn't read.
#   --base     the base the brief names, else *Defaults*' base branch; without
#              it, refs/remotes/origin/HEAD
#   --exclude  a path *Defaults* skips, once per path
#
# Exit: 0 scoped; 2 usage; 3 no usable base or head; 4 not a checkout it will read.
#
# It never fetches, contacts a remote or writes to the repo: the caller fetches
# first. The checkout may hold a hostile diff, so every git call refuses an
# embedded bare repository and fsmonitor, git's own stderr is dropped (it
# prints repo paths raw), and every value from the repo is stripped of control
# characters and printed after a fixed label or indented. Only `read:`,
# `file:` and `warning:` lines carry instructions, and all three come from
# fixed templates.
set -u

exec 3>&2 2>/dev/null
die() { printf 'scope.sh: %s\n' "$2" >&3; exit "$1"; }
usage() { sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; }

# Inherited git variables could point git at another repo, index or config.
# Those that add config or attributes still reach the read: lines, which run
# in the caller's environment, so note them first.
envcfg=""
[[ ${GIT_CONFIG_GLOBAL-/dev/null} == /dev/null && ${GIT_CONFIG_SYSTEM-/dev/null} == /dev/null ]] || envcfg=1
[[ ${GIT_CONFIG_COUNT:-0} == 0 && -z ${GIT_CONFIG_PARAMETERS-} && -z ${GIT_ATTR_SOURCE-} ]] || envcfg=1
for v in $(env | sed -n 's/^\(GIT_[A-Za-z0-9_]*\)=.*/\1/p'); do
  case $v in GIT_CEILING_DIRECTORIES|GIT_DISCOVERY_ACROSS_FILESYSTEM) ;; *) unset "$v" ;; esac
done
export GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 GIT_TERMINAL_PROMPT=0 LC_ALL=C

g() {
  git --no-pager -c safe.bareRepository=explicit -c core.fsmonitor=false \
    -c color.ui=false -c log.showSignature=false -c diff.relative=false "$@"
}
# Unicode's line and paragraph separators and NEL can read as line breaks too.
# Each becomes a ?: deleting one would let the bytes around it close up into
# another.
LS=$(printf '\342\200\250') PS=$(printf '\342\200\251') NEL=$(printf '\302\205')
clean() { tr -d '\000-\010\013-\037\177' | sed "s/$LS/?/g; s/$PS/?/g; s/$NEL/?/g"; }
indent() { clean | sed 's/^/  /'; }

# A value that goes into a printed command, or into a git argument.
unsafe_path() {
  case $1 in -*|'') return 0 ;; esac
  [[ $1 == *[\'\\\$\`]* || $1 == *$'\n'* || $1 == *$'\t'* ]] && return 0
  [[ $(printf '%s' "$1" | clean) != "$1" ]]
}
safe_ref() { [[ $1 =~ ^[A-Za-z0-9._/@+-]+$ && $1 != -* ]]; }
safe_head() { [[ $1 =~ ^refs/pr/[1-9][0-9]{0,9}$ || $1 =~ ^[0-9a-f]{40}$ || $1 =~ ^[0-9a-f]{64}$ ]]; }
# A path that may go into a file: line: kit:review's name rule.
safe_file() {
  [[ $1 =~ ^[A-Za-z0-9._/-]+$ && $1 != -* && $1 != /* ]] || return 1
  [[ /$1/ != *//* && /$1/ != */./* && /$1/ != */../* ]]
}

dir="" base="" excl=() hd=""
while [[ $# -gt 0 ]]; do
  case $1 in
    -C) [[ $# -ge 2 ]] || die 2 "-C needs a path"; dir=$2; shift 2 ;;
    --head) [[ $# -ge 2 ]] || die 2 "--head needs a commit"; hd=$2; shift 2 ;;
    --base) [[ $# -ge 2 ]] || die 2 "--base needs a ref"; base=$2; shift 2 ;;
    --exclude) [[ $# -ge 2 ]] || die 2 "--exclude needs a path"; excl+=("$2"); shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&3; exit 2 ;;
  esac
done
[[ -z $dir ]] || ! unsafe_path "$dir" || die 2 "-C: a path with no ' \\ \$ \` or control characters, not starting with -"
[[ -z $base ]] || safe_ref "$base" || die 2 "--base: letters, digits and . _ / @ + - only, not starting with -"
[[ -z $hd ]] || safe_head "$hd" || die 2 "--head: refs/pr/<N> or a full SHA only"
[[ -z $hd || -z $dir ]] || die 2 "--head and -C don't go together: run it from the checkout you're in"
[[ -z $hd || ${#excl[@]} -eq 0 ]] || die 2 "--head reviews every path someone else changed: leave out --exclude"
for e in ${excl[@]+"${excl[@]}"}; do
  ! unsafe_path "$e" || die 2 "--exclude: a path with no ' \\ \$ \` or control characters, not starting with -"
done

command -v git >/dev/null || die 4 "git isn't installed"
here_common=$(g rev-parse --path-format=absolute --git-common-dir 2>/dev/null) \
  || die 4 "not inside a git checkout (or it's a bare repository, which scope.sh won't read)"
here_top=$(g rev-parse --show-toplevel 2>/dev/null) || die 4 "not inside a git work tree"
if [[ -n $dir ]]; then
  [[ -d $dir ]] || die 4 "-C: no such directory: $dir"
  there_common=$(g -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) \
    || die 4 "-C: not a git checkout (or it's a bare repository, which scope.sh won't read)"
  [[ $(cd "$there_common" && pwd -P) == $(cd "$here_common" && pwd -P) ]] \
    || die 4 "-C: not a worktree of the repo you're in; start the session there instead"
  top=$(g -C "$dir" rev-parse --show-toplevel 2>/dev/null) || die 4 "-C: not a git work tree"
else
  top=$here_top
fi
! unsafe_path "$top" || die 4 "the checkout's path has characters scope.sh won't print in a command"
G() { g -C "$top" "$@"; }

head=$(G rev-parse -q --verify 'HEAD^{commit}') || die 4 "HEAD has no commits yet"
branch=$(G symbolic-ref -q --short HEAD | clean)
hname="HEAD"

# --head: a commit reviewed without checking it out. From here on $head is its
# full SHA, and the working tree and HEAD are never read.
if [[ -n $hd ]]; then
  if [[ $hd == refs/* ]]; then
    G show-ref --verify -q "$hd" || die 3 "head $hd doesn't exist (fetch the PR first)"
    ! G symbolic-ref -q "$hd" >/dev/null || die 3 "head $hd is a symbolic ref"
    head=$(G rev-parse -q --verify "$hd^{commit}") || die 3 "head $hd isn't a commit"
  else
    for r in "refs/$hd" "refs/tags/$hd" "refs/heads/$hd" "refs/remotes/$hd"; do
      ! G show-ref --verify -q "$r" || die 3 "head $hd is ambiguous: a ref has that name"
    done
    [[ $(G cat-file -t "$hd") == commit ]] || die 3 "head $hd isn't a commit here"
    head=$hd
  fi
  hname="the head"
fi

# The base, as one full refname or a full SHA. A bare name like origin/main
# resolves to a tag of that name before the remote branch, so look for each
# kind of ref git would accept and refuse a name that matches two.
if [[ -n $base ]]; then
  src="from --base"
else
  base=$(G symbolic-ref -q refs/remotes/origin/HEAD) \
    || die 3 "no base: origin has no default branch (refs/remotes/origin/HEAD). Ask the caller for the base."
  safe_ref "$base" || die 3 "origin/HEAD points at a ref scope.sh won't use: ask the caller for the base"
  src="from origin/HEAD"
fi
if [[ $base == refs/* ]]; then
  G show-ref --verify -q "$base" || die 3 "base $base doesn't exist"
  full=$base
else
  full="" found=0
  for r in "refs/$base" "refs/tags/$base" "refs/heads/$base" "refs/remotes/$base"; do
    if G show-ref --verify -q "$r"; then full=$r; found=$((found + 1)); fi
  done
  # A hex base names an object too, which a ref of the same name would shadow.
  if [[ $base =~ ^[0-9a-f]{4,64}$ && $found -gt 0 ]]; then
    for o in $(G rev-parse --disambiguate="$base"); do
      [[ $(G cat-file -t "$o") == commit ]] && { found=$((found + 1)); break; }
    done
  fi
  [[ $found -le 1 ]] || die 3 "base $base is ambiguous: more than one ref or object has that name (a tag and a branch?). Ask the caller for the full ref."
  if [[ -z $full ]]; then
    [[ $base =~ ^[0-9a-f]{7,64}$ ]] || die 3 "base $base doesn't exist (has origin been fetched?)"
    full=$(G rev-parse -q --verify "$base^{commit}") || die 3 "base $base isn't a commit here"
  fi
fi
base_commit=$(G rev-parse -q --verify "$full^{commit}") || die 3 "base $full isn't a commit"
mb=$(G merge-base "$base_commit" "$head") || die 3 "$full and $hname share no history"

# When origin was last fetched: this worktree's FETCH_HEAD, the main
# checkout's, or the base's reflog when it's a remote-tracking ref, whichever
# is newest.
common=$(G rev-parse --path-format=absolute --git-common-dir)
stamps=("$(G rev-parse --path-format=absolute --git-path FETCH_HEAD)" "$common/FETCH_HEAD")
[[ $full == refs/remotes/* ]] && stamps+=("$common/logs/$full")
fetched="no record"
for f in "${stamps[@]}"; do
  [[ -f $f ]] || continue
  if [[ -n $(find "$f" -mmin -60 2>/dev/null) ]]; then fetched="within the last hour"; break; fi
  fetched="over an hour ago"
done

ps=(-- :/)
for e in ${excl[@]+"${excl[@]}"}; do ps+=(":(top,exclude)$e"); done
# `git diff HEAD` refreshes and rewrites the index even with optional locks
# off, so diffs against the working tree use a copy of it.
idx=$(G rev-parse --path-format=absolute --git-path index)
tmpidx=$(mktemp "${TMPDIR:-/tmp}/scope-index.XXXXXX") || die 4 "can't make a temporary file"
trap 'rm -f "$tmpidx"' EXIT
if [[ -f $idx ]]; then cp "$idx" "$tmpidx"; else rm -f "$tmpidx"; fi
D() { GIT_INDEX_FILE=$tmpidx G diff --no-ext-diff --no-textconv "$@"; }

# git's stderr is dropped, so a failure here would otherwise read as a clean tree.
ncommits=$(G rev-list --count "$mb..$head") || die 4 "git rev-list failed"
status="" tracked_dirty="" untracked=""
if [[ -z $hd ]]; then
  # A submodule's move shows even when config or .gitmodules hides it; the
  # uncommitted diff leaves out files changed inside a submodule.
  status=$(G status --porcelain -uall --ignore-submodules=none) || die 4 "git status failed"
  tracked_dirty=$(D --name-only --ignore-submodules=dirty HEAD --) || die 4 "git diff failed"
  untracked=$(G ls-files -o --exclude-standard --) || die 4 "git ls-files failed"
fi

# Commands for the agent to copy. Only SHAs and validated paths go in them.
qx=""
for e in ${excl[@]+"${excl[@]}"}; do qx+=" ':(top,exclude)$e'"; done
gc="git"
[[ $top == "$here_top" ]] || gc="git -C '$top'"
# A reviewer reads the files' own bytes: no textconv or external diff driver
# runs on them, and under --head the commit is someone else's.
# This checkout's .gitmodules, or the person's config, could set a submodule's
# ignore = all and hide its move, and diff.submodule = diff would diff its
# files with the drivers on.
dx=" --no-textconv --no-ext-diff --ignore-submodules=none --submodule=short" sm=(--ignore-submodules=none)
# In default permission mode --no-textconv and --ignore-submodules=none each
# make a read: line ask for approval, so a checked-out branch's lines carry
# them only when its diff needs them.
# The textconvs the person's config sets, one config key a line, and whether
# diff.submodule would diff a submodule's own files (with the drivers on).
tcs=$'\n'$(G config --name-only --get-regexp '^diff\..*\.textconv$')$'\n'
dsub=$(G config --get diff.submodule)
[[ -z $envcfg ]] || dsub=diff
sub_re='^:(160000 |[0-7]{6} 160000 )'
needs() { # <diff args...>: the flags the read: line for that diff needs; a flag whose git call fails is added
  local f="" sub="" a v raw rd ok=""
  if ! raw=$(D --raw --no-renames --ignore-submodules=none "$@" "${ps[@]}"); then
    printf '%s' "$dx"; return
  fi
  if printf '%s\n' "$raw" | grep -qE "$sub_re"; then
    # A move, which ignore = all would hide; else files changed inside one.
    if ! rd=$(D --raw --no-renames --ignore-submodules=dirty "$@" "${ps[@]}") || printf '%s\n' "$rd" | grep -qE "$sub_re"; then
      sub=" --ignore-submodules=none --submodule=short"
    elif [[ -n $dsub && $dsub != short ]]; then
      sub=" --submodule=short"
    fi
  fi
  if [[ -n $envcfg ]]; then f=" --no-textconv"
  elif [[ $tcs != $'\n\n' ]]; then
    # A value of set, unset or unspecified may also be a driver's name. An
    # empty path closes the list, so a failed git call reads as one.
    while IFS= read -r -d '' a && IFS= read -r -d '' a && IFS= read -r -d '' v; do
      if [[ -z $a$v ]]; then ok=1; break; fi
      if [[ $tcs == *$'\n'"diff.$v.textconv"$'\n'* ]]; then ok=1; f=" --no-textconv"; break; fi
    done < <( (set -o pipefail; D --name-only -z --no-renames "${sm[@]}" "$@" "${ps[@]}" | G check-attr -z --stdin diff) && printf '\0\0\0')
    [[ -n $ok ]] || f=" --no-textconv"
  fi
  printf '%s' "$f --no-ext-diff$sub"
}
reads=()
if [[ -n $hd ]]; then
  [[ $ncommits -eq 0 ]] || reads+=("$gc diff$dx $mb $head -- :/$qx")
else
  [[ $ncommits -eq 0 ]] || reads+=("$gc diff$(needs "$mb" "$head") $mb $head -- :/$qx")
  [[ -z $tracked_dirty ]] || reads+=("$gc diff$(needs "$head") $head -- :/$qx")
fi

warnings=()
CAP=200
# A file that diffs as binary only because .gitattributes says so (-diff,
# binary) hides its text from a reviewer: give a --text read line for it.
binaries() { # <diff args...>: numstat records, NUL-separated; binary ones start with "-<TAB>-<TAB>"
  D --numstat --no-renames -z "$@" "${ps[@]}"
}
attr_binary() { # <path>: binary by attribute, though its content is text?
  local out
  out=$(G check-attr diff binary -- "$1")
  [[ $out == *": diff: unset"* || $out == *": binary: set"* ]] || return 1
  ! has_nul "$1"
}
has_nul() { # <path>: a NUL in its first 8000 bytes, git's own test for binary
  local n
  n=$( if [[ $spec == uncommitted && -f "$top/$1" ]]; then cat "$top/$1"
       else G cat-file blob "$head:$1" || G cat-file blob "$mb:$1"; fi \
       | head -c 8000 | tr -dc '\000' | wc -c)
  [[ $n -gt 0 ]]
}
for spec in committed uncommitted; do
  if [[ $spec == committed ]]; then
    [[ $ncommits -gt 0 ]] || continue
    args=("$mb" "$head"); range="$mb $head"
  else
    [[ -n $tracked_dirty ]] || continue
    args=("$head"); range="$head"
  fi
  while IFS= read -r -d '' rec; do
    case $rec in "-	-	"?*) p=${rec#-	-	} ;; *) continue ;; esac
    attr_binary "$p" || continue
    if [[ -n $hd ]] && ! safe_file "$p"; then
      warnings+=("a file diffs as binary only because .gitattributes says so, and its name can't go in a command: report it as unread (the files on disk aren't the head's)")
    elif [[ -n $hd ]]; then
      warnings+=("a file diffs as binary only because .gitattributes says so; the read: line with --text shows it (if that's refused, report it as unread: the files on disk aren't the head's)")
      reads+=("$gc diff --text$dx $range -- ':(top,literal)$p'")
    elif unsafe_path "$p"; then
      warnings+=("a file diffs as binary only because .gitattributes says so, and its name can't go in a command: open it with Read")
    else
      warnings+=("a file diffs as binary only because .gitattributes says so; the read: line with --text shows it (if that's refused, open the file with Read)")
      reads+=("$gc diff --text$dx $range -- ':(top,literal)$p'")
    fi
  done < <(binaries "${args[@]}")
done

if [[ $fetched == "no record" ]]; then
  warnings+=("nobody has fetched origin here: the diff may include commits already on the base")
elif [[ $fetched != "within the last hour" ]]; then
  warnings+=("nobody has fetched origin in the last hour: the diff may include commits already on the base")
fi
[[ $ncommits -gt 0 ]] || warnings+=("no commits past the merge base: if the caller expected branch work, the base may be wrong")
# The read: lines can't carry --no-relative (it asks for approval), so say
# when the person's config would narrow them to the current directory.
if [[ $(git -C "$top" config --type=bool --get diff.relative) == true ]]; then
  warnings+=("your git config sets diff.relative, so the read: lines show only the directory they run in: run them from the repo's top level")
fi

# --head: one file: line per file the head adds or changes, so a reviewer
# reads it whole from the commit, never from disk, which holds this checkout's
# files. A link gets none: its target is a path, and only the diff shows it.
files=() nfail=0 nlink=0 nsub=0
if [[ -n $hd && $ncommits -gt 0 ]]; then
  while IFS= read -r -d '' meta && IFS= read -r -d '' p; do
    m=${meta#:* }; m=${m%% *}  # the new mode
    case $m in
      160000) nsub=$((nsub + 1)); continue ;;
      120000) nlink=$((nlink + 1)); continue ;;
    esac
    if safe_file "$p"; then files+=("git show '$head:$p'"); else nfail=$((nfail + 1)); fi
  done < <(G diff "${sm[@]}" --raw -z --no-abbrev --no-renames --diff-filter=d "$mb" "$head" "${ps[@]}")
  warnings+=("--head: this commit isn't checked out, and the files on disk are this checkout's: read a file the diff adds or changes whole only by running its file: line, never with Read or Grep, and run nothing from the commit")
  [[ $nfail -eq 0 ]] || warnings+=("$nfail changed file(s) have names that can't go in a command, so they have no file: line: read them only in the read: diff, and say so")
  [[ $nlink -eq 0 ]] || warnings+=("$nlink changed file(s) are symbolic links: the read: diff shows each target; never open a target")
  [[ $nsub -eq 0 ]] || warnings+=("$nsub submodule(s) point at new commits this review can't read: report each as unreviewed code")
  [[ ${#files[@]} -le $CAP ]] || warnings+=("$((${#files[@]} - CAP)) changed file(s) past the first $CAP have no file: line: read them only in the read: diff, and say so")
fi

changed=$( { [[ $ncommits -eq 0 ]] || G diff ${sm[@]+"${sm[@]}"} --name-only "$mb" "$head" --; printf '%s\n' "$tracked_dirty" "$untracked"; } | sed '/^$/d' | sort -u)
# Case-insensitive, since macOS's file system is: .GitAttributes takes effect
# there. A quoted path ("…") is one git escaped; a bare .claude may be a symlink.
has() { printf '%s\n' "$changed" | grep -qiE "$1"; }
if has '(^"?|/)\.gitattributes"?$'; then
  if [[ -n $hd ]]; then warnings+=("the diff changes .gitattributes, which decides how files diff and check out once merged (this review's diffs use this checkout's)")
  else warnings+=("the diff changes .gitattributes, which decides how files diff: read it before trusting the diffs"); fi
fi
if has '^"?\.claude/kit/'; then
  if [[ -n $hd ]]; then warnings+=("the diff changes .claude/kit/, the repo's kit extensions, which set later reviews' base or excluded paths once merged (this review uses this checkout's)")
  else warnings+=("the diff changes .claude/kit/, the repo's kit extensions, which may set this review's base or excluded paths"); fi
fi
if printf '%s\n' "$changed" | grep -viE '^"?\.claude/kit/' | grep -qiE '(^"?|/)\.claude(/|"?$)|(^"?|/)\.mcp\.json"?$'; then
  warnings+=("the diff changes .claude/ or .mcp.json, which can change the settings, hooks, agents, skills and servers a session here loads")
fi
if has '(^"?|/)claude(\.local)?\.md"?$'; then
  warnings+=("the diff changes CLAUDE.md, which sets this repo's rules")
fi
if [[ ${#excl[@]} -gt 0 && -n $changed ]]; then
  kept=$( { [[ $ncommits -eq 0 ]] || G diff "${sm[@]}" --name-only "$mb" "$head" "${ps[@]}"
            D --name-only --ignore-submodules=dirty HEAD "${ps[@]}"; G ls-files -o --exclude-standard "${ps[@]}"; } | sed '/^$/d' | sort -u)
  nall=$(printf '%s\n' "$changed" | wc -l | tr -d ' ')
  nkept=$(printf '%s\n' "$kept" | sed '/^$/d' | wc -l | tr -d ' ')
  if [[ $nkept -eq 0 ]]; then
    warnings+=("every changed file ($nall) is under an excluded path: nothing is left to review")
  elif [[ $nkept -lt $nall ]]; then
    warnings+=("$((nall - nkept)) changed file(s) are under an excluded path and aren't in the stat or the read: lines")
  fi
fi

# Output. The short, fixed lines come first and the lists from the repo
# last, each capped, so a huge diff can't push the read: and warning: lines
# out of what the agent sees.
capped() { # <lines>: the first $CAP, indented, then how many more
  local n
  n=$(printf '%s\n' "$1" | sed '/^$/d' | wc -l | tr -d ' ')
  printf '%s\n' "$1" | sed '/^$/d' | head -n "$CAP" | indent
  [[ $n -le $CAP ]] || echo "  … and $((n - CAP)) more"
}
if [[ -n $hd ]]; then echo "head: $head (from --head)"
else
  if [[ -n $branch ]]; then where="branch $branch"; else where="detached"; fi
  echo "head: $(G rev-parse --short "$head") ($where)" | clean
fi
echo "base: $full ($src)" | clean
echo "merge-base: $mb"
echo "fetched: $fetched"
if [[ ${#excl[@]} -gt 0 ]]; then
  printf 'excluded:'; printf ' %s' "${excl[@]}" | clean; echo
fi
if [[ -n $hd ]]; then echo "tree: not read (--head)"
elif [[ -z $status ]]; then echo "tree: clean"; else echo "tree: dirty"; fi
if [[ $ncommits -eq 0 ]]; then echo "commits: none"; else echo "commits: $ncommits past the merge base"; fi
if [[ -n $untracked ]]; then
  echo "untracked: $(printf '%s\n' "$untracked" | wc -l | tr -d ' ') (the ?? files under uncommitted): open each with Read"
fi
for r in ${reads[@]+"${reads[@]}"}; do echo "read: $r"; done
for w in ${warnings[@]+"${warnings[@]}"}; do echo "warning: $w"; done | awk '!seen[$0]++'
for f in ${files[@]+"${files[@]:0:$CAP}"}; do echo "file: $f"; done
if [[ -n $status ]]; then echo "uncommitted:"; capped "$status"; fi
if [[ $ncommits -gt 0 ]]; then
  echo "log:"
  capped "$(G log --no-decorate --format='%h %s' "$mb..$head" | cut -c1-220)"
  echo "stat:"
  capped "$(D ${sm[@]+"${sm[@]}"} --stat=1000 --stat-graph-width=20 "$mb" "$head" "${ps[@]}")"
fi
exit 0
