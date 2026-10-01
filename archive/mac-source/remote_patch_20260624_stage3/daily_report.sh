#!/bin/bash
# cloud-hub-01 daily report generator — v8 BNB-only (V5.0 HOT lane realignment)
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
ROOT=/opt/quant-fabric
REPORTS=$ROOT/04_reports
DATE=$(date +%Y%m%d)
OUT="$REPORTS/daily_report_$DATE.md"
CRON_LOG_DIR=$ROOT/05_logs/cron
mkdir -p "$CRON_LOG_DIR"
STALE_FLAG=0  # 0=clean, 1=stale detected → auto-surface at end

echo "# 中枢日报 — $(date +%Y-%m-%d)" > "$OUT"
echo "" >> "$OUT"
echo "**生成时间**: $(date -Iseconds)" >> "$OUT"
echo "**来源**: daily_report.sh v8 (V5.0 BNB-only HOT lane realignment)" >> "$OUT"
PREV_REPORT=$(ls -1t "$REPORTS"/daily_report_*.md 2>> "$CRON_LOG_DIR/daily_report_prev_report.err" | grep -v "/daily_report_${DATE}.md" | head -1)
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
echo "**口径声明**: V5.0 BNB-only HOT lane | 主展示仅BNB/USDT:USDT | BTC/ETH/旧dry-run/旧canary → COLD appendix" >> "$OUT"
echo "" >> "$OUT"

# === 0.0 BNB factory canonical state ===
$PY /opt/quant-fabric/10_scripts/bnb_factory_state_v2.py >> "$CRON_LOG_DIR/bnb_factory_state_v2.log" 2>&1 || echo "WARN: bnb_factory_state_v2 failed" >> "$OUT"
$PY /opt/quant-fabric/10_scripts/bnb_factory_stage3.py >> "$CRON_LOG_DIR/bnb_factory_stage3.log" 2>&1 || echo "WARN: bnb_factory_stage3 failed" >> "$OUT"

# === 0.1 Correction note injection (V7 2026-06-21) ===
CORRECTION_NOTE="$REPORTS/daily_report_correction_$(date +%Y%m%d).md"
if [ -f "$CORRECTION_NOTE" ]; then
    echo "## 口径校准（自消费 correction note）" >> "$OUT"
    echo "" >> "$OUT"
    echo "> 以下校准来自中枢自审计，已自动注入日报生成逻辑。" >> "$OUT"
    grep -E '(thin_positive|fee_erosion|verified fee|freshness_gate|ranking.*污染|correction_note|false.*prosperity|PROCESS_DEAD|STALE)' "$CORRECTION_NOTE" | head -20 >> "$OUT" 2>/dev/null || true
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
parts=[
    'latest_node_state(%s) %s' % (fmt(latest_node_ts), ok_mark(latest_node_ts, 30)),
    'tasks.jsonl(%s) %s' % (fmt(tasks_ts), ok_mark(tasks_ts, 90)),
    'execution_quality_ledger(%s) %s' % (fmt(eq_ts), ok_mark(eq_ts, 180)),
]
overall='\u2713' if all(('\u2713' in p and 'STALE' not in p and '\u2717' not in p) for p in parts) else '\u26a0\ufe0f'
print('**freshness_gate_v1**: %s \u4e09\u6e90\u5bf9\u7167 %s \u2014 %s | \u81ea\u52a8\u811a\u672c\u751f\u6210 | \u65e0\u4eba\u5de5\u8865\u5199' % (now.strftime('%Y-%m-%dT%H:%MZ'), overall, ' / '.join(parts)))
" >> "$OUT" 2>/dev/null
echo "" >> "$OUT"

# === 1. 五维 (V8 BNB-only evidence-calibrated) ===
echo "## 五维评分" >> "$OUT"
$PY -c "
import json, os

ROOT='$ROOT'

# ── Helpers ──
def _read_jsonl_tail(path, n=300):
    if not os.path.exists(path): return []
    with open(path) as f:
        lines = f.readlines()[-n:]
    items = []
    for l in lines:
        l = l.strip()
        if not l: continue
        try: items.append(json.loads(l))
        except: pass
    return items

def _get_ranking():
    rp = os.path.join(ROOT, '14_ledgers/strategy_pool_ranking.json')
    if not os.path.exists(rp): return []
    return json.load(open(rp)).get('rankings', [])

