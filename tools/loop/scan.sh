#!/usr/bin/env bash
# Loop scan (docs/CONTINUOUS_LOOP.md step 1). Zero AI: reads GitHub state and prints
# a JSON task matrix. Prevents: paying for a model run when there is nothing to do,
# and reviewing a PR twice for the same head SHA.
set -euo pipefail
repo="${GITHUB_REPOSITORY:?}"
# Exactly one open loop-status issue, the same rule as tools/macos_claude_launch.py
# current_issue(). Prevents: two status issues splitting quota labels from the launcher.
status="$(gh api "repos/$repo/issues?labels=loop-status&state=open&per_page=100" --jq '[.[] | select(.pull_request | not)]')"
count="$(jq 'length' <<<"$status")"
[ "$count" = 1 ] || { echo "loop-status: expected exactly 1 open issue, found $count" >&2; exit 1; }
paused="$(jq -r '[.[0].labels[].name] | join(" ")' <<<"$status")"
gh api --paginate "repos/$repo/pulls?state=open&per_page=100" --jq '.[] | select(.draft|not) | {n:.number, sha:.head.sha, ref:.head.ref}' |
while read -r row; do
  n=$(jq -r .n <<<"$row"); sha=$(jq -r .sha <<<"$row"); ref=$(jq -r .ref <<<"$row")
  case "$ref" in
    claude/*) fam=codex ;;   # reviewer is always the other family
    codex/*)  fam=claude ;;
    *) continue ;;
  esac
  case " $paused " in *" quota:$fam "*) continue ;; esac
  reviewer="qf-$fam-reviewer[bot]"
  done_=$(gh api --paginate "repos/$repo/pulls/$n/reviews?per_page=100" \
    --jq "[.[] | select(.user.login==\"$reviewer\" and .commit_id==\"$sha\")] | length" | awk '{s+=$1} END{print s+0}')
  [ "$done_" -gt 0 ] && continue
  jq -cn --argjson n "$n" --arg sha "$sha" --arg fam "$fam" '{kind:"review", pr:$n, sha:$sha, family:$fam}'
done | jq -cs '{include: .}'
