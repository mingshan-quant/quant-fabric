#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""Ranking post-processing gate — runs after absorber regenerates ranking.
Applies: net_negative_gate, historical_decay, active_boost.
This script is idempotent — safe to run repeatedly."""

import json, os
from datetime import datetime, timezone

RANKING_PATH = os.environ.get('QF_RANKING_PATH', '/opt/quant-fabric/14_ledgers/strategy_pool_ranking.json')
MIRROR_RANKING_PATH = os.environ.get('QF_MIRROR_RANKING_PATH', '/opt/quant-fabric/14_ledgers/pools/strategy_pool_ranking.json')
PUBLIC_RANKING_PATH = os.environ.get('QF_PUBLIC_RANKING_PATH', '/opt/quant-fabric/pools/strategy_pool_ranking.json')
EXTRA_RANKING_PATHS = [
    p.strip()
    for p in os.environ.get('QF_EXTRA_RANKING_PATHS', '').split(':')
    if p.strip()
]
POOL_PATH = os.environ.get('QF_POOL_PATH', '/opt/quant-fabric/14_ledgers/strategy_pool.jsonl')
FAILURE_PATTERNS_PATH = os.environ.get('QF_FAILURE_PATTERNS_PATH', '/opt/quant-fabric/14_ledgers/failure_patterns.jsonl')
EXECUTION_QUALITY_PATH = os.environ.get('QF_EXECUTION_QUALITY_PATH', '/opt/quant-fabric/14_ledgers/execution_quality_ledger.jsonl')

FREQAI_STALE_PID = '16528'
FREQAI_STALE_STRATEGY = 'FreqAIBoost005Strategy'
FREQAI_STALE_PAIR = 'BNB/USDT'
FREQAI_CORRECTED_STATUS = 'FREQAI_CANARY_SUCCESS_CLASS_DETECTION_GAP'
FREQAI_CORRECTED_VERDICT = 'VALID_RESEARCH_EVIDENCE_PID16528_STALE_CLEARED'
POST_GATE_VERSION = 'unified_v3_stale_active_evidence_20260628'
ACTIVE_EVIDENCE_MAX_AGE_HOURS = 48


def ranking_output_paths():
    """All reader-facing ranking copies must receive the post-gated ranking.

    Historically the absorber wrote /opt/quant-fabric/pools and
    /opt/quant-fabric/14_ledgers/pools, while the gate wrote only the canonical
    ledger path plus one mirror.  This left dashboard/observer readers seeing
    pre-gate stale PID / 0-trade entries.  Keep the list explicit and
    de-duplicated.
    """
    out = []
    for path in [RANKING_PATH, MIRROR_RANKING_PATH, PUBLIC_RANKING_PATH, *EXTRA_RANKING_PATHS]:
        if path and path not in out:
            out.append(path)
    return out


def write_json_atomic(path, payload):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f'{path}.tmp.{os.getpid()}'
    with open(tmp, 'w') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, path)

def get_pool_trades(strategy_name):
    """Cross-reference strategy_pool for max trades count."""
    max_tr = 0
    if not os.path.exists(POOL_PATH):
        return 0
    with open(POOL_PATH) as f:
        for line in f:
            try:
                d = json.loads(line.strip())
                if strategy_name in str(d.get('strategy', '')):
                    tr = d.get('trades', 0) or 0
                    if tr > max_tr:
                        max_tr = tr
            except:
                pass
    return max_tr


def detect_pid_lineage_conflicts(ranking):
    """Read EQ ledger and detect PID lineage conflicts in ranking entries.
    
    For each ranking entry with positive closed_trades from absorber:
    - Check if EQ shows those trades from a DIFFERENT PID (old PID → new PID mismatch)
    - Check if EQ scheduler_strategy ≠ ranking strategy name (field mapping bug)
    - If conflict found → zero out trades/pnl, mark status/verdict, set hub_correction.
    
    Returns list of corrections applied.
    """
    if not os.path.exists(EXECUTION_QUALITY_PATH):
        return []
    
    # Build EQ map: scheduler_strategy → {max_trades, pnl, pid}
    eq_map = {}
    with open(EXECUTION_QUALITY_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except:
                continue
            sched = item.get('scheduler_strategy', '')
            strategy_field = item.get('strategy', '')
            if not sched:
                continue
            closed = item.get('closed_trades', 0) or 0
            if closed == 0:
                continue
            pnl = item.get('pnl', 0) or 0
            pid = str(item.get('pid', ''))
            key = sched
            if key not in eq_map or closed > eq_map[key]['closed_trades']:
                eq_map[key] = {
                    'closed_trades': closed,
                    'pnl': pnl,
                    'pid': pid,
                    'strategy_field': strategy_field,
                }
    
    corrections = []
    for r in ranking.get('rankings', []):
        strategy = r.get('strategy', '')
        ranking_pid = str(r.get('process_id', ''))
        closed_trades = r.get('closed_trades', 0) or 0
        source = str(r.get('source') or '')
        
        # Only check absorber-sourced entries with positive trades
        if 'absorber' not in source.lower() or closed_trades == 0:
            continue
        
        eq_data = eq_map.get(strategy)
        if not eq_data:
            continue
        
        eq_pid = eq_data['pid']
        eq_closed = eq_data['closed_trades']
        eq_strategy_field = eq_data.get('strategy_field', '')
        
        conflict_type = None
        reason = ''
        
        # Check 1: PID lineage — EQ has trades from old PID, ranking shows current PID
        if eq_pid and ranking_pid and eq_pid != ranking_pid:
            conflict_type = 'PID_LINEAGE_CONFLICT'
            reason = f'EQ pid={eq_pid} trades={eq_closed} ≠ ranking pid={ranking_pid}. Old PID trades not inheritable.'
        
        # Check 2: Strategy field mismatch — absorber read wrong field
        if eq_strategy_field and eq_strategy_field != strategy:
            if not conflict_type:
                conflict_type = 'WRONG_STRATEGY_ATTRIBUTION'
                reason = f'EQ strategy_field={eq_strategy_field} ≠ ranking strategy={strategy}. Absorber field mapping bug.'
        
        if conflict_type:
            old_trades = r.get('closed_trades', 0)
            old_pnl = r.get('net_pnl', 0)
            r['closed_trades'] = 0
            r['net_pnl'] = 0.0
            r['open_trades'] = 0
            r['status'] = f'DRY_RUN_OBSERVE_{conflict_type}'
            r['verdict'] = f'{conflict_type}_OLD_PID_EQ_TRADES_NOT_INHERITABLE'
            r['active_boost'] = False
            r['ranking_priority'] = 0
            r['hub_correction'] = True
            r['hub_correction_ts'] = datetime.now(timezone.utc).isoformat()
            r['hub_correction_reason'] = reason
            r['old_pid_evidence'] = {
                'eq_pid': eq_pid,
                'eq_trades': eq_closed,
                'eq_pnl': eq_data['pnl'],
                'ranking_pid': ranking_pid
            }
            corrections.append({
                'gate': 'pid_lineage_guard',
                'strategy': strategy[:40],
                'conflict': conflict_type,
                'old_trades': old_trades,
                'old_pnl': old_pnl,
                'reason': reason,
            })
    
    return corrections


def _jsonl_records(path):
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def load_hub_correction_signals():
    """Read append-only ledgers for Hub corrections that must survive ranking regen.

    The signal is deliberately narrow: only the explicit Hub correction for
    FreqAIBoost005Strategy PID 16528 can clear that stale process from ranking.
    Normal strategy ranking remains automatic and evidence-driven.
    """
    correction = {}
    for rec in _jsonl_records(FAILURE_PATTERNS_PATH) or []:
        text = json.dumps(rec, ensure_ascii=False)
        if (
            rec.get('action') == 'hub_correction_ranking_stale_pid16528'
            or 'hub_correction_ranking_stale_pid16528' in text
        ):
            correction = {
                'hub_correction': True,
                'hub_correction_ts': rec.get('created_at') or rec.get('timestamp') or '',
                'hub_correction_source': 'failure_patterns.jsonl:hub_correction_ranking_stale_pid16528',
                'hub_correction_reason': rec.get('description') or 'Hub correction: PID 16528 is stale; canary evidence supersedes training snapshot.',
                'hub_correction_evidence': rec.get('evidence') or [],
            }

    if not correction:
        return {}

    canary = []
    for rec in _jsonl_records(EXECUTION_QUALITY_PATH) or []:
        if rec.get('strategy') != FREQAI_STALE_STRATEGY:
            continue
        if rec.get('task_type') != 'freqtrade_min_backtest':
            continue
        if rec.get('result_status') != 'success':
            continue
        canary.append({
            'task_id': rec.get('task_id', ''),
            'pair': rec.get('pair', ''),
            'timeframe': rec.get('timeframe', ''),
            'net_after_fee': rec.get('net_after_fee'),
            'winrate_pct': rec.get('winrate_pct'),
            'evidence_path': rec.get('evidence_path', ''),
            'quality_score': rec.get('quality_score'),
        })
    if canary:
        correction['hub_correction_canary_evidence'] = canary[-5:]
    return correction


def apply_hub_correction_precedence(ranking):
    """Apply Hub correction locks before score gates/active boost."""
    signal = load_hub_correction_signals()
    if not signal:
        return []
    corrections = []
    for r in ranking.get('rankings', []):
        is_target = (
            r.get('strategy') == FREQAI_STALE_STRATEGY
            and r.get('pair') == FREQAI_STALE_PAIR
            and str(r.get('process_id') or '') == FREQAI_STALE_PID
        )
        # Only the explicit FreqAI stale-PID target should receive this
        # correction.  Other rows may carry hub_correction from unrelated gates
        # such as thin_sample/null_trades; do not rewrite their status/verdict
        # into the FreqAI canary correction.
        if not is_target:
            continue

        old = {
            'process_id': r.get('process_id', ''),
            'status': r.get('status', ''),
            'dry_run_status': r.get('dry_run_status', ''),
            'verdict': r.get('verdict', ''),
            'score': r.get('score', 0),
            'active_boost': r.get('active_boost', False),
        }
        stale_pid = str(r.get('process_id') or '')
        if stale_pid:
            r['stale_process_id'] = stale_pid
        r['process_id'] = ''
        r['dry_run_status'] = ''
        r['active_boost'] = False
        r['active_reason'] = ''
        r['ranking_priority'] = 0
        r['status'] = FREQAI_CORRECTED_STATUS
        r['verdict'] = FREQAI_CORRECTED_VERDICT
        if r.get('base_score') is not None and old['active_boost']:
            try:
                r['score'] = float(r.get('base_score') or 0)
            except Exception:
                pass
        r.update(signal)
        r['hub_correction_preserved_by'] = 'ranking_post_gate'
        r['hub_correction_preserved_at'] = datetime.now(timezone.utc).isoformat()
        corrections.append({
            'gate': 'hub_correction_precedence',
            'strategy': r.get('strategy', '')[:40],
            'pair': r.get('pair', ''),
            'old': old,
            'new_status': r.get('status', ''),
        })
    return corrections

def detect_stopped_sessions(ranking):
    """Read EQ ledger and detect stopped sessions that still appear active in ranking.
    
    For each ranking entry that has a pid and shows non-stopped status:
    - Cross-reference the EQ ledger for the latest entry matching (strategy, pid)
    - If EQ shows dry_run_status == 'stopped' AND no recent evidence (age > 48h):
      mark as historical_residual.
    """
    if not os.path.exists(EXECUTION_QUALITY_PATH):
        return []
    
    from datetime import timedelta
    
    # Build EQ status map: (strategy, pid) → {dry_run_status, timestamp, closed_trades, pnl}
    eq_status = {}
    with open(EXECUTION_QUALITY_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except:
                continue
            strategy = item.get('strategy', '') or item.get('original_hub_strategy', '')
            pid = str(item.get('pid', '') or item.get('original_pid', ''))
            if not strategy or not pid:
                continue
            dryrun = str(item.get('dry_run_status', '')).lower()
            ts_str = item.get('timestamp', '') or item.get('absorbed_at', '')
            key = (strategy, pid)
            if key not in eq_status or ts_str > eq_status[key]['timestamp']:
                eq_status[key] = {
                    'dry_run_status': dryrun,
                    'timestamp': ts_str,
                    'closed_trades': item.get('closed_trades', 0) or 0,
                    'pnl': item.get('pnl', 0) or 0,
                }
    
    corrections = []
    now = datetime.now(timezone.utc)
    for r in ranking.get('rankings', []):
        strategy = r.get('strategy', '')
        pid = str(r.get('process_id', ''))
        if not strategy or not pid:
            continue
        
        key = (strategy, pid)
        eq_data = eq_status.get(key)
        if not eq_data:
            continue
        
        dryrun_status = eq_data['dry_run_status']
        if dryrun_status != 'stopped':
            continue
        
        # Mark as historical_residual — session is stopped
        old_score = r.get('score', 0)
        old_status = r.get('status', '')
        old_trades = r.get('closed_trades', 0) or 0
        old_pnl = r.get('net_pnl', 0) or 0
        
        r['historical_reference'] = True
        r['historical_reference_reason'] = (
            f'stopped_session_detected: EQ dry_run_status={dryrun_status}, '
            f'pid={pid}, last_evidence={eq_data["timestamp"][:16] if eq_data["timestamp"] else "unknown"}'
        )
        r['dry_run_status'] = 'stopped'
        r['active_reason'] = ''
        r['ranking_priority'] = 0
        r['active_boost'] = False
        r['status'] = f'STOPPED_HISTORICAL_RESIDUAL_{pid}'
        r['verdict'] = f'HISTORICAL_RESIDUAL_STOPPED_{pid}'
        r['hub_correction'] = True
        r['hub_correction_ts'] = now.isoformat()
        r['hub_correction_reason'] = (
            f'Auto-detected stopped session: pid={pid} strategy={strategy[:40]}. '
            f'EQ shows stopped with {old_trades}t/{old_pnl:.2f} net. '
            f'Marking as historical_residual — excluded from active ranking.'
        )
        
        # Apply historical_decay to score
        r['score'] = old_score * 0.3
        r['stopped_session_marked'] = True
        
        corrections.append({
            'gate': 'historical_residual_stopped',
            'strategy': strategy[:40],
            'pid': pid,
            'old_status': old_status,
            'old_score': old_score,
            'new_score': r['score'],
            'old_trades': old_trades,
            'old_pnl': old_pnl,
        })
    
    return corrections


def parse_timestamp(value):
    if not value:
        return None
    text = str(value).strip().replace('Z', '+00:00')
    try:
        parsed = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def expire_stale_active_evidence(ranking):
    """Keep old dry-run evidence auditable without treating it as current runtime proof."""
    corrections = []
    now = datetime.now(timezone.utc)
    for row in ranking.get('rankings', []):
        status = str(row.get('status') or '').upper()
        dryrun = str(row.get('dry_run_status') or '').lower()
        active_semantics = (
            dryrun in {'running', 'training'}
            or 'TRAINING' in status
            or 'AWAITING_TRADES' in status
        )
        if not active_semantics or row.get('historical_reference'):
            continue

        evidence_at = parse_timestamp(row.get('selected_timestamp'))
        if evidence_at is None:
            continue
        age_hours = (now - evidence_at).total_seconds() / 3600
        if age_hours <= ACTIVE_EVIDENCE_MAX_AGE_HOURS:
            continue

        old_score = float(row.get('score') or 0)
        row['historical_reference'] = True
        row['historical_reference_reason'] = (
            f'stale_active_evidence: selected_timestamp age={age_hours:.1f}h '
            f'exceeds {ACTIVE_EVIDENCE_MAX_AGE_HOURS}h; this is not process-death proof'
        )
        row['dry_run_status'] = 'stale_evidence'
        row['active_reason'] = ''
        row['ranking_priority'] = 0
        row['active_boost'] = False
        row['status'] = 'STALE_ACTIVE_EVIDENCE_COLD'
        row['verdict'] = 'STALE_EVIDENCE_NOT_ACTIVE_PROOF'
        row['hub_correction'] = True
        row['hub_correction_ts'] = now.isoformat()
        row['hub_correction_reason'] = (
            'Active/running labels require fresh runtime evidence. The historical '
            'record remains auditable but is excluded from active ranking.'
        )
        row['score'] = old_score * 0.3
        corrections.append({
            'gate': 'stale_active_evidence_cold',
            'strategy': str(row.get('strategy') or '')[:40],
            'pid': str(row.get('process_id') or ''),
            'age_hours': round(age_hours, 1),
            'old_score': old_score,
            'new_score': row['score'],
        })
    return corrections


def apply_gates(ranking):
    """Apply all post-processing gates. Returns list of corrections."""
    # Idempotence guard: daily_report and other readers may call this script
    # repeatedly.  Gate by version, not by the historical post_gate_applied
    # field, so newly added guards can run once against old already-gated
    # ranking documents.
    if ranking.get('post_gate_version') == POST_GATE_VERSION:
        return []

    corrections = []
    corrections.extend(apply_hub_correction_precedence(ranking))
    
    # PID lineage guard — detect old-PID trades wrongly attributed to current PID
    lineage_corrections = detect_pid_lineage_conflicts(ranking)
    corrections.extend(lineage_corrections)
    
    # Stopped session guard — detect stopped PIDs still in active ranking
    stopped_corrections = detect_stopped_sessions(ranking)
    corrections.extend(stopped_corrections)

    # Freshness guard — stale labels are historical evidence, not live process truth.
    corrections.extend(expire_stale_active_evidence(ranking))
    
    for r in ranking.get('rankings', []):
        strategy = r.get('strategy', '')
        pnl_raw = r.get('net_pnl')
        pnl_missing = pnl_raw is None or str(pnl_raw).strip().upper() in {'', 'N/A', 'NA', 'NONE', 'NULL'}
        try:
            pnl = float(pnl_raw) if not pnl_missing else 0.0
        except Exception:
            pnl_missing = True
            pnl = 0.0
        priority = r.get('ranking_priority', 0)
        closed_trades_raw = r.get('closed_trades')
        closed_trades = None if closed_trades_raw is None else (closed_trades_raw or 0)
        status = r.get('status', '')
        pid = r.get('process_id', '')
        dryrun = str(r.get('dry_run_status', ''))
        
        # === GATE 1: Net-negative ===
        pool_tr = get_pool_trades(strategy)
        effective_trades = max(int(closed_trades or 0), int(pool_tr))
        
        if not pnl_missing and pnl < -5 and effective_trades >= 15 and priority > 0:
            r['ranking_priority'] = 0
            r['net_negative_gate'] = True
            r['net_negative_gate_reason'] = (
                f'PnL={pnl:.2f} trades={effective_trades} — priority zeroed'
            )
            # Remove any existing boost from gated entries
            if r.get('active_boost'):
                r['active_boost'] = False
                r['score'] = r.get('score', 0) - 2.0
            corrections.append({
                'gate': 'net_negative',
                'strategy': strategy[:40],
                'pnl': pnl,
                'trades': effective_trades,
            })
        
        # Also fix: if already gated but still has boost, remove it
        if r.get('net_negative_gate') and r.get('active_boost'):
            r['active_boost'] = False
            r['score'] = r.get('score', 0) - 2.0
            corrections.append({
                'gate': 'unboost_gated',
                'strategy': strategy[:40],
            })
        
        # === GATE 2: Historical decay ===
        if r.get('historical_reference'):
            old_score = r.get('score', 0)
            r['score'] = old_score * 0.3
            corrections.append({
                'gate': 'historical_decay',
                'strategy': strategy[:40],
                'old_score': old_score,
                'new_score': r['score'],
            })
        
        # === GATE 3: Active boost (exclude net-negative gated, prevent double-boost) ===
        is_gated = r.get('net_negative_gate', False)
        already_boosted = r.get('active_boost', False)
        if pid and priority > 0 and not r.get('hub_correction') and not is_gated and not already_boosted and (
            'TRAINING' in status.upper()
            or 'running' in dryrun.lower()
        ):
            old_score = r.get('score', 0)
            r['score'] = old_score + 2.0
            r['active_boost'] = True
            corrections.append({
                'gate': 'active_boost',
                'strategy': strategy[:40],
                'pid': pid,
                'old_score': old_score,
                'new_score': r['score'],
            })
        
        # Fix accumulated double-boost: if score seems inflated, normalize
        base_score = r.get('base_score', 0)
        if already_boosted and base_score > 0 and r.get('score', 0) > base_score + 3.0:
            r['score'] = base_score + 2.0
            corrections.append({
                'gate': 'fix_double_boost',
                'strategy': strategy[:40],
                'old_score': r.get('score', 0),
                'new_score': base_score + 2.0,
            })
        
        # === GATE 4: Mark legacy paramscan as historical ===
        if 'paramscan' in strategy.lower() and not pid:
            r['historical_reference'] = True
            if not r.get('historical_reference_reason'):
                r['historical_reference_reason'] = 'Legacy paramscan — superseded by active training PID'
            old_score = r.get('score', 0)
            r['score'] = old_score * 0.3
            corrections.append({
                'gate': 'historical_mark',
                'strategy': strategy[:40],
                'old_score': old_score,
                'new_score': r['score'],
            })

        # ============================================================
        # V7 gates (2026-06-21): prevent thin-sample, demoted, training,
        # null-trade, and N/A entries from re-entering positive ranking.
        # ============================================================

        # Thin sample — a few positive trades are observe-only, not positive rank.
        if not pnl_missing and effective_trades < 20 and pnl >= 0 and priority > 0:
            if r.get('verdict', '') in ('DRY_RUN_NET_POSITIVE', 'DRY_RUN_POSITIVE_OBSERVE'):
                r['thin_sample_gate'] = True
                r['thin_sample_trades'] = effective_trades
                r['verdict'] = 'thin_positive_observe'
                r['status'] = 'THIN_SAMPLE_OBSERVE_ONLY'
                old_score = r.get('score', 0)
                r['score'] = old_score * 0.25
                r['ranking_priority'] = 0
                if r.get('active_boost'):
                    r['active_boost'] = False
                r['hub_correction'] = True
                corrections.append({
                    'gate': 'thin_sample',
                    'strategy': strategy[:45],
                    'trades': effective_trades,
                    'old_score': old_score,
                    'new_score': r['score'],
                })

        # Demoted strategies must not occupy positive ranks.
        demoted_statuses = ('DEMOTED', 'DEMOTE_', 'DEMOTED_FEE_EROSION')
        if any(d in str(status).upper() for d in demoted_statuses) and float(r.get('score', 0)) > 0:
            r['demoted_strip_gate'] = True
            old_score = r.get('score', 0)
            r['score'] = 0.0
            r['ranking_priority'] = 0
            if r.get('active_boost'):
                r['active_boost'] = False
            r['hub_correction'] = True
            corrections.append({
                'gate': 'demoted_strip',
                'strategy': strategy[:45],
                'old_score': old_score,
                'new_score': 0.0,
            })

        # Null trades without evidence are not reliable rank evidence.
        if closed_trades is None and not r.get('latest_evidence') and float(r.get('score', 0)) > 0:
            r['null_trades_gate'] = True
            r['null_trades_reason'] = 'trades=None + no evidence file — field unreliable'
            old_score = r.get('score', 0)
            r['score'] = max(0, old_score * 0.1)
            r['ranking_priority'] = 0
            if r.get('active_boost'):
                r['active_boost'] = False
            r['hub_correction'] = True
            r['status'] = str(r.get('status', '')) + ' NULL_TRADES_UNRELIABLE'
            corrections.append({
                'gate': 'null_trades_validity',
                'strategy': strategy[:45],
                'old_score': old_score,
                'new_score': r['score'],
            })

        # Training is a capability state, not realized profit evidence.
        is_training = 'TRAINING' in str(status).upper()
        has_zero_trades = int(closed_trades or 0) == 0
        if is_training and has_zero_trades and float(r.get('score', 0)) > 0:
            r['training_not_profit_gate'] = True
            r['training_bucket'] = True
            old_score = r.get('score', 0)
            r['score'] = old_score * 0.1
            r['ranking_priority'] = 0
            if r.get('active_boost'):
                r['active_boost'] = False
            r['hub_correction'] = True
            corrections.append({
                'gate': 'training_not_profit',
                'strategy': strategy[:45],
                'old_score': old_score,
                'new_score': r['score'],
            })

        # N/A PnL is not rankable.
        if pnl_missing and float(r.get('score', 0)) > 0:
            r['na_pnl_gate'] = True
            r['na_pnl_reason'] = 'net_pnl=N/A — cannot rank'
            old_score = r.get('score', 0)
            r['score'] = 0.0
            r['ranking_priority'] = 0
            if r.get('active_boost'):
                r['active_boost'] = False
            r['hub_correction'] = True
            corrections.append({
                'gate': 'na_pnl',
                'strategy': strategy[:45],
                'old_score': old_score,
                'new_score': 0.0,
            })
    
    return corrections


if __name__ == '__main__':
    if not os.path.exists(RANKING_PATH):
        print('RANKING_POST_GATE: ranking file not found')
        exit(0)
    
    with open(RANKING_PATH) as f:
        ranking = json.load(f)
    
    corrections = apply_gates(ranking)
    
    if corrections:
        # Re-sort
        rankings_list = ranking['rankings']
        rankings_list.sort(
            key=lambda x: (-x.get('ranking_priority', 0), -x.get('score', 0))
        )
        for i, r in enumerate(rankings_list):
            r['rank'] = i + 1
        
        ranking['post_gate_applied'] = datetime.now(timezone.utc).isoformat()
        ranking['post_gate_corrections'] = len(corrections)

    ranking['post_gate_version'] = POST_GATE_VERSION
    ranking['post_gate_synced_at'] = datetime.now(timezone.utc).isoformat()
    ranking['post_gate_output_paths'] = ranking_output_paths()

    for path in ranking_output_paths():
        write_json_atomic(path, ranking)

    if corrections:
        print(f'RANKING_POST_GATE: {len(corrections)} corrections applied')
        for c in corrections:
            print(f'  [{c["gate"]}] {c["strategy"][:45]}')
    else:
        print('RANKING_POST_GATE: no corrections needed (ranking clean); synced outputs')
        for path in ranking_output_paths():
            print(f'  [sync] {path}')
