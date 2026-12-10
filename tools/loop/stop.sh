#!/usr/bin/env bash
# Stop the loop (docs/CONTINUOUS_LOOP.md, 一个停机命令). Run by Main with an admin token.
# Order matters: seal main first, so nothing merges while runs are being cancelled.
set -euo pipefail
repo="${1:-quant-fabric-labs/quant-fabric}"
fid=$(gh api "repos/$repo/rulesets" --jq '.[] | select(.name=="loop-freeze") | .id')
[ -n "$fid" ] || { echo "loop-freeze ruleset missing: create it (disabled) before installing the loop" >&2; exit 2; }
gh api -X PUT "repos/$repo/rulesets/$fid" -f enforcement=active >/dev/null            # 0 seal main
auto() { gh api --paginate "repos/$repo/pulls?state=open&per_page=100" \
  --jq '.[] | select(.auto_merge!=null) | select(.head.ref|test("^(claude|codex)/")) | .number'; }
for n in $(auto); do gh pr merge "$n" -R "$repo" --disable-auto >/dev/null || true; done   # 1
gh api -X PUT "repos/$repo/actions/workflows/loop.yml/disable" >/dev/null             # 2
for id in $(gh api "repos/$repo/actions/workflows/loop.yml/runs?per_page=100" \
  --jq '.workflow_runs[] | select(.status!="completed") | .id'); do
  gh api -X POST "repos/$repo/actions/runs/$id/cancel" >/dev/null || true; done      # 3
for n in $(auto); do gh pr merge "$n" -R "$repo" --disable-auto >/dev/null || true; done   # 4
sleep 10
freeze=$(gh api "repos/$repo/rulesets/$fid" --jq .enforcement)
left=$(auto | wc -l | tr -d ' ')
running=$(gh api "repos/$repo/actions/workflows/loop.yml/runs?per_page=100" --jq '[.workflow_runs[] | select(.status!="completed")] | length')
wf=$(gh api "repos/$repo/actions/workflows/loop.yml" --jq .state)
echo "loop-freeze=$freeze auto_merge_prs=$left running=$running workflow=$wf"
[ "$freeze" = active ] && [ "$left" = 0 ] && [ "$running" = 0 ] && [ "$wf" = disabled_manually ]
