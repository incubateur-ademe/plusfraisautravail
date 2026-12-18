#!/usr/bin/env bash
# The gate's comment on a pull request: one comment, edited in place at each
# run, found by its marker. Not `gh pr comment --edit-last`: preview.yml posts
# as the same github-actions[bot] and would edit, or be edited by, this one.
#
#   pr-comment.sh PR BODY        (GH_TOKEN, GITHUB_REPOSITORY)
set -euo pipefail

pr=${1:?usage: pr-comment.sh PR BODY}
marker="<!-- security-gate -->"
body="$marker
$2"
id=$(gh api "repos/$GITHUB_REPOSITORY/issues/$pr/comments" --paginate \
    --jq ".[] | select(.user.login == \"github-actions[bot]\" and (.body | startswith(\"$marker\"))) | .id" | head -1)
if [ -n "$id" ]; then
    gh api -X PATCH "repos/$GITHUB_REPOSITORY/issues/comments/$id" -f body="$body" > /dev/null
else
    gh api "repos/$GITHUB_REPOSITORY/issues/$pr/comments" -f body="$body" > /dev/null
fi
