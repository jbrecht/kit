#!/usr/bin/env bash
# Fails if the catalog's kit entry would break installs and updates in every repo:
# its url must be this repo's https URL and its ref an existing tag.
set -euo pipefail

catalog=${1:-.claude-plugin/marketplace.json}
repo=${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}
want_url="https://github.com/$repo.git"

if ! source=$(jq -ce '.plugins[] | select(.name == "kit") | .source | objects' "$catalog"); then
  echo "::error file=$catalog::$catalog has no kit entry with a source object."
  exit 1
fi
url=$(jq -r '.url // empty' <<<"$source")
ref=$(jq -r '.ref // empty' <<<"$source")

fail=0
if [ "$url" != "$want_url" ]; then
  why=""
  case "$url" in https://*) ;; *) why=" Without https://, it clones over SSH and fails on a machine without a GitHub SSH key (#50)." ;; esac
  echo "::error file=$catalog::kit's source.url is '$url', not $want_url.$why"
  fail=1
fi

if [ -z "$ref" ]; then
  echo "::error file=$catalog::kit's source has no ref. It must name a release tag."
  fail=1
elif ! tags=$(git ls-remote --tags --refs origin); then
  echo "::error file=$catalog::Couldn't list origin's tags."
  fail=1
elif ! awk -F'\t' -v want="refs/tags/$ref" '$2 == want { found = 1 } END { exit !found }' <<<"$tags"; then
  echo "::error file=$catalog::kit's source.ref '$ref' isn't a tag. Tag the release's merge commit first, then open the catalog PR."
  fail=1
fi

if [ "$fail" = 0 ]; then
  echo "kit's catalog entry: $url at tag $ref"
fi
exit "$fail"
