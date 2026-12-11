#!/usr/bin/env bash
# Merge signal (docs/CONTINUOUS_LOOP.md step 5). Writes commit status review/other-family
# on the PR head: success only when the other family's reviewer App's latest review on
# that exact SHA is APPROVE. Prevents: a same-family or ordinary-collaborator approval,
# or an approval of an older push, letting a PR auto-merge.
# Usage: gate.sh <pr-number>   (needs GITHUB_TOKEN with statuses:write, pull-requests:read)
set -euo pipefail
repo="${GITHUB_REPOSITORY:?}"; n="${1:?pr}"
pr=$(gh api "repos/$repo/pulls/$n")
sha=$(jq -r .head.sha <<<"$pr"); ref=$(jq -r .head.ref <<<"$pr"); state=$(jq -r .state <<<"$pr")
[ "$state" = open ] || exit 0
case "$ref" in claude/*) fam=codex ;; codex/*) fam=claude ;; *) exit 0 ;; esac
reviewer="qf-$fam-reviewer[bot]"
last=$(gh api --paginate "repos/$repo/pulls/$n/reviews?per_page=100" \
  --jq ".[] | select(.user.login==\"$reviewer\") | [.commit_id,.state] | @tsv" | tail -n1)
if [ "$last" = "$(printf '%s\tAPPROVED' "$sha")" ]; then st=success; d="APPROVE by $reviewer on head"
else st=pending; d="waiting for $reviewer APPROVE on head"; fi
gh api -X POST "repos/$repo/statuses/$sha" -f state="$st" -f context=review/other-family -f description="$d" >/dev/null
echo "pr=$n sha=$sha $st"
