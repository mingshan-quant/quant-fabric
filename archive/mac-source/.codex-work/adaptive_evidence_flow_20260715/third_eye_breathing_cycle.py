#!/usr/bin/env python3
"""Third Eye Breathing Cycle — updates all market perception organs every 30min.
Called by hub_cognitive_observer after observation + bridge."""
# LEDGER_READER_MODE: bounded_tail

import hashlib
import json, sqlite3, os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
LEDGER = ROOT / '14_ledgers'
now = datetime.now(timezone.utc)
now_iso = now.isoformat()
STATE_HEARTBEAT_SECONDS = 6 * 3600


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
        f.flush(); os.fsync(f.fileno())

def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f'.tmp.{os.getpid()}')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write('\n')
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

def tail_jsonl(path: Path, max_bytes=32 * 1024 * 1024):
    if not path.exists():
        return []
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open('rb') as handle:
        handle.seek(start)
        if start:
            handle.readline()
        data = handle.read()
    rows = []
    for raw in data.splitlines():
        try:
            value = json.loads(raw)
        except Exception:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows

def stable_hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()

def parse_iso(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)

def append_state_change_or_heartbeat(path: Path, entry: dict, previous: dict | None):
    fingerprint = str(entry.get('state_fingerprint') or '')
    previous_fingerprint = str((previous or {}).get('state_fingerprint') or '')
    previous_ts = parse_iso((previous or {}).get('timestamp'))
    heartbeat_due = not previous_ts or (now - previous_ts).total_seconds() >= STATE_HEARTBEAT_SECONDS
    if fingerprint != previous_fingerprint:
        reason = 'state_change'
    elif heartbeat_due:
        reason = 'six_hour_heartbeat'
    else:
        return False, 'unchanged_skip'
    entry['append_reason'] = reason
    append_jsonl(path, entry)
    return True, reason

def parse_db_time(value):
    if not value:
        return None
    text = str(value).replace('T', ' ')[:26]
    for fmt in ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return None

def compute_density_snapshot():
    dbs = [
        ('HBS_dry','/root/user_data/tradesv3.dryrun.cloudhub_hbs.sqlite'),
        ('PTP_fixed_dry','/root/user_data/tradesv3.dryrun.cloudhub_ptp_fixed.sqlite'),
        ('PTP_fixed_live_canary_L','/root/user_data/tradesv3.live.canary_L_futures_ptp_fixed.sqlite'),
    ]
    now_dt = datetime.now(timezone.utc)
    signals_24h = 0
    signals_72h = 0
    open_positions = 0
    decayed_score = 0.0
    db_errors = []
    recent_trades = []
    for label, db_path in dbs:
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            rows = c.execute('SELECT id, pair, open_date, close_date, is_open, exit_reason FROM trades ORDER BY open_date DESC LIMIT 200').fetchall()
            conn.close()
            for row in rows:
                opened_at = parse_db_time(row['open_date'])
                if opened_at is None:
                    continue
                age_hours = max(0.0, (now_dt - opened_at).total_seconds() / 3600.0)
                if age_hours <= 24:
                    signals_24h += 1
                if age_hours <= 72:
                    signals_72h += 1
                    decayed_score += 0.5 ** (age_hours / 24.0)
                if int(row['is_open'] or 0) == 1:
                    open_positions += 1
                recent_trades.append({'bot': label, 'trade_id': row['id'], 'pair': row['pair'], 'open_date': row['open_date'], 'age_hours': round(age_hours, 2), 'is_open': row['is_open'], 'exit_reason': row['exit_reason']})
        except Exception as exc:
            db_errors.append({'bot': label, 'db_path': db_path, 'error': repr(exc)})
    density_v1_24h = min(100, round(signals_24h / 24 * 500))
    density_v2_raw = min(100, round(decayed_score / 24 * 500))
    open_position_floor = 15 if open_positions else 0
    density_v2 = max(open_position_floor, density_v2_raw)
    window_artifact_guard = bool(density_v1_24h == 0 and density_v2 > 0)
    return {
        'density_score': density_v2,
        'density_v1_24h_binary': density_v1_24h,
        'density_v2_decay72_open_floor': density_v2,
        'density_v2_raw': density_v2_raw,
        'density_formula_version': 'v2_decay72_open_floor_20260602',
        'density_formula_v1': 'min(100, round(signals_24h / 24 * 500))',
        'density_formula_v2': 'max(open_position_floor, min(100, round(sum(0.5 ** (age_hours/24) for trades<=72h) / 24 * 500)))',
        'signals_24h': signals_24h,
        'signals_72h': signals_72h,
        'open_positions': open_positions,
        'open_position_floor': open_position_floor,
        'decayed_signal_score_72h': round(decayed_score, 4),
        'window_artifact_guard': window_artifact_guard,
        'db_errors': db_errors,
        'recent_trades_sample': recent_trades[:12],
    }


