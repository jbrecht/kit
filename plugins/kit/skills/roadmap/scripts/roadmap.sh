#!/usr/bin/env bash
# Roadmap helper for the repo in the current directory. Finds the GitHub Project linked to the
# repo (or $ROADMAP_PROJECT="owner/number") and resolves field and option ids at run time.
#
#   roadmap.sh project                  # owner, number, id and URL of the repo's Project
#   roadmap.sh open [--no-browser]      # print the Project's URL and open it in the browser (gh picks it);
#                                       #   --no-browser only prints the URL
#   roadmap.sh plan [OWNER/REPO…]       # open issues from every repo on the board, grouped by priority, in card
#                                       #   order within each group: priority, status, milestone, idle days,
#                                       #   sub-issues, blockers, PRs, branches;
#                                       #   then this repo's (and each named repo's) issues missing from the board
#   roadmap.sh issues [N…]              # open issues with bodies and comment counts (with numbers, just those)
#   roadmap.sh facts [N…]               # each open issue's grooming facts, in plan's order: Decision lines, latest
#                                       #   comment, parent, blockers, PRs, branches, commits, named paths; no writes
#   roadmap.sh milestones               # milestones in order, with open/closed counts
#   roadmap.sh set N [N…] FIELD OPTION  # e.g. set 12 Status Todo; adds each issue to the Project, or
#                                       #   unarchives its card, if needed
#   roadmap.sh claim N [N…]             # start work: Status In Progress, but claims none if any of them is
#                                       #   already In Progress or closed; adds an issue to the Project, or
#                                       #   unarchives its card, if needed
#   roadmap.sh apply FILE [--check]     # apply an approved change list, skipping lines whose value has moved;
#                                       #   --check only reports what it would do (format in SKILL.md)
#   roadmap.sh block N M                # issue N is blocked by issue M
#   roadmap.sh sub PARENT CHILD         # CHILD becomes a sub-issue of PARENT
#   roadmap.sh access                   # what you can write here: your permission on the repo, whether you
#                                       #   can write to its Project, and what each allows; reads only
#   roadmap.sh limit                    # is GitHub accepting calls, and when do the limits reset?
set -euo pipefail

die() { echo "roadmap.sh: $*" >&2; exit 1; }
command -v gh >/dev/null || die "gh is not installed"
command -v jq >/dev/null || die "jq is not installed"

ERRF=$(mktemp); trap 'rm -f "$ERRF"' EXIT

reset_times() {
  gh api rate_limit --jq '"  graphql: \(.resources.graphql.remaining)/\(.resources.graphql.limit) left, resets \(.resources.graphql.reset | todate)\n  rest: \(.resources.core.remaining)/\(.resources.core.limit) left, resets \(.resources.core.reset | todate)"' 2>/dev/null || true
}

# gh, with gh's own error passed through. A refusal that looks like a rate limit (including
# gh project's misleading "unknown owner type") also prints the reset times.
g() {
  if gh "$@" 2>"$ERRF"; then return 0; fi
  local msg; msg=$(cat "$ERRF")
  echo "roadmap.sh: gh $1 failed: $msg" >&2
  if grep -qiE 'rate limit|secondary|abuse|too quickly|unknown owner type' <<<"$msg"; then
    echo "roadmap.sh: GitHub looks to be refusing calls. Stop writing, and check again in a few minutes with: roadmap.sh limit" >&2
    reset_times >&2
  fi
  exit 1
}

pause() { sleep 1; }   # between GitHub writes, so a burst can't trip the secondary rate limit

REPO=$(g repo view --json nameWithOwner --jq .nameWithOwner)

# Sets P_OWNER, P_NUMBER, P_ID, P_URL.
resolve_project() {
  local projects
  if [[ -n "${ROADMAP_PROJECT:-}" ]]; then
    P_OWNER=${ROADMAP_PROJECT%/*}
    P_NUMBER=${ROADMAP_PROJECT#*/}
    projects=$(g project view "$P_NUMBER" --owner "$P_OWNER" --format json)
    P_ID=$(jq -r .id <<<"$projects")
    P_URL=$(jq -r .url <<<"$projects")
    return
  fi
  projects=$(g repo view --json projectsV2 --jq '[.projectsV2.Nodes[] | select(.closed | not)]')
  local count
  count=$(jq length <<<"$projects")
  if [[ $count -gt 1 ]]; then
    # Prefer the one named "… Roadmap".
    local roadmaps
    roadmaps=$(jq '[.[] | select(.title | test("roadmap$"; "i"))]' <<<"$projects")
    [[ $(jq length <<<"$roadmaps") -eq 1 ]] || die "several Projects linked to $REPO; set ROADMAP_PROJECT=owner/number:
$(jq -r '.[] | "  \(.resourcePath)  \(.title)"' <<<"$projects")"
    projects=$roadmaps
  fi
  [[ $(jq length <<<"$projects") -eq 1 ]] || die "no Project linked to $REPO that you can see (see references/setup.md)"
  P_ID=$(jq -r '.[0].id' <<<"$projects")
  P_URL=$(jq -r '.[0].url' <<<"$projects")
  P_NUMBER=$(jq -r '.[0].number' <<<"$projects")
  # resourcePath is /users/<login>/projects/<n> or /orgs/<login>/projects/<n>
  P_OWNER=$(jq -r '.[0].resourcePath | split("/")[2]' <<<"$projects")
}

issue_db_id() { g api "repos/$REPO/issues/$1" --jq .id; }

