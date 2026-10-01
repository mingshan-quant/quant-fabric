#!/bin/bash
# cloud-hub-01 daily report generator — v11 canonical control plane
# LEDGER_READER_MODE: bounded_tail
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
ROOT=/opt/quant-fabric
REPORTS=$ROOT/04_reports
DATE=$(date +%Y%m%d)
OUT="${DAILY_REPORT_OUTPUT:-$REPORTS/daily_report_$DATE.md}"
CRON_LOG_DIR=$ROOT/05_logs/cron
EVO_SECTION_TMP="/tmp/daily_evolution_section_${DATE}_$$.md"
mkdir -p "$CRON_LOG_DIR"
trap 'rm -f "$EVO_SECTION_TMP"' EXIT
STALE_FLAG=0  # 0=clean, 1=stale detected → auto-surface at end

echo "# 分布式量化协作组 V6 日报 Drilldown — $(date +%Y-%m-%d)" > "$OUT"
echo "" >> "$OUT"
echo "**生成时间**: $(date -Iseconds)" >> "$OUT"
echo "**来源**: daily_report_v5_drilldown.sh v11 (V6 retained control-plane detail)" >> "$OUT"
PREV_REPORT=$(ls -1t "$REPORTS"/daily_report_*.md 2>> "$CRON_LOG_DIR/daily_report_prev_report.err" | grep -v "/daily_report_${DATE}" | head -1)
if [ -n "$PREV_REPORT" ]; then
    echo "**日报窗口**: 主窗口=过去24小时；副窗口=since_last_report($(basename "$PREV_REPORT"))；当前状态=as_of $(date -Iseconds)" >> "$OUT"
else
    echo "**日报窗口**: 主窗口=过去24小时；副窗口=since_last_report(FIRST_REPORT)；当前状态=as_of $(date -Iseconds)" >> "$OUT"
fi
ROOT_VERSION=$(python3 - <<'PYROOT'
import json
try:
    d=json.load(open('/opt/quant-fabric/00_root_seed/current_root_package.json', encoding='utf-8'))
    print(d.get('current_root_package_version') or d.get('version') or 'UNKNOWN')
except Exception:
    print('UNKNOWN')
PYROOT
)
echo "**当前主根包**: ${ROOT_VERSION}" >> "$OUT"
echo "**口径声明**: V7.0 资产角色以 multi_asset_factory_state_v7.json 的实时租约为准 | 本 drilldown 保留 BNB 研究深链 | 旧 BTC/ETH/spot/dry-run/canary 仅进入 COLD appendix" >> "$OUT"
echo "" >> "$OUT"

# === 0.0 BNB factory canonical state ===
$PY /opt/quant-fabric/10_scripts/evidence_index_bnb_min_backtest_absorber.py >> "$CRON_LOG_DIR/evidence_index_bnb_min_backtest_absorber.log" 2>&1 || echo "WARN: BNB min_backtest absorber failed" >> "$OUT"
$PY /opt/quant-fabric/10_scripts/bnb_factory_stage3.py >> "$CRON_LOG_DIR/bnb_factory_stage3.log" 2>&1 || echo "WARN: bnb_factory_stage3 failed" >> "$OUT"
$PY /opt/quant-fabric/10_scripts/bnb_factory_state_v2.py >> "$CRON_LOG_DIR/bnb_factory_state_v2.log" 2>&1 || echo "WARN: bnb_factory_state_v2 failed" >> "$OUT"

# CFB-023: refresh evolution ledgers before freshness_gate_v2 evaluates them.
# Preserve the generated markdown for section 9 so the organ writes only once.
if ! $PY "$ROOT/10_scripts/daily_evolution_organ.py" > "$EVO_SECTION_TMP" 2>> "$CRON_LOG_DIR/daily_evolution_organ.err"; then
    echo "WARN: daily_evolution_organ failed" >> "$OUT"
    : > "$EVO_SECTION_TMP"
fi

# === 0.1 Correction note injection (V7 2026-06-21) ===
CORRECTION_NOTE="$REPORTS/daily_report_correction_$(date +%Y%m%d).md"
if [ -f "$CORRECTION_NOTE" ]; then
    echo "## 口径校准（自消费 correction note）" >> "$OUT"
    echo "" >> "$OUT"
    echo "> 以下校准来自中枢自审计，已自动注入日报生成逻辑。" >> "$OUT"
    grep -E '(thin_positive|fee_erosion|verified fee|freshness_gate|ranking.*污染|correction_note|false.*prosperity|PROCESS_DEAD|STALE)' "$CORRECTION_NOTE" \
        | head -20 >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_correction.err" || true
    echo "" >> "$OUT"
fi

# === 0. Freshness gate — pre-write three-source check ===
$PY -c "
import json, os
from datetime import datetime, timezone

root='$ROOT'
now=datetime.now(timezone.utc)