def classify_market_regime(snapshot):
    """Return a conservative, evidence-linked regime classification.

    This is intentionally rule-first and low authority.  It does not create
    trading permission; it only keeps opportunity_density from emitting null
    state/regime fields.
    """
    density = int(snapshot.get('density_score') or 0)
    signals_24h = int(snapshot.get('signals_24h') or 0)
    signals_72h = int(snapshot.get('signals_72h') or 0)
    open_positions = int(snapshot.get('open_positions') or 0)
    db_errors = snapshot.get('db_errors') or []
    if db_errors:
        return {
            'state': 'UNKNOWN_WITH_REASON',
            'regime': 'unknown_db_error',
            'confidence': 0.2,
            'reason': 'density DB query produced errors',
        }
    if density <= 20 and signals_24h == 0 and open_positions > 0:
        return {
            'state': 'OBSERVE_WAIT',
            'regime': 'low_opportunity_open_position_floor',
            'confidence': 0.62,
            'reason': 'no 24h signals; 72h/open-position floor keeps density above zero',
        }
    if density <= 40:
        return {
            'state': 'WAIT_RESEARCH',
            'regime': 'low_opportunity',
            'confidence': 0.68,
            'reason': 'density below research threshold',
        }
    if density <= 60:
        return {
            'state': 'RESEARCH_VALIDATE',
            'regime': 'moderate_opportunity',
            'confidence': 0.64,
            'reason': 'density supports research/validation but not live gate',
        }
    if density <= 80:
        return {
            'state': 'VALIDATE_DRY_RUN',
            'regime': 'elevated_opportunity',
            'confidence': 0.6,
            'reason': 'density elevated; requires strategy evidence before dry-run/live_small',
        }
    return {
        'state': 'TRADABLE_EVIDENCE_REQUIRED',
        'regime': 'high_opportunity',
        'confidence': 0.58,
        'reason': 'density high; still gated by strategy/live_small evidence',
    }