# The issue's URL, state (OPEN or CLOSED), its card on this Project ("-" if it has none), "archived"
# if that card is archived ("-" if not), and the card's value for single-select field $2 ("none" if
# empty), tab-separated. An archived card isn't on the board plan reads, but it still holds its
# values, and a write to it lands where nobody sees it. Needs resolve_project.
issue_card() {
  g api graphql -f owner="${REPO%/*}" -f name="${REPO#*/}" -F n="$1" -f f="$2" -f query='
      query($owner: String!, $name: String!, $n: Int!, $f: String!) {
        repository(owner: $owner, name: $name) { issue(number: $n) { url state
          projectItems(first: 20, includeArchived: true) { nodes { id isArchived project { id }
            fieldValueByName(name: $f) { ... on ProjectV2ItemFieldSingleSelectValue { name } } } } } } }' \
    --jq ".data.repository.issue as \$i | ([\$i.projectItems.nodes[] | select(.project.id == \"$P_ID\")][0]) as \$it
          | [\$i.url, \$i.state, (\$it.id // \"-\"), (if \$it.isArchived then \"archived\" else \"-\" end),
             (\$it.fieldValueByName.name // \"none\")] | @tsv"
}

# Unarchives card $1, so it's back on the board. Needs resolve_project.
unarchive() { g project item-archive "$P_NUMBER" --owner "$P_OWNER" --id "$1" --undo >/dev/null; }

# Sets FIELD_ID and OPTION_ID: single-select field $1's option $2 on the Project. Needs resolve_project.
field_option() {
  local ids
  ids=$(g project field-list "$P_NUMBER" --owner "$P_OWNER" --format json \
    | jq -r --arg f "$1" --arg o "$2" '
        .fields[] | select(.name == $f)
        | [.id, ((.options // [])[] | select(.name == $o) | .id)] | @tsv')
  FIELD_ID=$(cut -f1 <<<"$ids"); OPTION_ID=$(cut -s -f2 <<<"$ids")
  [[ -n "$FIELD_ID" ]] || die "no field \"$1\" on the Project"
  [[ -n "$OPTION_ID" ]] || die "field \"$1\" has no option \"$2\""
}

# The issue numbers in the arguments, space-separated, each once, without # or leading zeros.
issue_numbers() {
  local n out=" "
  for n in "$@"; do
    n=${n#\#}
    [[ $n =~ ^[0-9]+$ ]] || die "not an issue number: $n"
    n=$((10#$n))
    [[ $out == *" $n "* ]] || out+="$n "
  done
  out=${out# }; printf %s "${out% }"
}

cmd=${1:-}; shift || true
case "$cmd" in
  project)
    resolve_project
    printf 'owner=%s\nnumber=%s\nid=%s\nurl=%s\n' "$P_OWNER" "$P_NUMBER" "$P_ID" "$P_URL"
    ;;

  open)
    [[ $# -eq 0 || ( $# -eq 1 && $1 == --no-browser ) ]] || die "usage: roadmap.sh open [--no-browser]"
    resolve_project
    echo "$P_URL"
    [[ $# -eq 1 ]] || g project view "$P_NUMBER" --owner "$P_OWNER" --web
    ;;

  plan)
    for r in "$@"; do [[ $r =~ ^[^/[:space:]]+/[^/[:space:]]+$ ]] || die "not an owner/repo: $r"; done
    resolve_project
    # One paginated query, in board (POSITION) order, so card order within a column is kept, with
    # the Priority field's options in the board's own order, to group the table by.
    pages=$(g api graphql --paginate -F id="$P_ID" -f query='
      query($id: ID!, $endCursor: String) { node(id: $id) { ... on ProjectV2 {
        fields(first: 50) { nodes { ... on ProjectV2SingleSelectField { name options { name } } } }
        items(first: 50, after: $endCursor, orderBy: {field: POSITION, direction: ASC}) {
          pageInfo { hasNextPage endCursor }
          nodes {
            priority: fieldValueByName(name: "Priority") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
            status: fieldValueByName(name: "Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
            content { ... on Issue {
              number title state updatedAt
              repository { nameWithOwner }
              milestone { title }
              labels(first: 10) { nodes { name } }
              comments { totalCount }
              subIssuesSummary { total completed }
              blockedBy(first: 20) { nodes { number state repository { nameWithOwner } } }
              linkedBranches(first: 5) { nodes { ref { name } } }
              closedByPullRequestsReferences(first: 5, includeClosedPrs: false) { nodes { number repository { nameWithOwner } author { login } authorAssociation } }
            } } } } } } }' --jq '.data.node | {opts: [.fields.nodes[] | select(.name == "Priority") | .options[].name], items: .items.nodes}')
    items=$(jq -s '[.[].items[]]' <<<"$pages")
    popts=$(jq -s '.[0].opts // []' <<<"$pages")
    now=$(date +%s)
    {
      printf '#\tPRIORITY\tSTATUS\tMILESTONE\tLABELS\tIDLE\tCMTS\tSUBS\tLINKS\tTITLE\n'
      # Items from other repos on a shared board show as owner/repo#N. Grouped by Priority in the
      # field's option order, then a value that isn't an option, then none; sort_by is stable, so
      # card order holds within each group.
      jq -r --arg repo "$REPO" --argjson now "$now" --argjson opts "$popts" '
        def ref: if .repository.nameWithOwner == $repo then "#\(.number)"
                 else "\(.repository.nameWithOwner)#\(.number)" end;
        def rank: .priority.name as $p
          | if $p == null then ($opts | length) + 1 else ($opts | index($p)) // ($opts | length) end;
        # Anyone can open a PR that says it fixes an issue: one from outside reads as activity only
        # with its author shown, in facts'"'"' words.
        def unverified: .authorAssociation as $a
          | if ["OWNER", "MEMBER", "COLLABORATOR"] | index($a) then ""
            else " (unverified: by \(.author.login // "ghost") (\($a)))" end;
        [.[] | select(.content.number and .content.state == "OPEN")] | sort_by(rank) | .[]
        | .content as $c
        | ([ ($c.blockedBy.nodes[] | select(.state == "OPEN") | "blocked-by:\(ref)"),
             ($c.closedByPullRequestsReferences.nodes[] | "pr:\(ref)\(unverified)"),
             ($c.linkedBranches.nodes[] | "branch:\(.ref.name)") ] | join(" ")) as $links
        | [ ($c | ref), (.priority.name // "NO PRIORITY"), (.status.name // "NO STATUS"),
            ($c.milestone.title // "backlog"), ([$c.labels.nodes[].name] | join(",") | if . == "" then "-" else . end),
            "\((($now - ($c.updatedAt | fromdateiso8601)) / 86400) | floor)d",
            ($c.comments.totalCount | tostring),
            (if $c.subIssuesSummary.total > 0 then "\($c.subIssuesSummary.completed)/\($c.subIssuesSummary.total)" else "-" end),
            (if $links == "" then "-" else $links end), $c.title ] | @tsv' <<<"$items"
    } | column -t -s $'\t'
    # Open issues that aren't on the Project at all, from this repo and the repos named. Not every
    # repo with items on the board: a board can hold a few of another repo's issues on purpose.
    # gh spells each repo as GitHub does, so it matches the board's nameWithOwner whatever case was typed.
    checked=$REPO
    for r in "$@"; do checked+=$'\n'$(g repo view "$r" --json nameWithOwner --jq .nameWithOwner); done
    checked=$(awk '!seen[$0]++' <<<"$checked")
    missing=""
    while read -r r; do
      on_board=$(jq --arg r "$r" '[.[] | select(.content.repository.nameWithOwner == $r) | .content.number | select(.)]' <<<"$items")
      prefix=""; [[ $r == "$REPO" ]] || prefix=$r
      missing+=$(g issue list -R "$r" --state open --limit 1000 --json number,title \
        | jq -r --argjson on "$on_board" --arg p "$prefix" '.[] | select(.number as $n | $on | index($n) | not)
            | "  \($p)#\(.number) \(.title)"')$'\n'
    done <<<"$checked"
    missing=$(sed '/^$/d' <<<"$missing")
    echo
    if [[ -n "$missing" ]]; then echo "NOT ON THE PROJECT:"; echo "$missing"
    else echo "All open issues in $(paste -sd , - <<<"$checked" | sed 's/,/, /g') are on the Project."; fi
    # Only repos with an open issue on the board: a closed card waiting to be archived isn't work.
    unchecked=$(jq -r '.[] | select(.content.number and .content.state == "OPEN") | .content.repository.nameWithOwner' <<<"$items" \
      | sort -u | grep -vxF -f <(echo "$checked") || true)
    if [[ -n "$unchecked" ]]; then
      echo "Also on the board, not checked for missing issues: $(paste -sd ' ' - <<<"$unchecked")"
      echo "  Only if the Roadmap section says this board holds a repo's whole plan: roadmap.sh plan <that repo>"
    fi
    ;;

  issues)
    # Open issues with their bodies, for reading the backlog in one go; with numbers, only those.
    want=$(issue_numbers "$@")
    # GraphQL, not gh issue list: its comments array stops at 100, and totalCount doesn't. Every
    # page is read before any is printed, so a refused page prints nothing.
    pages=$(g api graphql --paginate -f owner="${REPO%/*}" -f name="${REPO#*/}" -f query='
      query Issues($owner: String!, $name: String!, $endCursor: String) { repository(owner: $owner, name: $name) {
        issues(states: OPEN, first: 100, after: $endCursor, orderBy: {field: CREATED_AT, direction: ASC}) {
          pageInfo { hasNextPage endCursor }
          nodes { number title updatedAt body milestone { title } labels(first: 100) { nodes { name } } comments { totalCount } } } } }' \
      --jq '.data.repository.issues.nodes')
    jq -rs --arg repo "$REPO" --argjson want "[${want// /,}]" '
          # Issue text is untrusted: no control characters but tab and newline, which could forge lines.
          # Each match of a jq gsub costs the length of the whole string, so the class runs over short
          # pieces; every character it matches is one code point, so no match spans two.
          def text: split("\r\n") | join("\n")
            | [range(0; length; 256) as $i | .[$i:$i + 256] | gsub("[\\x{0}-\\x{8}\\x{b}-\\x{1f}\\x{7f}-\\x{9f}\\p{Cf}\\p{Zl}\\p{Zp}]"; " ")]
            | add // "";
          add as $open
          | (if $want == [] then $open else $open | map(select(.number as $n | $want | index($n))) end) as $shown
          | ($shown | sort_by(.number)[] |
              "## #\(.number) \(.title | text)\n[\([.labels.nodes[].name] | join(", ") | text)] milestone: \(.milestone.title // "backlog" | text) · updated \(.updatedAt[0:10]) · \(.comments.totalCount) comments\n\n\(.body | text)\n"),
            ([$want[] | select(. as $n | [$shown[].number] | index($n) | not) | "#\(.)"]
             | select(length > 0) | "Not open issues of \($repo) (closed, a pull request, or no such number): \(join(" "))")' <<<"$pages"
    ;;

  facts)
    # Grooming facts for every open issue (or the ones named), in plan's order, then the issues
    # that aren't on the board. One paginated query reads the board's order, one reads the issues
    # 50 at a time, and each extra page of comments is one query for every issue that has one.
    # Commits, branches and paths come from this checkout's git, so facts covers this repo only.
    # Issue text is untrusted: it's printed without control characters, cut to length before any
    # regex, and only ever tested as data.
    for a in "$@"; do
      [[ $a =~ ^#?[0-9]+$ ]] || die "not an issue number of $REPO: $a. facts reads this checkout's git, so run it in another repo's own checkout for that repo's issues."
    done
    want=$(issue_numbers "$@")
    top=$(git rev-parse --show-toplevel 2>/dev/null) || die "facts reads the repo's git history: run it inside a checkout of $REPO"
    resolve_project
    T=$(mktemp -d); trap 'rm -rf "$T"; rm -f "$ERRF"' EXIT
    calls=2   # gh repo view and the Project lookup

    g api graphql --paginate -F id="$P_ID" -f query='
      query FactsBoard($id: ID!, $endCursor: String) { node(id: $id) { ... on ProjectV2 {
        fields(first: 50) { nodes { ... on ProjectV2SingleSelectField { name options { name } } } }
        items(first: 100, after: $endCursor, orderBy: {field: POSITION, direction: ASC}) {
          pageInfo { hasNextPage endCursor }
          nodes {
            priority: fieldValueByName(name: "Priority") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
            status: fieldValueByName(name: "Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
            content { ... on Issue { number state repository { nameWithOwner } } } } } } } }' \
      --jq '.data.node | {opts: [.fields.nodes[] | select(.name == "Priority") | .options[].name], items: .items.nodes}' >"$T/board"
    calls=$((calls + $(jq -s length "$T/board")))

    CMTS='pageInfo { hasNextPage endCursor } nodes { author { login } authorAssociation createdAt body }'
    PR='number state author { login } authorAssociation repository { nameWithOwner }'
    ISSUE="number title state updatedAt body author { login } authorAssociation editor { login } milestone { title }
      parent { number state repository { nameWithOwner } }
      subIssuesSummary { total completed }
      blockedBy(first: 50) { nodes { number state repository { nameWithOwner } } }
      linkedBranches(first: 20) { nodes { ref { name } } }
      closedByPullRequestsReferences(first: 20, includeClosedPrs: true) { nodes { $PR } }
      timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], last: 50) { nodes { ... on CrossReferencedEvent {
        source { ... on PullRequest { $PR } } } } }
      comments(first: 100) { totalCount $CMTS }"
    if [[ -z $want ]]; then
      # The issues' pageInfo comes before the comments' in the query, since gh --paginate follows
      # the first pageInfo in each response.
      g api graphql --paginate -f owner="${REPO%/*}" -f name="${REPO#*/}" -f query="
        query FactsIssues(\$owner: String!, \$name: String!, \$endCursor: String) { repository(owner: \$owner, name: \$name) {
          issues(states: OPEN, first: 50, after: \$endCursor, orderBy: {field: CREATED_AT, direction: ASC}) {
            pageInfo { hasNextPage endCursor } nodes { $ISSUE } }
          owner { login } defaultBranchRef { name } } }" \
        --jq '{owner: .data.repository.owner.login, def: .data.repository.defaultBranchRef.name, issues: .data.repository.issues.nodes}' >"$T/pages"
    else
      # The numbers named, 50 to a query. GitHub refuses the whole query if one isn't an issue.
      : >"$T/pages"
      set -- $want
      while [[ $# -gt 0 ]]; do
        sel="" k=0
        while [[ $# -gt 0 && $k -lt 50 ]]; do sel+=" i$1: issue(number: $1) { $ISSUE }"; shift; k=$((k + 1)); done
        g api graphql -f owner="${REPO%/*}" -f name="${REPO#*/}" -f query="
          query FactsSlice(\$owner: String!, \$name: String!) { repository(owner: \$owner, name: \$name) {
            owner { login } defaultBranchRef { name } $sel } }" \
          --jq '{owner: .data.repository.owner.login, def: .data.repository.defaultBranchRef.name,
                 issues: [.data.repository | to_entries[] | select(.key | test("^i[0-9]+$")) | .value]}' >>"$T/pages"
      done
    fi
    calls=$((calls + $(jq -s length "$T/pages")))
    jq -s '[.[].issues[]]' "$T/pages" >"$T/issues"
    def=$(jq -rs '.[0].def // empty' "$T/pages")
    owner=$(jq -rs '.[0].owner // empty' "$T/pages")

    # The rest of each long thread: one query a round, for every issue with another page.
    while :; do
      more=$(jq -r '.[] | select(.comments.pageInfo.hasNextPage) | "\(.number)\t\(.comments.pageInfo.endCursor)"' "$T/issues")
      [[ -n $more ]] || break
      decl="" sel="" vars=()
      while IFS=$'\t' read -r n c; do
        decl+=", \$c$n: String!" sel+=" i$n: issue(number: $n) { comments(first: 100, after: \$c$n) { $CMTS } }"
        vars+=(-f "c$n=$c")
      done <<<"$more"
      g api graphql -f owner="${REPO%/*}" -f name="${REPO#*/}" "${vars[@]}" -f query="
        query FactsComments(\$owner: String!, \$name: String!$decl) { repository(owner: \$owner, name: \$name) {$sel } }" \
        --jq '[.data.repository | to_entries[] | {n: (.key[1:] | tonumber), c: .value.comments}]' >"$T/more"
      calls=$((calls + 1))
      jq --slurpfile m "$T/more" '
        ($m[0] | map({key: (.n | tostring), value: .c}) | from_entries) as $add
        | map(if $add[.number | tostring] then $add[.number | tostring] as $c
              | .comments.nodes += $c.nodes | .comments.pageInfo = $c.pageInfo else . end)' "$T/issues" >"$T/issues2"
      mv "$T/issues2" "$T/issues"
    done

    # Local facts, one git call each, whatever the number of issues. A stash isn't work on a branch.
    git -C "$top" log --exclude=refs/stash --all --format='%H%x1f%cs%x1f%s%x1f%b%x1e' >"$T/log" 2>/dev/null || : >"$T/log"
    : >"$T/main"
    for ref in "refs/remotes/origin/$def" "refs/heads/$def"; do
      if [[ -n $def ]] && git -C "$top" rev-parse -q --verify "$ref^{commit}" >/dev/null; then
        git -C "$top" log "$ref" --format=%H >"$T/main"; break
      fi
    done
    git -C "$top" for-each-ref --format='%(refname)%09%(committerdate:short)' refs/heads refs/remotes >"$T/refs"
    git -C "$top" worktree list --porcelain >"$T/wt" 2>/dev/null || : >"$T/wt"
    git -C "$top" -c core.quotepath=off ls-files -co --exclude-standard >"$T/files"
    # FETCH_HEAD is per worktree, and any worktree's fetch updates the shared remote branches.
    common=$(git -C "$top" rev-parse --git-common-dir); [[ $common == /* ]] || common=$top/$common
    fetched=""
    for f in "$(git -C "$top" rev-parse --git-path FETCH_HEAD)" "$common/FETCH_HEAD" "$common"/worktrees/*/FETCH_HEAD; do
      [[ $f == /* ]] || f=$top/$f
      [[ -f $f ]] || continue
      t=$(date -r "$f" '+%Y-%m-%d %H:%M')
      [[ $t < $fetched ]] || fetched=$t
    done

    FACTS_JQ='
      def trim: sub("^\\s+"; "") | sub("\\s+$"; "");
      def uniq: to_entries | unique_by(.value) | sort_by(.key) | map(.value);   # first of each, in order
      # Untrusted text, printable on one line: no control, format or line-separator characters
      # (a bare CR or an escape sequence could forge a line), and cut to length.
      def safe($n): gsub("[\\x{0}-\\x{1f}\\x{7f}-\\x{9f}\\p{Cf}\\p{Zl}\\p{Zp}]"; " ") | if length > $n then .[0:$n] + "…" else . end;
      # Lines outside fenced code blocks, each cut to $n characters before any regex sees it.
      def prose($n): [foreach (split("\n")[] | .[0:$n]) as $l ({fence: false, keep: null};
          if ($l | test("^\\s*(```|~~~)")) then {fence: (.fence | not), keep: null}
          elif .fence then {fence: true, keep: null} else {fence: false, keep: $l} end;
          select(.keep != null) | .keep)];
      # Numbers in a branch name that stand alone between /, - or _: skills/78-facts has 78, but
      # release/v1.2.0 has none, and kit-122 has 122 but not 12. Bots name branches for versions.
      def branch_nums: if test("^(dependabot|renovate)/") then []
        else [scan("(?:^|[/_-])([0-9]+)(?=[/_-]|$)") | .[0] | tonumber] end;
      # Paths named in backticks outside fenced blocks, that look like files or directories.
      def path_cands:
        # Split on backticks rather than scan with a regex: each match of a jq scan costs the
        # length of the whole string, so a body full of names would take quadratic time.
        [prose(65536)[] | split("`") | (if length % 2 == 0 then .[0:-1] else . end) as $s
           | range(1; $s | length; 2) as $i | $s[$i] | select(length >= 1 and length <= 300) | trim
           | sub("(:[0-9]+(-[0-9]+)?|#L[0-9]+(-L?[0-9]+)?)$"; "")
           | select(test("^[A-Za-z0-9_.][A-Za-z0-9_.+@/-]*$") and (test("(^|/)\\.\\.(/|$)") | not)
                    and (test("\\.[A-Za-z][A-Za-z0-9]{0,5}$") or endswith("/")))]
        | uniq;'

    # Ignored files the body names (.env, say) that exist in the checkout. git decides what's
    # ignored, so a name that differs only in case from a tracked file isn't found on a
    # case-insensitive disk either. A path through a symlink would stop check-ignore at that line.
    jq -r "$FACTS_JQ"' .[] | .body // "" | path_cands[0:30][]' "$T/issues" | sort -u | while IFS= read -r p; do
      d=$p; ok=1
      while [[ $d == */* ]]; do d=${d%/*}; if [[ -L $top/$d ]]; then ok=0; break; fi; done
      if [[ $ok -eq 1 ]]; then echo "$p"; fi
    done >"$T/cands"
    { git -C "$top" check-ignore --no-index --stdin <"$T/cands" 2>/dev/null || :; } | while IFS= read -r p; do
      if [[ -n $p && -e $top/$p ]]; then echo "$p"; fi
    done >"$T/disk"

    jq -rn --arg repo "$REPO" --arg owner "$owner" --arg def "$def" --arg fetched "$fetched" --argjson calls "$calls" \
      --arg mode "${want:+slice}" --arg project "$P_OWNER/$P_NUMBER" \
      --slurpfile board "$T/board" --slurpfile issues "$T/issues" --rawfile log "$T/log" --rawfile main "$T/main" \
      --rawfile refs "$T/refs" --rawfile wt "$T/wt" --rawfile files "$T/files" --rawfile disk "$T/disk" "$FACTS_JQ"'
      def ref: if .repository.nameWithOwner == $repo then "#\(.number)" else "\(.repository.nameWithOwner)#\(.number)" end;
      def trusted: .authorAssociation as $a | ["OWNER", "MEMBER", "COLLABORATOR"] | index($a) != null;
      def who: "\(.author.login // "ghost" | safe(40)) (\(.authorAssociation))";
      # Lines with a dated Decision (…) outside code: fenced blocks and inline `code` are examples.
      def decisions: [prose(1000)[] | select(gsub("`[^`]*`"; "")
          | [match("Decision \\(([^)]{0,100})\\)"; "g") | .captures[0].string | select(test("[0-9]{4}-[0-9]{2}-[0-9]{2}"))] | length > 0)
        | trim | safe(1000)];
      def firstline: [prose(1000)[] | trim | select(. != "")][0] // "" | safe(200);
      def plural($n; $w): "\($n) \($w)\(if $n == 1 then "" else "s" end)";

      ($board | map(.items[])) as $items
      | ($board[0].opts // []) as $opts
      | def rank: .priority.name as $p
          | if $p == null then ($opts | length) + 1 else ($opts | index($p)) // ($opts | length) end;
        ([$items[] | select(.content.number and .content.repository.nameWithOwner == $repo)] | sort_by(rank)) as $cards
      | ($cards | to_entries | map({key: (.value.content.number | tostring), value: (.value + {pos: .key})}) | from_entries) as $card
      | $issues[0] as $all
      | ($all | map(select($card[.number | tostring])) | sort_by($card[.number | tostring].pos)) as $on
      | ($all | map(select($card[.number | tostring] | not)) | sort_by(.number)) as $off

      # Commits mentioning #N or this repo#N, or merging a branch named for N, newest first.
      | ($log | split("\u001e") | map(ltrimstr("\n") | split("\u001f") | select(length >= 3)
          | {h: .[0], d: .[1], s: .[2], b: (.[3] // "")})) as $commits
      | (reduce ($commits[] | . as $c | ((.s + "\n" + .b) | .[0:20000]) as $t
          | ([($t | scan("(?<![A-Za-z0-9_./&-])#([0-9]+)(?![A-Za-z0-9_])") | .[0] | tonumber),
              ($t | scan("([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#([0-9]+)(?![A-Za-z0-9_])")
                  | select(.[0] | ascii_downcase == ($repo | ascii_downcase)) | .[1] | tonumber),
              (.s | (capture("^Merge pull request #[0-9]+ from [^/ ]+/(?<b>\\S+)")
                     // capture("^Merge (remote-tracking )?branch \\x27(?<b>[^\\x27]+)\\x27"))
                  | .b | sub("^origin/"; "") | branch_nums[])] | unique)[] | [., $c])
          as [$n, $c] ({}; .[$n | tostring] += [$c])) as $mentions
      | ($main | split("\n") | map(select(. != "") | {key: ., value: true}) | from_entries) as $onmain

      | ($refs | split("\n") | map(select(. != "") | split("\t") | {ref: .[0], d: .[1]}
          | if .ref | startswith("refs/heads/") then {name: .ref[11:], at: "local", d}
            else (.ref[13:] | capture("^(?<r>[^/]+)/(?<n>.+)$")) as $m | {name: $m.n, at: $m.r, d} end)) as $branches
      | ($wt | split("\n\n") | map(split("\n")
          | {p: ((map(select(startswith("worktree ")))[0] // "")[9:]),
             b: ((map(select(startswith("branch refs/heads/")))[0] // "")[18:])}
          | select(.b != "") | {key: .b, value: .p}) | from_entries) as $wtof

      # The checkout'"'"'s files, indexed once: by path, by file name, and every directory.
      | ($files | split("\n") | map(select(. != ""))) as $fl
      | (($fl + ($disk | split("\n"))) | map(select(. != "") | {key: ., value: true}) | from_entries) as $fset
      | (reduce $fl[] as $f ({}; .[$f | split("/") | last] += [$f])) as $byname
      | (reduce ($fl[] | split("/") | .[0:-1] | select(length > 0) | range(1; length + 1) as $k | .[0:$k] | join("/") + "/")
           as $d ({}; .[$d] = true)) as $dirs
      | def where_is: . as $p | ($p | rtrimstr("/") | split("/") | last) as $b
          | if $fset[$p] or $dirs[$p] then $p
            elif endswith("/") then
              ([$dirs | keys[] | select(endswith("/" + $p))]) as $m
              | if $m == [] then null else "\($p) (at \($m[0]))" end
            else ([$byname[$b] // [] | .[] | select(endswith("/" + $p))]) as $m
              | if $m == [] then null
                else "\($p) (at \($m[0])\(if ($m | length) > 1 then ", +\(($m | length) - 1) more" else "" end))" end
            end
          | if . != null then .
            # A bare name that matches nothing is likely not a file at all (console.log, example.com).
            elif ($p | contains("/") | not) and ($p | test("\\.(md|markdown|txt|sh|bash|zsh|py|js|mjs|cjs|ts|tsx|jsx|json|ya?ml|toml|ini|cfg|conf|sql|css|scss|html?|go|rs|rb|java|kt|swift|c|h|cpp|hpp|cs|php|lua|tf|lock|xml|svg|png|jpe?g|gif|pdf|csv|env)$"; "i") | not) then empty
            else ($byname[$b] // [])[0:2] as $same
              | "\($p) MISSING\(if $same == [] then "" else " (same name: \($same | join(", ")))" end)" end;

        def pr_line: .s as $s | .how as $how
          | "\(.r) \($s) (\(if $how == "closes it" and $s == "closed" then "was to close it" else $how end)\(
              if .trusted then "" else "; unverified: by \(.who)" end))";

        def block: .number as $n | ($card[$n | tostring]) as $c | . as $i
          # A body Decision line counts when the repo'"'"'s owner, a member or a collaborator wrote the
          # issue, or the repo owner edited it last; anyone else can type one.
          | ((trusted) or (.editor.login != null and .editor.login == $owner)) as $bodyok
          | "#\($n) \(.title | safe(300))\(if .state == "CLOSED" then " (closed)" else "" end)",
            "  card: \(if $c then "\($c.priority.name // "NO PRIORITY") · \($c.status.name // "NO STATUS")" else "not on the board" end) · milestone: \(.milestone.title // "backlog" | safe(100)) · updated \(.updatedAt[0:10])",
            (.parent | select(.) | "  parent: \(ref) (\(.state | ascii_downcase))"),
            (.subIssuesSummary | select(.total > 0) | "  sub-issues: \(.completed)/\(.total) done"),
            ([.blockedBy.nodes[] | select(.state == "OPEN") | ref] | select(length > 0) | "  blocked by: \(join(", "))"),
            ((.body // "") | decisions[] | if $bodyok then "  decision: body: \(.)"
              else "  unverified decision: body by \($i | who)\(if $i.editor.login then ", last edited by \($i.editor.login | safe(40))" else "" end): \(.)" end),
            (.comments.nodes[] | . as $m | (.body // "") | decisions[]
              | "  \(if $m | trusted then "" else "unverified " end)decision: comment by \($m | who) \($m.createdAt[0:10]): \(.)"),
            (.comments | select(.totalCount > 0) | (.nodes[-1] // null) as $l
              | if $l == null then "  comments: \(.totalCount)" else
                  ([$l.body | prose(1000)[] | trim | select(. != "")][0] // "" | safe(1000)) as $first
                  | "  comments: \(.totalCount); latest \($l | who) \($l.createdAt[0:10]): \(
                      if any($l.body | decisions[]; . == $first) then "its first line is the decision above" else $l.body | firstline end)" end),
            "  prs: \(([.closedByPullRequestsReferences.nodes[] | {r: ref, s: (.state | ascii_downcase), how: "closes it", trusted: trusted, who: who}]
                       + [.timelineItems.nodes[] | (.source // {}) | select(.number) | {r: ref, s: (.state | ascii_downcase), how: "mentions it", trusted: trusted, who: who}])
                      | reduce .[] as $p ([]; if any(.[]; .r == $p.r) then . else . + [$p] end)
                      | map(pr_line) | if . == [] then "none" else join(", ") end)",
            "  branches: \(([.linkedBranches.nodes[].ref.name]) as $linked
                | ([$branches[] | select(any(.name | branch_nums[]; . == $n))] | group_by(.name)
                   | map({key: .[0].name, value: {at: map(.at), d: (map(.d) | max)}}) | from_entries) as $local
                | ([$local | keys[]] + $linked | uniq)
                | map(. as $b | [($local[$b].at // [] | sort_by(. != "local") | .[]),
                                 (select(any($linked[]; . == $b)) | "linked on GitHub")] | join(", ") as $at
                      | [$at, ($local[$b].d | select(.) | "last commit \(.)"), ($wtof[$b] | select(.) | "worktree \(.)")]
                      | map(select(. != "")) | "\($b | safe(200)) (\(join("; ")))")
                | if . == [] then "none" else join("; ") end)",
            "  commits: \(($mentions[$n | tostring] // []) as $cs
                | if $cs == [] then "none" else
                    "\($cs | length)\(if $def != "" then " (\([$cs[] | select($onmain[.h])] | length) on \($def))" else "" end); newest: "
                    + ($cs[0:3] | map("\(.h[0:7]) \(.d) \(.s | safe(200))") | join("; ")) end)",
            ((.body // "") | path_cands | (.[0:30] | map(where_is)) + (if length > 30 then ["+\(length - 30) more not checked"] else [] end)
              | select(length > 0) | "  paths: \(join("; "))"),
            "";

        "\($repo): \(if $mode == "slice" then plural($all | length; "issue") + " named" else plural($all | length; "open issue") end), \($on | length) on the board in plan'"'"'s order, then \($off | length) not on it.",
        "Remote branches as of the last fetch\(if $fetched == "" then ": none recorded" else ", \($fetched)" end). Commits and branches are this checkout'"'"'s.",
        "",
        ($on[], $off[] | block),
        ([$items[] | select(.content.number and .content.state == "OPEN") | .content.repository.nameWithOwner | select(. != $repo)]
          | unique | select(length > 0 and $mode != "slice")
          | "Also on the board, not covered: \(join(" ")). In each one'"'"'s checkout: ROADMAP_PROJECT=\($project) roadmap.sh facts"),
        "roadmap.sh facts: \($calls) GitHub calls, no writes."'
    ;;

  milestones)
    # In number order, which is the order the goals are worked through.
    g api "repos/$REPO/milestones?state=all&per_page=100" \
      | jq -r 'sort_by(.number)[] | "\(.number). \(.title) [\(.state), \(.open_issues) open / \(.closed_issues) closed]: \(.description // "")"'
    ;;

  set)
    [[ $# -ge 3 ]] || die "usage: roadmap.sh set ISSUE [ISSUE…] FIELD OPTION"
    args=("$@")
    field=${args[$#-2]} option=${args[$#-1]}
    issues=()
    for n in "${args[@]:0:$#-2}"; do
      n=${n#\#}
      [[ $n =~ ^[0-9]+$ ]] || die "not an issue number: $n"
      n=$((10#$n))
      [[ " ${issues[*]:-} " == *" $n "* ]] || issues+=("$n")
    done
    # Look the Project and its field ids up once, however many issues are set.
    resolve_project
    field_option "$field" "$option"
    first=1
    for n in "${issues[@]}"; do
      [[ $first -eq 1 ]] || pause; first=0
      url=$(g api "repos/$REPO/issues/$n" --jq .html_url)
      # The issue's item on this Project, if it's already there, and whether it's archived.
      out=$(g api graphql -f query='query($url:URI!){resource(url:$url){... on Issue{
          projectItems(first:20, includeArchived:true){nodes{id isArchived project{id}}}}}}' -f url="$url" \
          --jq ".data.resource.projectItems.nodes[] | select(.project.id == \"$P_ID\")
                | [.id, (if .isArchived then \"archived\" else \"-\" end)] | @tsv")
      IFS=$'\t' read -r item arch <<<"$out"
      note=""
      if [[ -z "$item" ]]; then
        item=$(g project item-add "$P_NUMBER" --owner "$P_OWNER" --url "$url" --format json --jq .id)
        pause
      elif [[ $arch == archived ]]; then
        unarchive "$item"
        pause
        note=" (its card was archived: unarchived it)"
      fi
      g project item-edit --id "$item" --project-id "$P_ID" --field-id "$FIELD_ID" \
        --single-select-option-id "$OPTION_ID" >/dev/null
      echo "#$n: $field = $option$note"
    done
    ;;

  claim)
    [[ $# -ge 1 ]] || die "usage: roadmap.sh claim ISSUE [ISSUE…]"
    list=" "
    for n in "$@"; do
      n=${n#\#}
      [[ $n =~ ^[0-9]+$ ]] || die "not an issue number: $n"
      n=$((10#$n))
      [[ $list == *" $n "* ]] || list+="$n "
    done
    resolve_project
    field_option Status "In Progress"
    # Read every issue before writing any: if one is taken, claim none, so there's nothing to undo.
    refused=""
    for n in $list; do
      out=$(issue_card "$n" Status) || { echo "roadmap.sh: nothing claimed." >&2; exit 1; }
      IFS=$'\t' read -r _ st _ arch cur <<<"$out"
      on=""; [[ $arch != archived ]] || on=" on an archived card"
      if [[ $st == CLOSED ]]; then refused+="roadmap.sh: #$n is closed: check the number."$'\n'
      elif [[ $cur == "In Progress" ]]; then refused+="roadmap.sh: #$n is already In Progress$on: someone may be working on it."$'\n'; fi
    done
    if [[ -n $refused ]]; then printf %s "$refused" >&2; echo "roadmap.sh: nothing claimed." >&2; exit 1; fi

    claimed=""
    # $1 is the issue the run stopped at; $2 is race when it was taken after the read, or edit when
    # its Status write failed, which may have landed all the same.
    stop_claim() {
      local rest="" seen=0 m
      for m in $list; do
        [[ $m != "$1" ]] || seen=1
        [[ $seen -eq 0 ]] || rest+=" $m"
      done
      echo "Stopped. Claimed:${claimed:- none}. Not claimed:$(sed 's/ / #/g' <<<"$rest")." >&2
      [[ $unarched != "$1" ]] || echo "This run unarchived #$1's card, so it's back on the board, but its Status may not be set. plan showed its Status as none: if a rerun claims it, undo that claim with Todo, not the old value the rerun prints." >&2
      if [[ ${2:-} == race ]]; then
        [[ -z $claimed ]] || echo "Ask the person whether to keep the claims above. Undo one with: roadmap.sh set N Status <the value it had, or Todo for none>" >&2
      else
        echo "Once the error above is dealt with (if GitHub refused the call, once roadmap.sh limit says it accepts calls), run: roadmap.sh claim${rest}${claimed:+ (not the whole list: the issues this run claimed would be refused)}" >&2
        [[ ${2:-} != edit ]] || echo "A failed write can still land: if #$1 reads In Progress now, this run claimed it, so leave it out of that rerun." >&2
      fi
      exit 1
    }
    first=1 unarched=""
    for n in $list; do
      [[ $first -eq 1 ]] || pause; first=0
      # Read again just before writing, which narrows the race with another claim but can't close it.
      out=$(issue_card "$n" Status) || stop_claim "$n"
      IFS=$'\t' read -r url st item arch cur <<<"$out"
      if [[ $st == CLOSED ]]; then echo "roadmap.sh: #$n was closed after this run read it." >&2; stop_claim "$n" race; fi
      if [[ $cur == "In Progress" ]]; then echo "roadmap.sh: #$n went In Progress after this run read it: someone else may have just claimed it." >&2; stop_claim "$n" race; fi
      note=""
      if [[ $item == - ]]; then
        item=$(g project item-add "$P_NUMBER" --owner "$P_OWNER" --url "$url" --format json --jq .id) || stop_claim "$n"
        pause
        note=" (it wasn't on the board: added its card, with no Priority yet)"
      elif [[ $arch == archived ]]; then
        (unarchive "$item") || stop_claim "$n"
        unarched=$n
        pause
        # plan showed the issue as off the board, so its Status read as none; the archived card's
        # value is a leftover, and the undo a claim prints shouldn't put it back on the board.
        note=" (its card was archived: unarchived it)"
        [[ $cur == none ]] || note=" (its card was archived, holding $cur: unarchived it)"
        cur=none
      fi
      (g project item-edit --id "$item" --project-id "$P_ID" --field-id "$FIELD_ID" \
        --single-select-option-id "$OPTION_ID" >/dev/null) || stop_claim "$n" edit
      echo "#$n: Status $cur → In Progress$note"
      claimed+=" #$n"
    done
    ;;

  apply)
    usage="usage: roadmap.sh apply FILE [--check]"
    check=0 file=""
    for a in "$@"; do
      case $a in
        --check) check=1 ;;
        -*) die "$usage" ;;
        *) [[ -z $file ]] || die "$usage"; file=$a ;;
      esac
    done
    [[ -n $file ]] || die "$usage"
    [[ -r $file ]] || die "can't read $file"

    trim() { local s=$1; s=${s#"${s%%[![:space:]]*}"}; s=${s%"${s##*[![:space:]]}"}; printf %s "$s"; }
    lower() { tr '[:upper:]' '[:lower:]' <<<"$1"; }

    # One entry per change: kind (newgoal, goal, field, milestone, close), issue, field, value when
    # read, new value, extra (a new goal's description or a close's comment), the goal a goal line
    # closes or reopens, line number in the file.
    K=() N=() F=() OLD=() NEW=() X=() G=() LNO=() FID=() OID=() CMS=() CST=() OUTS=()
    lno=0
    while IFS= read -r line || [[ -n $line ]]; do
      lno=$((lno + 1)); line=${line%$'\r'}
      [[ -n $(trim "$line") ]] || continue
      # Split on tabs by hand: read with IFS=tab would merge empty columns.
      cols=(); rest=$line
      while [[ $rest == *$'\t'* ]]; do cols+=("$(trim "${rest%%$'\t'*}")"); rest=${rest#*$'\t'}; done
      cols+=("$(trim "$rest")")
      nc=${#cols[@]}
      while [[ $nc -gt 1 && -z ${cols[$((nc - 1))]} ]]; do unset "cols[$((nc - 1))]"; nc=$((nc - 1)); done
      title=""
      if [[ ${cols[0]} == new-goal ]]; then
        [[ $nc -le 3 && -n ${cols[1]:-} ]] || die "line $lno: expected new-goal<TAB>title[<TAB>description]"
        K+=(newgoal) N+=("") F+=("") OLD+=("") NEW+=("${cols[1]}") X+=("${cols[2]:-}")
      elif [[ ${cols[0]} == goal ]]; then
        [[ $nc -eq 4 && -n ${cols[1]} ]] || die "line $lno: expected goal<TAB>title<TAB>current<TAB>new (open or closed)"
        title=${cols[1]} old=$(lower "${cols[2]}") new=$(lower "${cols[3]}")
        [[ ($old == open || $old == closed) && ($new == open || $new == closed) ]] \
          || die "line $lno: a goal is open or closed, not \"${cols[2]}\" → \"${cols[3]}\""
        K+=(goal) N+=("") F+=(state) OLD+=("$old") NEW+=("$new") X+=("")
      elif [[ ${cols[0]} =~ ^#?[0-9]+$ ]]; then
        [[ $nc -ge 4 && $nc -le 5 ]] || die "line $lno: expected issue<TAB>field<TAB>current<TAB>new"
        n=${cols[0]#\#} fld=$(lower "${cols[1]}") old=${cols[2]} new=${cols[3]}
        [[ -n $old && -n $new ]] || die "line $lno: the current and new values can't be empty (use none)"
        if [[ $(lower "$old") == none ]]; then old=none; fi
        if [[ $(lower "$new") == none ]]; then new=none; fi
        case $fld in
          milestone)
            kind=milestone ;;
          close)
            kind=close
            old=$(lower "${old//_/ }") new=$(lower "${new//_/ }")
            [[ $old == open || $old == completed || $old == "not planned" || $old == duplicate ]] \
              || die "line $lno: an issue's close state is open, completed, not planned or duplicate, not \"${cols[2]}\""
            [[ $new == open || $new == completed || $new == "not planned" ]] \
              || die "line $lno: close takes open, completed or not planned, not \"${cols[3]}\"" ;;
          *)
            kind=field fld=${cols[1]}
            # roadmap.sh plan prints an empty field as "NO PRIORITY", "NO STATUS".
            if [[ $(lower "$old") == "no $(lower "$fld")" ]]; then old=none; fi ;;
        esac
        [[ $nc -eq 4 || $kind == close ]] || die "line $lno: only a close line takes a fifth column (its comment)"
        K+=("$kind") N+=("$n") F+=("$fld") OLD+=("$old") NEW+=("$new") X+=("${cols[4]:-}")
      else
        die "line $lno: not new-goal, goal or an issue number of $REPO (apply works on this repo's issues only): $line"
      fi
      G+=("$title") LNO+=("$lno") FID+=("") OID+=("") CMS+=("") CST+=("") OUTS+=("")
    done <"$file"
    count=${#K[@]}
    [[ $count -gt 0 ]] || die "no changes in $file"

    # Check every line before reading anything from the board, so a typo never stops a run halfway.
    MS=$(g api "repos/$REPO/milestones?state=all&per_page=100")
    ms_number() { jq -r --arg t "$1" '.[] | select(.title == $t) | .number' <<<"$MS"; }
    goal_in_file() {
      local j
      for ((j = 0; j < count; j++)); do
        if [[ ${K[$j]} == newgoal && ${NEW[$j]} == "$1" ]]; then return 0; fi
      done
      return 1
    }
    fields=""
    for ((i = 0; i < count; i++)); do
      for ((j = 0; j < i; j++)); do
        if [[ ${K[$i]} == newgoal && ${K[$j]} == newgoal && ${NEW[$i]} == "${NEW[$j]}" ]] \
          || [[ ${K[$i]} == goal && ${K[$j]} == goal && ${G[$i]} == "${G[$j]}" ]] \
          || [[ -n ${N[$i]} && ${N[$i]} == "${N[$j]}" && $(lower "${F[$i]}") == $(lower "${F[$j]}") ]]; then
          die "line ${LNO[$i]} repeats line ${LNO[$j]}"
        fi
      done
      case ${K[$i]} in
        goal)
          if [[ -z $(ms_number "${G[$i]}") ]]; then
            ! goal_in_file "${G[$i]}" \
              || die "line ${LNO[$i]}: goal \"${G[$i]}\" is created by a new-goal line in this file, and a new goal starts open"
            die "line ${LNO[$i]}: no goal \"${G[$i]}\". If it was renamed or deleted since the list was read, read the board again."
          fi ;;
        milestone)
          # roadmap.sh plan prints an issue without a milestone as "backlog", unless a goal has that
          # name or this file creates one.
          if [[ $(lower "${OLD[$i]}") == backlog && -z $(ms_number "${OLD[$i]}") ]]; then OLD[i]=none; fi
          if [[ $(lower "${NEW[$i]}") == backlog && -z $(ms_number "${NEW[$i]}") ]] && ! goal_in_file "${NEW[$i]}"; then
            NEW[i]=none
          fi
          old=${OLD[$i]} new=${NEW[$i]} known=0
          [[ $old == none || -n $(ms_number "$old") ]] \
            || die "line ${LNO[$i]}: no milestone \"$old\", the current value. If it was renamed or deleted since the list was read, read the board again."
          if [[ $new == none || -n $(ms_number "$new") ]]; then known=1; fi
          for ((j = 0; j < count; j++)); do
            if [[ ${K[$j]} == newgoal && ${NEW[$j]} == "$new" ]]; then known=1; fi
          done
          [[ $known -eq 1 ]] || die "line ${LNO[$i]}: no milestone \"$new\", and no new-goal line creates it" ;;
        field)
          if [[ -z $fields ]]; then
            resolve_project
            fields=$(g project field-list "$P_NUMBER" --owner "$P_OWNER" --format json)
          fi
          ids=$(jq -r --arg f "$(lower "${F[$i]}")" --arg o "${NEW[$i]}" --arg c "${OLD[$i]}" '
              .fields[] | select((.name | ascii_downcase) == $f and .options)
              | [.name, .id, ((.options[] | select(.name == $o) | .id) // "-"),
                 ([.options[] | select(.name == $c)] | length)] | @tsv' <<<"$fields")
          [[ -n $ids ]] || die "line ${LNO[$i]}: no single-select field \"${F[$i]}\" on the Project (or milestone, or close)"
          IFS=$'\t' read -r 'F[i]' 'FID[i]' 'OID[i]' old_ok <<<"$ids"
          [[ ${NEW[$i]} == none || ${OID[$i]} != - ]] \
            || die "line ${LNO[$i]}: field \"${F[$i]}\" has no option \"${NEW[$i]}\""
          [[ ${OLD[$i]} == none || $old_ok -gt 0 ]] \
            || die "line ${LNO[$i]}: field \"${F[$i]}\" has no option \"${OLD[$i]}\", the current value (none means empty). If it was renamed since the list was read, read the board again." ;;
      esac
    done

    # CUR, the value now (and for a Project field, URL, ITEM, the issue's card or "-", and ARCH,
    # "archived" if that card is, "-" if not). An issue's milestone or close line also sets CMS and
    # CST, its milestone and state; a line that closes an open goal sets GOPEN, the issues and PRs
    # still open in it.
    read_current() {
      local i=$1 out is_pr ms st reason
      ARCH=-
      case ${K[$i]} in
        newgoal)
          MS=$(g api "repos/$REPO/milestones?state=all&per_page=100") || return 1
          CUR=none; [[ -z $(ms_number "${NEW[$i]}") ]] || CUR=${NEW[$i]} ;;
        goal)
          MS=$(g api "repos/$REPO/milestones?state=all&per_page=100") || return 1
          CUR=$(jq -r --arg t "${G[$i]}" '[.[] | select(.title == $t) | .state][0] // "gone"' <<<"$MS")
          GOPEN=""
          if [[ $CUR == open && ${NEW[$i]} == closed ]]; then
            GOPEN=$(g api "repos/$REPO/issues?milestone=$(ms_number "${G[$i]}")&state=open&per_page=100" \
              --jq '[.[].number | tostring] | join(" ")') || return 1
          fi ;;
        milestone|close)
          out=$(g api "repos/$REPO/issues/${N[$i]}" \
            --jq '[(.pull_request != null), (.milestone.title // "none"), .state, (.state_reason // "completed")] | @tsv') || return 1
          IFS=$'\t' read -r is_pr ms st reason <<<"$out"
          [[ $is_pr == false ]] || die "line ${LNO[$i]}: #${N[$i]} is a pull request, not an issue"
          CMS[i]=$ms CST[i]=$st
          if [[ ${K[$i]} == milestone ]]; then CUR=$ms
          elif [[ $st == open ]]; then CUR=open
          else CUR=${reason//_/ }; fi ;;
        field)
          out=$(issue_card "${N[$i]}" "${F[$i]}") || return 1
          IFS=$'\t' read -r URL _ ITEM ARCH CUR <<<"$out" ;;
      esac
    }

    # Issue numbers as "#3 #12", in order.
    refs() { tr ' ' '\n' <<<"$1" | sed '/^$/d' | sort -n | sed 's/^/#/' | paste -sd ' ' -; }

    # For --check: the issues and PRs that would still be open in goal $1 once this file's issue
    # lines have run. Those open in it now, less the ones the file moves out or closes, plus the
    # ones it moves in or reopens. Reads OUTS, so it runs after every issue line is classified.
    predict_open() {
      local t=$1 n j k ms st touched=" " left=""
      for ((j = 0; j < count; j++)); do
        if [[ (${K[$j]} == milestone || ${K[$j]} == close) && $touched != *" ${N[$j]} "* ]]; then touched+="${N[$j]} "; fi
      done
      for n in $GOPEN; do [[ $touched == *" $n "* ]] || left+=" $n"; done
      for n in $touched; do
        ms="" st=""
        for ((j = 0; j < count; j++)); do
          [[ ${N[$j]} == "$n" && (${K[$j]} == milestone || ${K[$j]} == close) ]] || continue
          [[ -n $ms ]] || ms=${CMS[$j]} st=${CST[$j]}
        done
        for ((k = 0; k < count; k++)); do
          [[ ${N[$k]} == "$n" && ${OUTS[$k]} == change ]] || continue
          case ${K[$k]} in
            milestone) ms=${NEW[$k]} ;;
            close) if [[ ${NEW[$k]} == open ]]; then st=open; else st=closed; fi ;;
          esac
        done
        [[ $ms != "$t" || $st != open ]] || left+=" $n"
      done
      printf %s "$left"
    }

    # OUT (done, moved, held or change) and W, the writes it takes. BYBOARD is a value the board's
    # own workflow set on a card this run added; LEFTOVER, a value an archived card still held;
    # HELD, what's still open in a goal the line closes. UNARCH is 1 when the line unarchives the
    # issue's card first, and EDIT 0 when that's all it does.
    classify() {
      local i=$1
      OUT=change W=1 BYBOARD="" LEFTOVER="" HELD="" UNARCH=0 EDIT=1
      # --check unarchives nothing, so it counts each card's unarchive once, on its first line that
      # isn't moved.
      if [[ ${K[$i]} == field && $ARCH == archived && ($running -eq 1 || $unarched != *" ${N[$i]} "*) ]]; then UNARCH=1; fi
      if [[ $CUR == "${NEW[$i]}" ]]; then
        if [[ $UNARCH -eq 1 ]]; then EDIT=0; else OUT=done W=0; fi
      # The card was off the board when the list was read, so the field was empty, and nobody else
      # has had time to set it: the "item added" workflow did, when this run added the card.
      elif [[ ${K[$i]} == field && ${OLD[$i]} == none && $CUR != none && $added == *" ${N[$i]} "* ]]; then BYBOARD=$CUR
      # plan showed the issue as off the board, so the field read as empty, but its archived card
      # kept the value it had when it was archived.
      elif [[ ${K[$i]} == field && ${OLD[$i]} == none && $CUR != none && ($ARCH == archived || $unarched == *" ${N[$i]} "*) ]]; then
        LEFTOVER=$CUR W=$((1 + UNARCH))
      elif [[ ${K[$i]} != newgoal && $CUR != "${OLD[$i]}" ]]; then OUT=moved W=0 UNARCH=0
      elif [[ ${K[$i]} == field && $ITEM == - ]]; then W=2          # add the card, then set the field
      elif [[ $UNARCH -eq 1 ]]; then W=2                             # unarchive the card, then set the field
      elif [[ ${K[$i]} == close && -n ${X[$i]} ]]; then W=2         # close, then comment
      elif [[ ${K[$i]} == goal && ${NEW[$i]} == closed ]]; then
        if [[ $running -eq 1 ]]; then HELD=$GOPEN; else HELD=$(predict_open "${G[$i]}"); fi
        if [[ -n ${HELD// /} ]]; then OUT=held W=0 HELD=$(refs "$HELD"); fi
      fi
    }

    describe() {
      case ${K[$1]} in
        newgoal) printf 'line %s  new goal "%s"' "${LNO[$1]}" "${NEW[$1]}" ;;
        goal) printf 'line %s  goal "%s": %s → %s' "${LNO[$1]}" "${G[$1]}" "${OLD[$1]}" "${NEW[$1]}" ;;
        *) printf 'line %s  #%s %s: %s → %s' "${LNO[$1]}" "${N[$1]}" "${F[$1]}" "${OLD[$1]}" "${NEW[$1]}" ;;
      esac
    }

    # New goals first, so the lines that use them find them; then goals reopened, so issues can
    # move into them; then issue lines in file order; then goals closed, once the issues they
    # empty have moved. --check reports in the same order.
    order=()
    for ((i = 0; i < count; i++)); do [[ ${K[$i]} != newgoal ]] || order+=("$i"); done
    for ((i = 0; i < count; i++)); do [[ ${K[$i]} != goal || ${NEW[$i]} != open ]] || order+=("$i"); done
    for ((i = 0; i < count; i++)); do [[ -z ${N[$i]} ]] || order+=("$i"); done
    for ((i = 0; i < count; i++)); do [[ ${K[$i]} != goal || ${NEW[$i]} != closed ]] || order+=("$i"); done

    report_moved() {
      local m
      if [[ ${#moved[@]} -gt 0 ]]; then
        echo "Moved since the list was read, so not applied; ask the owner about these:"
        for m in "${moved[@]}"; do echo "  $m"; done
      fi
      if [[ ${#held[@]} -gt 0 ]]; then
        echo "Goals not closed, because issues or PRs are still open in them; ask the owner about these:"
        for m in "${held[@]}"; do echo "  $m"; done
      fi
    }

    # carded lists the off-board issues whose card add is already counted: a run adds it once.
    # added lists the issues whose card the real run has added.
    # unarched lists the issues whose card this run has unarchived (in --check, counted).
    total=0 goals=0 carded=" " added=" " unarched=" " running=0 moved=() held=()
    for ((p = 0; p < count; p++)); do
      i=${order[$p]}
      read_current "$i" || exit 1
      classify "$i"
      OUTS[i]=$OUT
      if [[ ${K[$i]} == field && $ITEM == - && $OUT == change ]]; then
        if [[ $carded == *" ${N[$i]} "* ]]; then W=1; else carded+="${N[$i]} "; fi
      fi
      [[ $UNARCH -eq 0 || $OUT != change ]] || unarched+="${N[$i]} "
      case $OUT in
        done) note="already done" ;;
        moved) note="moved: it's now $CUR"; moved+=("$(describe "$i") (now $CUR)") ;;
        held) note="will be skipped: $HELD would still be open in it"; held+=("$(describe "$i") ($HELD still open)") ;;
        change)
          if [[ $EDIT -eq 0 ]]; then note="will unarchive its card (it already has $CUR)"
          elif [[ $UNARCH -eq 1 ]]; then note="will change ($W writes: unarchives its card first${LEFTOVER:+; it holds $LEFTOVER})"
          elif [[ -n $LEFTOVER ]]; then note="will change (over $LEFTOVER, which its archived card holds)"
          else note="will change"; [[ $W -eq 1 ]] || note+=" ($W writes)"; fi
          [[ ${K[$i]} != newgoal ]] || goals=$((goals + 1)) ;;
      esac
      echo "$(describe "$i")   $note"
      total=$((total + W))
    done
    # A milestone's number is its place in the order, and GitHub can't change it, so each new goal
    # stays listed after every goal that exists when it's created. The warning names those that
    # will be open: open now or reopened by this file, less those it closes (a held close stays
    # open), and the new goals above it in the file.
    if [[ $goals -gt 0 ]]; then
      goals_to() {
        local i
        for ((i = 0; i < count; i++)); do
          [[ ${K[$i]} != goal || ${NEW[$i]} != "$1" || ${OUTS[$i]} != change ]] || printf '%s\n' "${G[$i]}"
        done
      }
      before=$(jq -r --arg r "$(goals_to open)" --arg c "$(goals_to closed)" '
        ($r | split("\n")) as $r | ($c | split("\n")) as $c | sort_by(.number)[] | . as $m
        | select(($m.state == "open" or any($r[]; . == $m.title)) and (any($c[]; . == $m.title) | not))
        | .title' <<<"$MS")
      for ((i = 0; i < count; i++)); do
        [[ ${K[$i]} == newgoal && ${OUTS[$i]} == change ]] || continue
        if [[ -n $before ]]; then
          names="goal" k=0 last=$(grep -c '' <<<"$before")
          [[ $last -eq 1 ]] || names="goals"
          while IFS= read -r t; do
            k=$((k + 1))
            if [[ $k -eq 1 ]]; then names+=" \"$t\""
            elif [[ $k -eq $last ]]; then names+=" and \"$t\""
            else names+=", \"$t\""; fi
          done <<<"$before"
          echo "New goal \"${NEW[$i]}\" will be listed after the open $names, and can't be moved once it's created. To work on it sooner, give its issues a higher Priority and move their cards up."
        fi
        before+="${before:+$'\n'}${NEW[$i]}"
      done
    fi
    echo "Writes: $total"
    [[ $check -eq 0 ]] || exit 0
    [[ $total -gt 0 ]] || { echo "Nothing to write."; report_moved; exit 0; }
    running=1 unarched=" "

    wrote=0
    # The pause before a line comes ahead of its re-read, so the read is as fresh as it can be.
    # wpause then skips the line's first write and paces any second one.
    fresh=0
    wpause() {
      if [[ $fresh -eq 1 ]]; then fresh=0
      elif [[ $wrote -eq 1 ]]; then pause; fi
      wrote=1
    }

    # g exits on any gh failure, so each write runs in a subshell and a failure returns here instead.
    write_line() {
      local i=$1 n=${N[$1]} num args
      case ${K[$i]} in
        newgoal)
          args=(-f title="${NEW[$i]}"); [[ -z ${X[$i]} ]] || args+=(-f description="${X[$i]}")
          wpause; (g api "repos/$REPO/milestones" "${args[@]}" >/dev/null) || return 1 ;;
        goal)
          wpause; (g api -X PATCH "repos/$REPO/milestones/$(ms_number "${G[$i]}")" -f state="${NEW[$i]}" >/dev/null) || return 1 ;;
        field)
          if [[ $ITEM == - ]]; then
            wpause; ITEM=$(g project item-add "$P_NUMBER" --owner "$P_OWNER" --url "$URL" --format json --jq .id) || return 1
            added+="$n "
          elif [[ $UNARCH -eq 1 ]]; then
            wpause; (unarchive "$ITEM") || return 1
            unarched+="$n "
          fi
          [[ $EDIT -eq 1 ]] || return 0
          args=(--single-select-option-id "${OID[$i]}"); [[ ${NEW[$i]} != none ]] || args=(--clear)
          wpause; (g project item-edit --id "$ITEM" --project-id "$P_ID" --field-id "${FID[$i]}" "${args[@]}" >/dev/null) || return 1 ;;
        milestone)
          num=null
          if [[ ${NEW[$i]} != none ]]; then
            num=$(ms_number "${NEW[$i]}")
            [[ -n $num ]] || { MS=$(g api "repos/$REPO/milestones?state=all&per_page=100") || return 1; num=$(ms_number "${NEW[$i]}"); }
            [[ -n $num ]] || { echo "roadmap.sh: no milestone \"${NEW[$i]}\"" >&2; return 1; }
          fi
          wpause; (g api -X PATCH "repos/$REPO/issues/$n" -F milestone="$num" >/dev/null) || return 1 ;;
        close)
          if [[ ${NEW[$i]} == open ]]; then args=(-f state=open -f state_reason=reopened)
          else args=(-f state=closed -f state_reason="${NEW[$i]// /_}"); fi
          wpause; (g api -X PATCH "repos/$REPO/issues/$n" "${args[@]}" >/dev/null) || return 1
          # After the close, so a rerun never posts the comment twice.
          if [[ -n ${X[$i]} ]]; then
            CLOSED=1
            wpause
            if ! (g api "repos/$REPO/issues/$n/comments" -f body="${X[$i]}" >/dev/null); then
              echo "roadmap.sh: #$n is ${NEW[$i]}, but its comment wasn't posted. Post it by hand once GitHub accepts calls:" >&2
              echo "  gh issue comment $n --body $(printf %q "${X[$i]}")" >&2
              return 1
            fi
          fi ;;
      esac
    }

    stop() {
      local p j warned=" "
      echo "Stopped. Not applied:"
      for ((p = $1; p < count; p++)); do echo "  $(describe "${order[$p]}")"; done
      report_moved
      # A rerun can't tell the board's workflow from a person, so say which lines it may misreport.
      for ((p = $1; p < count; p++)); do
        j=${order[$p]}
        if [[ ${K[$j]} == field && ${OLD[$j]} == none && $added == *" ${N[$j]} "* && $warned != *" ${N[$j]} "* ]]; then
          warned+="${N[$j]} "
          echo "This run added #${N[$j]}'s card, and the board's own workflow may have set a field on it (Status to Todo, say). If a rerun shows a line for #${N[$j]} as moved to that value, the board moved it, not a person."
        fi
        if [[ ${K[$j]} == field && ${OLD[$j]} == none && $unarched == *" ${N[$j]} "* && $warned != *" ${N[$j]} "* ]]; then
          warned+="${N[$j]} "
          echo "This run unarchived #${N[$j]}'s card, which kept the values it had when it was archived. If a rerun shows a line for #${N[$j]} as moved to one of them, that's the archived card's value, not a person's."
        fi
      done
      echo "Once the error above is dealt with (for a refusal, once roadmap.sh limit says GitHub accepts calls), rerun the same file: lines already applied count as done, so nothing is written twice."
      exit 1
    }

    echo
    applied=0 already=0 moved=() held=()
    for ((p = 0; p < count; p++)); do
      i=${order[$p]}
      # Read again just before writing: someone may have changed it since the check.
      if [[ $wrote -eq 1 ]]; then pause; fi
      fresh=1
      read_current "$i" || stop "$p"
      classify "$i"
      case $OUT in
        done) echo "$(describe "$i")   already done"; already=$((already + 1)) ;;
        moved) echo "$(describe "$i")   moved: it's now $CUR, skipped"; moved+=("$(describe "$i") (now $CUR)") ;;
        held) echo "$(describe "$i")   skipped: $HELD still open in it"; held+=("$(describe "$i") ($HELD still open)") ;;
        change)
          CLOSED=0
          if ! write_line "$i"; then
            if [[ $CLOSED -eq 1 ]]; then p=$((p + 1)); fi   # closed, only the comment failed
            stop "$p"
          fi
          note=applied; [[ -z $BYBOARD ]] || note+=" (the board set it to $BYBOARD when this run added the card)"
          if [[ $EDIT -eq 0 ]]; then note="unarchived its card (it already had $CUR)"
          elif [[ $UNARCH -eq 1 ]]; then note+=" (its card was archived${LEFTOVER:+, holding $LEFTOVER}: unarchived it)"
          elif [[ -n $LEFTOVER ]]; then note+=" (over $LEFTOVER, which its archived card held)"; fi
          echo "$(describe "$i")   $note"; applied=$((applied + 1)) ;;
      esac
    done
    echo
    summary="Applied $applied, already done $already, moved ${#moved[@]}"
    [[ ${#held[@]} -eq 0 ]] || summary+=", goals not closed ${#held[@]}"
    echo "$summary."
    report_moved
    ;;

  block)
    [[ $# -eq 2 ]] || die "usage: roadmap.sh block ISSUE BLOCKER"
    g api -X POST "repos/$REPO/issues/$1/dependencies/blocked_by" \
      -F issue_id="$(issue_db_id "$2")" >/dev/null
    echo "#$1 is blocked by #$2"
    ;;

  sub)
    [[ $# -eq 2 ]] || die "usage: roadmap.sh sub PARENT CHILD"
    g api -X POST "repos/$REPO/issues/$1/sub_issues" \
      -F sub_issue_id="$(issue_db_id "$2")" >/dev/null
    echo "#$2 is a sub-issue of #$1"
    ;;

  access)
    [[ $# -eq 0 ]] || die "usage: roadmap.sh access"
    who=$(g api graphql -f owner="${REPO%/*}" -f name="${REPO#*/}" -f query='
        query Access($owner: String!, $name: String!) {
          viewer { login } repository(owner: $owner, name: $name) { viewerPermission } }' \
      --jq '[.data.viewer.login, (.data.repository.viewerPermission // "NONE")] | @tsv')
    login=$(cut -f1 <<<"$who"); perm=$(cut -f2 <<<"$who")
    case $perm in
      ADMIN) rank=5 ;; MAINTAIN) rank=4 ;; WRITE) rank=3 ;; TRIAGE) rank=2 ;; READ) rank=1 ;; *) rank=0 ;;
    esac
    # A private board the viewer can't see, or a token without the project scope, makes finding the
    # Project fail. Here that's an answer, not an error, so look in a process of its own.
    if found=$("$BASH" "$0" project 2>"$ERRF"); then
      P_ID=$(sed -n 's/^id=//p' <<<"$found")
      proj="$(sed -n 's/^owner=//p' <<<"$found")/$(sed -n 's/^number=//p' <<<"$found")"
      # On a line of its own, so a refusal here exits through g rather than reading as a read-only board.
      pc=$(g api graphql -f id="$P_ID" -f query='
            query AccessProject($id: ID!) { node(id: $id) { ... on ProjectV2 { viewerCanUpdate } } }' \
            --jq '.data.node.viewerCanUpdate')
      if [[ $pc == true ]]; then pw=write; else pw=read; fi
      # viewerCanUpdate is the person's role on the board, not their token's scopes: a token with
      # read:project but not project still has its writes refused. A token that lists no scopes
      # (a fine-grained one) can't be checked here.
      scopes=$(gh api -i rate_limit 2>/dev/null | tr -d '\r' \
        | awk 'tolower($0) ~ /^x-oauth-scopes:/ { sub(/^[^:]*: */, ""); print; exit }') || scopes=""
      if [[ $pw == write && -n $scopes && ", $scopes," != *", project,"* ]]; then pw=scope; fi
      if [[ $pw == scope ]]; then project="$proj read (your token has no project scope)"; else project="$proj $pw"; fi
    elif grep -q '^roadmap.sh: GitHub looks to be refusing' "$ERRF"; then
      cat "$ERRF" >&2; exit 1
    elif grep -qE 'no Project linked to|Could not resolve to a ProjectV2' "$ERRF"; then
      pw=none; project="none you can see"
    else
      pw=unknown; project="unknown: $(head -1 "$ERRF" | sed 's/^roadmap\.sh: //')"
    fi
    can=() cannot=()
    if [[ $rank -ge 1 ]]; then can+=("comment on and file issues"); else cannot+=("comment on or file issues (needs READ)"); fi
    if [[ $rank -ge 2 ]]; then can+=("label issues, severity included, set their milestone, and close or reopen them")
    else cannot+=("label issues, severity included, set their milestone, or close or reopen them (needs TRIAGE)"); fi
    if [[ $rank -ge 3 ]]; then can+=("push a branch and open a pull request from it, and create labels and milestones")
    else cannot+=("push a branch or open a pull request from it, or create labels and milestones (needs WRITE)"); fi
    if [[ $rank -ge 5 ]]; then can+=("change rulesets and branch protection")
    else cannot+=("change rulesets or branch protection (needs ADMIN)"); fi
    case $pw in
      write) can+=("claim issues and set Status and Priority on the Project") ;;
      read) cannot+=("claim issues or set Status and Priority (the Project is read-only to you)") ;;
      scope) cannot+=("claim issues or set Status and Priority (your token has no project scope: gh auth refresh -s project adds it)") ;;
      none) cannot+=("claim issues or set Status and Priority (no Project you can see)") ;;
      *) cannot+=("claim issues or set Status and Priority (couldn't tell: see project=)") ;;
    esac
    printf 'viewer=%s\nrepo=%s %s\nproject=%s\n' "$login" "$REPO" "$perm" "$project"
    [[ ${#can[@]} -eq 0 ]] || printf 'can: %s\n' "${can[@]}"
    [[ ${#cannot[@]} -eq 0 ]] || printf 'cannot: %s\n' "${cannot[@]}"
    ;;

  limit)
    # rate_limit's "remaining" can't be trusted while a secondary limit is on, so also try
    # one one-point query to see whether calls are actually accepted.
    if gh api graphql -f query='{viewer{login}}' >/dev/null 2>"$ERRF"; then
      echo "GitHub is accepting GraphQL calls."
    else
      echo "GitHub refused a one-point GraphQL call: $(cat "$ERRF")"
    fi
    reset_times
    ;;

  *)
    awk 'NR > 1 && /^set -euo/ { exit } NR > 1' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