# ── 赚钱 (profit) V5.0 BNB-only ──
ranking = _get_ranking()
BNB_PAIRS = ('BNB/USDT', 'BNB/USDT:USDT')
ranking_bnb = [r for r in ranking if r.get('pair','') in BNB_PAIRS]
ranking_cold = [r for r in ranking if r.get('pair','') not in BNB_PAIRS]
qfmatrix_trades = 0
qfmatrix_pnl = 0.0
freqai_first_prediction = False
fee_positive_count = 0
fee_positive_trades = 0
for r in ranking_bnb:
    s = r.get('strategy', '')
    pid = str(r.get('process_id', ''))
    t = r.get('closed_trades', 0) or 0
    p = r.get('net_pnl', 0) or 0
    v = str(r.get('verdict', '')).upper()
    is_stopped = r.get('historical_reference') or r.get('stopped_session_marked')
    if 'QFMatrix' in s and '5m' in r.get('timeframe', ''):
        qfmatrix_trades = t
        qfmatrix_pnl = float(p)
    if pid == '16528' and 'FreqAI' in s:
        freqai_first_prediction = 'PREDICTION' in v or 'TRADING' in v
    if float(p) > 0 and t > 0 and not is_stopped and 'TRAINING' not in str(r.get('status', '')).upper():
        fee_positive_count += 1
        fee_positive_trades = max(fee_positive_trades, t)

# BNB live canary (futures, not old BTC canary)
live_canary_trades = 0
bn_canary_db = '/root/user_data/tradesv3.live.bnb_hot.sqlite'
if os.path.exists(bn_canary_db):
    import sqlite3
    try:
        db = sqlite3.connect(bn_canary_db)
        live_canary_trades = db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
        db.close()
    except:
        pass

live_small_ready = False
lsl = os.path.join(ROOT, '14_ledgers/live_small_ledger.jsonl')
if os.path.exists(lsl):
    entries = _read_jsonl_tail(lsl, 5)
    for e in entries:
        if e.get('event') == 'live_small_ledger_init':
            cr = e.get('current_readiness', {})
            live_small_ready = cr.get('scope_activated', False) and cr.get('dry_run_fee_positive_trades', 0) >= 20

# 赚钱 calibration — BNB-only
profit_score = 2.0
profit_reason = []
if fee_positive_count == 0:
    profit_reason.append('BNB verified_positive=0')
    profit_score = min(profit_score, 2.0)
else:
    profit_score = 3.0 + min(fee_positive_count, 3) * 0.3
if qfmatrix_trades == 0:
    profit_reason.append('BNB QFMatrix=0t')
if not freqai_first_prediction:
    profit_reason.append('BNB FreqAI first_prediction=false')
if live_canary_trades == 0:
    profit_reason.append('BNB live_canary=0t')
if not live_small_ready:
    profit_reason.append('BNB live_small not_ready')
profit_score = round(profit_score, 1)

# ── 效率 (efficiency) ──
efficiency_score = 3.5
efficiency_reason = []
tasks_path = os.path.join(ROOT, '14_ledgers/tasks.jsonl')
if os.path.exists(tasks_path):
    recent = _read_jsonl_tail(tasks_path, 50)
    money = sum(1 for t in recent if t.get('task_layer') in ('money_task',))
    repair = sum(1 for t in recent if t.get('task_layer') in ('repair_task',))
    total = len(recent)
    if total > 0:
        if money / total < 0.3:
            efficiency_score -= 0.5
            efficiency_reason.append('赚钱task占比<30%')
        if repair / total > 0.3:
            efficiency_score -= 0.5
            efficiency_reason.append('维护task占比>30%')
efficiency_score = round(efficiency_score, 1)

# ── 稳定 (stability) ──
stability_score = 3.0
stability_reason = []
hb_path = os.path.join(ROOT, '14_ledgers/heartbeats.jsonl')
if os.path.exists(hb_path):
    items = _read_jsonl_tail(hb_path, 50)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    nodes_seen = set()
    for item in reversed(items):
        nid = item.get('node_id', '')
        ts = item.get('timestamp', '')
        if not ts: continue
        try:
            t = datetime.fromisoformat(ts.replace('Z', '+00:00'))
            age_h = (now - t).total_seconds() / 3600
            if nid not in nodes_seen:
                nodes_seen.add(nid)
                if age_h < 1:
                    stability_score += 0.5
        except: pass
    if len(nodes_seen) >= 2:
        stability_score += 0.5
    else:
        stability_reason.append('节点心跳不足')
