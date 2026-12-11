#!/usr/bin/env bash
# Restart the loop: enable the workflow, then lift loop-freeze last.
set -euo pipefail
repo="${1:-quant-fabric-labs/quant-fabric}"
gh api -X PUT "repos/$repo/actions/workflows/loop.yml/enable" >/dev/null
fid=$(gh api "repos/$repo/rulesets" --jq '.[] | select(.name=="loop-freeze") | .id')
gh api -X PUT "repos/$repo/rulesets/$fid" -f enforcement=disabled >/dev/null
echo "loop started; loop-freeze=$(gh api "repos/$repo/rulesets/$fid" --jq .enforcement)"