def update_opportunity_density():
    """Update density ledger from live dry-run DB with v1/v2 self-auditing."""
    snapshot = compute_density_snapshot()
    density = snapshot['density_score']
    regime = classify_market_regime(snapshot)
    stable_state = {
        'density_score': density,
        'density_v1_24h_binary': snapshot['density_v1_24h_binary'],
        'density_v2_raw': snapshot['density_v2_raw'],
        'density_formula_version': snapshot['density_formula_version'],
        'signals_24h': snapshot['signals_24h'],
        'signals_72h': snapshot['signals_72h'],
        'open_positions': snapshot['open_positions'],
        'window_artifact_guard': snapshot['window_artifact_guard'],
        'state': regime['state'],
        'regime': regime['regime'],
        'best_action': 'WAIT' if density <= 40 else 'RESEARCH' if density <= 60 else 'SCALE' if density <= 80 else 'TRADABLE',
    }
    entry = {
        'event': 'opportunity_density_snapshot',
        'timestamp': now_iso,
        'sequence': 'auto',
        'state_fingerprint': stable_hash(stable_state),
        'tradable': density > 60,
        'regime_confidence': regime['confidence'],
        'regime_reason': regime['reason'],
        'evidence_path': str(LEDGER / 'opportunity_density_ledger.jsonl'),
        'evidence_sources': [
            '/root/user_data/tradesv3.dryrun.cloudhub_hbs.sqlite',
            '/root/user_data/tradesv3.dryrun.cloudhub_ptp_fixed.sqlite',
            '/root/user_data/tradesv3.live.canary_L_futures_ptp_fixed.sqlite',
        ],
        **snapshot,
        **stable_state,
    }
    density_path = LEDGER / 'opportunity_density_ledger.jsonl'
    previous_rows = tail_jsonl(density_path, max_bytes=512 * 1024)
    previous = previous_rows[-1] if previous_rows else {}
    appended, append_reason = append_state_change_or_heartbeat(
        density_path, entry, previous
    )

    scheduler_path = LEDGER / 'strategy_scheduler.json'
    sched = {}
    if scheduler_path.exists():
        try:
            with open(scheduler_path, encoding='utf-8') as f:
                sched = json.load(f)
        except Exception:
            sched = {}
        scheduler_state = {
            'density_score': density,
            'density_v1_24h_binary': snapshot['density_v1_24h_binary'],
            'density_formula_version': snapshot['density_formula_version'],
            'current_regime': regime['regime'],
            'market_state': regime['state'],
            'regime_confidence': regime['confidence'],
            'regime_state_fingerprint': entry['state_fingerprint'],
        }
        scheduler_changed = any(sched.get(key) != value for key, value in scheduler_state.items())
        if scheduler_changed:
            sched.update(scheduler_state)
            sched['regime_evidence_path'] = str(density_path)
            if isinstance(sched.get('schedule'), dict):
                sched['schedule']['note'] = f"Density {density}/100; state={regime['state']}; regime={regime['regime']}; action={entry['best_action']}. Evidence: opportunity_density_ledger."
            sched['timestamp'] = now_iso
            atomic_write_json(scheduler_path, sched)

    previous_comparable = bool(previous)
    density_changed = previous_comparable and any(
        previous.get(key) != entry.get(key)
        for key in ('density_score', 'state', 'regime', 'density_formula_version')
    )
    window_guard_transition = bool(
        snapshot.get('window_artifact_guard')
        and not previous.get('window_artifact_guard')
    )
    ranking_refresh_needed = density_changed or window_guard_transition

    if ranking_refresh_needed and sched:
        sched['ranking_refresh_needed'] = True
        sched['ranking_refresh_reason'] = (
            'window_artifact_guard_transition'
            if window_guard_transition
            else 'opportunity_density_state_change'
        )
        atomic_write_json(scheduler_path, sched)

    if window_guard_transition:
        append_jsonl(LEDGER / 'rule_self_audit.jsonl', {
            'event': 'rule_self_audit',
            'timestamp': now_iso,
            'rule_id': 'R004_density_formula_sentinel',
            'status': 'guarded_window_boundary_artifact',
            'old_formula_density': snapshot['density_v1_24h_binary'],
            'new_formula_density': density,
            'signals_72h': snapshot['signals_72h'],
            'open_positions': snapshot['open_positions'],
            'action': 'use v2 decay72/open-position-floor while preserving v1 in ledger for audit',
            'state_fingerprint': entry['state_fingerprint'],
        })
    entry['write_result'] = append_reason
    return density

def update_execution_quality():
    """Scan dry-run + live canary DBs for new closed trades. Write to execution_quality_ledger + live_canary_ledger."""
    eq_dbs = [
        ('PTP_fixed_dry', '/root/user_data/tradesv3.dryrun.cloudhub_ptp_fixed.sqlite', 'dry_run'),
        ('PTP_fixed_live_canary_L', '/root/user_data/tradesv3.live.canary_L_futures_ptp_fixed.sqlite', 'live_canary_L_futures'),
    ]
    for label, db_path, source_type in eq_dbs:
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute("SELECT id, pair, open_date, close_date, open_rate, close_rate, close_profit_abs, fee_open_cost+fee_close_cost FROM trades WHERE is_open=0 ORDER BY id DESC LIMIT 10")
            trades = c.fetchall()
            conn.close()
            
            for t in trades:
                tid, pair, od, cd, opr, cpr, pnl, fee = t
                if pnl is None: continue
                fee_ratio = round(fee / (abs(pnl) + fee + 0.001), 2)
                entry = {
                    'event': 'execution_quality_snapshot', 'timestamp': now_iso,
                    'source': source_type, 'bot': label, 'trade_id': tid, 'pair': pair,
                    'open_date': od, 'close_date': cd,
                    'open_rate': opr, 'close_rate': cpr,
                    'pnl': round(pnl,4), 'fee': round(fee,4) if fee else 0,
                    'fee_ratio': fee_ratio,
                    'fee_erosion': fee_ratio > 0.3,
                    'slippage_note': 'real_fill' if source_type.startswith('live') else 'dry_run_estimate',
                    'verdict': 'FEE_EROSION' if fee_ratio > 0.5 else 'NEGATIVE' if pnl < 0 else 'POSITIVE'
                }
                # Dedup by trade_id within execution_quality_ledger
                eq_path = LEDGER / 'execution_quality_ledger.jsonl'
                already = False
                if eq_path.exists():
                    with open(eq_path) as f:
                        for line in f:
                            try:
                                if json.loads(line.strip()).get('trade_id') == tid:
                                    already = True; break
                            except: pass
                if not already:
                    append_jsonl(eq_path, entry)
                # For live canary trades, also write to dedicated live_canary_ledger
                if source_type.startswith('live_canary'):
                    lc_path = LEDGER / 'live_canary_ledger.jsonl'
                    lc_already = False
                    if lc_path.exists():
                        with open(lc_path) as f:
                            for line in f:
                                try:
                                    if json.loads(line.strip()).get('trade_id') == tid:
                                        lc_already = True; break
                                except: pass
                    if not lc_already:
                        lc_entry = dict(entry)
                        lc_entry['event'] = 'live_canary_trade_closed'
                        lc_entry['canary_tier'] = 'L_futures'
                        lc_entry['strategy'] = 'QuantFabricSampleStrategy_PTP_fixed'
                        lc_entry['live_db_path'] = db_path
                        append_jsonl(lc_path, lc_entry)
        except: pass

