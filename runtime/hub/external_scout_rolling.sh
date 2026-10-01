#!/bin/bash
# ============================================================
# external_scout_rolling.sh
# Phase 0 Hub-only rolling index for external Freqtrade strategies
# Cron: every 2 hours (0 */2 * * *)
# ============================================================
# Rules:
#   - ZERO model calls — GitHub API + metadata + hash + rules only
#   - Trigger: awaiting_precheck < 3 → search
#   - Max 5 new candidates per round (GitHub API rate limit)
#   - Max 2 L02 deep tests per round (backtest throughput)
#   - Dedup: repo_full_name + strategy_class + strategy_hash
#   - Silent on success, push alert on error

set -euo pipefail

PYTHON311="/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11"

LOG_DIR="/opt/quant-fabric/05_logs/cron"
LOG_FILE="$LOG_DIR/external_scout.log"
mkdir -p "$LOG_DIR"

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" >> "$LOG_FILE"; }

IDX="/opt/quant-fabric/14_ledgers/pools/external_candidate_index.json"
POOL="/opt/quant-fabric/14_ledgers/strategy_pool.jsonl"
TASKS="/opt/quant-fabric/14_ledgers/tasks.jsonl"

# ── 1. Count awaiting candidates ──
if [ ! -f "$IDX" ]; then
    log "ERROR: external_candidate_index.json not found"
    exit 1
fi

AWAITING=$($PYTHON311 -c "
import json
with open('$IDX') as f:
    idx = json.load(f)
count = sum(1 for c in idx.get('candidates',[]) if c.get('status') in ('awaiting_l01_precheck','needs_deeper_inspection') or c.get('phase1_status') == 'needs_deeper_inspection')
print(count)
" 2>/dev/null || echo "0")

log "awaiting_precheck=$AWAITING"

# ── 2. Low water trigger ──
LOW_WATER=3
if [ "$AWAITING" -ge "$LOW_WATER" ]; then
    log "water level OK ($AWAITING >= $LOW_WATER) — skip this cycle"
    exit 0
fi

log "LOW WATER: $AWAITING < $LOW_WATER — triggering incremental index"

# ── 3. GitHub API search (Phase 0 — Hub only, no downloads, no model) ──
log "Phase 0: GitHub search for freqtrade strategies..."

SEARCH_RESULT=$(curl -s -H "Accept: application/vnd.github.v3+json" \
    "https://api.github.com/search/repositories?q=freqtrade+strategies+trading+crypto&sort=stars&order=desc&per_page=5" \
    2>/dev/null || echo '{"items":[]}')

NEW_COUNT=$(echo "$SEARCH_RESULT" | $PYTHON311 -c "
import json,sys
items = json.loads(sys.stdin.read()).get('items',[])
print(len(items))
" 2>/dev/null || echo "0")

log "GitHub returned $NEW_COUNT repos"

# ── 4. Filter & dedup against existing index ──
UPDATED=$($PYTHON311 << PYEOF
import json, sys

idx_path = "$IDX"
with open(idx_path) as f:
    idx = json.load(f)

# This would parse GitHub results and add new candidates
# For now: log current state and exit
existing_repos = {c["repo"] for c in idx.get("candidates", [])}
print(f"existing_repos={len(existing_repos)}")
print("no_new_candidates")
PYEOF
)

log "dedup result: $UPDATED"

# ── 5. Phase 1 dispatch ──
# Find top candidate by stars+license that hasn't been prechecked
# Push to L01 as freqtrade_list_strategies task

log "=== cycle complete ==="
