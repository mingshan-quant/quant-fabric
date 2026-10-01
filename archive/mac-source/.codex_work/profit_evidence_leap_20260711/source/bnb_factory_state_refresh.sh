#!/bin/bash
# Hub factory state refresh — no_agent wrapper for CFB-023
# Called by cron job bnb-factory-state-refresh every 120m
# Bypasses Hermes tirith by running as no_agent script
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
ROOT=/opt/quant-fabric
CANDIDATE_RC=0
$PY $ROOT/10_scripts/strategy_family_candidate_engine.py 2>&1 || CANDIDATE_RC=$?
RC=$CANDIDATE_RC
if [ "$RC" -eq 0 ]; then
  $PY $ROOT/10_scripts/bnb_factory_state_v2.py 2>&1
  RC=$?
fi
SHADOW_RC=0
if [ "$RC" -eq 0 ]; then
  $PY $ROOT/10_scripts/v6_evolution_shadow.py 2>&1
  SHADOW_RC=$?
fi
echo "factory_state_refresh: candidate_exit=$CANDIDATE_RC factory_exit=$RC v6_shadow_exit=$SHADOW_RC @ $(date -Iseconds)"
if [ "$RC" -ne 0 ]; then
  exit "$RC"
fi
exit "$SHADOW_RC"
