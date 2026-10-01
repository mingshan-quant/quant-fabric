#!/bin/bash
# CFB-025: 4h evidence absorption — lightweight idempotent run
# Runs the same three absorbers as daily_report.sh Section 0.0 + Section 4
# All absorbers are idempotent (key-based dedup via absorption manifest)
# Safe to run at any frequency — duplicates are skipped
set -e
ROOT=/opt/quant-fabric
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
CRON_LOG=/opt/quant-fabric/05_logs/cron
GATE=$ROOT/10_scripts/owner_attention_gate.py
OUT=$(mktemp /tmp/cfb025-owner-output.XXXXXX)
trap 'rm -f "$OUT"' EXIT
mkdir -p "$CRON_LOG"

{
echo "=== CFB-025 4h absorption @ $(date -u +%Y-%m-%dT%H:%MZ) ==="

# 0. Exact-window OHLCV/mark/funding continuity absorber
$PY "$ROOT/10_scripts/futures_data_continuity_absorber.py" \
    >> "$CRON_LOG/cfb025_futures_continuity.log" 2>&1 \
    || echo "WARN: futures continuity absorber non-zero exit (checked)"

# 1. BNB min_backtest absorber (→ structured_backtest_results + execution_quality)
$PY "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py" \
    >> "$CRON_LOG/cfb025_min_backtest.log" 2>&1 \
    || echo "WARN: min_backtest absorber non-zero exit (checked)"

# 2. R4 staging → EQ absorber
$PY "$ROOT/09_configs/hermes/scripts/staging_to_eq_absorber.py" \
    >> "$CRON_LOG/cfb025_staging_eq.log" 2>&1 \
    || echo "WARN: staging_to_eq absorber non-zero exit (checked)"

# 3. Parameter matrix absorber
$PY "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py" \
    >> "$CRON_LOG/cfb025_param_matrix.log" 2>&1 \
    || echo "WARN: parameter_matrix absorber non-zero exit (checked)"

echo "=== CFB-025 done ==="
} > "$OUT"

# Keep absorption and diagnostics running, but route any future Owner-facing
# stdout through the same state-change gate as the active cron projections.
MESSAGE=$(cat "$OUT")
if "$GATE" --job-id "cfb025-evidence-absorption" \
    --category "cfb025_evidence_absorption" --text "$MESSAGE"; then
    printf '%s\n' "$MESSAGE"
fi