def cognitive_compute_routing_check():
    """Check if any conditions require model escalation (Flash or Pro).
    V2 (2026-06-15): Added FreqAI milestone, QFMatrix stall, fee drought, five-dim split gates."""
    router_path = LEDGER / "cognitive_compute_router.json"
    if not router_path.exists():
        return {"escalation": "none", "reason": "router not loaded"}
    
    with open(router_path) as f: router = json.load(f)
    
    checks = []
    
    # Check if Pro escalation needed
    # 1. Live_small readiness approaching
    scheduler_path = LEDGER / "strategy_scheduler.json"
    if scheduler_path.exists():
        with open(scheduler_path) as f: sched = json.load(f)
        ptp_trades = sched.get('dry_run_trades', {}).get('PTP_fixed', 0)
        if ptp_trades >= 15:
            checks.append({"escalation": "Pro", "reason": f"PTP_fixed approaching 20-trade gate ({ptp_trades}/20)", "action": "prepare_live_small_readiness_assessment", "profit_relevance": 4})
    
    # 2. Regime shift detected
    density_path = LEDGER / "opportunity_density_ledger.jsonl"
    if density_path.exists():
        with open(density_path) as f:
            for line in f: pass
            last_den = json.loads(line.strip())
        if last_den.get('density_score', 0) > 70:
            checks.append({"escalation": "Pro", "reason": f"Density spike to {last_den['density_score']}/100", "action": "regime_shift_assessment", "profit_relevance": 4})
    
    # 3. New failure pattern (unknown)
    fp_path = LEDGER / "failure_patterns.jsonl"
    if fp_path.exists():
        with open(fp_path) as f:
            for line in f: pass
            last_fp = json.loads(line.strip())
        if 'unknown' in last_fp.get('pattern_name', '').lower():
            checks.append({"escalation": "Flash", "reason": "New unknown failure pattern", "action": "classify_new_pattern", "profit_relevance": 3})
    
    # ── V2: 新增4个赚钱证据路由门 ──
    
    # 4. FreqAI first_prediction milestone OR repeated FreqAI backtest failure
    pool_path = LEDGER / "strategy_pool_ranking.json"
    results_path = LEDGER / "results.jsonl"
    freqai_first_pred = False
    freqai_failed_count = 0
    freqai_capability_verified = False
    
    if pool_path.exists():
        try:
            ranking = json.load(open(pool_path)).get('rankings', [])
            for r in ranking:
                s = r.get('strategy', '')
                v = str(r.get('verdict', '')).upper()
                if 'FreqAI' in s or 'freqai' in s.lower():
                    if 'PREDICTION' in v or 'TRADING' in v:
                        freqai_first_pred = True
        except: pass
    
    if results_path.exists():
        try:
            now_dt = datetime.now(timezone.utc)
            from datetime import timedelta
            cutoff = now_dt - timedelta(hours=48)
            for d in tail_jsonl(results_path, max_bytes=64 * 1024 * 1024):
                if d.get('status') == 'failed':
                    st = d.get('summary', '')
                    if 'freqai' in st.lower() or 'FreqAI' in str(d.get('task_id', '')).lower():
                        ts = d.get('timestamp', '')
                        if ts:
                            t = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                            if t >= cutoff:
                                freqai_failed_count += 1
        except: pass
    
    if freqai_first_pred:
        checks.append({"escalation": "Pro", "reason": "FreqAI first_prediction=true milestone reached", "action": "assess_freqai_readiness_for_live_or_dry_run_expansion", "profit_relevance": 5, "trigger": "FreqAI_first_prediction_milestone"})
    elif freqai_failed_count >= 3:
        checks.append({"escalation": "Pro", "reason": f"FreqAI backtest failed {freqai_failed_count}x in 48h — repeated failure blockade", "action": "diagnose_freqai_root_cause", "profit_relevance": 5, "trigger": "FreqAI_repeated_backtest_failure"})
    
    # 5. QFMatrix 0t awaiting evidence stall (>72h since any evidence)
    qfmatrix_stalled_hours = None
    evidence_index_path = LEDGER / "evidence_index.jsonl"
    if evidence_index_path.exists():
        try:
            last_evidence_ts = None
            for d in tail_jsonl(evidence_index_path):
                if 'QFMatrix' in str(d.get('strategy', '')) or 'QFMatrix' in str(d.get('task_id', '')):
                    ts = d.get('timestamp', '') or d.get('generated_at', '')
                    if ts:
                        t = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                        if last_evidence_ts is None or t > last_evidence_ts:
                            last_evidence_ts = t
            if last_evidence_ts is None:
                # Fallback: check ranking for QFMatrix
                if pool_path.exists():
                    ranking2 = json.load(open(pool_path)).get('rankings', [])
                    for r in ranking2:
                        if 'QFMatrix' in r.get('strategy', ''):
                            if r.get('closed_trades', 0) == 0:
                                qfmatrix_stalled_hours = 999  # effectively stalled indefinitely
                            break
            elif last_evidence_ts:
                qfmatrix_stalled_hours = (datetime.now(timezone.utc) - last_evidence_ts).total_seconds() / 3600
        except: pass
    
    if qfmatrix_stalled_hours and qfmatrix_stalled_hours > 72:
        checks.append({"escalation": "Pro", "reason": f"QFMatrix 0t awaiting evidence stalled for {qfmatrix_stalled_hours:.0f}h", "action": "diagnose_qfmatrix_evidence_blockade", "profit_relevance": 4, "trigger": "QFMatrix_evidence_stall"})
    
    # 6. Fee-positive strategy drought (持续为0 的检测)
    fee_positive_days = None
    eq_path = LEDGER / "execution_quality_ledger.jsonl"
    if eq_path.exists() and pool_path.exists():
        try:
            # Check ranking for fee_positive_count
            ranking3 = json.load(open(pool_path)).get('rankings', [])
            fee_pos = 0
            for r in ranking3:
                p = float(r.get('net_pnl', 0) or 0)
                t = r.get('closed_trades', 0) or 0
                is_stopped = r.get('historical_reference') or r.get('stopped_session_marked')
                v = str(r.get('verdict', '')).upper()
                if p > 0 and t > 0 and not is_stopped and 'TRAINING' not in v:
                    fee_pos += 1
            if fee_pos == 0:
                # Check how long this has been the case via self_growth_decision
                growth_path = LEDGER / "self_growth_decision.jsonl"
                drought_start_ts = None
                if growth_path.exists():
                    with open(growth_path) as f:
                        for line in f:
                            try:
                                d = json.loads(line.strip())
                                if d.get('event') == 'self_growth_decision':
                                    promoted = d.get('strategy_promoted', [])
                                    if not promoted:
                                        ts = d.get('generated_at', '')
                                        if ts:
                                            t = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                                            drought_start_ts = t
                            except: pass
                if drought_start_ts:
                    fee_positive_days = (datetime.now(timezone.utc) - drought_start_ts).total_seconds() / 86400
        except: pass
    
    if fee_positive_days and fee_positive_days >= 7:
        checks.append({"escalation": "Pro", "reason": f"Fee后净正策略数=0已持续≥{fee_positive_days:.0f}天 — 赚钱停滞系统裁决", "action": "systemic_profit_drought_diagnosis", "profit_relevance": 5, "trigger": "fee_positive_strategy_drought"})
    
    # 7. Five-dimension caliber split detection
    fivem_path = LEDGER / "five_dimension_metrics.jsonl"
    if fivem_path.exists():
        try:
            sources = {}
            with open(fivem_path) as f:
                for line in f:
                    try:
                        d = json.loads(line.strip())
                        src = d.get('source', '')
                        ts = d.get('generated_at', '')
                        if not src or not ts: continue
                        date_key = ts[:10]  # YYYY-MM-DD
                        if date_key not in sources or ts > sources[date_key][0]:
                            sources[date_key] = (ts, src, d.get('scores', {}))
                    except: pass
            # Check if today has both calibrated and daemon entries with diverging scores
            today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            all_sources_today = set()
            for dk, (ts, src, sc) in sources.items():
                if dk == today_str:
                    all_sources_today.add(src)
            if 'daily_report_evidence_calibrated' in all_sources_today and 'self_operating_daemon_snapshot_layer' in all_sources_today:
                cal_scores = None
                dae_scores = None
                for dk, (ts, src, sc) in sources.items():
                    if dk == today_str:
                        if 'evidence_calibrated' in src:
                            cal_scores = sc
                        elif 'snapshot_layer' in src:
                            dae_scores = sc
                if cal_scores and dae_scores:
                    if abs(float(cal_scores.get('profit', 0)) - float(dae_scores.get('profit', 0))) > 1.0:
                        checks.append({"escalation": "Pro", "reason": "Five-dimension caliber split detected (calibrated vs daemon profit delta > 1.0)", "action": "resolve_five_dim_source_of_truth", "profit_relevance": 3, "trigger": "five_dimension_caliber_split"})
        except: pass
    
    # Default: no model needed
    if not checks:
        checks.append({"escalation": "none", "reason": "all rule-based checks passed, no model needed this cycle", "profit_relevance": 0})
    
    # This function routes cognition but does not call a model.  Record a
    # change-only decision with zero actual cost instead of manufacturing
    # model-usage rows and spend every 30 minutes.
    hypothetical_cost = 0.0 if checks[0]["escalation"] == "none" else (0.003 if checks[0]["escalation"] == "Flash" else 0.03)
    decision_state = {
        'route': checks[0]['escalation'],
        'reason': checks[0].get('reason', ''),
        'action': checks[0].get('action', ''),
        'trigger_gate': checks[0].get('trigger', ''),
    }
    decision_fingerprint = stable_hash(decision_state)
    usage_note = {
        "event": "model_route_decision",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": os.environ.get("QF_MODEL_SESSION_ID") or f"third_eye_breathing_cycle:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "organ": "third_eye_breathing_cycle",
        "router": "cognitive_compute_routing_check",
        "route": checks[0]["escalation"],
        "escalation": checks[0]["escalation"],
        "reason": checks[0].get("reason", ""),
        "action": checks[0].get("action", ""),
        "trigger_gate": checks[0].get("trigger", ""),
        "decision_fingerprint": decision_fingerprint,
        "state_fingerprint": decision_fingerprint,
        "model_call_executed": False,
        "rules_avoided_model_call": checks[0]["escalation"] == "none",
        # V2: model_money_binding fields
        "profit_relevance": checks[0].get("profit_relevance", 0),
        "estimated_cost_rmb": 0.0,
        "hypothetical_route_cost_rmb": hypothetical_cost,
        "赚钱_impact_potential": "0=no_impact | 1=indirect | 2=direct_profit_path" if checks[0]["escalation"] == "Pro" else "0=no_impact"
    }
    model_log_path = LEDGER / "model_usage_log.jsonl"
    previous_decisions = [
        row for row in tail_jsonl(model_log_path, max_bytes=512 * 1024)
        if row.get('organ') == 'third_eye_breathing_cycle'
    ]
    previous_decision = previous_decisions[-1] if previous_decisions else {}
    append_state_change_or_heartbeat(model_log_path, usage_note, {
        **previous_decision,
        'state_fingerprint': previous_decision.get('decision_fingerprint'),
    })
    
    return checks[0]

