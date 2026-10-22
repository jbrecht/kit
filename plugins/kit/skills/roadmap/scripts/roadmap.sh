#!/usr/bin/env bash
# Roadmap helper for the repo in the current directory. Finds the GitHub Project linked to the
# repo (or $ROADMAP_PROJECT="owner/number") and resolves field and option ids at run time.
#
#   roadmap.sh project                  # owner, number, id and URL of the repo's Project
#   roadmap.sh plan                     # open issues in board order: priority, status, milestone, idle days,
#                                       #   sub-issues, blockers, PRs, branches; then issues missing from the board
#   roadmap.sh issues                   # open issues with bodies and comment counts
#   roadmap.sh milestones               # milestones in order, with open/closed counts
#   roadmap.sh set N [N…] FIELD OPTION  # e.g. set 12 Status "In Progress"; adds each issue to the Project if needed
#   roadmap.sh block N M                # issue N is blocked by issue M
#   roadmap.sh sub PARENT CHILD         # CHILD becomes a sub-issue of PARENT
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
  [[ $(jq length <<<"$projects") -eq 1 ]] || die "no Project linked to $REPO (see references/setup.md)"
  P_ID=$(jq -r '.[0].id' <<<"$projects")
  P_URL=$(jq -r '.[0].url' <<<"$projects")
  P_NUMBER=$(jq -r '.[0].number' <<<"$projects")
  # resourcePath is /users/<login>/projects/<n> or /orgs/<login>/projects/<n>
  P_OWNER=$(jq -r '.[0].resourcePath | split("/")[2]' <<<"$projects")
}

issue_db_id() { g api "repos/$REPO/issues/$1" --jq .id; }

cmd=${1:-}; shift || true
case "$cmd" in
  project)
    resolve_project
    printf 'owner=%s\nnumber=%s\nid=%s\nurl=%s\n' "$P_OWNER" "$P_NUMBER" "$P_ID" "$P_URL"
    ;;

  plan)
    resolve_project
    # One paginated query, in board (POSITION) order, so card order within a column is kept.
    items=$(g api graphql --paginate -F id="$P_ID" -f query='
      query($id: ID!, $endCursor: String) { node(id: $id) { ... on ProjectV2 {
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
              closedByPullRequestsReferences(first: 5, includeClosedPrs: false) { nodes { number } }
            } } } } } } }' --jq '.data.node.items.nodes[]' | jq -s .)
    now=$(date +%s)
    {
      printf '#\tPRIORITY\tSTATUS\tMILESTONE\tLABELS\tIDLE\tCMTS\tSUBS\tLINKS\tTITLE\n'
      jq -r --arg repo "$REPO" --argjson now "$now" '
        .[] | select(.content.number and .content.repository.nameWithOwner == $repo and .content.state == "OPEN")
        | .content as $c
        | ([ ($c.blockedBy.nodes[] | select(.state == "OPEN")
               | if .repository.nameWithOwner == $repo then "blocked-by:#\(.number)"
                 else "blocked-by:\(.repository.nameWithOwner)#\(.number)" end),
             ($c.closedByPullRequestsReferences.nodes[] | "pr:#\(.number)"),
             ($c.linkedBranches.nodes[] | "branch:\(.ref.name)") ] | join(" ")) as $links
        | [ "#\($c.number)", (.priority.name // "NO PRIORITY"), (.status.name // "NO STATUS"),
            ($c.milestone.title // "backlog"), ([$c.labels.nodes[].name] | join(",")),
            "\((($now - ($c.updatedAt | fromdateiso8601)) / 86400) | floor)d",
            ($c.comments.totalCount | tostring),
            (if $c.subIssuesSummary.total > 0 then "\($c.subIssuesSummary.completed)/\($c.subIssuesSummary.total)" else "-" end),
            (if $links == "" then "-" else $links end), $c.title ] | @tsv' <<<"$items"
    } | column -t -s $'\t'
    # Open issues that aren't on the Project at all.
    on_board=$(jq --arg repo "$REPO" '[.[] | select(.content.repository.nameWithOwner == $repo) | .content.number | select(.)]' <<<"$items")
    missing=$(g issue list -R "$REPO" --state open --limit 1000 --json number,title \
      | jq -r --argjson on "$on_board" '.[] | select(.number as $n | $on | index($n) | not)
          | "  #\(.number) \(.title)"')
    echo
    if [[ -n "$missing" ]]; then echo "NOT ON THE PROJECT:"; echo "$missing"
    else echo "All open issues are on the Project."; fi
    ;;

  issues)
    # Open issues with their bodies, for reading the backlog in one go.
    g issue list -R "$REPO" --state open --limit 1000 \
      --json number,title,labels,milestone,updatedAt,comments,body \
      | jq -r 'sort_by(.number)[] |
          "## #\(.number) \(.title)\n[\([.labels[].name] | join(", "))] milestone: \(.milestone.title // "backlog") · updated \(.updatedAt[0:10]) · \(.comments | length) comments\n\n\(.body)\n"'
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
    issues=("${args[@]:0:$#-2}")
    for n in "${issues[@]}"; do [[ $n =~ ^[0-9]+$ ]] || die "not an issue number: $n"; done
    # Look the Project and its field ids up once, however many issues are set.
    resolve_project
    ids=$(g project field-list "$P_NUMBER" --owner "$P_OWNER" --format json \
      | jq -r --arg f "$field" --arg o "$option" '
          .fields[] | select(.name == $f)
          | [.id, ((.options // [])[] | select(.name == $o) | .id)] | @tsv')
    field_id=$(cut -f1 <<<"$ids"); option_id=$(cut -s -f2 <<<"$ids")
    [[ -n "$field_id" ]] || die "no field \"$field\" on the Project"
    [[ -n "$option_id" ]] || die "field \"$field\" has no option \"$option\""
    first=1
    for n in "${issues[@]}"; do
      [[ $first -eq 1 ]] || pause; first=0
      url=$(g api "repos/$REPO/issues/$n" --jq .html_url)
      # The issue's item on this Project, if it's already there.
      item=$(g api graphql -f query='query($url:URI!){resource(url:$url){... on Issue{
          projectItems(first:20){nodes{id project{id}}}}}}' -f url="$url" \
          --jq ".data.resource.projectItems.nodes[] | select(.project.id == \"$P_ID\") | .id")
      if [[ -z "$item" ]]; then
        item=$(g project item-add "$P_NUMBER" --owner "$P_OWNER" --url "$url" --format json --jq .id)
        pause
      fi
      g project item-edit --id "$item" --project-id "$P_ID" --field-id "$field_id" \
        --single-select-option-id "$option_id" >/dev/null
      echo "#$n: $field = $option"
    done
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
    sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