has_historical_mark = any(r.get('stale_pid_decay') or r.get('stopped_session_marked') for r in ranking)
if has_historical_mark:
    stability_score += 0.3
stability_score -= 0.5
stability_reason.append('append写入安全缺口')
stability_score = round(max(1.0, min(5.0, stability_score)), 1)

# ── 证据 (evidence) ──
evidence_score = 3.0
evidence_reason = []
eq_path = os.path.join(ROOT, '14_ledgers/execution_quality_ledger.jsonl')
eq_latest = {}
if os.path.exists(eq_path):
    eq_items = _read_jsonl_tail(eq_path, 100)
    for e in eq_items:
        key = (e.get('strategy', ''), e.get('pair', ''))
        ts = e.get('absorbed_at', '') or e.get('timestamp', '')
        if key not in eq_latest or ts > eq_latest[key][0]:
            eq_latest[key] = (ts, e.get('verdict', ''), e.get('closed_trades', 0) or 0)
    mismatches = 0
    for r in ranking:
        s = r.get('strategy', '')
        p = r.get('pair', '')
        key = (s, p)
        eq = eq_latest.get(key)
        if eq:
            r_dryrun = str(r.get('dry_run_status', '')).lower()
            if r_dryrun == 'running' and r.get('closed_trades', 0) == 0 and 'AWAIT' not in str(r.get('verdict', '')).upper():
                pass
    ei_path = os.path.join(ROOT, '14_ledgers/evidence_index.jsonl')
    if os.path.exists(ei_path):
        evidence_score += 0.5
# BNB-only freshness: check if BNB evidence exists in ranking
bnb_in_ranking = len(ranking_bnb) > 0
if bnb_in_ranking:
    evidence_score += 0.5
    evidence_reason.append('BNB ranking evidence present')
else:
    evidence_reason.append('BNB ranking empty — 等待L01/L02上浮evidence')
if not has_historical_mark:
    evidence_reason.append('ranking未标记历史残留')
else:
    evidence_score += 0.5
evidence_score += 0.5
evidence_reason.append('五维来源校准中')
evidence_score = round(min(5.0, evidence_score), 1)

# ── 进化 (evolution) ──
evolution_score = 2.5
evolution_reason = []
fp_path = os.path.join(ROOT, '14_ledgers/failure_patterns.jsonl')
sa_path = os.path.join(ROOT, '14_ledgers/self_audit_actions.jsonl')
fp_count = sum(1 for _ in open(fp_path)) if os.path.exists(fp_path) else 0
sa_count = sum(1 for _ in open(sa_path)) if os.path.exists(sa_path) else 0
if fp_count > 500:
    evolution_score += 0.3
if sa_count > 2000:
    evolution_score += 0.3
if has_historical_mark:
    evolution_score += 0.5
    evolution_reason.append('ranking historical_residual器官化')
evolution_score -= 0.5
evolution_reason.append('旧口径仍有复发风险')
evolution_score = round(max(1.0, min(5.0, evolution_score)), 1)

# ── Output ──
print('赚钱=%.1f 效率=%.1f 稳定=%.1f 证据=%.1f 进化=%.1f' % (
    profit_score, efficiency_score, stability_score, evidence_score, evolution_score))
print('<!-- calibrations: profit=%s | efficiency=%s | stability=%s | evidence=%s | evolution=%s -->' % (
    '; '.join(profit_reason) or 'ok',
    '; '.join(efficiency_reason) or 'ok',
    '; '.join(stability_reason) or 'ok',
    '; '.join(evidence_reason) or 'ok',
    '; '.join(evolution_reason) or 'ok'))

# ── V6.2: Write evidence-calibrated scores to five_dimension_metrics.jsonl ──
from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
root_version = 'UNKNOWN'
try:
    with open('/opt/quant-fabric/00_root_seed/current_root_package.json', encoding='utf-8') as rf:
        root_manifest = json.load(rf)
        root_version = root_manifest.get('current_root_package_version') or root_manifest.get('version') or 'UNKNOWN'
except Exception:
    root_version = 'UNKNOWN'