if __name__ == '__main__':
    density = update_opportunity_density()
    update_execution_quality()
    result = cognitive_compute_routing_check()
    # === LEARNING LOOP ===
    cycle_counter_path = LEDGER / "breathing_cycle_counter.json"
    cycle = 1
    if cycle_counter_path.exists():
        with open(cycle_counter_path) as f: cycle = json.load(f).get('count', 0) + 1
    with open(cycle_counter_path, 'w') as f: json.dump({'count': cycle, 'last': now_iso}, f)
    
    # Every 5 cycles, check degradation candidates
    if cycle % 5 == 0:
        tree_path = LEDGER / "cognitive_compute_router_learning_tree.json"
        if tree_path.exists():
            with open(tree_path) as f: tree = json.load(f)
            degraded = 0
            for item in tree.get('degradation_candidates', {}).get('pro_to_flash', []):
                if item.get('decision', '').startswith('DEGRADE'):
                    degraded += 1
            for item in tree.get('degradation_candidates', {}).get('flash_to_rule', []):
                if item.get('decision', '').startswith('CODIFY') or item.get('decision', '').startswith('ALREADY'):
                    degraded += 1
            print(f'LEARNING_CYCLE: cycle={cycle} degradations_found={degraded}')
    
    # === SENTINEL AUDIT: cold-check hot-path rules ===
    if cycle % 10 == 0:
        density_path = LEDGER / "opportunity_density_ledger.jsonl"
        if density_path.exists():
            expected = compute_density_snapshot()
            last_density = None
            try:
                with open(density_path, encoding='utf-8') as f:
                    for line in f:
                        if line.strip():
                            last_density = json.loads(line.strip())
            except Exception as exc:
                append_jsonl(LEDGER / 'rule_self_audit.jsonl', {
                    'event': 'rule_self_audit', 'timestamp': now_iso,
                    'rule_id': 'R004_density_formula_sentinel',
                    'status': 'density_ledger_read_error', 'error': repr(exc),
                })
            if last_density:
                drift = abs(float(last_density.get('density_score', 0)) - float(expected['density_score']))
                window_cliff = bool(last_density.get('density_v1_24h_binary', expected['density_v1_24h_binary']) == 0 and expected['density_score'] > 0)
                db_error = bool(expected.get('db_errors'))
                if drift > 20 or window_cliff or db_error:
                    append_jsonl(LEDGER / 'rule_self_audit.jsonl', {
                        'event': 'rule_self_audit', 'timestamp': now_iso,
                        'rule_id': 'R004_density_formula_sentinel',
                        'status': 'attention' if db_error else 'ok_guarded',
                        'drift': drift,
                        'last_density': last_density.get('density_score'),
                        'expected_density': expected['density_score'],
                        'density_v1_24h_binary': expected['density_v1_24h_binary'],
                        'signals_24h': expected['signals_24h'],
                        'signals_72h': expected['signals_72h'],
                        'open_positions': expected['open_positions'],
                        'db_errors': expected.get('db_errors'),
                        'window_artifact_guard': expected.get('window_artifact_guard'),
                    })
                    print(f'SENTINEL: density audit density={expected["density_score"]} v1={expected["density_v1_24h_binary"]} signals72={expected["signals_72h"]} open={expected["open_positions"]}')
    
    if cycle % 20 == 0:
        # Check fee erosion rule + handler map
        eq_path = LEDGER / "execution_quality_ledger.jsonl"
        if eq_path.exists():
            fee_flags = 0
            with open(eq_path) as f:
                for line in f:
                    try:
                        if json.loads(line.strip()).get('fee_erosion'): fee_flags += 1
                    except: pass
            if fee_flags > 0:
                print(f'SENTINEL: {fee_flags} fee_erosion flags in execution_quality → monitor')
    
    if cycle % 30 == 0:
        # Full cold audit: memory dedup + cold_archive
        mem_path = LEDGER / "incremental_backtest_memory.json"
        pool_path = LEDGER / "strategy_pool.jsonl"
        if mem_path.exists():
            with open(mem_path) as f: mem = json.load(f)
            active_strategies = set()
            with open(pool_path) as f:
                for line in f:
                    try:
                        d = json.loads(line.strip())
                        if 'COLD_ARCHIVED' not in str(d.get('status','')):
                            active_strategies.add(d.get('strategy_name',''))
                    except: pass
            print(f'SENTINEL cycle={cycle}: memory={len(mem.get("entries",[]))} combos, active_strategies={len(active_strategies)}, density={density}/100')
    
    print(
        f'THIRD_EYE_BREATHING: density={density}/100 '
        f'model_route_recommendation={result["escalation"]} '
        f'model_call_executed=false cycle={cycle}'
    )
