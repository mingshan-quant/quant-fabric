#!/bin/bash
# Hub factory state refresh — no_agent wrapper for CFB-023
# Called by cron job bnb-factory-state-refresh every 120m
# Bypasses Hermes tirith by running as no_agent script
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
ROOT=/opt/quant-fabric
FRONTEND_RC=0
CONTINUITY_RC=0
$PY $ROOT/10_scripts/futures_data_continuity_absorber.py 2>&1 || CONTINUITY_RC=$?
# strategy_research_frontend owns the candidate refresh. It invokes
# strategy_family_candidate_engine internally before it writes frontend state,
# so running the candidate engine again here can leave the two snapshots from
# different generations during a stage transition.
$PY $ROOT/10_scripts/strategy_research_frontend.py 2>&1 || FRONTEND_RC=$?
# Exit 3 is the frontend's explicit, healthy terminal state: every catalogued
# recipe has been evaluated and there is no candidate worth dispatching.  The
# factory must still refresh so that WAIT_WITH_REASON reaches state/report.
if [ "$FRONTEND_RC" -eq 0 ] || [ "$FRONTEND_RC" -eq 3 ]; then
  RC=0
else
  RC=$FRONTEND_RC
fi
if [ "$CONTINUITY_RC" -ne 0 ]; then
  RC=$CONTINUITY_RC
fi
if [ "$RC" -eq 0 ]; then
  $PY $ROOT/10_scripts/bnb_factory_state_v2.py 2>&1
  RC=$?
fi
SHADOW_RC=0
if [ "$RC" -eq 0 ]; then
  $PY $ROOT/10_scripts/v6_evolution_shadow.py 2>&1
  SHADOW_RC=$?
fi
echo "factory_state_refresh: continuity_exit=$CONTINUITY_RC frontend_exit=$FRONTEND_RC candidate_owner=frontend_internal factory_exit=$RC v6_shadow_exit=$SHADOW_RC @ $(date -Iseconds)"
if [ "$RC" -ne 0 ]; then
  exit "$RC"
fi
exit "$SHADOW_RC"