def parse_ts(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace('Z','+00:00')).astimezone(timezone.utc)
    except Exception:
        return None

def latest_jsonl_ts(path, keys=('timestamp','created_at','updated_at','completed_at','absorbed_at')):
    ts=None
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8', errors='ignore') as f:
            lines=f.readlines()[-500:]
        for line in reversed(lines):
            try:
                d=json.loads(line.strip())
            except Exception:
                continue
            for key in keys:
                cand=parse_ts(d.get(key))
                if cand and (ts is None or cand>ts):
                    ts=cand
            if ts:
                break
    except Exception:
        return None
    return ts

def fmt(ts):
    return ts.strftime('%H:%M') if ts else 'missing'

def ok_mark(ts, max_age_min):
    if not ts:
        return '\u2717'
    age=(now-ts).total_seconds()/60
    return '\u2713' if age <= max_age_min else 'STALE'

latest_node_path=f'{root}/14_ledgers/latest_node_state.json'
latest_node_ts=None
if os.path.exists(latest_node_path):
    try:
        d=json.load(open(latest_node_path, encoding='utf-8'))
        latest_node_ts=parse_ts(d.get('updated_at') or d.get('generated_at') or d.get('timestamp'))
    except Exception:
        pass

tasks_ts=latest_jsonl_ts(f'{root}/14_ledgers/tasks.jsonl')
eq_ts=latest_jsonl_ts(f'{root}/14_ledgers/execution_quality_ledger.jsonl')