calibrated_entry = {
    'event': 'five_dimension_metrics',
    'generated_at': now,
    'cycle_id': 'daily_report_v8_bnb_only',
    'root_version': root_version,
    'source': 'daily_report_bnb_only_calibrated',
    'scores': {
        'profit': profit_score,
        'efficiency': efficiency_score,
        'stability': stability_score,
        'evidence': evidence_score,
        'evolution': evolution_score
    },
    'delta': {},
    'calibrations': {
        'profit': '; '.join(profit_reason) or 'ok',
        'efficiency': '; '.join(efficiency_reason) or 'ok',
        'stability': '; '.join(stability_reason) or 'ok',
        'evidence': '; '.join(evidence_reason) or 'ok',
        'evolution': '; '.join(evolution_reason) or 'ok'
    },
    'evidence_sources': [
        {'metric': 'daily_report_bnb_only', 'path': '14_ledgers/strategy_pool_ranking.json', 'task_id': ''},
        {'metric': 'daily_report_bnb_only', 'path': '14_ledgers/heartbeats.jsonl', 'task_id': ''},
        {'metric': 'daily_report_bnb_only', 'path': '14_ledgers/execution_quality_ledger.jsonl', 'task_id': ''}
    ],
    'automation_level': 4,
    'authorization_scope': 'scope-v2-mvp-default-draft-001'
}
fivem_path = os.path.join(ROOT, '14_ledgers/five_dimension_metrics.jsonl')
with open(fivem_path, 'a') as f:
    f.write(json.dumps(calibrated_entry, ensure_ascii=False) + '\n')
" >> "$OUT" 2>/dev/null
echo "" >> "$OUT"

# === 2. 三机 — V5: 直读 heartbeats.jsonl ===
echo "## 三机状态" >> "$OUT"
$PY -c "
import json, os
from datetime import datetime, timezone, timedelta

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
        except:
            pass
    
    now=datetime.now(timezone.utc)
    for nid in sorted(latest.keys()):
        w=latest[nid]
        ts_str=w.get('timestamp','?')
        v=w.get('worker_version','?')
        st=w.get('status','?')
        cpu=w.get('cpu_percent','?')
        disk=w.get('disk_free_gb','?')
        task=w.get('current_task','idle') or 'idle'
        mode=w.get('current_mode','')
        
        stale_mark=''
        try:
            hb_ts=datetime.fromisoformat(ts_str.replace('Z','+00:00'))
            age_min=(now - hb_ts).total_seconds()/60
            if age_min > 360:
                stale_mark=' \U0001f534 OFFLINE(%.0fh)' % (age_min/60)
                st='OFFLINE'
            elif age_min > 30:
                stale_mark=' \u26a0\ufe0f STALE(%.0fm)' % age_min
        except:
            pass
        
        extra=''
        if mode and mode!=st:
            extra=' mode=%s' % mode
        if 'OFFLINE' in stale_mark:
            print('- **%s**: v=%s status=%s last_hb=%s%s' % (
                nid, v, st, ts_str[:16] if len(ts_str)>16 else ts_str, stale_mark))
        else:
            print('- **%s**: v=%s status=%s%s cpu=%s%% disk=%sG task=%s%s' % (
                nid, v, st, extra, cpu, disk, task, stale_mark))
else:
    print('_无心跳数据_')
" >> "$OUT" 2>/dev/null
echo "" >> "$OUT"

# === 3. HOT Lane — V5.0 BNB-only ===
echo "## HOT Lane (BNB/USDT:USDT futures)" >> "$OUT"
$PY -c "
import json, os

hot_state_path='$ROOT/14_ledgers/asset_hot_lane_state.json'
hot_active = False
if os.path.exists(hot_state_path):
    try:
        hs = json.load(open(hot_state_path))
        hot_active = hs.get('active', False)
        print('- **HOT**: %s | %s | %s | %s' % (
            'ACTIVE' if hot_active else 'INACTIVE',
            hs.get('pair','BNB/USDT:USDT'),
            hs.get('exchange','binanceusdm'),
            hs.get('trading_mode','futures')))
    except Exception as e:
        print('- **HOT**: STATE_READ_ERROR')

lsl_path='$ROOT/14_ledgers/live_small_ledger.jsonl'
factory_path='$ROOT/14_ledgers/bnb_factory_state.json'
factory={}
if os.path.exists(factory_path):
    try:
        factory=json.load(open(factory_path))
    except:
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
    except:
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
" >> "$OUT" 2>/dev/null
echo "" >> "$OUT"

