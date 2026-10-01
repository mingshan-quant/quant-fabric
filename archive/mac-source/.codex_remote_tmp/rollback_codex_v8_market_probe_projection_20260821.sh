#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_v8_market_probe_projection_20260821T125300Z"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

restore() {
  local target="$1" backup="$2" current="$3" original="$4"
  test "$(sha256sum "$target" | awk '{print $1}')" = "$current"
  test "$(sha256sum "$backup" | awk '{print $1}')" = "$original"
  cp --preserve=all "$backup" "$target"
}

restore "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$BACKUP/strategy_family_candidate_engine.py" \
  91eca149928a71d64cae88f82eaf3d4cd9cb5bd3c69e9dcb656c6c6ac2ed3f8b \
  1c666b3a86f1ffd84c8f405f4699bb6560763335fe9b3992e0bb6d72ccc5d7c0
restore "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$BACKUP/strategy_family_proposer.py" \
  7f7c5526228cd1cd5e5681458ce1443c09120e6e31abf0e7395fb012254f13fa \
  ed7051838f7c26244e76c98d24b634abe3c6b83fdada06517c256bff1a090597
restore "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$BACKUP/research_opportunity_compiler.py" \
  f08edcdbefbd25f1e8c791a522695f527b4828610fd6db755c2ca5a5f621b942 \
  e83d6d2bc8d707bb7822b2d5bc6981b3f14409583f0903b14d1d8941ffea1f49

"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/research_opportunity_compiler.py"
"$PY" "$ROOT/10_scripts/strategy_research_frontend.py" >/dev/null
echo ROLLBACK_OK