# V11 CFB-023: evolution ledger freshness — check last 'date' field, not timestamp
def latest_evo_date(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()[-50:]
        for line in reversed(lines):
            try:
                d = json.loads(line.strip())
                date_str = d.get('date', '')
                if date_str:
                    return datetime.strptime(date_str, '%Y-%m-%d').replace(tzinfo=timezone.utc)
            except Exception:
                continue
    except Exception:
        return None
    return None

evo_date_max_stale_hours = 36  # evolution ledger entries expected daily
evo_parts = []
for evo_name in ['daily_five_dimension_delta', 'daily_five_dimension_snapshot',
                 'profit_evolution_trace', 'self_growth_decision', 'worker_value_trace']:
    evo_path = f'{root}/14_ledgers/{evo_name}.jsonl'
    evo_dt = latest_evo_date(evo_path)
    if evo_dt:
        age_h = (now - evo_dt).total_seconds() / 3600
        mark = '\u2713' if age_h <= evo_date_max_stale_hours else 'STALE'
        evo_parts.append('%s(date=%s,%.0fh) %s' % (evo_name, evo_dt.strftime('%m-%d'), age_h, mark))
    else:
        evo_parts.append('%s(missing) \u2717' % evo_name)
evo_overall = '\u2713' if all('\u2713' in p and 'STALE' not in p for p in evo_parts) else '\u26a0\ufe0f'

parts=[
    'latest_node_state(%s) %s' % (fmt(latest_node_ts), ok_mark(latest_node_ts, 30)),
    'tasks.jsonl(%s) %s' % (fmt(tasks_ts), ok_mark(tasks_ts, 90)),
    'execution_quality_ledger(%s) %s' % (fmt(eq_ts), ok_mark(eq_ts, 180)),
]
overall='\u2713' if all(('\u2713' in p and 'STALE' not in p and '\u2717' not in p) for p in parts) else '\u26a0\ufe0f'
print('**freshness_gate_v2**: %s 三源对照 %s — %s | 自动脚本生成 | 无人工补写' % (now.strftime('%Y-%m-%dT%H:%MZ'), overall, ' / '.join(parts)))
print('**evo_ledger_freshness_v1** (CFB-023): %s — %s' % (evo_overall, ' / '.join(evo_parts)))
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_freshness_gate.err"
echo "" >> "$OUT"

# === 0.5 Append-only ledger integrity check (CFB-024) ===
echo "**ledger_integrity_v1** (CFB-024): " >> "$OUT"
$PY "$ROOT/10_scripts/append_only_guard.py" check 2>> "$CRON_LOG_DIR/append_only_guard.err" >> "$OUT" || echo "⚠️ integrity check failed — see append_only_violations.jsonl" >> "$OUT"
echo "" >> "$OUT"

# === 1. Canonical control plane ===
$PY "$ROOT/10_scripts/cron_operational_audit.py" \
    >> "$CRON_LOG_DIR/cron_operational_audit.log" \
    2>> "$CRON_LOG_DIR/cron_operational_audit.err" \
    || echo "WARN: cron operational audit failed" >> "$OUT"
$PY "$ROOT/10_scripts/bnb_capability_network_audit.py" \
    >> "$CRON_LOG_DIR/bnb_capability_network_audit.log" \
    2>> "$CRON_LOG_DIR/bnb_capability_network_audit.err" \
    || echo "WARN: BNB capability network audit failed" >> "$OUT"
$PY "$ROOT/10_scripts/rollback_integrity_audit.py" \
    >> "$CRON_LOG_DIR/rollback_integrity_audit.log" \
    2>> "$CRON_LOG_DIR/rollback_integrity_audit.err" \
    || echo "WARN: rollback integrity audit failed" >> "$OUT"
$PY "$ROOT/10_scripts/ledger_reader_audit.py" \
    >> "$CRON_LOG_DIR/ledger_reader_audit.log" \
    2>> "$CRON_LOG_DIR/ledger_reader_audit.err" \
    || echo "WARN: ledger reader audit failed" >> "$OUT"
$PY "$ROOT/10_scripts/task_lifecycle_closure_audit.py" \
    >> "$CRON_LOG_DIR/task_lifecycle_closure_audit.log" \
    2>> "$CRON_LOG_DIR/task_lifecycle_closure_audit.err" \
    || echo "WARN: task lifecycle closure audit failed" >> "$OUT"
$PY "$ROOT/10_scripts/daily_control_plane.py" \
    >> "$OUT" \
    2>> "$CRON_LOG_DIR/daily_control_plane.err" \
    || echo "WARN: daily control plane failed" >> "$OUT"
echo "" >> "$OUT"

# === 1.5 V2 auto-append: write calibrated scores to five_dimension_metrics_v2.jsonl ===
$PY -c "
import json, os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ROOT = '$ROOT'
V2_PATH = os.path.join(ROOT, '14_ledgers', 'five_dimension_metrics_v2.jsonl')
REPORT_PATH = '$OUT'
NOW = datetime.now(timezone.utc)
TODAY = NOW.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')

# Extract calibrated scores from the just-written report
scores = {}
try:
    with open(REPORT_PATH, encoding='utf-8') as f:
        text = f.read()
    # Parse five-dimension table: | 赚钱 | 3.5 | ...
    dims = {'profit': '赚钱', 'efficiency': '效率', 'stability': '稳定', 'evidence': '证据', 'evolution': '进化'}
    for key, cn in dims.items():
        import re
        m = re.search(r'\| ' + cn + r' \| ([0-9.]+) \|', text)
        if m:
            scores[key] = float(m.group(1))
except Exception as e:
    print(f'WARN: V2 append — failed to parse scores from report: {e}')
    exit(0)

if len(scores) != 5:
    print('WARN: V2 append — incomplete score extraction, skipping')
    exit(0)

# Read factory state for hard_gates and factory_level
factory = {}
try:
    fp = os.path.join(ROOT, '14_ledgers', 'bnb_factory_state.json')
    if os.path.exists(fp):
        d = json.load(open(fp, encoding='utf-8'))
        lg = d.get('level_gate', {})
        factory_level = lg.get('current_level', d.get('current_level', 'UNKNOWN'))
        hard_gates = {
            'verified_positive': d.get('verified_positive', lg.get('verified_positive', 0)),
            'forward_candidate': d.get('forward_candidate', lg.get('forward_candidate', 0)),
            'live_small': d.get('live_small_readiness', lg.get('live_small_readiness', 'NOT_READY')),
        }
except Exception:
    factory_level = 'UNKNOWN'
    hard_gates = {'verified_positive': 0, 'forward_candidate': 0, 'live_small': 'NOT_READY'}

# Idempotency guard: skip if today already has entry with same source
source = 'daily_report_evidence_calibrated_v2_stage3'
skip = False
try:
    if os.path.exists(V2_PATH):
        with open(V2_PATH, encoding='utf-8', errors='ignore') as f:
            for line in f:
                try:
                    d = json.loads(line.strip())
                    if d.get('date') == TODAY and d.get('source') == source:
                        skip = True
                        break
                except Exception:
                    continue
except Exception:
    pass

if skip:
    print(f'V2 append skipped — {TODAY} already present with source={source}')
    exit(0)

entry = {
    'event': 'five_dimension_metrics_v2',
    'date': TODAY,
    'generated_at': NOW.isoformat(),
    'source': source,
    'scores': scores,
    'factory_level': factory_level,
    'hard_gates': hard_gates,
    'asset': 'BNB/USDT:USDT',
    'report_path': os.path.basename(REPORT_PATH),
}
with open(V2_PATH, 'a', encoding='utf-8') as f:
    f.write(json.dumps(entry, ensure_ascii=False) + '\n')
print(f'V2 appended: {TODAY} scores={scores} source={source} factory_level={factory_level} hard_gates={hard_gates}')
" >> "$CRON_LOG_DIR/daily_report_v2_append.log" 2>> "$CRON_LOG_DIR/daily_report_v2_append.err" || true

# === 2. 当前运行拓扑 — read the current-state snapshot, never scan the heartbeat ledger ===
echo "## 当前运行拓扑" >> "$OUT"
$PY -c "
import json
from datetime import datetime, timezone

path='$ROOT/14_ledgers/latest_node_state.json'
try:
    workers=(json.load(open(path, encoding='utf-8')).get('workers') or {})
except Exception as exc:
    workers={}
    print('_latest_node_state read error: %s_' % type(exc).__name__)
for nid in ('local-01',):
    row=workers.get(nid) or {}
    seen=row.get('last_seen') or row.get('timestamp')
    age='unknown'
    heartbeat_ok=False
    if seen:
        try:
            stamp=datetime.fromisoformat(str(seen).replace('Z','+00:00'))
            age_seconds=max(0,(datetime.now(timezone.utc)-stamp).total_seconds())
            age='%.0fs' % age_seconds
            heartbeat_ok=age_seconds <= 300
        except Exception:
            age='invalid_timestamp'
    print('- **%s**: v=%s heartbeat_ok=%s age=%s task=%s cpu=%s%% disk=%sG' % (
        nid,
        row.get('worker_version','?'),
        heartbeat_ok,
        age,
        row.get('current_task') or 'idle',
        row.get('cpu_percent','?'),
        row.get('disk_free_gb','?')))
print('- **local-02**: retired_from_current_runtime_topology=true audit_history_only=true')
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_nodes.err"
echo "" >> "$OUT"

# === 3. BNB research lineage drilldown; current role comes from V7 state ===
echo "## BNB research lineage drilldown (BNB/USDT:USDT futures)" >> "$OUT"
$PY -c "
import json, os

hot_state_path='$ROOT/14_ledgers/asset_hot_lane_state.json'
hot_active = False
if os.path.exists(hot_state_path):
    try:
        hs = json.load(open(hot_state_path))
        hot_active = hs.get('active', False)
        print('- **HOT asset**: ACTIVE | %s | %s | %s' % (
            hs.get('pair','BNB/USDT:USDT'),
            hs.get('exchange','binanceusdm'),
            hs.get('trading_mode','futures')))
        print('- **Throttle / exclusive gate**: %s' % (
            'ACTIVE' if hot_active else 'CLEARED'))
    except Exception as e:
        print('- **HOT**: STATE_READ_ERROR')

lsl_path='$ROOT/14_ledgers/live_small_ledger.jsonl'
factory_path='$ROOT/14_ledgers/bnb_factory_state.json'
factory={}
if os.path.exists(factory_path):
    try:
        factory=json.load(open(factory_path))
    except Exception:
        factory={}
sched=factory.get('scheduler', {}) if isinstance(factory, dict) else {}
if sched:
    print('- **Live Small**: scope=BNB_HOT_RESEARCH | fee_pos_trades=0 | activated=False | verdict=%s' % sched.get('live_small_readiness', 'NOT_READY'))
elif os.path.exists(lsl_path):
    try:
        lines = open(lsl_path).readlines()
        for l in reversed(lines[-20:]):
            d = json.loads(l.strip())
            if d.get('event') == 'live_small_ledger_init':
                cr = d.get('current_readiness', {})
                print('- **Live Small**: scope=%s | fee_pos_trades=%d | activated=%s | verdict=%s' % (
                    cr.get('scope','BNB_HOT_RESEARCH'),
                    cr.get('dry_run_fee_positive_trades',0),
                    cr.get('scope_activated', False),
                    cr.get('verdict','NOT_READY')))
                break
    except Exception:
        print('- **Live Small**: PARSE_ERROR')
else:
    print('- **Live Small**: scope=BNB_HOT_RESEARCH | fee_pos_trades=0 | activated=False | verdict=NOT_READY')

print('')
print('### COLD: \u65e7 BTC Canary (FROZEN V5.0)')
old_db='/root/user_data/tradesv3.live.canary_L_futures_ptp_fixed.sqlite'
if os.path.exists(old_db):
    import sqlite3
    db=sqlite3.connect(old_db)
    ttl=db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
    clsd=db.execute('SELECT COUNT(*) FROM trades WHERE is_open=0').fetchone()[0]
    pnl=db.execute('SELECT COALESCE(SUM(CASE WHEN is_open=0 THEN close_profit_abs ELSE 0 END),0) FROM trades').fetchone()[0]
    db.close()
    print('- PTP_fixed BTC/USDT:USDT | %dt/%dc PnL=%.2f | FROZEN' % (ttl,clsd,pnl))
else:
    print('- DB cleaned')
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_hot_lane.err"
echo "" >> "$OUT"

if [ -f "$REPORTS/bnb_factory_state_latest.md" ]; then
    awk '
        /^### Five Dimension v2 \(0-10\)/ { skip=1; next }
        skip && /^### / { skip=0 }
        !skip { print }
    ' "$REPORTS/bnb_factory_state_latest.md" >> "$OUT"
    echo "" >> "$OUT"
fi

echo "### BNB 5m / 15m 同口径回测证据" >> "$OUT"
$PY -c "
import json
path='$ROOT/14_ledgers/execution_quality_ledger.jsonl'
source='evidence_index_bnb_min_backtest_absorber_v1'
latest={}
try:
    with open(path, encoding='utf-8', errors='ignore') as fh:
        lines=fh.readlines()[-2000:]
    for line in lines:
        try:
            row=json.loads(line)
        except Exception:
            continue
        if row.get('source') != source or row.get('pair') != 'BNB/USDT:USDT':
            continue
        tf=str(row.get('timeframe') or '')
        if tf not in ('5m','15m'):
            continue
        latest[tf]=row
except Exception as exc:
    print('_EQ_READ_ERROR: %s_' % type(exc).__name__)
print('| TF | Trades | Winrate | PnL USDT | Fee | Fee/PnL | PF | Drawdown | Exit reasons | Cost failure | Decision |')
print('|----|--------|---------|----------|-----|---------|----|----------|--------------|--------------|----------|')
for tf in ('5m','15m'):
    row=latest.get(tf)
    if not row:
        print('| %s | awaiting evidence | - | - | - | - | - | - | - | - | - |' % tf)
        continue
    exits=', '.join('%s:%s' % item for item in sorted((row.get('exit_reason_counts') or {}).items()))
    decision=row.get('promotion_decision', row.get('verdict', 'unknown'))
    if isinstance(decision, dict):
        decision=next((key for key in ('promote_candidate','demote_candidate','eliminate_candidate') if decision.get(key)), 'observe')
    print('| %s | %s | %s%% | %.4f | %s | %s | %s | %s | %s | %s | %s |' % (
        tf,
        row.get('total_trades', 0),
        row.get('winrate', 0),
        float(row.get('profit_total_abs') or 0),
        row.get('fee_estimate', 'N/A'),
        row.get('fee_to_profit_ratio', 'N/A'),
        row.get('profit_factor', 'N/A'),
        row.get('max_drawdown', 'N/A'),
        exits or 'unknown',
        row.get('cost_failure_reason', 'unknown'),
        decision,
    ))
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_bnb_multitf.err"
echo "" >> "$OUT"

if [ -f "$REPORTS/bnb_factory_stage3_latest.md" ]; then
    cat "$REPORTS/bnb_factory_stage3_latest.md" >> "$OUT"
    echo "" >> "$OUT"
fi

# === 3.1 Level 总裁决口径 (V8.1 CFB-021: 统一 Level 源为 level_gate_v2.json) ===
echo "## Level 总裁决口径" >> "$OUT"
$PY -c "
import json, os
lg_path = os.path.join('$ROOT', '14_ledgers/level_gate_v2.json')
if os.path.exists(lg_path):
    d = json.load(open(lg_path))
    cl = d.get('current_level', 'UNKNOWN')
    vp = d.get('verified_positive', '?')
    fc = d.get('forward_candidate', '?')
    ls = d.get('live_small_readiness', '?')
    ts = d.get('timestamp', 'N/A')
    print('- **总裁决Level**: %s (source: level_gate_v2.json @ %s)' % (cl, ts[:19] if ts != 'N/A' else ts))
    print('- **Hard Gates**: verified_positive=%s | forward_candidate=%s | live_small=%s' % (vp, fc, ls))
    for lv in d.get('levels', []):
        lname = lv.get('level', '')
        if lname in ('L4', 'L5', 'L6', 'L7', 'L8', 'L9'):
            comp = lv.get('completion', 0)
            passed = lv.get('passed', False)
            gap = lv.get('gap', '')
            mark = '✓' if passed else '✗ BLOCKED'
            if gap:
                mark += ' (%s)' % gap
            print('- **%s**: completion=%.2f %s %s' % (lname, comp, mark, lv.get('title', '')))
else:
    print('- LEVEL_GATE_UNAVAILABLE')
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_level_gate.err"
echo "" >> "$OUT"

# === 4. BNB Strategy Family Status ===
echo "## BNB \u7b56\u7565\u65cf\u72b6\u6001" >> "$OUT"

# V5.1: Absorb R4 staging into EQ ledger before reading ranking
$PY /opt/quant-fabric/09_configs/hermes/scripts/staging_to_eq_absorber.py >> "$CRON_LOG_DIR/staging_to_eq_absorber.log" 2>&1 || echo "WARN: staging_to_eq_absorber failed" >> "$OUT"
$PY /opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py >> /opt/quant-fabric/05_logs/cron/evidence_index_parameter_matrix_absorber.log 2>&1 || echo "WARN: evidence_index_parameter_matrix_absorber failed" >> "$OUT"

# === 4. BNB Strategy Family Status (v9 layered) ===
$PY /opt/quant-fabric/10_scripts/daily_report_v9_bnb_section.py >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_v9_bnb_section.err" || echo "WARN: daily_report_v9_bnb_section failed" >> "$OUT"
echo "" >> "$OUT"

# === 5. COLD summary only: audit details stay out of the HOT control report ===
echo "## COLD 审计摘要" >> "$OUT"
$PY -c "
import json, os
ranking_path='$ROOT/14_ledgers/strategy_pool_ranking.json'
count=0
if os.path.exists(ranking_path):
    try:
        r=json.load(open(ranking_path))
        count=sum(1 for e in r.get('rankings',[]) if e.get('pair','') not in ('BNB/USDT','BNB/USDT:USDT'))
    except Exception:
        count=-1
print('- 非 BNB COLD ranking 条目=%s；仅保留审计引用，不在 HOT 日报逐条展开。' % count)
print('- 详细恢复与清理证据：runtime_first_principles_prune_20260628.json / current_control_plane_20260628。')
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_cold_appendix.err"
echo "" >> "$OUT"

# === 6. BNB Risk / Funding / Mark ===
echo "## BNB Risk Snapshot" >> "$OUT"
$PY -c "
import json, os

factory_path='$ROOT/14_ledgers/bnb_factory_state.json'
if os.path.exists(factory_path):
    try:
        factory=json.load(open(factory_path))
        risk=factory.get('risk', {})
        print('- **Pair**: %s' % risk.get('pair','BNB/USDT:USDT'))
        print('- **Source**: %s' % risk.get('risk_source_status','RISK_SOURCE_UNAVAILABLE'))
        print('- **Funding Rate**: %s' % risk.get('funding_rate','RISK_SOURCE_UNAVAILABLE'))
        print('- **Mark Price**: %s' % risk.get('mark_price','RISK_SOURCE_UNAVAILABLE'))
        print('- **Open Interest**: %s' % risk.get('open_interest','RISK_SOURCE_UNAVAILABLE'))
        print('- **Slippage Est**: %s' % risk.get('slippage_estimate','RISK_SOURCE_UNAVAILABLE'))
        print('- **Slippage Source**: %s' % risk.get('slippage_source_status','RISK_SOURCE_UNAVAILABLE'))
        print('- **Orderbook Impact (bps @ 1000 USDT)**: %s' % risk.get('slippage_estimate_bps','RISK_SOURCE_UNAVAILABLE'))
        print('- **Liquidation Distance**: %s' % risk.get('liquidation_distance_pct','RISK_SOURCE_UNAVAILABLE'))
        print('- **Liquidation Source**: %s' % risk.get('liquidation_source_status','RISK_SOURCE_UNAVAILABLE'))
        raise SystemExit(0)
    except SystemExit:
        raise
    except Exception:
        pass

risk_path='$ROOT/14_ledgers/futures_risk_ledger.jsonl'
if os.path.exists(risk_path):
    try:
        lines=open(risk_path).readlines()
        latest=None
        for l in reversed(lines[-50:]):
            d=json.loads(l.strip())
            if d.get('pair','') in ('BNB/USDT:USDT','BNB/USDT'):
                latest=d
                break
        if latest:
            print('- **Pair**: %s' % latest.get('pair','BNB/USDT:USDT'))
            print('- **Funding Rate**: %s' % latest.get('funding_rate','?'))
            print('- **Mark Price**: %s' % latest.get('mark_price','?'))
            print('- **Open Interest**: %s' % latest.get('open_interest','?'))
            print('- **Slippage Est**: %s' % latest.get('slippage','?'))
        else:
            print('_BNB risk data not yet populated_')
    except Exception:
        print('_Risk ledger parse error_')
else:
    print('_Risk ledger not found_')
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_risk.err"
echo "" >> "$OUT"

# === 7. Alerts & Cron Health ===
echo "## \u544a\u8b66 & Cron\u5065\u5eb7" >> "$OUT"
$PY -c "
import json, os

fp_path='$ROOT/14_ledgers/failure_patterns.jsonl'
fp_count=0
if os.path.exists(fp_path):
    fp_count=sum(1 for _ in open(fp_path))

sa_path='$ROOT/14_ledgers/self_audit_actions.jsonl'
sa_count=0; sa_level25=0
if os.path.exists(sa_path):
    for l in open(sa_path):
        sa_count+=1
        if '2.5' in l: sa_level25+=1

rsa_path='$ROOT/14_ledgers/rule_self_audit.jsonl'
rsa_count=0; rsa_level25=0
if os.path.exists(rsa_path):
    for l in open(rsa_path):
        rsa_count+=1
        if '2.5' in l: rsa_level25+=1

da_path='$ROOT/14_ledgers/dry_run_lifecycle_absorption_manifest.jsonl'
da_count=0
if os.path.exists(da_path):
    da_count=sum(1 for _ in open(da_path))

ei_path='$ROOT/14_ledgers/evidence_index.jsonl'
ei_size=os.path.getsize(ei_path) if os.path.exists(ei_path) else 0

print('- Failure Patterns: %d \u6761' % fp_count)
print('- Self-Audit Actions: %d \u6761 (Level 2.5: %d)' % (sa_count, sa_level25))
print('- Rule Self-Audit: %d \u6761 (Level 2.5: %d)' % (rsa_count, rsa_level25))
print('- Ranking Absorber: %d \u5438\u6536\u8bb0\u5f55' % da_count)
print('- Evidence Index: active ledger %.2f MiB (exact row count intentionally omitted from hot report path)' % (ei_size/1024/1024))

" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_ledger_counts.err"
echo "" >> "$OUT"

# === 8. Next Natural Action ===
echo "## BNB Next Natural Action" >> "$OUT"
$PY -c "
import json
factory=json.load(open('$ROOT/14_ledgers/bnb_factory_state.json'))
rows=[]
with open('$ROOT/14_ledgers/structured_backtest_results.jsonl', errors='replace') as handle:
    for line in handle:
        if (
            'entry_quality_buy_signal_v1' not in line
            and 'entry_regime_adx_mtf_v1' not in line
        ):
            continue
        try: rows.append(json.loads(line))
        except Exception: pass
if rows:
    latest=max(rows, key=lambda row: str(row.get('absorbed_at') or row.get('timestamp') or ''))
    axis=latest.get('research_axis')
    if axis == 'entry_regime_adx_mtf_v1':
        effective=bool(latest.get('regime_filter_effective'))
        print('1. regime/ADX/多周期协频消费已证实=%s；按四步 control 对照裁决。' % effective)
        print('2. 不重复旧 buy_rsi 矩阵；仅在数据门、消费证明和非重叠窗口门通过后扩证。')
    else:
        effective=bool(latest.get('entry_parameter_effective'))
        print('1. entry-quality 参数消费已证实=%s；停止重复入口链验证。' % effective)
        print('2. 当前 entry 变体全部净负；下一轮只允许 regime/ADX/多周期协频 affected-slice，不做同参数盲重跑。')
else:
    print('1. 等待 entry-quality structured evidence；未入账前不扩实验。')
print('3. near_positive/verified_positive/forward_candidate 按 30-day fee 后净值硬门裁决。')
print('4. 仅当 verified_positive 与跨切片证据成立，才生成 forward dry-run gate。')
" >> "$OUT"
echo "" >> "$OUT"
echo "" >> "$OUT"
echo "---" >> "$OUT"
echo "*归口: V7.0 多资产租约由阿里云中枢 cloud-hub-01 / Hermes 自运营，明山只看异常与硬门*" >> "$OUT"
echo "*口径: 实时 HOT/WARM/COLD 以 V7 canonical state 为准；本文件仅展开 BNB 深链，主报展示三资产角色*" >> "$OUT"
$PY -c "
import json
from datetime import datetime, timezone
path='$ROOT/14_ledgers/latest_node_state.json'
try:
    state=json.load(open(path, encoding='utf-8'))
    workers=state.get('workers') or {}
    ages={}
    for node in ('local-01',):
        row=workers.get(node) or {}
        value=row.get('last_seen') or row.get('timestamp')
        if not value:
            ages[node]=None
            continue
        ts=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        ages[node]=max(0, (datetime.now(timezone.utc)-ts).total_seconds())
    known=[age for age in ages.values() if age is not None]
    status='OK' if len(known)==1 and max(known) <= 300 else 'DEGRADED'
    detail=' / '.join('%s=%s' % (node, 'unknown' if age is None else '%.0fs' % age) for node,age in ages.items())
    print('*证据新鲜度: %s (%s；local-02 audit_history_only)，由 latest_node_state 动态计算*' % (status, detail))
except Exception as exc:
    print('*证据新鲜度: UNKNOWN (%s)，需检查 latest_node_state*' % type(exc).__name__)
" >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_freshness.err"
echo "" >> "$OUT"

# === 9. Five-dimension evolution organ (CFB-023: restored from COLD reference) ===
# The organ already refreshed the five ledgers before freshness_gate_v2.
# Render its cached markdown here without writing duplicate ledger rows.
cat "$EVO_SECTION_TMP" >> "$OUT"
echo "" >> "$OUT"

echo "Daily report written to $OUT"

# === 10. V5: Auto-surface — 检测 staleness 并自动入账 failure_patterns ===
$PY -c "
import json, os
from datetime import datetime, timezone

now=datetime.now(timezone.utc).isoformat()
stale_items=[]

stale_file='/tmp/daily_report_stale_ranking'
if os.path.exists(stale_file):
    with open(stale_file) as f:
        for line in f:
            if 'ranking_stale_hours' in line:
                stale_items.append('ranking:%s' % line.strip())
    os.remove(stale_file)

hb_path='$ROOT/14_ledgers/heartbeats.jsonl'
if os.path.exists(hb_path):
    lines=open(hb_path).readlines()
    latest={}
    for l in lines:
        try:
            d=json.loads(l.strip())
            nid=d.get('node_id','')
            ts=d.get('timestamp','')
            if nid and ts:
                if nid not in latest or ts > latest[nid]['timestamp']:
                    latest[nid]=d
        except Exception:
            pass
    for nid,w in latest.items():
        try:
            hb_ts=datetime.fromisoformat(w['timestamp'].replace('Z','+00:00'))
            age_min=(datetime.now(timezone.utc)-hb_ts).total_seconds()/60
            if age_min > 30:
                stale_items.append('heartbeat:%s_stale_%.0fm' % (nid, age_min))
        except Exception:
            pass

if stale_items:
    fp_entry={
        'event':'failure_pattern_observed',
        'pattern_id':'daily_report_stale_data_auto_detected',
        'pattern':'日报V8自动检测到%d处数据过期' % len(stale_items),
        'severity':'MEDIUM',
        'observed_at':now,
        'source':'daily_report_v8_auto_surface',
        'details':{'stale_items': stale_items},
        'auto_action':'已在日报中标注STALE'
    }
    fp_path='$ROOT/14_ledgers/failure_patterns.jsonl'
    with open(fp_path,'a') as f:
        f.write(json.dumps(fp_entry, ensure_ascii=False)+'\n')
    
    sa_entry={
        'event':'self_audit_action',
        'action_id':'daily-report-v8-auto-stale-detection-%s' % datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S'),
        'action_type':'daily_report_auto_stale_detection',
        'trigger':'V8 freshness gate自动检测',
        'verdict':'%d处数据过期，已在日报中标注STALE' % len(stale_items),
        'level':'A1',
        'stale_items':stale_items,
        'timestamp':now
    }
    sa_path='$ROOT/14_ledgers/self_audit_actions.jsonl'
    with open(sa_path,'a') as f:
        f.write(json.dumps(sa_entry, ensure_ascii=False)+'\n')
    
    print('V8 auto-surface: %d stale items detected -> failure_patterns + self_audit_actions written' % len(stale_items))
else:
    # CFB-023: also check evolution ledger freshness
    evo_stale = False
    from datetime import timedelta
    for evo_name in ['daily_five_dimension_delta', 'daily_five_dimension_snapshot',
                     'profit_evolution_trace', 'self_growth_decision', 'worker_value_trace']:
        evo_path = os.path.join('$ROOT', '14_ledgers', evo_name + '.jsonl')
        if os.path.exists(evo_path):
            try:
                with open(evo_path, encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()[-10:]
                last_date = None
                for line in reversed(lines):
                    try:
                        d = json.loads(line.strip())
                        last_date = d.get('date', '')
                        if last_date:
                            break
                    except Exception:
                        continue
                if last_date:
                    date_dt = datetime.strptime(last_date, '%Y-%m-%d').replace(tzinfo=timezone.utc)
                    age_h = (datetime.now(timezone.utc) - date_dt).total_seconds() / 3600
                    if age_h > 36:
                        stale_items.append('evo:%s(last=%s,%.0fh_old)' % (evo_name, last_date, age_h))
                        evo_stale = True
            except Exception:
                pass
    if evo_stale:
        print('V8 auto-surface: all original sources fresh, but evolution ledger stale -> writing failure_patterns')
        fp_entry={
            'event':'failure_pattern_observed',
            'pattern_id':'evolution_ledger_stale_CFB023',
            'pattern':'进化账本%d处陈旧(last>36h)' % len([s for s in stale_items if s.startswith('evo:')]),
            'severity':'MEDIUM',
            'observed_at':now,
            'source':'daily_report_v8_evo_check_CFB023',
            'details':{'stale_items': stale_items},
            'auto_action':'已在freshness_gate_v2标注STALE'
        }
        fp_path='$ROOT/14_ledgers/failure_patterns.jsonl'
        with open(fp_path,'a') as f:
            f.write(json.dumps(fp_entry, ensure_ascii=False)+'\n')
        sa_entry={
            'event':'self_audit_action',
            'action_id':'evo-ledger-stale-cfb023-%s' % datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S'),
            'action_type':'evolution_ledger_stale_detection',
            'trigger':'CFB-023 evolution ledger freshness gate',
            'verdict':'%d个进化账本陈旧' % len([s for s in stale_items if s.startswith('evo:')]),
            'level':'A1',
            'stale_items':stale_items,
            'timestamp':now
        }
        sa_path='$ROOT/14_ledgers/self_audit_actions.jsonl'
        with open(sa_path,'a') as f:
            f.write(json.dumps(sa_entry, ensure_ascii=False)+'\n')
    else:
        print('V8 auto-surface: all data sources fresh, no staleness detected')
" 2>> "$CRON_LOG_DIR/daily_report_auto_surface.err"

# === 11. Output report to stdout for no_agent cron delivery ===
cat "$OUT"