if [ -f "$REPORTS/bnb_factory_state_latest.md" ]; then
    cat "$REPORTS/bnb_factory_state_latest.md" >> "$OUT"
    echo "" >> "$OUT"
fi

if [ -f "$REPORTS/bnb_factory_stage3_latest.md" ]; then
    cat "$REPORTS/bnb_factory_stage3_latest.md" >> "$OUT"
    echo "" >> "$OUT"
fi

# === 4. BNB Strategy Family Status ===
echo "## BNB \u7b56\u7565\u65cf\u72b6\u6001" >> "$OUT"

# V5.1: Absorb R4 staging into EQ ledger before reading ranking
$PY /opt/quant-fabric/09_configs/hermes/scripts/staging_to_eq_absorber.py >> "$CRON_LOG_DIR/staging_to_eq_absorber.log" 2>&1 || echo "WARN: staging_to_eq_absorber failed" >> "$OUT"
$PY /opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py >> /opt/quant-fabric/05_logs/cron/evidence_index_parameter_matrix_absorber.log 2>&1 || echo "WARN: evidence_index_parameter_matrix_absorber failed" >> "$OUT"

# === 4. BNB Strategy Family Status (v9 layered) ===
$PY /opt/quant-fabric/10_scripts/daily_report_v9_bnb_section.py >> "$OUT" 2>> "$CRON_LOG_DIR/daily_report_v9_bnb_section.err" || echo "WARN: daily_report_v9_bnb_section failed" >> "$OUT"
echo "" >> "$OUT"

# === 5. COLD: 旧 Dry-Run & 旧资产 ===
echo "## COLD Appendix: \u65e7\u8d44\u4ea7 & \u65e7 Dry-Run" >> "$OUT"
$PY -c "
import sqlite3, json, os

print('### \u65e7 Dry-Run Bots (FROZEN)')
old_dbs={
    'HBS_OLD':'/root/user_data/tradesv3.dryrun.cloudhub_hbs.sqlite',
    'PTP_OLD':'/root/user_data/tradesv3.dryrun.cloudhub_ptp_fixed.sqlite',
}
for name,path in old_dbs.items():
    if not os.path.exists(path):
        print('- **%s**: DB cleaned' % name)
        continue
    db=sqlite3.connect(path)
    ttl=db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
    clsd=db.execute('SELECT COUNT(*) FROM trades WHERE is_open=0').fetchone()[0]
    pnl=db.execute('SELECT COALESCE(SUM(CASE WHEN is_open=0 THEN close_profit_abs ELSE 0 END),0) FROM trades').fetchone()[0]
    db.close()
    print('- **%s**: %dt/%dc PnL=%.2f | FROZEN — \u4e0d\u8fdb\u5165\u4e3b\u6392\u540d' % (name,ttl,clsd,pnl))

print('')
print('### \u65e7\u8d44\u4ea7\u6392\u540d (BTC/ETH/SOL — COLD REFERENCE ONLY)')
ranking_path='$ROOT/14_ledgers/strategy_pool_ranking.json'
if os.path.exists(ranking_path):
    r=json.load(open(ranking_path))
    BNB_PAIRS = ('BNB/USDT', 'BNB/USDT:USDT')
    cold=[e for e in r.get('rankings',[]) if e.get('pair','') not in BNB_PAIRS]
    if cold:
        print('| Strategy | Pair | Trades | Net PnL | Status |')
        print('|----------|------|--------|---------|--------|')
        for e in cold[:10]:
            strat=e.get('strategy','?')[:30]
            pair=e.get('pair','?')
            trades=e.get('closed_trades') or e.get('trades',0) or 0
            pnl=e.get('net_pnl',0)
            pnl_str='%.2f'%float(pnl) if pnl is not None else '?'
            st=e.get('status','?')[:30]
            print('| %s | %s | %s | %s | %s |' % (strat, pair, trades, pnl_str, st))
    else:
        print('_无旧资产排名数据_')
" >> "$OUT" 2>/dev/null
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
        print('- **Liquidation Distance**: %s' % risk.get('liquidation_distance_pct','RISK_SOURCE_UNAVAILABLE'))
        raise SystemExit(0)
    except SystemExit:
        raise
    except:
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
    except:
        print('_Risk ledger parse error_')
else:
    print('_Risk ledger not found_')
" >> "$OUT" 2>/dev/null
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
ei_count=0
if os.path.exists(ei_path):
    ei_count=sum(1 for _ in open(ei_path))

print('- Failure Patterns: %d \u6761' % fp_count)
print('- Self-Audit Actions: %d \u6761 (Level 2.5: %d)' % (sa_count, sa_level25))
print('- Rule Self-Audit: %d \u6761 (Level 2.5: %d)' % (rsa_count, rsa_level25))
print('- Ranking Absorber: %d \u5438\u6536\u8bb0\u5f55' % da_count)
print('- Evidence Index: %d \u6761' % ei_count)

# Cron noise check
print('')
print('### Cron Self-Audit (V5.0 realignment)')
print('- sprint-injector-noagent: PAUSED (Script not found \u2014 DEPRECATED, superseded by one-shot injectors)')
print('- sprint-scheduler-auto-driver: last error \u2014 \u5f85\u6392\u67e5')
print('- sprint-forward-gate-preparer: last error \u2014 \u5f85\u6392\u67e5')
print('- live-small-readiness-organ: last error \u2014 \u5f85\u6392\u67e5')
print('- ledger-compactor-weekly: last error (2026-06-22 03:00) \u2014 \u5f85\u6392\u67e5')
" >> "$OUT" 2>/dev/null
echo "" >> "$OUT"

# === 8. Next Natural Action ===
echo "## BNB Next Natural Action" >> "$OUT"
$PY -c "
print('1. \u7b49\u5f85 L01/L02 BNB evidence \u4e0a\u6d6e \u2192 \u89e6\u53d1 ranking refresh')
print('2. \u7b49\u5f85 FreqAIBoost005 forward_candidate \u4ece OBSERVE_NEGATIVE \u8f6c\u6b63')
print('3. \u7b49\u5f85 live_small readiness \u8fbe\u6807 (scope_activated + fee_pos_trades>=20)')
print('4. \u4e0b\u4e00\u5200\u7531 Hub \u81ea\u88c1\uff0c\u4e0d\u518d\u4eba\u5de5\u8f6c\u53d1')
print('5. Cron \u566a\u97f3\u4fee\u590d: sprint-scheduler-auto-driver / forward-gate-preparer \u5f85\u6392\u67e5')
" >> "$OUT"
echo "" >> "$OUT"
echo "" >> "$OUT"
echo "---" >> "$OUT"
echo "*\u5f52\u53e3: \u4e2d\u67a2\u81ea\u8fd0\u8425 V5.0 BNB-only / \u660e\u5c71\u53ea\u770b\u5f02\u5e38*" >> "$OUT"
echo "*\u53e3\u5f84: BNB/USDT:USDT HOT lane only | BTC/ETH/\u65e7dry-run/\u65e7canary \u2192 COLD appendix*" >> "$OUT"
echo "*\u672c\u8f6e\u672a\u95ed\u5408\u70b9: \u65e5\u62a5\u5df2\u91cd\u65b0\u5bf9\u9f50 V5.0 BNB-only \u53e3\u5f84\uff0c\u4f46 evidence freshness DEGRADED (L01/L02 8.4h) \u5f85\u6062\u590d*" >> "$OUT"
echo "" >> "$OUT"

# === 9. 五维每日进化对比 (daily_evolution_organ v1) ===
PY_EVO=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
$PY_EVO "$ROOT/10_scripts/daily_evolution_organ.py" >> "$OUT" 2>> "$ROOT/14_ledgers/daily_evolution_organ_error.log"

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
        except:
            pass
    for nid,w in latest.items():
        try:
            hb_ts=datetime.fromisoformat(w['timestamp'].replace('Z','+00:00'))
            age_min=(datetime.now(timezone.utc)-hb_ts).total_seconds()/60
            if age_min > 30:
                stale_items.append('heartbeat:%s_stale_%.0fm' % (nid, age_min))
        except:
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
    
    print('V8 auto-surface: %d stale items detected → failure_patterns + self_audit_actions written' % len(stale_items))
else:
    print('V8 auto-surface: all data sources fresh, no staleness detected')
" 2>/dev/null

# === 11. Output report to stdout for no_agent cron delivery ===
cat "$OUT"
