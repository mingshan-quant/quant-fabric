#!/usr/bin/env python3
"""
observer_candidate_bridge.py — 中枢自生器官 V1
==============================================
从 self_question 读取 L02 high-value candidates →
去重 → handler映射 → governance_signature →
注入 tasks.jsonl → 入账 self_audit_actions

进化链: bridge_v2 → canary_v1 → canary_v2 → organ V1
触发: 由 hub_cognitive_observer 每 30min 调用
模式: 最大 3 task/周期, canary 模式 (失败不扩散)
"""
# LEDGER_READER_MODE: bounded_tail

import contextlib, io
import json, os, hashlib, re, subprocess, sys, traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path
from jsonl_safe_reader import iter_jsonl_stream, read_jsonl_tail
from hypothesis_execution_gate import annotate_task, best_fee_lineage
from research_data_time_contract import exclusive_boundary_after_inclusive_date
from metadata_preflight_observability_contract import (
    requires_stage_evidence,
    normalize_marker as normalize_metadata_preflight_marker,
    STAGE_OBSERVATION_EVIDENCE,
)
from safe_task_ingestion import append_jsonl as locked_append_jsonl
from safe_task_ingestion import ingest_tasks, lookup_deterministic_validator_metadata_contract
from v7_market_opportunity_engine import observer_candidates as v7_observer_candidates
from topology_policy import active_worker_nodes, retired_worker_nodes
from worker_dispatch_gate import classify_task_risk, evaluate_worker_dispatch
from v81_information_gain_controller import observer_candidate as v81_observer_candidate
from research_lifecycle_truth import project as project_research_lifecycle_truth

try:
    from profit_evidence_orchestrator import reconcile as reconcile_profit_evidence
except Exception as _profit_evidence_orchestrator_import_error:
    reconcile_profit_evidence = None

try:
    from research_artifact_revision_producer import run as produce_research_artifact_revisions
except Exception as _research_artifact_revision_producer_import_error:
    produce_research_artifact_revisions = None

try:
    from futures_data_continuity_absorber import main as absorb_futures_data_continuity
except Exception as _futures_data_continuity_absorber_import_error:
    absorb_futures_data_continuity = None

try:
    from evidence_index_bnb_min_backtest_absorber import main as absorb_strategy_backtest_evidence
except Exception as _strategy_backtest_absorber_import_error:
    absorb_strategy_backtest_evidence = None

LEDGER = '/opt/quant-fabric/14_ledgers'
INBOX = '/opt/quant-fabric/03_evidence/inbox'
HOT_LANE_STATE = f'{LEDGER}/asset_hot_lane_state.json'
MAX_TASKS_PER_CYCLE = 3
FREQAI_STRATEGY = 'FreqAIBoost005Strategy'
FREQAI_MODEL = 'LightGBMRegressor'
FREQAI_CONFIG = 'config_freqai_boost005.json'
FREQAI_TIMERANGE = '20260510-20260516'
FREQAI_TIMEFRAME = '5m'
FREQAI_RESEARCH_PAIRS = ['BNB/USDT:USDT']
FREQAI_REQUIRED_PAIRS = ['BNB/USDT:USDT']
DEFAULT_HOT_ASSET = 'BNB/USDT:USDT'
ACTIVE_WORKER_DEFAULT = (active_worker_nodes() or ('local-01',))[0]
DEDUP_STATE = f'{LEDGER}/observer_bridge_dedup_state.json'
CAPABILITY_NETWORK = '/opt/quant-fabric/04_reports/bnb_l02_capability_network_latest.json'
WORKER_MANIFEST = '/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json'
DATA_COVERAGE_STATE = f'{LEDGER}/bnb_data_coverage_state.json'
FEE_SENSITIVITY_STATE = f'{LEDGER}/fee_sensitivity_research_state.json'
STRATEGY_FAMILY_CANDIDATE_STATE = f'{LEDGER}/strategy_family_candidate_state.json'
RESEARCH_OPPORTUNITY_COMPILER_STATE = f'{LEDGER}/research_opportunity_compiler_state.json'
STRATEGY_RESEARCH_FRONTEND = '/opt/quant-fabric/10_scripts/strategy_research_frontend.py'
SELF_QUESTION_SNAPSHOT = '/opt/quant-fabric/04_reports/five_dimension_self_question_latest.json'
_REPORTED_JSONL_ERROR_SIGNATURES = set()
TEMPORAL_ROBUSTNESS_WINDOWS = (
    ('20250601', '20250901'),
    ('20250901', '20251201'),
    ('20251201', '20260301'),
    ('20260301', '20260601'),
)

NON_TERMINAL_OR_ACTIVE = {
    'pending', 'claimed', 'running', 'completed', 'success', 'partial',
    'need_worker_upgrade', 'worker_version_mismatch'
}
ARCHIVED_STATUSES = {'archived', 'superseded', 'cancelled'}

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def refresh_strategy_research_frontend():
    """Refresh proposal/materialization/candidate state before task selection."""
    if not Path(STRATEGY_RESEARCH_FRONTEND).is_file():
        return {'status': 'missing', 'returncode': 2}
    completed = subprocess.run(
        [sys.executable, STRATEGY_RESEARCH_FRONTEND],
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    status = 'ok' if completed.returncode == 0 else 'terminal_wait' if completed.returncode == 3 else 'failed'
    result = {
        'status': status,
        'returncode': completed.returncode,
        'stdout_tail': (completed.stdout or '')[-1600:],
        'stderr_tail': (completed.stderr or '')[-1600:],
    }
    if completed.returncode not in {0, 3}:
        record_failure_pattern(
            'strategy_research_frontend_refresh_failed',
            'strategy research frontend could not refresh before observer selection',
            severity='high',
            result=result,
            immunity_rule='Observer may continue other duties, but it must not fabricate a candidate when frontend refresh fails.',
        )
    return result


def refresh_continuity_absorption():
    """Absorb fresh continuity evidence before readiness is projected.

    The observer remains the single scheduled control path.  The absorber is
    an existing canonical projection writer; this call only closes the result
    to readiness ordering gap and never creates a task or changes a gate.
    """
    if absorb_futures_data_continuity is None:
        import_error = globals().get('_futures_data_continuity_absorber_import_error')
        result = {
            'status': 'unavailable',
            'returncode': 2,
            'error': (
                f'{type(import_error).__name__}:{import_error}'
                if import_error is not None else 'unknown_import_error'
            ),
        }
        record_failure_pattern(
            'FUTURES_CONTINUITY_ABSORBER_UNAVAILABLE',
            'fresh continuity results cannot be projected before candidate readiness refresh',
            status='blocked_before_candidate_refresh',
            severity='high',
            error=result['error'],
            immunity_rule='No continuity-dependent readiness transition may rely on a stale snapshot when the absorber is unavailable.',
        )
        return result
    try:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            returncode = int(absorb_futures_data_continuity())
        result = {
            'status': 'ok' if returncode == 0 else 'failed',
            'returncode': returncode,
            'source': 'futures_data_continuity_absorber_v1',
        }
        report_path = Path('/opt/quant-fabric/04_reports/futures_data_continuity_absorber_latest.json')
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding='utf-8'))
                result.update({
                    'absorbed_count': int(report.get('absorbed_count') or 0),
                    'continuity_gate_passed': report.get('continuity_gate_passed'),
                    'task_id': report.get('task_id'),
                })
            except Exception as exc:
                result['report_read_error'] = f'{type(exc).__name__}:{exc}'
        return result
    except Exception as exc:
        result = {
            'status': 'failed',
            'returncode': 1,
            'error': f'{type(exc).__name__}:{exc}',
        }
        record_failure_pattern(
            'FUTURES_CONTINUITY_ABSORBER_FAILED',
            'fresh continuity results could not be projected before candidate readiness refresh',
            status='blocked_before_candidate_refresh',
            severity='high',
            error=result['error'],
            immunity_rule='A continuity absorption failure remains visible and fail-closed; no stale proof may authorize a discovery retry.',
        )
        return result


def refresh_strategy_backtest_absorption():
    """Project newly indexed strategy results before candidate selection.

    This reuses the existing idempotent canonical projection writer.  Its CLI
    output is captured because the observer owns the single machine-readable
    result envelope; absorber failures remain visible through the normal
    failure-pattern ledger and never authorize a task from stale projection.
    """
    if absorb_strategy_backtest_evidence is None:
        import_error = globals().get('_strategy_backtest_absorber_import_error')
        result = {
            'status': 'unavailable',
            'returncode': 2,
            'error': (
                f'{type(import_error).__name__}:{import_error}'
                if import_error is not None else 'unknown_import_error'
            ),
        }
        record_failure_pattern(
            'STRATEGY_BACKTEST_ABSORBER_UNAVAILABLE',
            'indexed strategy results cannot be projected before candidate readiness refresh',
            status='blocked_before_candidate_refresh',
            severity='high',
            error=result['error'],
            immunity_rule='No economic candidate may be selected from a stale structured projection when the existing absorber is unavailable.',
        )
        return result
    try:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            returncode = int(absorb_strategy_backtest_evidence())
        result = {
            'status': 'ok' if returncode == 0 else 'failed',
            'returncode': returncode,
            'source': 'evidence_index_strategy_backtest_absorber_v2',
        }
        report_path = Path(LEDGER) / 'bnb_min_backtest_absorber_latest.json'
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding='utf-8'))
                result.update({
                    'absorbed_count': int(report.get('absorbed_count') or 0),
                    'duplicate_skips': int(report.get('duplicate_skips') or 0),
                    'errors': report.get('errors') or [],
                })
            except Exception as exc:
                result['report_read_error'] = f'{type(exc).__name__}:{exc}'
        if returncode != 0:
            record_failure_pattern(
                'STRATEGY_BACKTEST_ABSORBER_FAILED',
                'indexed strategy results could not be projected before candidate readiness refresh',
                status='blocked_before_candidate_refresh',
                severity='high',
                result=result,
                immunity_rule='Economic readiness cannot rely on stale projection after an absorber failure; retain raw evidence and retry idempotently.',
            )
        return result
    except Exception as exc:
        result = {
            'status': 'failed',
            'returncode': 1,
            'error': f'{type(exc).__name__}:{exc}',
            'source': 'evidence_index_strategy_backtest_absorber_v2',
        }
        record_failure_pattern(
            'STRATEGY_BACKTEST_ABSORBER_FAILED',
            'indexed strategy results could not be projected before candidate readiness refresh',
            status='blocked_before_candidate_refresh',
            severity='high',
            result=result,
            immunity_rule='Economic readiness cannot rely on stale projection after an absorber failure; retain raw evidence and retry idempotently.',
        )
        return result
def parse_ts(value):
    try:
        return datetime.fromisoformat(str(value or '').replace('Z', '+00:00'))
    except Exception:
        return None


def parse_calendar_date(value):
    normalized = str(value or '').strip()
    for date_format in ('%Y-%m-%d', '%Y%m%d'):
        try:
            return datetime.strptime(normalized, date_format)
        except ValueError:
            continue
    raise ValueError(f'invalid_calendar_date:{normalized}')


def worker_version_tuple(value):
    parts = [int(part) for part in re.findall(r'\d+', str(value or ''))]
    return tuple((parts + [0, 0, 0, 0])[:4])

def active_hot_lane():
    state = read_json_file(HOT_LANE_STATE, {}) or {}
    if not isinstance(state, dict) or not state.get('active'):
        return {}
    expires = parse_ts(state.get('expires_at'))
    if expires and expires <= datetime.now(timezone.utc):
        return {}
    return state

def pair_base(pair):
    return str(pair or '').split(':')[0].upper()

def current_hot_asset():
    state = read_json_file(HOT_LANE_STATE, {}) or {}
    if isinstance(state, dict) and state.get('asset'):
        return str(state.get('asset') or DEFAULT_HOT_ASSET)
    return DEFAULT_HOT_ASSET

def pair_in_hot_scope(pair):
    return pair_base(pair) == pair_base(current_hot_asset())

def freqai_hot_allowed():
    report = read_json_file(CAPABILITY_NETWORK, {}) or {}
    for ability in report.get('abilities', []):
        if str(ability.get('name') or '').lower() != 'freqai':
            continue
        return bool(ability.get('hot_allowed')) and str(
            ability.get('status') or ''
        ).lower() not in {'cold', 'partial_cold', 'archived'}
    return False

def append_jsonl(path, obj):
    locked_append_jsonl(Path(path), obj)

def record_bridge_event(status, summary, **extra):
    event = {
        'event': 'self_audit_action',
        'action_id': f'A1-observer-bridge-dedup-{datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")}',
        'action_type': 'A1',
        'dimension': 'evolution',
        'organ': 'observer_candidate_bridge_v1',
        'status': status,
        'summary': summary,
        'timestamp': now_iso(),
    }
    event.update(extra)
    append_jsonl(f'{LEDGER}/self_audit_actions.jsonl', event)

def record_failure_pattern(pattern_name, summary, **extra):
    event = {
        'timestamp': now_iso(),
        'pattern_name': pattern_name,
        'severity': extra.pop('severity', 'medium'),
        'status': extra.pop('status', 'detected'),
        'root_cause': summary,
        'immunity_rule': extra.pop('immunity_rule', ''),
        'source': 'observer_candidate_bridge_v1',
    }
    event.update(extra)
    append_jsonl(f'{LEDGER}/failure_patterns.jsonl', event)

def read_json_file(path, default=None):
    try:
        if not os.path.exists(path):
            return default
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default

def write_json_atomic(path, payload):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write('\n')
    os.replace(tmp, path)


def record_all_filtered_if_changed(skipped, dedup_errors, bridged_count):
    """Keep observer WAIT evidence without appending the same row every tick."""
    now = datetime.now(timezone.utc)
    normalized = sorted(str(item) for item in skipped)
    signature = hashlib.sha256(
        json.dumps(
            {
                'skipped': normalized,
                'dedup_errors': dedup_errors,
                'bridged_count': bridged_count,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    state = read_json_file(DEDUP_STATE, {}) or {}
    previous_at = parse_ts(state.get('last_all_filtered_at'))
    age_seconds = (
        (now - previous_at).total_seconds()
        if previous_at
        else None
    )
    should_record = (
        signature != state.get('last_all_filtered_signature')
        or age_seconds is None
        or age_seconds >= 6 * 3600
    )
    state['last_all_filtered_signature'] = signature
    state['last_all_filtered_at'] = now.isoformat()
    state['last_all_filtered_skipped_count'] = len(normalized)
    write_json_atomic(DEDUP_STATE, state)
    if should_record:
        record_bridge_event(
            'all_filtered',
            'observer bridge created no tasks after dedup/filter',
            skipped=skipped,
            dedup_errors=dedup_errors,
            bridged_count=bridged_count,
            repeat_suppression_window_hours=6,
        )
    return should_record

def latest_jsonl_record(path):
    result = read_jsonl_tail(
        path,
        limit=1,
        max_bytes=4 * 1024 * 1024,
        include_recovered=True,
    )
    records = result.get('records') or []
    return records[-1] if records else {}

def iter_jsonl(path, errors, max_errors=20):
    reader_errors = []
    yield from iter_jsonl_stream(
        path,
        include_recovered=True,
        errors=reader_errors,
    )
    errors.extend(reader_errors[:max(0, max_errors - len(errors))])

# ============================================================
# HANDLER MAP — validated through bridge v2 + canary v1/v2
# ============================================================
HANDLER_MAP = {
    'research_development_supply': {
        'task_type': 'deepseek_harness_real_research',
        'annotation': 'Bounded data-only development proposal; no economic acceptance.',
        'priority': 95,
        'research_only': True,
    },
    'governed_research_program': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'Frozen, budgeted development trials; not independent mechanism promotion.',
        'priority': 96,
        'research_only': True,
    },
    'v81_blind_hypothesis': {
        'task_type': 'deepseek_harness_blind_hypothesis',
        'annotation': 'V8.1 outcome-blind, pre-committed hypothesis contract; hidden results remain on Hub for deterministic fast falsification.',
        'priority': 99,
        'research_only': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'parameter_sweep': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'QFMatrix family (handler ignores params.strategy). RSI-based variants.',
        'priority': 92,
        'note': 'NOT for QFS parameter sweep. Use regime_backtest with autocreated_variant for QFS.'
    },
    'bnb_signal_exit_research_matrix': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'BNB futures research-only matrix driven by current signal_exit loss evidence. No live/deploy/dry-run activation.',
        'priority': 96,
        'research_only': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_fee_efficiency_research_matrix': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'BNB futures research-only matrix for a thin net-positive 5m sample with high fee burden. No live/deploy/dry-run activation.',
        'priority': 97,
        'research_only': True,
        'fee_efficiency_matrix': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_fee_sensitivity': {
        'task_type': 'freqtrade_fee_sensitivity',
        'annotation': 'BNB futures research-only maker/taker fee sensitivity on one reproducible strategy artifact and baseline lineage.',
        'priority': 99,
        'research_only': True,
        'fee_sensitivity': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_exit_signal_parameter_effectiveness': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'P0 research-only probe proving sell_rsi consumption and exit-signal variance in generated QFMatrix strategies.',
        'priority': 99,
        'research_only': True,
        'parameter_effectiveness_probe': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_buy_signal_entry_quality': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'Research-only BNB entry-quality matrix proving buy_rsi consumption across 5m/15m while holding the validated RSI-only exit baseline constant.',
        'priority': 98,
        'research_only': True,
        'entry_quality_probe': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_entry_regime_adx_mtf': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'Research-only four-step BNB entry filter experiment: control, ADX, 1h confirmation, then 1h+4h consensus.',
        'priority': 99,
        'research_only': True,
        'regime_adx_probe': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_entry_regime_adx_mtf_repair': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'One bounded repair run for an incomplete regime/ADX matrix; requires the control and all three filtered variants in one evidence package.',
        'priority': 99,
        'research_only': True,
        'regime_adx_probe': True,
        'regime_repair': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_entry_regime_fee_aware': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'Research-only four-step refinement of the proven 1h regime slice: control, EMA-cross trigger, EMA8 reclaim trigger, then EMA-cross plus rising ADX.',
        'priority': 99,
        'research_only': True,
        'regime_fee_aware_probe': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_strategy_family_radar': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'BNB-only two-stage family radar. Discovery can only create OOS validation candidates; it cannot promote, deploy, dry-run or open live gates.',
        'priority': 98,
        'research_only': True,
        'strategy_family_radar_probe': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'temporal_fold_diagnostic': {
        'task_type': 'freqtrade_parameter_matrix',
        'annotation': 'BNB-only four-fold frozen-parent temporal robustness diagnostic. Each fold is an independent bounded parameter matrix on a fixed historical window. Diagnostic only — never OOS or forward evidence.',
        'priority': 97,
        'research_only': True,
        'strategy_family_radar_probe': True,
        'temporal_fold': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'regime_backtest': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'Base strategy, NO roi/stoploss → bypasses autocreated_variant class_resolution_failure. Use for cross-pair regime diagnosis.',
        'priority': 93,
        'workaround': True
    },
    'strategy_candidate_validation': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'Small-sample gate for new strategy candidates. Use base strategy class directly.',
        'priority': 94,
    },
    'bnb_strategy_family_artifact': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'One loadable BNB-only strategy-family artifact, first on fixed discovery and only then on a disjoint OOS window.',
        'priority': 99,
        'research_only': True,
        'strategy_artifact': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_strategy_family_data_continuity': {
        'task_type': 'freqtrade_futures_data_continuity',
        'annotation': 'Repair and SHA-prove exact-window BNB futures OHLCV, mark and funding history before one frozen discovery retry.',
        'priority': 100,
        'research_only': True,
        'strategy_artifact_continuity': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_strategy_family_bias_validation': {
        'task_type': 'freqtrade_bias_analysis',
        'annotation': 'One hash-pinned post-OOS lookahead or recursive analysis for a research-only BNB family.',
        'priority': 99,
        'research_only': True,
        'strategy_artifact': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_strategy_family_walk_forward': {
        'task_type': 'freqtrade_walk_forward_validation',
        'annotation': 'Frozen-parameter rolling OOS diagnostic after OOS and bias checks; cannot open forward/live.',
        'priority': 99,
        'research_only': True,
        'strategy_artifact': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'bnb_strategy_family_data_backfill': {
        'task_type': 'freqtrade_download_sample_data',
        'annotation': 'One bounded 1h/4h historical dependency backfill for a hash-pinned BNB strategy-family artifact window.',
        'priority': 99,
        'research_only': True,
        'strategy_artifact_data_backfill': True,
        'historical_backfill': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'freqai_capability_test': {
        'task_type': 'freqai_capability_check',
        'annotation': 'ML capability probe. L02: LightGBM+XGBoost installed (15/15 OK, 2026-06-02). Torch 2.0.1 stable. FreqAI FULLY_OPERATIONAL.',
        'priority': 90,
    },
    'data_coverage_precheck': {
        'task_type': 'freqtrade_download_sample_data',
        'annotation': 'Check data availability before heavy backtest. check_only mode.',
        'priority': 90,
    },
    'v7_asset_data_coverage': {
        'task_type': 'freqtrade_download_sample_data',
        'annotation': 'V7 low-cost BTC/ETH futures identity and 1h/4h data gate. It cannot backtest, deploy, dry-run or open trading gates.',
        'priority': 96,
        'research_only': True,
        'v7_asset_gate': True,
        'pair_whitelist': ['BTC/USDT:USDT', 'ETH/USDT:USDT'],
    },
    'data_backfill_historical': {
        'task_type': 'freqtrade_download_sample_data',
        'annotation': 'BNB-only historical prepend for the fixed 1h parent and its 4h informative dependency. Research data only.',
        'priority': 99,
        'research_only': True,
        'historical_backfill': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
    },
    'freqai_cross_pair_research': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'RESEARCH ONLY — FreqAI cross-pair evidence builder. No live/deploy/dry-run activation.',
        'priority': 91,
        'research_only': True,
        'freqai_strategy': True,
    },
    'freqai_data_coverage_precheck': {
        'task_type': 'freqtrade_download_sample_data',
        'annotation': 'RESEARCH ONLY — precheck/incremental data coverage before retrying FreqAI cross-pair backtest.',
        'priority': 89,
        'research_only': True,
        'freqai_strategy': True,
    },
    'freqai_fee_drag_optimization': {
        'task_type': 'freqtrade_min_backtest',
        'annotation': 'V5.0 BNB-ONLY — FreqAI fee-drag optimization. BTC hard-blocked. Only BNB/USDT:USDT allowed. No live/deploy/dry-run activation.',
        'priority': 92,
        'research_only': True,
        'freqai_strategy': True,
        'fee_drag_optimization': True,
        'pair_whitelist': ['BNB/USDT:USDT'],
        'reject_btc': True,
    },
    'futures_matrix': {
        'handler': None,
        'annotation': 'OBSERVE ONLY — futures not in simulation_only scope.',
        'priority': 0,
    },
    'hyperopt_capability_test': {
        'handler': None,
        'annotation': 'OBSERVE ONLY — no handler exists yet. Codex candidate.',
        'priority': 0,
    }
}

# ============================================================
# DEDUP: what's been bridged today
# ============================================================
def get_bridged_today():
    bridged = set()
    errors = []
    now = datetime.now(timezone.utc)
    date_tag = now.strftime('%Y%m%d')
    date_dash = now.strftime('%Y-%m-%d')  # pool uses dashed format
    durable = read_json_file(DEDUP_STATE, {}) or {}
    if durable.get('date') == date_tag:
        bridged.update(str(value) for value in durable.get('keys', []) if value)
    
    # Direct source→candidate mapping (bridge v2 pool entries lack source_metric field)
    SOURCE_CANDIDATE_MAP = {
        'hbs_validate': 'strategy_candidate_validation',
        'regime_bt': 'regime_backtest',
        'param_sweep': 'parameter_sweep',
        'freqai_cap': 'freqai_capability_test',
        'data_ck': 'data_coverage_precheck',
        'canary_v1': 'regime_backtest',
        'canary_v2': 'regime_backtest',
        'candidate_bridge': 'candidate_bridge_systemic',
    }
    
    pool_path = f'{LEDGER}/strategy_pool.jsonl'
    for d in iter_jsonl(pool_path, errors):
        ts = str(d.get('timestamp',''))
        src = str(d.get('source',''))
        if date_dash not in ts and date_tag not in ts:
            continue
        
        # Direct match by source fragment
        for frag, ckey in SOURCE_CANDIDATE_MAP.items():
            if frag in src:
                bridged.add(f'{ckey}_{date_tag}')
        
        # Explicit dedup fields may appear top-level or in nested params/details.
        params = d.get('params') if isinstance(d.get('params'), dict) else {}
        for key in ('dedup_key', 'governance_signature'):
            value = d.get(key) or params.get(key)
            if value:
                bridged.add(str(value))
    
    # Check every observer task created today, including terminal tasks.  The
    # previous active-only filter forgot completed work and recreated the same
    # matrix every observer cycle.
    tasks_path = f'{LEDGER}/tasks.jsonl'
    for d in iter_jsonl(tasks_path, errors):
        status = str(d.get('status') or '').lower()
        tid = str(d.get('task_id',''))
        created = str(d.get('created_at') or d.get('timestamp') or '')
        if date_tag not in tid and date_tag not in created.replace('-', ''):
            continue
        params = d.get('params') if isinstance(d.get('params'), dict) else {}
        source = str(d.get('source') or params.get('task_source') or params.get('generated_by') or '')
        is_observer_task = (
            'observer-' in tid or 'bridge-' in tid or
            'observer' in source or
            params.get('generated_by') == 'observer_organ_v1'
        )
        if not is_observer_task:
            continue
        bridged.add(tid)
        for key in ('source_metric', 'dedup_key', 'governance_signature'):
            value = d.get(key) or params.get(key)
            if value:
                bridged.add(str(value))
        ckey = d.get('source_metric') or params.get('candidate') or params.get('dedup_key', '').split('_')[0]
        if ckey:
            bridged.add(f'{ckey}_{date_tag}')

    # tasks.jsonl is a hot pool and may be compacted.  Evidence and structured
    # results are the durable truth that prevents completed observer work from
    # being regenerated after pool slimming.
    task_tokens = {
        'bnb_signal_exit_rese': 'bnb_signal_exit_research_matrix',
        'bnb_fee_efficiency_r': 'bnb_fee_efficiency_research_matrix',
        'bnb_exit_signal_para': 'bnb_exit_signal_parameter_effectiveness',
        'bnb_buy_signal_entry': 'bnb_buy_signal_entry_quality',
        'bnb_entry_regime_fe': 'bnb_entry_regime_fee_aware',
        'parameter_sweep': 'parameter_sweep',
        'regime_backtest': 'regime_backtest',
        'freqai_capability_te': 'freqai_capability_test',
        'data_coverage_preche': 'data_coverage_precheck',
        'strategy_candidate_va': 'strategy_candidate_validation',
    }
    for path, task_field in (
        (f'{LEDGER}/evidence_index.jsonl', 'task_id'),
        (f'{LEDGER}/structured_backtest_results.jsonl', 'source_task_id'),
    ):
        for d in recent_jsonl_records(path, limit=5000):
            tid = str(d.get(task_field) or d.get('task_id') or '')
            timestamp = str(
                d.get('timestamp')
                or d.get('absorbed_at')
                or d.get('created_at')
                or ''
            )
            if date_tag not in tid and date_dash not in timestamp:
                continue
            for token, ckey in task_tokens.items():
                if token in tid:
                    bridged.add(f'{ckey}_{date_tag}')
                    bridged.add(tid)
    if errors:
        record_bridge_event(
            'dedup_parse_errors_observed',
            f'observer bridge saw {len(errors)} JSONL parse/read errors while building dedup set; proceeding with parsed rows and logging evidence',
            errors=errors,
            bridged_count=len(bridged),
        )
    return bridged, errors

# ============================================================
# LOW-VALUE FILTER
# ============================================================
def is_low_value(candidate_key, handler_info):
    """Skip candidates that have been recently satisfied or are observ-only"""
    if handler_info.get('priority', 0) == 0:
        return True, 'observ_only'
    if candidate_key in {'governed_research_program', 'research_development_supply'}:
        # The frozen trial identity, not its shared candidate type, is deduped
        # against all existing tasks by the program selector and ingestion.
        return False, None

    if candidate_key == 'parameter_sweep':
        cooldown = read_json_file(f'{LEDGER}/bnb_dedup_cooldown_state.json', {}) or {}
        if cooldown.get('cooldown_active'):
            return True, 'generic_matrix_blocked_by_all_negative_duplicate_cooldown'
    
    # Check if we already have recent evidence for this candidate
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    pool_path = f'{LEDGER}/strategy_pool.jsonl'
    recent_candidates = set()
    if os.path.exists(pool_path):
        errors = []
        for d in iter_jsonl(pool_path, errors):
            ts = str(d.get('timestamp',''))
            src = str(d.get('source',''))
            if today in ts and ('bridge' in src or 'canary' in src):
                # Track which candidates have evidence today
                metric = d.get('source_metric', d.get('source_dimension',''))
                recent_candidates.add(metric)
        if errors:
            record_bridge_event('low_value_pool_parse_errors_observed', f'low-value filter saw {len(errors)} strategy_pool parse errors', errors=errors)
    
    # If this exact candidate type was satisfied today, skip
    if candidate_key in recent_candidates:
        return True, f'already_bridged_today:{candidate_key}'
    
    return False, None

def bnb_signal_exit_research_candidate():
    """Create one targeted matrix only when current 5m/15m evidence warrants it."""
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    latest = {}
    for rec in recent_jsonl_records(f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000):
        if rec.get('pair') != DEFAULT_HOT_ASSET:
            continue
        if rec.get('absorbed_by') != 'evidence_index_bnb_min_backtest_absorber_v1':
            continue
        tf = str(rec.get('timeframe') or '')
        if tf not in ('5m', '15m'):
            continue
        stamp = str(rec.get('absorbed_at') or rec.get('timestamp') or '')
        if tf not in latest or stamp >= str(latest[tf].get('absorbed_at') or latest[tf].get('timestamp') or ''):
            latest[tf] = rec
    if not latest:
        return None
    signal_exit = sum(int((rec.get('exit_reason_counts') or {}).get('signal_exit') or 0) for rec in latest.values())
    trades = sum(int(rec.get('total_trades') or rec.get('closed_trades') or 0) for rec in latest.values())
    net = sum(float(rec.get('net_pnl') or 0) for rec in latest.values())
    if trades <= 0 or signal_exit / trades < 0.5 or net >= 0:
        return None
    return {
        'candidate': 'bnb_signal_exit_research_matrix',
        'reason': '5m/15m canonical evidence is net negative and signal_exit dominates; run one targeted research-only matrix',
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '5m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#evidence_index_bnb_min_backtest_absorber_v1',
            'timeframes': sorted(latest),
            'signal_exit_count': signal_exit,
            'trade_count': trades,
            'signal_exit_ratio': round(signal_exit / trades, 6),
            'net_pnl_sum': round(net, 8),
        },
        'resource_state': resource_state,
    }


def bnb_fee_efficiency_research_candidate():
    """Protect and challenge a thin Freqtrade net-positive 5m sample.

    Freqtrade profit_total_abs is already net of exchange fees. A fee/net
    ratio above one means a high cost burden, not that fees should be
    subtracted a second time.
    """
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    latest = None
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if rec.get('pair') != DEFAULT_HOT_ASSET:
            continue
        if rec.get('absorbed_by') != 'evidence_index_bnb_min_backtest_absorber_v1':
            continue
        if str(rec.get('timeframe') or '') != '5m':
            continue
        stamp = str(rec.get('absorbed_at') or rec.get('timestamp') or '')
        if latest is None or stamp >= str(
            latest.get('absorbed_at') or latest.get('timestamp') or ''
        ):
            latest = rec
    if not latest:
        return None
    net_pnl = float(latest.get('net_pnl') or latest.get('profit_total_abs') or 0)
    fee = float(latest.get('fee_estimate') or 0)
    profit_factor = float(latest.get('profit_factor') or 0)
    trades = int(latest.get('total_trades') or latest.get('closed_trades') or 0)
    gross_before_fee = net_pnl + fee
    fee_to_gross = fee / gross_before_fee if gross_before_fee > 0 else None
    high_fee_burden = (
        net_pnl > 0
        and profit_factor > 1.0
        and trades >= 20
        and fee_to_gross is not None
        and fee_to_gross >= 0.5
    )
    if not high_fee_burden:
        return None
    return {
        'candidate': 'bnb_fee_efficiency_research_matrix',
        'reason': (
            '5m canonical Freqtrade result is thin net-positive after fees, '
            'but estimated fees consume at least half of pre-fee gross; test '
            'lower frequency, wider ROI and higher-quality exits on 30 days'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '5m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#evidence_index_bnb_min_backtest_absorber_v1',
            'source_task_id': latest.get('source_task_id'),
            'pnl_semantics': 'freqtrade_profit_total_abs_net_after_fees',
            'net_pnl_after_fees': round(net_pnl, 8),
            'estimated_fee': round(fee, 8),
            'estimated_gross_before_fee': round(gross_before_fee, 8),
            'fee_to_estimated_gross_ratio': round(fee_to_gross, 8),
            'profit_factor': profit_factor,
            'trade_count': trades,
        },
        'success_gates': {
            'near_positive': {
                'net_pnl_after_fees_min': -1.0,
                'profit_factor_min': 0.95,
                'trade_count_min': 20,
                'unknown_exit_ratio_max': 0.0,
            },
            'verified_positive': {
                'net_pnl_after_fees_min_exclusive': 0.0,
                'profit_factor_min': 1.05,
                'trade_count_min': 30,
                'fee_to_estimated_gross_ratio_max': 0.6,
                'unknown_exit_ratio_max': 0.0,
                'independent_positive_windows_min': 2,
            },
            'forward_candidate': {
                'verified_positive_required': True,
                'non_overlapping_oos_windows_min': 2,
                'max_drawdown_pct_max': 2.0,
            },
            'forward_dry_run_gate': {
                'forward_candidate_required': True,
                'execution_quality_complete': True,
                'live_forbidden': True,
            },
            'live_small_readiness': {
                'forward_dry_run_gate_pass_required': True,
                'activation_request_required': True,
                'authorization_scope_required': True,
                'ming_shan_approval_required': True,
            },
        },
        'resource_state': resource_state,
    }


def fee_sensitivity_retry_block():
    state = read_json_file(FEE_SENSITIVITY_STATE, {}) or {}
    updated = parse_ts(state.get('updated_at') if isinstance(state, dict) else '')
    if not updated or (datetime.now(timezone.utc) - updated).total_seconds() > 15 * 60:
        os.system(
            '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python '
            '/opt/quant-fabric/10_scripts/fee_sensitivity_research_watcher.py '
            '>/dev/null 2>&1'
        )
    state = read_json_file(FEE_SENSITIVITY_STATE, {}) or {}
    latest = state.get('latest_attempt') if isinstance(state, dict) else {}
    if not isinstance(latest, dict):
        return False, '', {}
    status = str(latest.get('result_status') or latest.get('status') or '').lower()
    failure_class = str(
        latest.get('failure_class') or latest.get('failure_reason') or ''
    )
    failure_counts = latest.get('failure_counts') or {}
    if not failure_class and isinstance(failure_counts, dict) and failure_counts:
        failure_class = sorted(
            failure_counts.items(), key=lambda item: (item[1], item[0]), reverse=True
        )[0][0]
    if status not in {'failed', 'partial'} and not failure_class:
        return False, '', state
    ts = parse_ts(latest.get('timestamp') or state.get('updated_at'))
    age = (
        (datetime.now(timezone.utc) - ts).total_seconds()
        if ts
        else None
    )
    cooldown_seconds = 0
    if failure_class.startswith('exchange_') or failure_class in {
        'process_timeout',
        'returncode_nonzero',
    }:
        cooldown_seconds = 6 * 3600
    elif failure_class == 'worker_path_junction_untrusted_mount':
        cooldown_seconds = 24 * 3600
    elif failure_class in {'config_error', 'config_schema_error'}:
        cooldown_seconds = 12 * 3600
    if cooldown_seconds and (age is None or age < cooldown_seconds):
        remaining = None if age is None else int(cooldown_seconds - age)
        return True, (
            f'fee_sensitivity_retry_blocked:{failure_class}:'
            f'{remaining if remaining is not None else "unknown"}s_remaining'
        ), state
    return False, '', state


def bnb_fee_sensitivity_candidate():
    """Emit one fee-only comparison after artifact and lineage proof exists."""
    resource_ok, resource_state = l02_resource_gate(
        required_capability='fee_sensitivity_failure_classifier_v1123_28'
    )
    if not resource_ok:
        return None
    blocked, reason, state = fee_sensitivity_retry_block()
    if blocked:
        record_bridge_event(
            'fee_sensitivity_retry_cooldown',
            'fee-sensitivity natural retry is paused until the latest blocker clears',
            reason=reason,
            latest_attempt=(state or {}).get('latest_attempt', {}),
        )
        return None
    lineage = best_fee_lineage()
    if not lineage:
        return None
    return {
        'candidate': 'bnb_fee_sensitivity',
        'reason': (
            'A real loadable BNB futures strategy and a reproducible >=30-trade '
            'baseline exist; isolate maker/taker fee sensitivity before any '
            'new parent or promotion claim.'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': lineage.get('timeframe'),
        'timerange': lineage.get('timerange'),
        'strategy': lineage.get('strategy'),
        'strategy_artifact_id': lineage.get('strategy_artifact_id'),
        'baseline_lineage_id': lineage.get('baseline_lineage_id'),
        'baseline_total_trades': lineage.get('total_trades'),
        'baseline_net_pnl': lineage.get('net_pnl'),
        'baseline_profit_factor': lineage.get('profit_factor'),
        'samples': [
            {'sample_id': 'taker_0005', 'label': 'taker', 'fee': 0.0005},
            {'sample_id': 'maker_0002', 'label': 'maker', 'fee': 0.0002},
        ],
        'evidence_gate': {
            'strategy_artifact_loadable': True,
            'baseline_reproducible': True,
            'data_ready': bool(lineage.get('data_ready')),
            'export_locator': lineage.get('export_locator'),
            'source_task_id': lineage.get('source_task_id'),
            'evidence_ref': lineage.get('evidence_ref'),
        },
        'resource_state': resource_state,
    }


def bnb_exit_signal_parameter_effectiveness_candidate():
    """Escalate when varied sell_rsi values produce invariant signal exits."""
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis')
            == 'exit_signal_parameter_effectiveness_v1'
            and rec.get('parameter_effective') is True
            and rec.get('strategy_parameter_consumption_proof')
        ):
            return None
    grouped = {}
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if rec.get('pair') != DEFAULT_HOT_ASSET:
            continue
        if rec.get('research_axis') != 'fee_efficiency_frequency_roi_duration_v1':
            continue
        task_id = str(rec.get('source_task_id') or '')
        if not task_id:
            continue
        variant = str(rec.get('parameter_set_id') or rec.get('variant') or '')
        grouped.setdefault(task_id, {})[variant] = rec
    if not grouped:
        return None
    task_id = sorted(grouped)[-1]
    rows = list(grouped[task_id].values())
    signal_counts = {
        str(row.get('parameter_set_id') or row.get('variant')): int(
            (row.get('exit_reason_counts') or {}).get('signal_exit')
            or (row.get('exit_reason_counts') or {}).get('exit_signal')
            or 0
        )
        for row in rows
    }
    sell_values = {
        (row.get('parameter_set') or {}).get('sell_rsi')
        for row in rows
        if (row.get('parameter_set') or {}).get('sell_rsi') is not None
    }
    if len(rows) < 3 or len(sell_values) < 2 or len(set(signal_counts.values())) != 1:
        return None
    invariant_count = next(iter(signal_counts.values()))
    return {
        'candidate': 'bnb_exit_signal_parameter_effectiveness',
        'reason': (
            'sell_rsi varied across the latest 30-day matrix but signal_exit '
            'remained invariant; isolate RSI-only exit thresholds and require '
            'strategy parameter consumption proof'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '5m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#fee_efficiency_frequency_roi_duration_v1',
            'source_task_id': task_id,
            'variant_count': len(rows),
            'sell_rsi_values': sorted(sell_values),
            'signal_exit_by_variant': signal_counts,
            'invariant_signal_exit_count': invariant_count,
            'classification': 'EXIT_SIGNAL_PARAMETER_INVARIANCE',
        },
        'success_gates': {
            'parameter_effective': True,
            'signal_exit_variance_min_exclusive': 0,
            'strategy_parameter_consumption_proof_required': True,
            'all_generated_strategy_hashes_required': True,
            'verified_positive_unchanged_until_profit_gate': True,
        },
        'resource_state': resource_state,
    }


def bnb_buy_signal_entry_quality_candidate():
    """Grow an entry-quality affected slice after exit consumption is proven."""
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis') == 'entry_quality_buy_signal_v1'
            and rec.get('entry_parameter_effective') is True
            and rec.get('strategy_parameter_consumption_proof')
        ):
            return None
    rows = []
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if rec.get('pair') != DEFAULT_HOT_ASSET:
            continue
        if rec.get('research_axis') != 'exit_signal_parameter_effectiveness_v1':
            continue
        if rec.get('parameter_effective') is not True:
            continue
        if not rec.get('strategy_parameter_consumption_proof'):
            continue
        rows.append(rec)
    if not rows:
        return None
    best = max(
        rows,
        key=lambda row: float(
            row.get('net_pnl')
            if row.get('net_pnl') is not None
            else -999999
        ),
    )
    return {
        'candidate': 'bnb_buy_signal_entry_quality',
        'reason': (
            'exit-signal parameter consumption is proven while every 30-day '
            'variant remains negative; isolate entry quality by varying buy_rsi '
            'across 5m/15m with ROI, stoploss and RSI-only exit held constant'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '5m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#exit_signal_parameter_effectiveness_v1',
            'source_task_id': best.get('source_task_id'),
            'exit_baseline_variant': best.get('parameter_set_id')
            or best.get('variant'),
            'exit_baseline_sell_rsi': 75,
            'exit_parameter_effective': True,
            'exit_signal_variance': best.get('exit_signal_variance'),
            'classification': 'ENTRY_QUALITY_AFFECTED_SLICE_READY',
        },
        'success_gates': {
            'entry_parameter_effective': True,
            'entry_count_variance_min_exclusive': 0,
            'strategy_parameter_consumption_proof_required': True,
            'timeframes_required': ['5m', '15m'],
            'verified_positive_unchanged_until_profit_gate': True,
        },
        'resource_state': resource_state,
    }


def bnb_entry_regime_adx_mtf_candidate():
    """Escalate a proven but net-negative entry slice through four filters."""
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    )
    regime_groups = {}
    for rec in eq_rows:
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis') == 'entry_regime_adx_mtf_v1'
        ):
            task_id = str(rec.get('source_task_id') or '')
            if task_id:
                regime_groups.setdefault(task_id, []).append(rec)
    repair_context = None
    if regime_groups:
        latest_regime_task, latest_regime_rows = max(
            regime_groups.items(),
            key=lambda item: max(
                int(row.get('evidence_index_line') or 0)
                for row in item[1]
            ),
        )
        control_rows = [
            row for row in latest_regime_rows
            if (row.get('parameter_set_id') or row.get('variant'))
            == '15m_control_buy_rsi_65'
        ]
        control_valid = any(
            row.get('net_pnl') is not None
            and int(row.get('total_trades') or 0) >= 0
            for row in control_rows
        )
        latest_regime_state = (
            latest_regime_rows[0].get('regime_effectiveness') or {}
        )
        all_variants_valid = bool(
            latest_regime_state.get('all_variants_valid')
            if 'all_variants_valid' in latest_regime_state
            else len(latest_regime_rows) == 4 and control_valid
        )
        if control_valid and all_variants_valid:
            return None
        repair_attempts = sum(
            any(
                bool(
                    (
                        row.get('evidence_gate')
                        if isinstance(row.get('evidence_gate'), dict)
                        else {}
                    ).get('repair_context')
                )
                for row in group_rows
            )
            for group_rows in regime_groups.values()
        )
        if repair_attempts >= 2:
            record_bridge_event(
                'regime_matrix_repair_budget_exhausted',
                'two bounded repair attempts failed; stop automatic reruns and escalate the latest explicit diagnostics',
                task_ids=sorted(regime_groups),
            )
            return None
        repair_context = {
            'source_task_id': latest_regime_task,
            'control_valid': control_valid,
            'all_variants_valid': all_variants_valid,
            'classification': 'REGIME_MATRIX_REPAIR_REQUIRED',
            'repair_generation': repair_attempts + 1,
        }
    grouped = {}
    for rec in eq_rows:
        if rec.get('pair') != DEFAULT_HOT_ASSET:
            continue
        if rec.get('research_axis') != 'entry_quality_buy_signal_v1':
            continue
        if rec.get('entry_parameter_effective') is not True:
            continue
        task_id = str(rec.get('source_task_id') or '')
        if task_id:
            grouped.setdefault(task_id, []).append(rec)
    if not grouped and not repair_context:
        return None
    if repair_context:
        source_task_id = repair_context['source_task_id']
        best = {}
    else:
        source_task_id, rows = max(
            grouped.items(),
            key=lambda item: max(
                int(row.get('evidence_index_line') or 0) for row in item[1]
            ),
        )
        if len(rows) < 4 or any(
            float(
                row.get('net_pnl')
                if row.get('net_pnl') is not None
                else 0
            )
            >= 0
            for row in rows
        ):
            return None
        best = max(
            rows,
            key=lambda row: float(
                row.get('net_pnl')
                if row.get('net_pnl') is not None
                else -999999
            ),
        )
    return {
        'candidate': (
            'bnb_entry_regime_adx_mtf_repair'
            if repair_context
            else 'bnb_entry_regime_adx_mtf'
        ),
        'reason': (
            'buy_rsi consumption is proven but every 30-day entry variant is '
            'net negative; isolate trend-strength and higher-timeframe '
            'confirmation in a four-step affected-slice experiment'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '15m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#entry_quality_buy_signal_v1',
            'source_task_id': source_task_id,
            'control_variant': (
                best.get('parameter_set_id')
                or best.get('variant')
                or '15m_control_buy_rsi_65'
            ),
            'control_net_pnl': best.get('net_pnl'),
            'control_profit_factor': best.get('profit_factor'),
            'entry_parameter_effective': True,
            'classification': (
                repair_context.get('classification')
                if repair_context
                else 'REGIME_ADX_MTF_AFFECTED_SLICE_READY'
            ),
            'repair_context': repair_context or {},
        },
        'success_gates': {
            'control_reproduction_required': True,
            'regime_filter_consumption_proof_required': True,
            'entry_count_must_change': True,
            'net_pnl_must_improve_over_control': True,
            'near_positive_requires_fee_after_net_gate': True,
            'verified_positive_unchanged_until_multi_window_gate': True,
        },
        'resource_state': resource_state,
        'repair_generation': (
            repair_context.get('repair_generation')
            if repair_context
            else None
        ),
    }


def bnb_regime_stage_complete():
    grouped = {}
    for rec in recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    ):
        if (
            rec.get('pair') != DEFAULT_HOT_ASSET
            or rec.get('research_axis') != 'entry_regime_adx_mtf_v1'
        ):
            continue
        task_id = str(rec.get('source_task_id') or '')
        if task_id:
            grouped.setdefault(task_id, []).append(rec)
    if not grouped:
        return False
    _, rows = max(
        grouped.items(),
        key=lambda item: max(
            int(row.get('evidence_index_line') or 0) for row in item[1]
        ),
    )
    variants = {
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in rows
        if row.get('net_pnl') is not None
    }
    state = rows[0].get('regime_effectiveness') or {}
    return bool(
        len(variants) == 4
        and '15m_control_buy_rsi_65' in variants
        and state.get('control_valid') is True
        and state.get('all_variants_valid') is True
    )


def bnb_parent_and_candidate_terminal():
    """Return true when V7 has no dispatchable candidate and only terminal/parked history."""
    candidate_state = read_json_file(STRATEGY_FAMILY_CANDIDATE_STATE, {}) or {}
    rows = [
        row for row in candidate_state.get('candidates') or []
        if isinstance(row, dict)
    ]
    dispatchable = [
        row for row in rows
        if str(row.get('stage') or '') not in {
            'OOS_SEALED_WAIT_FOR_WINDOW',
            'RESEARCH_VALIDATED_AWAITING_HUB_REVIEW',
        }
        and not str(row.get('stage') or '').startswith((
            'COLD_ARCHIVE_', 'RESEARCH_VALIDATED_'
        ))
    ]
    return bool(rows and not dispatchable)


def bnb_entry_regime_fee_aware_candidate():
    """Refine only the strongest proven 1h regime slice toward fee-after PF=1."""
    resource_ok, resource_state = l02_resource_gate()
    if not resource_ok:
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=5000
    )

    completed = {}
    for rec in eq_rows:
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis') == 'entry_regime_fee_aware_v1'
            and rec.get('net_pnl') is not None
        ):
            task_id = str(rec.get('source_task_id') or '')
            if task_id:
                completed.setdefault(task_id, []).append(rec)
    if any(
        len({
            str(row.get('parameter_set_id') or row.get('variant') or '')
            for row in rows
            if row.get('net_pnl') is not None
        }) >= 4
        for rows in completed.values()
    ):
        return None

    regime_groups = {}
    for rec in eq_rows:
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis') == 'entry_regime_adx_mtf_v1'
            and rec.get('net_pnl') is not None
        ):
            task_id = str(rec.get('source_task_id') or '')
            if task_id:
                regime_groups.setdefault(task_id, []).append(rec)
    if not regime_groups:
        return None
    source_task_id, rows = max(
        regime_groups.items(),
        key=lambda item: max(
            int(row.get('evidence_index_line') or 0) for row in item[1]
        ),
    )
    variants = {
        str(row.get('parameter_set_id') or row.get('variant') or ''): row
        for row in rows
        if row.get('net_pnl') is not None
    }
    if len(variants) < 4:
        return None
    best = max(
        variants.values(),
        key=lambda row: (
            float(row.get('profit_factor') or 0),
            float(row.get('net_pnl') or -999999),
        ),
    )
    best_id = str(best.get('parameter_set_id') or best.get('variant') or '')
    best_pf = float(best.get('profit_factor') or 0)
    best_pnl = float(best.get('net_pnl') or 0)
    if (
        best_id != '15m_adx20_1h_regime'
        or not (0.7 <= best_pf < 1.0)
        or best_pnl >= 0
    ):
        return None
    return {
        'candidate': 'bnb_entry_regime_fee_aware',
        'reason': (
            'the 1h-confirmed 15m slice is the closest current edge '
            f'(PF={best_pf:.3f}, net={best_pnl:.3f}) but remains fee-after '
            'negative; test only stricter entry quality before any broader search'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '15m',
        'days': 30,
        'evidence_gate': {
            'source': 'execution_quality_ledger#entry_regime_adx_mtf_v1',
            'source_task_id': source_task_id,
            'source_variant': best_id,
            'source_net_pnl': best_pnl,
            'source_profit_factor': best_pf,
            'source_fee_estimate': best.get('fee_estimate'),
            'classification': 'ONE_HOUR_REGIME_FEE_AWARE_REFINEMENT_READY',
        },
        'success_gates': {
            'all_four_variants_required': True,
            'minimum_trades_per_variant': 8,
            'profit_factor_target': 1.0,
            'net_pnl_target': 0.0,
            'must_improve_over_source_pf': best_pf,
            'must_reduce_or_justify_trade_count': True,
            'must_reduce_stoploss_cluster': True,
            'verified_positive_unchanged_until_independent_window_gate': True,
        },
        'resource_state': resource_state,
    }


def _latest_matrix_group(eq_rows, research_axis):
    groups = {}
    for rec in eq_rows:
        if (
            rec.get('pair') == DEFAULT_HOT_ASSET
            and rec.get('research_axis') == research_axis
            and rec.get('net_pnl') is not None
        ):
            task_id = str(rec.get('source_task_id') or '')
            if task_id:
                groups.setdefault(task_id, []).append(rec)
    if not groups:
        return '', []
    return max(
        groups.items(),
        key=lambda item: max(
            int(row.get('evidence_index_line') or 0) for row in item[1]
        ),
    )


def _radar_window():
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    discovery_start = month_start - timedelta(days=92)
    oos_end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sample_start = month_start - timedelta(days=365)
    return {
        'discovery_timerange': (
            discovery_start.strftime('%Y%m%d')
            + '-'
            + month_start.strftime('%Y%m%d')
        ),
        'discovery_window_id': (
            discovery_start.strftime('%Y%m%d')
            + '_'
            + month_start.strftime('%Y%m%d')
        ),
        'oos_timerange': (
            month_start.strftime('%Y%m%d') + '-' + oos_end.strftime('%Y%m%d')
        ),
        'oos_window_id': (
            month_start.strftime('%Y%m%d')
            + '_'
            + oos_end.strftime('%Y%m%d')
        ),
        'sample_expansion_timerange': (
            sample_start.strftime('%Y%m%d')
            + '-'
            + month_start.strftime('%Y%m%d')
        ),
        'sample_expansion_window_id': (
            sample_start.strftime('%Y%m%d')
            + '_'
            + month_start.strftime('%Y%m%d')
        ),
    }


def _radar_row_eligible(row, minimum_trades=20):
    net_pnl = float(row.get('net_pnl') or 0)
    profit_factor = float(row.get('profit_factor') or 0)
    trades = int(row.get('total_trades') or row.get('closed_trades') or 0)
    max_drawdown = abs(float(row.get('max_drawdown') or 0))
    unknown_ratio = float(row.get('exit_reason_unknown_ratio') or 0)
    stressed = row.get('net_after_fee_slippage_stress')
    if stressed is None:
        stressed = net_pnl
    return bool(
        trades >= minimum_trades
        and profit_factor >= 1.05
        and net_pnl > 0
        and float(stressed) > 0
        and max_drawdown <= 0.15
        and unknown_ratio <= 0.05
    )


def _radar_task_active(radar_stage, window_id):
    latest = {}
    for row in recent_jsonl_records(f'{LEDGER}/tasks.jsonl', limit=5000):
        params = row.get('params') if isinstance(row.get('params'), dict) else {}
        if (
            row.get('source_metric') != 'bnb_strategy_family_radar'
            or params.get('radar_stage') != radar_stage
            or str(params.get('radar_window_id') or '') != str(window_id or '')
        ):
            continue
        task_id = str(row.get('task_id') or '')
        if task_id:
            latest[task_id] = str(row.get('status') or '').lower()
    return any(
        status in NON_TERMINAL_OR_ACTIVE for status in latest.values()
    )


def _radar_parent_fingerprint(row):
    parameter_set = dict(row.get('parameter_set') or {})
    stable_parameter_set = {
        key: parameter_set.get(key)
        for key in (
            'strategy_family',
            'timeframe',
            'roi',
            'stoploss',
            'buy_rsi',
            'sell_rsi',
            'entry_signal_mode',
            'exit_signal_mode',
            'adx_threshold',
            'informative_timeframes',
            'regime_consensus',
            'fee',
            'slippage_assumption',
            'coverage_fingerprint',
        )
    }
    material = {
        'asset': DEFAULT_HOT_ASSET,
        'strategy': row.get('strategy') or 'QuantFabricSampleStrategy',
        'strategy_family': row.get('strategy_family_label')
        or parameter_set.get('strategy_family'),
        'parameter_set': stable_parameter_set,
    }
    return hashlib.sha256(
        json.dumps(
            material, ensure_ascii=False, sort_keys=True
        ).encode('utf-8')
    ).hexdigest()


def _completed_temporal_windows(eq_rows, parent_fingerprint):
    completed = set()
    for row in eq_rows:
        if (
            row.get('pair') != DEFAULT_HOT_ASSET
            or row.get('research_axis')
            != 'strategy_family_temporal_robustness_v1'
            or row.get('parent_fingerprint') != parent_fingerprint
            or row.get('net_pnl') is None
        ):
            continue
        window_id = str(
            row.get('temporal_fold_id')
            or row.get('radar_window_id')
            or ''
        )
        if window_id:
            completed.add(window_id)
    return completed


def _temporal_failed_attempts(fold_id):
    attempts = 0
    for row in recent_jsonl_records(f'{LEDGER}/tasks.jsonl', limit=5000):
        params = row.get('params') if isinstance(row.get('params'), dict) else {}
        gate = params.get('evidence_gate') if isinstance(
            params.get('evidence_gate'), dict
        ) else {}
        if (
            row.get('source_metric') == 'bnb_strategy_family_radar'
            and params.get('radar_stage') == 'temporal_robustness'
            and gate.get('temporal_fold_id') == fold_id
            and str(row.get('status') or '').lower() == 'failed'
        ):
            attempts += 1
    return attempts


def _latest_temporal_failure_time(fold_id):
    latest = None
    for row in recent_jsonl_records(f'{LEDGER}/tasks.jsonl', limit=5000):
        params = row.get('params') if isinstance(row.get('params'), dict) else {}
        gate = params.get('evidence_gate') if isinstance(
            params.get('evidence_gate'), dict
        ) else {}
        if (
            row.get('source_metric') != 'bnb_strategy_family_radar'
            or params.get('radar_stage') != 'temporal_robustness'
            or gate.get('temporal_fold_id') != fold_id
            or str(row.get('status') or '').lower() != 'failed'
        ):
            continue
        stamp = parse_ts(
            row.get('completed_at')
            or row.get('timestamp')
            or row.get('created_at')
        )
        if stamp and (latest is None or stamp > latest):
            latest = stamp
    return latest


def _l02_freqtrade_resolution_after(failure_time):
    if failure_time is None:
        return {}
    for record in reversed(
        recent_jsonl_records(
            f'{LEDGER}/evidence_index.jsonl', limit=5000
        )
    ):
        if (
            record.get('node_id') != 'local-02'
            or record.get('evidence_type') != 'freqtrade_basic_doctor'
        ):
            continue
        stamp = parse_ts(record.get('timestamp'))
        if not stamp or stamp <= failure_time:
            continue
        stored_as = str(record.get('stored_as') or '')
        document = read_json_file(
            os.path.join(INBOX, stored_as), {}
        ) or {}
        freqtrade_probe = document.get('freqtrade')
        if not isinstance(freqtrade_probe, dict):
            continue
        stderr = str(freqtrade_probe.get('stderr') or '')
        if (
            document.get('status_ok') is True
            and document.get('result_status') == 'success'
            and int(freqtrade_probe.get('returncode') or 0) == 0
            and '4551' not in stderr
        ):
            return {
                'evidence_ref': stored_as,
                'content_sha256': record.get('content_sha256'),
                'timestamp': record.get('timestamp'),
                'task_id': record.get('task_id'),
            }
    return {}


def _temporal_robustness_candidate(
    source_row, source_task_id, eq_rows, resource_state
):
    """Replay one frozen parent fold for historical stability diagnostics."""
    parent_fingerprint = _radar_parent_fingerprint(source_row)
    completed = _completed_temporal_windows(
        eq_rows, parent_fingerprint
    )
    parameter_set = dict(source_row.get('parameter_set') or {})
    source_id = str(
        source_row.get('parameter_set_id')
        or source_row.get('variant')
        or 'parent'
    )
    for fold_number, (start, end) in enumerate(
        TEMPORAL_ROBUSTNESS_WINDOWS, 1
    ):
        fold_id = f'temporal_{start}_{end}'
        failed_attempts = _temporal_failed_attempts(fold_id)
        resolution = _l02_freqtrade_resolution_after(
            _latest_temporal_failure_time(fold_id)
        )
        task_window_id = (
            fold_id
            if failed_attempts == 0
            else (
                f'{fold_id}_resolved_'
                + str(resolution.get('content_sha256') or '')[:8]
            )
            if resolution
            else f'{fold_id}_repair_{failed_attempts}'
        )
        if fold_id in completed:
            continue
        if (
            failed_attempts >= 2
            and not resolution
        ) or _radar_task_active(
            'temporal_robustness', task_window_id
        ):
            return None
        fold_parameter_set = dict(parameter_set)
        fold_parameter_set.update({
            'parameter_set_id': f'tr{fold_number:02d}_parent',
            'temporal_fold_id': fold_id,
            'parent_fingerprint': parent_fingerprint,
            'frozen_parent_source_task_id': source_task_id,
            'frozen_parent_source_variant': source_id,
        })
        return {
            'candidate': 'bnb_strategy_family_radar',
            'reason': (
                'the frozen full-coverage parent has an independent OOS '
                'sample below its own minimum-trade gate; replay one '
                'non-overlapping historical fold to measure temporal '
                'concentration without claiming OOS or forward readiness'
            ),
            'target_pair': DEFAULT_HOT_ASSET,
            'timeframe': str(source_row.get('timeframe') or '1h'),
            'radar_stage': 'temporal_robustness',
            'timerange': f'{start}-{end}',
            'radar_window_id': task_window_id,
            'parameter_sets': [fold_parameter_set],
            'source_discovery_task_id': source_task_id,
            'resource_state': resource_state,
            'evidence_gate': {
                'source': (
                    'execution_quality_ledger'
                    '#strategy_family_radar_full_coverage_v1'
                ),
                'source_task_id': source_task_id,
                'source_variant': source_id,
                'parent_fingerprint': parent_fingerprint,
                'temporal_fold_id': fold_id,
                'retry_generation': failed_attempts,
                'execution_resolution_evidence': resolution,
                'validation_semantics': (
                    'HISTORICAL_TEMPORAL_DIAGNOSTIC_NOT_OOS'
                ),
                'frozen_parent': True,
                'cannot_open_verified_positive': True,
                'cannot_open_forward_candidate': True,
            },
        }
    return None


def _backfill_task_active(dedup_key):
    latest = {}
    for row in recent_jsonl_records(f'{LEDGER}/tasks.jsonl', limit=5000):
        params = row.get('params') if isinstance(row.get('params'), dict) else {}
        if (
            row.get('source_metric') != 'data_backfill_historical'
            or str(params.get('dedup_key') or '') != dedup_key
        ):
            continue
        task_id = str(row.get('task_id') or '')
        if task_id:
            latest[task_id] = str(row.get('status') or '').lower()
    return any(
        status in {'pending', 'claimed', 'running'}
        for status in latest.values()
    )


def bnb_historical_backfill_candidate():
    """Backfill only the fixed 1h parent and required 4h warm-up data."""
    resource_ok, resource_state = l02_resource_gate(
        required_capability='historical_timerange_backfill_v1123_26'
    )
    if not resource_ok:
        return None
    state = read_json_file(DATA_COVERAGE_STATE, {}) or {}
    if (
        state.get('backfill_complete') is True
        and state.get('coverage_gate_passed') is True
    ):
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=8000
    )
    source = next(
        (
            row for row in reversed(eq_rows)
            if row.get('research_axis')
            == 'strategy_family_radar_sample_expansion_v1'
            and row.get('parameter_set_id')
            == 'sample_expansion_1h_trend_4h'
        ),
        None,
    )
    if not source:
        return None
    conversions = {
        str(item.get('timeframe') or ''): item
        for item in (source.get('data_prepare') or {}).get('conversions', [])
        if isinstance(item, dict)
    }
    one_hour = conversions.get('1h') or {}
    four_hour = conversions.get('4h') or {}
    if not one_hour.get('first_candle_ms') or not four_hour.get(
        'first_candle_ms'
    ):
        return None
    historical_ranges = {
        '1h': {
            'start_date': '2025-06-01',
            'end_date': '2025-12-22',
        },
        '4h': {
            'start_date': '2025-05-15',
            'end_date': '2026-04-21',
        },
    }
    range_fingerprint = hashlib.sha256(
        json.dumps(historical_ranges, sort_keys=True).encode('utf-8')
    ).hexdigest()
    dedup_key = (
        'data_backfill_historical_bnb_usdt_usdt_'
        + range_fingerprint[:16]
    )
    if _backfill_task_active(dedup_key):
        return None
    return {
        'candidate': 'data_backfill_historical',
        'reason': (
            'the 365-day 1h parent was evaluated on incomplete 1h and 4h '
            'data; prepend only the missing parent and informative ranges'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '1h',
        'timeframes': ['1h', '4h'],
        'timerange': '20250601-20251222',
        'historical_ranges': historical_ranges,
        'range_fingerprint': range_fingerprint,
        'dedup_key': dedup_key,
        'resource_state': resource_state,
        'evidence_gate': {
            'source_task_id': source.get('source_task_id'),
            'source_evidence_ref': source.get('evidence_ref'),
            'one_hour_first_candle_ms': one_hour.get('first_candle_ms'),
            'four_hour_first_candle_ms': four_hour.get('first_candle_ms'),
            'target_window': '[2025-06-01,2026-06-01)',
            'startup_candle_count_4h': 100,
        },
    }


def candidate_is_already_deduplicated_today(candidate):
    """Avoid letting a terminal generic repair mask a distinct ready card.

    The generic historical repair and a strategy-family card share a single
    observer cycle.  Terminal generic work is deliberately deduplicated for
    the day, but it must not remain a higher-priority no-op that prevents an
    independently identified card from reaching the normal admission path.
    """
    if not isinstance(candidate, dict):
        return False
    dedup_key = str(candidate.get("dedup_key") or "")
    if not dedup_key:
        return False
    bridged, _errors = get_bridged_today()
    return dedup_key in bridged


def strategy_family_required_capability(candidate):
    requirements = candidate.get('data_requirements') or {}
    if requirements.get('feature_sidecars'):
        sidecars = requirements.get('feature_sidecars') or []
        policy = str(
            (sidecars[0] if isinstance(sidecars[0], dict) else {}).get(
                'gap_policy'
            ) or 'strict_fail_closed'
        )
        return (
            'futures_microstructure_sidecar_gap_exclusion_v1123_82'
            if policy == 'exclude_incomplete_bucket'
            else 'futures_microstructure_sidecar_v1123_38'
        )
    candidate_stage = str(candidate.get('candidate_stage') or '')
    execution_asset = str(candidate.get('hot_asset') or DEFAULT_HOT_ASSET)
    data_pairs = requirements.get('data_pairs') or [execution_asset]
    informative_pairs = requirements.get('informative_pairs') or []
    needs_informative_pair_bridge = bool(
        informative_pairs or set(data_pairs) - {execution_asset}
    )
    return (
        'futures_exact_window_continuity_v1123_35'
        if candidate_stage == 'data_continuity_repair'
        else 'informative_pair_data_bridge_v1123_34'
        if needs_informative_pair_bridge
        else 'min_backtest_custom_strategy_payload_v1123_3'
    )


def validated_metadata_preflight_observability(marker):
    """Return the release-pinned retry marker only when its syntax is exact."""
    return normalize_metadata_preflight_marker(marker)


def compiler_candidate_is_current(candidate):
    """Require a compiler-built candidate to retain current typed admission."""
    if str((candidate or {}).get('generated_by') or '') != 'research_opportunity_compiler_v1':
        return True
    state = read_json_file(RESEARCH_OPPORTUNITY_COMPILER_STATE, {}) or {}
    selected_ids = {
        str(value) for value in state.get('selected_opportunity_ids') or []
    }
    candidate_id = str((candidate or {}).get('candidate_id') or '')
    return any(
        isinstance(card, dict)
        and str(card.get('candidate_id') or '') == candidate_id
        and bool(card.get('eligible'))
        and (
            bool(card.get('selected'))
            or str(card.get('opportunity_id') or '') in selected_ids
        )
        for card in state.get('cards') or []
    )


def bnb_strategy_family_artifact_candidate():
    """Expose exactly one engine-validated new-family stage to L02."""
    state = read_json_file(STRATEGY_FAMILY_CANDIDATE_STATE, {}) or {}
    candidate = state.get('active_candidate') if isinstance(
        state.get('active_candidate'), dict
    ) else {}
    if state.get('status') != 'CANDIDATE_READY' or not candidate.get(
        'dispatch_ready'
    ):
        return None
    if not compiler_candidate_is_current(candidate):
        return None
    continuity_proof = (
        candidate.get('continuity_proof')
        if isinstance(candidate.get('continuity_proof'), dict)
        else {}
    )
    post_continuity_rerun = (
        str(candidate.get('stage') or '')
        == 'DISCOVERY_RETRY_READY_AFTER_CONTINUITY'
    )
    execution_asset = str(candidate.get('hot_asset') or DEFAULT_HOT_ASSET)
    requirements = candidate.get('data_requirements') or {}
    candidate_stage = str(candidate.get('candidate_stage') or '')
    data_pairs = requirements.get('data_pairs') or [execution_asset]
    informative_pairs = requirements.get('informative_pairs') or []
    needs_informative_pair_bridge = bool(
        informative_pairs or set(data_pairs) - {execution_asset}
    )
    required_capability = strategy_family_required_capability(candidate)
    required_capabilities = list(dict.fromkeys([
        required_capability,
        *(requirements.get('required_worker_capabilities') or []),
    ]))
    required_version = requirements.get('required_worker_version')
    marker_source = candidate.get('metadata_preflight_observability')
    metadata_preflight_observability = (
        validated_metadata_preflight_observability(marker_source)
        if marker_source is not None else {}
    )
    if marker_source is not None:
        if not metadata_preflight_observability:
            record_failure_pattern(
                'STRATEGY_FAMILY_METADATA_OBSERVABILITY_MARKER_INVALID',
                'candidate engine returned a malformed metadata-observability retry marker',
                candidate_id=candidate.get('candidate_id'),
                marker=marker_source,
                immunity_rule='A malformed retry marker cannot be silently dropped or turn into an unpinned research task.',
            )
            return None
        capability = str(metadata_preflight_observability['capability'])
        worker_version = str(metadata_preflight_observability['worker_version'])
        required_capabilities = list(dict.fromkeys([
            *required_capabilities,
            capability,
        ]))
        required_version = worker_version
    resource_ok, resource_state = research_worker_resource_gate(
        required_capabilities=required_capabilities,
        required_version=required_version,
    )
    if not resource_ok:
        return None
    artifact_path = Path(str(candidate.get('artifact_path') or ''))
    candidate_root = Path(
        '/opt/quant-fabric/11_packages/strategy_family_candidates'
    ).resolve()
    try:
        artifact_path = artifact_path.resolve(strict=True)
        artifact_path.relative_to(candidate_root)
    except (OSError, ValueError):
        record_failure_pattern(
            'STRATEGY_FAMILY_ARTIFACT_PATH_OUTSIDE_REGISTRY',
            'candidate engine returned an artifact path outside the Hub research registry',
            candidate_id=candidate.get('candidate_id'),
            artifact_path=str(artifact_path),
            immunity_rule='Only files below strategy_family_candidates may enter inline research tasks.',
        )
        return None
    historical_ranges = (
        requirements.get('oos_historical_ranges')
        if candidate_stage == 'oos_validation'
        else requirements.get('historical_ranges')
    ) or {}
    range_fingerprint = hashlib.sha256(
        json.dumps(historical_ranges, sort_keys=True).encode('utf-8')
    ).hexdigest() if historical_ranges else ''
    range_starts = sorted(
        str(spec.get('start_date') or '').replace('-', '')
        for spec in historical_ranges.values() if isinstance(spec, dict)
    )
    range_ends = sorted(
        str(spec.get('end_date') or '').replace('-', '')
        for spec in historical_ranges.values() if isinstance(spec, dict)
    )
    backfill_timerange = (
        f'{range_starts[0]}-{exclusive_boundary_after_inclusive_date(range_ends[-1])}'
        if range_starts and range_ends else ''
    )
    if candidate_stage == 'data_continuity_repair':
        source_candidate = 'bnb_strategy_family_data_continuity'
    elif candidate_stage == 'data_backfill':
        source_candidate = 'bnb_strategy_family_data_backfill'
    elif candidate_stage in {'lookahead_analysis', 'recursive_analysis'}:
        source_candidate = 'bnb_strategy_family_bias_validation'
    elif candidate_stage == 'walk_forward':
        source_candidate = 'bnb_strategy_family_walk_forward'
    else:
        source_candidate = 'bnb_strategy_family_artifact'
    research_input_artifact = candidate.get('research_input_artifact')
    research_input_artifact_revision = str(
        candidate.get('research_input_artifact_revision') or ''
    )
    metadata_preflight_retry_cohort_id = str(
        candidate.get('metadata_preflight_retry_cohort_id') or ''
    )
    return {
        'candidate': source_candidate,
        'candidate_id': candidate.get('candidate_id'),
        'candidate_stage': candidate_stage,
        'repair_generation': int(candidate.get('repair_generation') or 1),
        'reason': candidate.get('hypothesis'),
        'declared_novelty': candidate.get('declared_novelty'),
        'parent_failure_cluster': candidate.get('parent_failure_cluster'),
        'target_node': resource_state.get('node_id'),
        'target_pair': execution_asset,
        'hot_asset': execution_asset,
        'timeframe': candidate.get('timeframe') or '1h',
        'informative_timeframes': candidate.get('informative_timeframes') or [],
        'data_pairs': data_pairs,
        'informative_pairs': informative_pairs,
        'feature_sidecars': requirements.get('feature_sidecars') or [],
        'required_worker_capabilities': required_capabilities,
        'required_worker_version': required_version,
        # An absent optional marker must stay absent.  An empty object would
        # be interpreted by build_task() as a malformed retry marker.
        'metadata_preflight_observability': (
            metadata_preflight_observability
            if metadata_preflight_observability else None
        ),
        'metadata_preflight_retry_cohort_id': metadata_preflight_retry_cohort_id,
        'needs_informative_pair_bridge': needs_informative_pair_bridge,
        'timerange': (
            backfill_timerange
            if candidate_stage == 'data_backfill'
            else (candidate.get('windows') or {}).get('discovery')
            if candidate_stage == 'data_continuity_repair'
            else (candidate.get('windows') or {}).get(candidate_stage)
            or (candidate.get('windows') or {}).get('oos_validation')
        ),
        'timeframes': (
            sorted(historical_ranges)
            if candidate_stage == 'data_backfill' and historical_ranges
            else ['1h', '4h']
        ),
        'historical_ranges': historical_ranges,
        'data_requirements': candidate.get('data_requirements') or {},
        'time_boundary_contract': requirements.get('time_boundary_contract') or {},
        'windows': candidate.get('windows') or {},
        'range_fingerprint': range_fingerprint,
        'dedup_key': (
            f"strategy_family_data_continuity_{candidate.get('candidate_id')}_{str(candidate.get('artifact_sha256_actual') or '')[:16]}_{str((candidate.get('windows') or {}).get('discovery') or '')}_r{int(candidate.get('repair_generation') or 1)}"
            if candidate_stage == 'data_continuity_repair'
            else f"strategy_family_data_backfill_{candidate.get('candidate_id')}_{range_fingerprint[:16]}_r{int(candidate.get('retry_generation') or 1)}"
            if candidate_stage == 'data_backfill'
            else ''
        ),
        'strategy_class': candidate.get('strategy_class'),
        'artifact_path': str(artifact_path),
        'artifact_sha256': candidate.get('artifact_sha256_actual'),
        'contract_path': candidate.get('contract_path'),
        'contract_sha256': candidate.get('contract_sha256_actual'),
        'research_input_artifact': research_input_artifact,
        'research_input_artifact_revision': research_input_artifact_revision,
        'contract_schema_version': candidate.get('schema_version'),
        'artifact_deploy_scope': candidate.get('artifact_deploy_scope'),
        'gates': (candidate.get('gates') or {}).get(
            candidate.get('candidate_stage')
        ) or {},
        'validation_plan': candidate.get('validation_plan') or {},
        'oos_timerange': (candidate.get('windows') or {}).get('oos_validation'),
        'fee': candidate.get('fee'),
        'slippage_assumption': candidate.get('slippage_assumption'),
        'stake_amount': candidate.get('stake_amount'),
        'max_open_trades': candidate.get('max_open_trades'),
        'resource_state': resource_state,
        'state_fingerprint': state.get('state_fingerprint'),
        'retry_generation': candidate.get('retry_generation'),
        'candidate_lifecycle_stage': candidate.get('stage'),
        'continuity_fingerprint': continuity_proof.get('continuity_fingerprint'),
        'post_continuity_rerun': post_continuity_rerun,
        'dependency_readiness_fingerprint': candidate.get('dependency_readiness_fingerprint'),
        'dependency_attempt_count': candidate.get('dependency_attempt_count'),
        'generated_by': candidate.get('generated_by'),
        'hypothesis_id': candidate.get('hypothesis_id'),
        'single_innovation': candidate.get('single_innovation'),
        'economic_mechanism': candidate.get('economic_mechanism'),
        'expected_regime': candidate.get('expected_regime'),
        'baseline_lineage_sha256': candidate.get('baseline_lineage_sha256'),
        'feature_tags': candidate.get('feature_tags') or [],
        'orthogonality_score': candidate.get('orthogonality_score'),
        'source_gaps': candidate.get('source_gaps') or [],
        'source_cluster_ids': candidate.get('source_cluster_ids') or [],
        'parent_failure_memory_fingerprint': candidate.get('parent_failure_memory_fingerprint'),
        'knowledge_cutoff': candidate.get('knowledge_cutoff'),
        'oos_seal': candidate.get('oos_seal') or {},
        'trial_budget': candidate.get('trial_budget') or {},
        'sealed_oos_id': candidate.get('sealed_oos_id'),
        'cost_model': candidate.get('cost_model') or {},
        'mechanism_spec_sha256': candidate.get('mechanism_spec_sha256'),
        'mechanism_grammar_version': candidate.get('mechanism_grammar_version'),
        'admission_id': candidate.get('admission_id'),
        'admission_contract_sha256': candidate.get('admission_contract_sha256'),
        'execution_contract_sha256': candidate.get('execution_contract_sha256'),
        'builder_translation_contract_sha256': candidate.get('builder_translation_contract_sha256'),
        'semantic_lineage_sha256': candidate.get('semantic_lineage_sha256'),
        'mechanism_lineage_id': candidate.get('mechanism_lineage_id'),
        'mechanism_experiment_sha256': candidate.get('mechanism_experiment_sha256'),
        'mechanism_family_lineage_sha256': candidate.get('mechanism_family_lineage_sha256'),
        'evidence_independence_class': candidate.get('evidence_independence_class'),
        'replication_of_candidate_id': candidate.get('replication_of_candidate_id'),
        'experiment_type': candidate.get('experiment_type'),
        'parent_candidate_ids': candidate.get('parent_candidate_ids') or [],
        'selection_protocol': candidate.get('selection_protocol'),
        'multiplicity_family_id': candidate.get('multiplicity_family_id'),
        'family_trial_count': candidate.get('family_trial_count'),
        'family_trial_budget': candidate.get('family_trial_budget'),
        'required_market_inputs': candidate.get('required_market_inputs') or [],
    }


def bnb_strategy_family_dispatch_wait_state():
    """Explain why a ready research artifact was intentionally not emitted."""
    state = read_json_file(STRATEGY_FAMILY_CANDIDATE_STATE, {}) or {}
    candidate = state.get('active_candidate') if isinstance(
        state.get('active_candidate'), dict
    ) else {}
    if state.get('status') != 'CANDIDATE_READY' or not candidate.get(
        'dispatch_ready'
    ):
        return None
    required_capability = strategy_family_required_capability(candidate)
    requirements = candidate.get('data_requirements') or {}
    required_capabilities = list(dict.fromkeys([
        required_capability,
        *(requirements.get('required_worker_capabilities') or []),
    ]))
    resource_ok, resource_state = research_worker_resource_gate(
        required_capabilities=required_capabilities,
        required_version=requirements.get('required_worker_version'),
    )
    if resource_ok:
        return None
    return {
        'reason': 'research_worker_resource_gate_wait',
        'candidate_id': candidate.get('candidate_id'),
        'candidate_stage': candidate.get('candidate_stage'),
        'required_capability': required_capability,
        'required_capabilities': required_capabilities,
        'resource_gate': resource_state,
    }


def refreshed_strategy_family_artifact_candidate(frontend_refresh):
    """Fail closed instead of dispatching a stale candidate after refresh failure."""
    if str((frontend_refresh or {}).get('status') or '') != 'ok':
        return None
    return bnb_strategy_family_artifact_candidate()


def bnb_strategy_family_radar_candidate():
    """Explore a small family set, then route only evidence-backed rows to OOS."""
    resource_ok, resource_state = l02_resource_gate(
        required_capability='bnb_strategy_family_radar_v1123_24'
    )
    if not resource_ok:
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=8000
    )
    _, fee_rows = _latest_matrix_group(
        eq_rows, 'entry_regime_fee_aware_v1'
    )
    if len({
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in fee_rows
    }) < 4:
        return None
    if any(row.get('fee_aware_target_met') is True for row in fee_rows):
        return None

    windows = _radar_window()
    discovery_task, discovery_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_discovery_v1'
    )
    discovery_variants = {
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in discovery_rows
    }
    if len(discovery_variants) < 6:
        if _radar_task_active(
            'discovery', windows['discovery_window_id']
        ):
            return None
        return {
            'candidate': 'bnb_strategy_family_radar',
            'reason': (
                'the current 15m+1h parent remains fee-after negative; run one '
                'bounded 15m/1h family discovery window before any larger search'
            ),
            'target_pair': DEFAULT_HOT_ASSET,
            'timeframe': '15m',
            'radar_stage': 'discovery',
            'timerange': windows['discovery_timerange'],
            'radar_window_id': windows['discovery_window_id'],
            'resource_state': resource_state,
            'evidence_gate': {
                'source': 'execution_quality_ledger#entry_regime_fee_aware_v1',
                'source_target_met': False,
                'hot_asset': DEFAULT_HOT_ASSET,
            },
        }

    eligible = [
        row for row in discovery_rows if _radar_row_eligible(row)
    ]
    eligible = sorted(
        eligible,
        key=lambda row: (
            float(row.get('profit_factor') or 0),
            float(row.get('net_after_fee_slippage_stress') or row.get('net_pnl') or 0),
        ),
        reverse=True,
    )[:2]
    expansion_task, expansion_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_sample_expansion_v1'
    )
    full_task, full_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_full_coverage_v1'
    )
    coverage_state = read_json_file(DATA_COVERAGE_STATE, {}) or {}
    if (
        not eligible
        and expansion_rows
        and coverage_state.get('backfill_complete') is True
        and coverage_state.get('coverage_gate_passed') is True
    ):
        if not full_rows:
            if _radar_task_active(
                'full_coverage_recheck',
                str(coverage_state.get('coverage_fingerprint') or ''),
            ):
                return None
            source = expansion_rows[0]
            parameter_set = dict(source.get('parameter_set') or {})
            parameter_set['parameter_set_id'] = (
                'full_coverage_1h_trend_4h'
            )
            parameter_set['coverage_fingerprint'] = (
                coverage_state.get('coverage_fingerprint')
            )
            parameter_set['backfill_evidence_ref'] = (
                coverage_state.get('evidence_ref')
            )
            return {
                'candidate': 'bnb_strategy_family_radar',
                'reason': (
                    'historical 1h and 4h coverage passed; rerun the exact '
                    'fixed parent once to separate data-incomplete from '
                    'signal-sparse'
                ),
                'target_pair': DEFAULT_HOT_ASSET,
                'timeframe': '1h',
                'radar_stage': 'full_coverage_recheck',
                'timerange': windows['sample_expansion_timerange'],
                'radar_window_id': str(
                    coverage_state.get('coverage_fingerprint') or ''
                ),
                'parameter_sets': [parameter_set],
                'source_discovery_task_id': expansion_task,
                'resource_state': resource_state,
                'evidence_gate': {
                    'source': DATA_COVERAGE_STATE,
                    'backfill_complete': True,
                    'coverage_gate_passed': True,
                    'coverage_fingerprint': coverage_state.get(
                        'coverage_fingerprint'
                    ),
                    'single_rerun_only': True,
                },
            }
        eligible = [
            row for row in full_rows if _radar_row_eligible(row)
        ]
        eligible = sorted(
            eligible,
            key=lambda row: (
                float(row.get('profit_factor') or 0),
                float(
                    row.get('net_after_fee_slippage_stress')
                    or row.get('net_pnl')
                    or 0
                ),
            ),
            reverse=True,
        )[:2]
        if not eligible:
            return None
        expansion_task = full_task
        expansion_rows = full_rows
    if not eligible:
        thin_positive = [
            row for row in discovery_rows
            if 3 <= int(row.get('total_trades') or 0) < 20
            and float(row.get('profit_factor') or 0) >= 1.05
            and float(
                row.get('net_after_fee_slippage_stress')
                if row.get('net_after_fee_slippage_stress') is not None
                else row.get('net_pnl')
                or 0
            ) > 0
            and float(row.get('exit_reason_unknown_ratio') or 0) <= 0.05
        ]
        thin_positive = sorted(
            thin_positive,
            key=lambda row: (
                float(row.get('profit_factor') or 0),
                float(row.get('net_pnl') or 0),
            ),
            reverse=True,
        )[:1]
        expansion_variants = {
            str(row.get('parameter_set_id') or row.get('variant') or '')
            for row in expansion_rows
        }
        if thin_positive and not expansion_variants:
            if _radar_task_active(
                'sample_expansion',
                windows['sample_expansion_window_id'],
            ):
                return None
            source = thin_positive[0]
            parameter_set = dict(source.get('parameter_set') or {})
            source_id = str(
                source.get('parameter_set_id') or source.get('variant') or ''
            )
            parameter_set['parameter_set_id'] = (
                'sample_expansion_' + source_id
            )
            parameter_set['discovery_source_task_id'] = discovery_task
            parameter_set['discovery_source_variant'] = source_id
            return {
                'candidate': 'bnb_strategy_family_radar',
                'reason': (
                    'discovery produced one cost-adjusted positive but '
                    'sample-thin 1h family; expand only that fixed variant '
                    'to 365 days before OOS'
                ),
                'target_pair': DEFAULT_HOT_ASSET,
                'timeframe': str(source.get('timeframe') or '1h'),
                'radar_stage': 'sample_expansion',
                'timerange': windows['sample_expansion_timerange'],
                'radar_window_id': windows['sample_expansion_window_id'],
                'parameter_sets': [parameter_set],
                'source_discovery_task_id': discovery_task,
                'resource_state': resource_state,
                'evidence_gate': {
                    'source': 'execution_quality_ledger#strategy_family_radar_discovery_v1',
                    'source_task_id': discovery_task,
                    'thin_positive_variant': source_id,
                    'sample_expansion_required': True,
                },
            }
        eligible = [
            row for row in expansion_rows
            if _radar_row_eligible(row)
        ]
        eligible = sorted(
            eligible,
            key=lambda row: (
                float(row.get('profit_factor') or 0),
                float(
                    row.get('net_after_fee_slippage_stress')
                    or row.get('net_pnl')
                    or 0
                ),
            ),
            reverse=True,
        )[:2]
    if not eligible:
        return None
    oos_task, oos_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_oos_v1'
    )
    oos_variants = {
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in oos_rows
    }
    required = {
        'oos_' + str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in eligible
    }
    if required and required.issubset(oos_variants):
        matching_oos = [
            row for row in oos_rows
            if str(row.get('parameter_set_id') or row.get('variant') or '')
            in required
        ]
        if matching_oos and all(
            int(row.get('total_trades') or 0) < 8
            for row in matching_oos
        ):
            return _temporal_robustness_candidate(
                eligible[0],
                expansion_task or discovery_task,
                eq_rows,
                resource_state,
            )
        return None
    if _radar_task_active('oos_validation', windows['oos_window_id']):
        return None
    parameter_sets = []
    for row in eligible:
        parameter_set = dict(row.get('parameter_set') or {})
        source_id = str(
            row.get('parameter_set_id') or row.get('variant') or ''
        )
        parameter_set['parameter_set_id'] = 'oos_' + source_id
        parameter_set['discovery_source_task_id'] = (
            expansion_task or discovery_task
        )
        parameter_set['discovery_source_variant'] = source_id
        parameter_sets.append(parameter_set)
    return {
        'candidate': 'bnb_strategy_family_radar',
        'reason': (
            'discovery produced sample-thick cost-adjusted candidate(s); '
            'validate only those rows on a disjoint OOS window'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '15m',
        'radar_stage': 'oos_validation',
        'timerange': windows['oos_timerange'],
        'radar_window_id': windows['oos_window_id'],
        'parameter_sets': parameter_sets,
        'source_discovery_task_id': expansion_task or discovery_task,
        'resource_state': resource_state,
        'evidence_gate': {
            'source': 'execution_quality_ledger#strategy_family_radar_discovery_v1',
            'source_task_id': expansion_task or discovery_task,
            'eligible_variants': sorted(required),
            'disjoint_oos_required': True,
        },
    }


def bnb_temporal_exit_attribution_candidate():
    """Turn unstable temporal folds into one bounded exit-family diagnosis."""
    temporal_path = f'{LEDGER}/bnb_temporal_robustness_state.json'
    temporal = read_json_file(temporal_path, {}) or {}
    if (
        temporal.get('classification')
        != 'REGIME_CONCENTRATED_OR_UNSTABLE'
        or int(temporal.get('completed_folds') or 0) < 4
    ):
        return None
    failed_folds = [
        fold for fold in (temporal.get('folds') or [])
        if fold.get('verdict') == 'TEMPORAL_WINDOW_FAIL'
    ]
    if len(failed_folds) < 2:
        return None

    resource_ok, resource_state = l02_resource_gate(
        required_capability='bnb_strategy_family_radar_v1123_24'
    )
    if not resource_ok:
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=8000
    )
    _, prior_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_temporal_exit_attribution_v1'
    )
    if len({
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in prior_rows
    }) >= 4:
        return None

    timerange = (
        str(failed_folds[0].get('timerange') or '').split('-', 1)[0]
        + '-'
        + str(failed_folds[-1].get('timerange') or '').split('-', 1)[-1]
    )
    window_id = 'temporal_exit_attribution_' + timerange
    if _radar_task_active('temporal_exit_attribution', window_id):
        return None

    base = {
        'strategy_family': 'trend_regime_parent',
        'timeframe': '1h',
        'roi': {'0': 0.025},
        'stoploss': -0.06,
        'buy_rsi': 58,
        'sell_rsi': 76,
        'entry_signal_mode': 'ema_rsi_adx_4h',
        'adx_threshold': 20,
        'informative_timeframes': ['4h'],
        'fee': 0.0005,
        'slippage_assumption': 0.0005,
    }
    parameter_sets = [
        {
            **base,
            'parameter_set_id': 'failed_slice_exit_' + exit_mode,
            'exit_signal_mode': exit_mode,
        }
        for exit_mode in (
            'rsi_only',
            'ema_only',
            'ema_and_rsi',
            'ema_or_rsi',
        )
    ]
    return {
        'candidate': 'bnb_strategy_family_radar',
        'reason': (
            'the frozen 1h+4h parent passed two historical folds and failed '
            'the two newest folds; freeze entry and isolate exit-family '
            'behavior on the combined failed slice'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '1h',
        'radar_stage': 'temporal_exit_attribution',
        'timerange': timerange,
        'radar_window_id': window_id,
        'parameter_sets': parameter_sets,
        'resource_state': resource_state,
        'evidence_gate': {
            'source': temporal_path,
            'classification': temporal.get('classification'),
            'completed_folds': temporal.get('completed_folds'),
            'pass_folds': temporal.get('pass_folds'),
            'failed_fold_ids': [
                fold.get('fold_id') for fold in failed_folds
            ],
            'frozen_entry': True,
            'single_affected_slice': True,
            'historical_diagnostic_only': True,
        },
    }


def bnb_temporal_regime_selector_candidate():
    """Test one bounded no-trade selector after static exits all fail."""
    scheduler = read_json_file(f'{LEDGER}/strategy_scheduler.json', {}) or {}
    complete_status = scheduler.get('bnb_complete_status') or {}
    next_experiment = complete_status.get('next_experiment') or {}
    failure_cluster = complete_status.get('temporal_failure_cluster') or {}
    if (
        next_experiment.get('type') != 'temporal_regime_selector'
        or next_experiment.get('state') != 'READY'
        or failure_cluster.get('state') != 'STATIC_EXIT_FAMILY_4_OF_4_REJECTED'
    ):
        return None
    temporal_path = f'{LEDGER}/bnb_temporal_robustness_state.json'
    temporal = read_json_file(temporal_path, {}) or {}
    if (
        temporal.get('classification')
        != 'REGIME_CONCENTRATED_OR_UNSTABLE'
        or int(temporal.get('completed_folds') or 0) < 4
    ):
        return None

    resource_ok, resource_state = l02_resource_gate(
        required_capability='bnb_strategy_family_radar_v1123_24'
    )
    if not resource_ok:
        return None
    eq_rows = recent_jsonl_records(
        f'{LEDGER}/execution_quality_ledger.jsonl', limit=8000
    )
    source_task_id, exit_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_radar_temporal_exit_attribution_v1'
    )
    exit_rows_by_variant = {
        str(row.get('parameter_set_id') or row.get('variant') or ''): row
        for row in exit_rows
        if row.get('net_pnl') is not None
    }
    if len(exit_rows_by_variant) < 4 or any(
        float(row.get('net_pnl') or 0) >= 0
        for row in exit_rows_by_variant.values()
    ):
        return None
    loss_clusters = {
        str(row.get('cost_failure_reason') or '')
        for row in exit_rows_by_variant.values()
    }
    required_clusters = {
        'stop_loss_dominant',
        'exit_signal_loss_dominant',
    }
    if not required_clusters.issubset(loss_clusters):
        return None

    _, prior_rows = _latest_matrix_group(
        eq_rows, 'strategy_family_temporal_regime_selector_v1'
    )
    if len({
        str(row.get('parameter_set_id') or row.get('variant') or '')
        for row in prior_rows
    }) >= 3:
        return None

    failed_folds = [
        fold for fold in (temporal.get('folds') or [])
        if fold.get('verdict') == 'TEMPORAL_WINDOW_FAIL'
    ]
    if len(failed_folds) < 2:
        return None
    timerange = (
        str(failed_folds[0].get('timerange') or '').split('-', 1)[0]
        + '-'
        + str(failed_folds[-1].get('timerange') or '').split('-', 1)[-1]
    )
    source_fingerprint = hashlib.sha256(
        json.dumps(
            {
                'source_task_id': source_task_id,
                'timerange': timerange,
                'loss_clusters': sorted(loss_clusters),
            },
            sort_keys=True,
        ).encode('utf-8')
    ).hexdigest()[:16]
    window_id = (
        'temporal_regime_selector_' + timerange + '_' + source_fingerprint
    )
    if _radar_task_active('temporal_regime_selector', window_id):
        return None

    base = {
        'strategy_family': 'trend_regime_parent',
        'timeframe': '1h',
        'roi': {'0': 0.025},
        'stoploss': -0.06,
        'buy_rsi': 58,
        'sell_rsi': 76,
        'entry_signal_mode': 'ema_rsi_adx_4h',
        'exit_signal_mode': 'rsi_only',
        'informative_timeframes': ['4h'],
        'fee': 0.0005,
        'slippage_assumption': 0.0005,
    }
    parameter_sets = [
        {
            **base,
            'parameter_set_id': f'failed_slice_regime_adx{threshold}',
            'adx_threshold': threshold,
            'regime_consensus': f'local_and_4h_adx_ge_{threshold}',
        }
        for threshold in (20, 25, 30)
    ]
    control = exit_rows_by_variant.get('failed_slice_exit_rsi_only') or {}
    return {
        'candidate': 'bnb_strategy_family_radar',
        'reason': (
            'all four static exit families failed on the two newest folds; '
            'freeze ROI/stop/RSI exit and test whether stronger local+4h ADX '
            'can reject the losing regime before adding a dynamic exit family'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '1h',
        'radar_stage': 'temporal_regime_selector',
        'timerange': timerange,
        'radar_window_id': window_id,
        'parameter_sets': parameter_sets,
        'source_discovery_task_id': source_task_id,
        'resource_state': resource_state,
        'evidence_gate': {
            'source': (
                'execution_quality_ledger'
                '#strategy_family_radar_temporal_exit_attribution_v1'
            ),
            'source_task_id': source_task_id,
            'source_variants': sorted(exit_rows_by_variant),
            'source_loss_clusters': sorted(loss_clusters),
            'source_control_net_pnl': control.get('net_pnl'),
            'source_control_profit_factor': control.get('profit_factor'),
            'source_control_stop_loss': (
                (control.get('exit_reason_stdout_tag_stats') or {})
                .get('stop_loss', {})
                .get('profit_abs')
            ),
            'frozen_exit': True,
            'single_affected_slice': True,
            'historical_diagnostic_only': True,
            'selector_semantics': (
                'stronger_local_and_4h_adx_is_a_no_trade_filter'
            ),
        },
        'success_gates': {
            'all_three_variants_required': True,
            'minimum_trades_per_variant': 8,
            'must_improve_over_control_pf': control.get('profit_factor'),
            'must_improve_cost_adjusted_net': True,
            'must_reduce_stop_loss_cluster': True,
            'pass_fold_replay_required_before_candidate': True,
            'verified_positive_unchanged_until_multi_window_gate': True,
        },
    }


def pair_slug(pair):
    return str(pair or '').replace('/', '_').replace(':', '_').replace('-', '_').lower()

def parse_record_time(rec):
    ts = str(rec.get('timestamp') or rec.get('created_at') or rec.get('generated_at') or '')
    if not ts:
        return None
    try:
        normalized = ts.replace('Z', '+00:00')
        if hasattr(datetime, 'fromisoformat'):
            return datetime.fromisoformat(normalized)
        match = re.match(
            r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})'
            r'(?:\.(\d+))?([+-]\d{2}:\d{2})?$',
            normalized,
        )
        if not match:
            return None
        base, micros, offset = match.groups()
        parsed = datetime.strptime(base, '%Y-%m-%dT%H:%M:%S')
        if micros:
            parsed = parsed.replace(
                microsecond=int((micros + '000000')[:6])
            )
        if offset:
            sign = 1 if offset[0] == '+' else -1
            hours, minutes = [
                int(value) for value in offset[1:].split(':', 1)
            ]
            parsed = parsed.replace(
                tzinfo=timezone(
                    sign * timedelta(hours=hours, minutes=minutes)
                )
            )
        else:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except Exception:
        return None

def record_mentions_pair(rec, pair):
    blob = text_blob(rec)
    pair_l = str(pair or '').lower()
    slug_l = pair_slug(pair)
    return bool(pair_l and pair_l in blob) or bool(slug_l and slug_l in blob)

def explicit_pair_matches(rec, pair):
    expected = str(pair or '')
    if not expected:
        return False
    details = rec.get('details') if isinstance(rec.get('details'), dict) else {}
    params = rec.get('params') if isinstance(rec.get('params'), dict) else {}
    values = []
    for container in (rec, details, params):
        for key in ('pair', 'target_pair'):
            if container.get(key):
                values.append(container.get(key))
        for key in ('pairs', 'target_pairs'):
            if isinstance(container.get(key), list):
                values.extend(container.get(key))
    return any(str(v) == expected for v in values)

def is_freqai_data_coverage_result(rec):
    task_id = str(rec.get('task_id') or '')
    task_type = str(rec.get('task_type') or rec.get('source_metric') or '')
    summary = str(rec.get('summary') or '')
    details = rec.get('details') if isinstance(rec.get('details'), dict) else {}
    return (
        'freqai_data_coverage' in task_id or
        task_type == 'freqtrade_download_sample_data' or
        summary.startswith('freqtrade_download_sample_data') or
        details.get('purpose') == 'freqai_data_coverage_precheck' or
        details.get('triggered_by') == 'observer_freqai_crosspair_research_only_activation_v1'
    )

def is_cold_observe_source_record(rec):
    status = str(rec.get('status') or '').lower()
    summary = str(rec.get('summary') or rec.get('root_cause') or '').lower()
    next_action = str(rec.get('next_action') or '').lower()
    if status == 'cold_observe':
        return True
    if status in {
        'cold_observe_active_skip',
        'cold_observe_superseded',
        'cold_observe_superseded_matcher_corrected',
        'patched_and_verified',
    }:
        return False
    if 'enters cold_observe' in summary or 'held in cold_observe' in summary:
        return True
    if 'cold_observe_until' in next_action:
        return True
    return False

def record_l02_capability_decision(status, summary, **extra):
    event = {
        'event': 'l02_capability_decision',
        'organ': 'observer_candidate_bridge_v1',
        'capability': 'freqai_crosspair_research_only_activation_v1',
        'status': status,
        'summary': summary,
        'timestamp': now_iso(),
    }
    event.update(extra)
    append_jsonl(f'{LEDGER}/l02_capability_decisions.jsonl', event)

def l02_decision_recorded_today(status, pair=''):
    today_dash = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    today_tag = datetime.now(timezone.utc).strftime('%Y%m%d')
    errors = []
    for rec in iter_jsonl(f'{LEDGER}/l02_capability_decisions.jsonl', errors):
        if str(rec.get('status') or '') != status:
            continue
        if pair and not record_mentions_pair(rec, pair):
            continue
        ts = str(rec.get('timestamp') or rec.get('created_at') or '')
        if today_dash in ts or today_tag in ts:
            return True
    return False

def observer_freqai_activation_state():
    cap = read_json_file(f'{LEDGER}/l02_capability_ledger.json', {}) or {}
    state = cap.get('observer_freqai_crosspair_research_only_activation_v1')
    if not isinstance(state, dict):
        return {
            'active': False,
            'status': '',
            'dry_run_status': '',
            'source': f'{LEDGER}/l02_capability_ledger.json',
            'reason': 'activation_state_missing',
        }
    status = str(state.get('status') or '').upper()
    dry_run_status = str(state.get('dry_run_status') or '').lower()
    active = status == 'LIVE_ACTIVATED' or dry_run_status == 'live_activated'
    return {
        'active': active,
        'status': status,
        'dry_run_status': dry_run_status,
        'source': f'{LEDGER}/l02_capability_ledger.json',
        'absorbed_at': state.get('absorbed_at'),
        'reason': 'live_activated' if active else 'not_live_activated',
    }

def text_blob(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, default=str).lower()
    except Exception:
        return str(obj).lower()

def recent_jsonl_records(path, limit=5000):
    result = read_jsonl_tail(path, limit=limit, max_bytes=16 * 1024 * 1024)
    rows = result['records']
    errors = result['errors']
    if errors:
        signature = hashlib.sha256(
            json.dumps(errors, sort_keys=True).encode()
        ).hexdigest()
        if signature not in _REPORTED_JSONL_ERROR_SIGNATURES:
            _REPORTED_JSONL_ERROR_SIGNATURES.add(signature)
            record_bridge_event(
                'unquarantined_jsonl_parse_errors_observed',
                f'new parse errors while reading {path}',
                errors=errors,
            )
    return rows

def classify_freqai_failure(record):
    blob = text_blob(record)
    if any(s in blob for s in ('no data', 'data not found', 'no pair data', 'missing data', 'no history', 'download data', 'not enough data')):
        return 'data_gap'
    if any(s in blob for s in ('insufficient history', 'startup_candle', 'not enough timerange', 'not enough candles')):
        return 'insufficient_history'
    if any(s in blob for s in ('pair unsupported', 'unsupported pair', 'market not found', 'symbol not found', 'invalid pair', 'pair is not tradable')):
        return 'pair_unsupported'
    if any(s in blob for s in ('config', 'configuration', 'freqaimodel', 'freqai config', 'freqai parameter')):
        return 'config_gap'
    if any(s in blob for s in ('traceback', 'handler', 'list_strategies', 'export_missing', 'no_backtest_export_file_found')):
        return 'handler_gap'
    return 'unknown_failure'

def failure_pattern_recorded_today(pattern_name, pair=''):
    today_dash = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    today_tag = datetime.now(timezone.utc).strftime('%Y%m%d')
    errors = []
    for rec in iter_jsonl(f'{LEDGER}/failure_patterns.jsonl', errors):
        if str(rec.get('pattern_name') or '') != pattern_name:
            continue
        if pair and str(rec.get('pair') or '') != pair:
            continue
        ts = str(rec.get('timestamp') or rec.get('created_at') or '')
        if today_dash in ts or today_tag in ts:
            return True
    return False

def freqai_cold_observe_state(pair):
    """Return whether a pair is still blocked by cold_observe.

    A later successful FreqAI data-coverage precheck supersedes cold_observe.
    This keeps SOL from blind retry loops while allowing evidence-driven thawing.
    """
    latest_cold = None
    for path in (f'{LEDGER}/self_audit_actions.jsonl', f'{LEDGER}/l02_capability_decisions.jsonl'):
        for rec in recent_jsonl_records(path):
            if 'cold_observe' not in text_blob(rec):
                continue
            if not is_cold_observe_source_record(rec):
                continue
            if not record_mentions_pair(rec, pair):
                continue
            rec_time = parse_record_time(rec)
            if latest_cold is None or (rec_time and rec_time > (latest_cold.get('time') or rec_time)):
                latest_cold = {
                    'time': rec_time,
                    'timestamp': str(rec.get('timestamp') or rec.get('created_at') or ''),
                    'source': path,
                    'summary': rec.get('summary') or rec.get('root_cause') or rec.get('status'),
                    'record_status': rec.get('status'),
                }
    if not latest_cold:
        return {'blocked': False, 'status': 'no_cold_observe_record', 'pair': pair}

    cold_time = latest_cold.get('time')
    latest_success = None
    for rec in recent_jsonl_records(f'{LEDGER}/results.jsonl'):
        if not explicit_pair_matches(rec, pair):
            continue
        if not is_freqai_data_coverage_result(rec):
            continue
        rec_time = parse_record_time(rec)
        if cold_time and rec_time and rec_time <= cold_time:
            continue
        status = str(rec.get('status') or '').lower()
        details = rec.get('details') if isinstance(rec.get('details'), dict) else {}
        result_status = str(details.get('result_status') or '').lower()
        if status == 'success' or result_status == 'success':
            if latest_success is None or (rec_time and rec_time > (latest_success.get('time') or rec_time)):
                latest_success = {
                    'time': rec_time,
                    'timestamp': str(rec.get('timestamp') or rec.get('created_at') or ''),
                    'source': f'{LEDGER}/results.jsonl',
                    'task_id': rec.get('task_id'),
                    'summary': rec.get('summary'),
                    'result_file': details.get('result_file') or details.get('evidence_file'),
                }
    if latest_success:
        return {
            'blocked': False,
            'status': 'cold_observe_superseded_by_data_coverage_success',
            'pair': pair,
            'cold_observe': {k: v for k, v in latest_cold.items() if k != 'time'},
            'superseded_by': {k: v for k, v in latest_success.items() if k != 'time'},
        }
    return {
        'blocked': True,
        'status': 'cold_observe_active',
        'pair': pair,
        'cold_observe': {k: v for k, v in latest_cold.items() if k != 'time'},
        'reason': 'No later successful FreqAI data coverage evidence was found.',
    }

def freqai_fee_drag_evidence():
    btc_pair = 'BTC/USDT'
    if not pair_in_hot_scope(btc_pair):
        if not l02_decision_recorded_today('cold_suppressed_non_hot_freqai_fee_drag', btc_pair):
            record_l02_capability_decision(
                'cold_suppressed_non_hot_freqai_fee_drag',
                'BTC FreqAI fee_drag optimization is historical COLD evidence and is suppressed while BNB/USDT:USDT is the HOT factory asset.',
                pair=btc_pair,
                hot_asset=current_hot_asset(),
                source='stage5_hub_purification_hot_scope_guard',
                live_forbidden=True,
                deploy_forbidden=True,
                task_generation_allowed=False,
            )
            record_failure_pattern(
                'observer_non_hot_freqai_fee_drag_residual_suppressed',
                'Observer still had a BTC FreqAI fee_drag candidate path; Stage5 HOT scope guard suppresses it as COLD while preserving audit evidence.',
                status='mitigated',
                severity='low',
                pair=btc_pair,
                hot_asset=current_hot_asset(),
                immunity_rule='Observer research candidates must pass pair_in_hot_scope before task generation; COLD fee_drag evidence remains audit-only.',
            )
        return None
    cap = read_json_file(f'{LEDGER}/l02_capability_ledger.json', {}) or {}
    matrix = cap.get('freqai_evidence_matrix') if isinstance(cap.get('freqai_evidence_matrix'), dict) else {}
    btc = matrix.get('btc') if isinstance(matrix.get('btc'), dict) else {}
    btc_blob = text_blob(btc)
    if str(btc.get('status') or '').lower() not in {'verified', 'active', 'open'}:
        return None
    if 'fee_drag' not in btc_blob and 'fee drag' not in btc_blob:
        return None
    latest = None
    for rec in recent_jsonl_records(f'{LEDGER}/execution_quality_ledger.jsonl'):
        if not record_mentions_pair(rec, 'BTC/USDT'):
            continue
        blob = text_blob(rec)
        if FREQAI_STRATEGY.lower() not in blob or 'fee_drag' not in blob:
            continue
        rec_time = parse_record_time(rec)
        if latest is None or (rec_time and rec_time > (latest.get('time') or rec_time)):
            latest = {'time': rec_time, 'record': rec}
    if not latest:
        return {
            'pair': 'BTC/USDT',
            'strategy': FREQAI_STRATEGY,
            'model': FREQAI_MODEL,
            'source': f'{LEDGER}/l02_capability_ledger.json',
            'capability_matrix_btc': btc,
            'cost_failure_reason': 'fee_drag',
            'evidence_quality_record_found': False,
        }
    rec = latest['record']
    details = rec.get('details') if isinstance(rec.get('details'), dict) else {}
    return {
        'pair': 'BTC/USDT',
        'strategy': FREQAI_STRATEGY,
        'model': FREQAI_MODEL,
        'evidence_source': f'{LEDGER}/execution_quality_ledger.jsonl',
        'capability_source': f'{LEDGER}/l02_capability_ledger.json',
        'capability_matrix_btc': btc,
        'source_task_id': rec.get('task_id'),
        'quality_score': rec.get('quality_score') or details.get('quality_score'),
        'net_after_fee': rec.get('net_after_fee') or details.get('net_after_fee'),
        'fee_estimate': rec.get('fee_estimate') or details.get('fee_estimate'),
        'cost_failure_reason': rec.get('cost_failure_reason') or details.get('cost_failure_reason') or 'fee_drag',
        'evidence_quality_record_found': True,
    }

def record_freqai_fee_drag_candidate_once():
    evidence = freqai_fee_drag_evidence()
    if not evidence:
        return None
    if l02_decision_recorded_today('freqai_fee_drag_parameter_optimization_candidate', 'BTC/USDT'):
        return evidence
    decision = dict(evidence)
    decision.update({
        'recommended_path': 'observer_research_only_freqai_fee_drag_optimization',
        'task_protocol': 'freqtrade_min_backtest_fee_drag_canary',
    })
    record_l02_capability_decision(
        'freqai_fee_drag_parameter_optimization_candidate',
        'BTC FreqAI fee_drag evidence is verified; eligible for research-only optimization canary when resource/dedup gates pass',
        decision=decision,
    )
    return evidence

def freqai_fee_drag_optimization_candidate(activation_state):
    evidence = freqai_fee_drag_evidence()
    if not evidence:
        return None
    if not activation_state.get('active'):
        return None
    return {
        'candidate': 'freqai_fee_drag_optimization',
        'reason': 'BTC FreqAI fee_drag verified in l02_capability_ledger; run research-only cost-sensitivity min_backtest canary',
        'target_pair': 'BTC/USDT',
        'timeframe': FREQAI_TIMEFRAME,
        'timerange': FREQAI_TIMERANGE,
        'fee_drag_evidence': evidence,
        'parameter_set': {
            'parameter_set_id': 'fee_drag_cost_sensitivity_v1',
            'fee': 0.00075,
            'stake_amount': 100,
            'max_open_trades': 1,
            'hypothesis': 'If gross edge is real but fee drag dominates, reduced cost assumption should show improved net result; if still weak, strategy remains demote/repair candidate.',
        },
        'parameter_sets': [
            {'parameter_set_id': 'baseline_observed_fee', 'fee': 0.001, 'stake_amount': 100, 'max_open_trades': 1},
            {'parameter_set_id': 'reduced_fee_sensitivity', 'fee': 0.00075, 'stake_amount': 100, 'max_open_trades': 1},
        ],
        'activation_state': activation_state,
    }

def worker_resource_gate(
    node_id,
    required_capability=None,
    required_capabilities=None,
    required_version=None,
    task_risk_class=None,
):
    state = read_json_file(f'{LEDGER}/latest_node_state.json', {}) or {}
    worker = ((state.get('workers') or {}).get(node_id) or {})
    if not worker:
        return False, {
            'node_id': node_id,
            'reason': f'{node_id} state missing',
            'source': f'{LEDGER}/latest_node_state.json',
        }
    required = set(required_capabilities or [])
    if required_capability:
        required.add(required_capability)
    dispatch_gate = evaluate_worker_dispatch(
        node_id,
        required_capabilities=sorted(required),
        required_version=required_version,
        require_idle=True,
        task_risk_class=task_risk_class,
    )
    cpu = worker.get('cpu_percent')
    mem_total = worker.get('memory_gb')
    mem_used = worker.get('memory_used_gb')
    disk_free = worker.get('disk_free_gb')
    current_task = str(worker.get('current_task') or '')
    heartbeat_age = dispatch_gate.get('canonical_runtime_age_seconds')
    manifest = read_json_file(WORKER_MANIFEST, {}) or {}
    package_hash = str(worker.get('package_hash') or '')
    manifest_hash = str(manifest.get('package_hash') or '')
    capabilities = set(worker.get('capabilities') or [])
    missing_capabilities = sorted(required - capabilities)
    worker_version = str(worker.get('worker_version') or '')
    version_ok = (
        not required_version
        or worker_version_tuple(worker_version)
        >= worker_version_tuple(required_version)
    )
    try:
        mem_avail = float(mem_total) - float(mem_used)
    except Exception:
        mem_avail = None
    ok = bool(dispatch_gate.get('dispatch_eligible'))
    reasons = list(dispatch_gate.get('blockers') or [])
    try:
        if cpu is not None and float(cpu) > 75:
            ok = False; reasons.append(f'cpu_high:{cpu}')
    except Exception:
        pass
    if mem_avail is not None and mem_avail < 2.0:
        ok = False; reasons.append(f'mem_avail_low:{mem_avail:.2f}GB')
    try:
        if disk_free is not None and float(disk_free) < 20:
            ok = False; reasons.append(f'disk_free_low:{disk_free}')
    except Exception:
        pass
    return ok, {
        'node_id': node_id,
        'cpu_percent': cpu,
        'memory_gb': mem_total,
        'memory_used_gb': mem_used,
        'memory_available_gb_estimate': mem_avail,
        'disk_free_gb': disk_free,
        'current_task': current_task,
        'heartbeat_age_seconds': heartbeat_age,
        'worker_package_hash': package_hash,
        'manifest_package_hash': manifest_hash,
        'worker_version': worker_version,
        'required_worker_version': required_version,
        'worker_version_match': version_ok,
        'required_capability': required_capability,
        'required_capabilities': sorted(required),
        'missing_capabilities': missing_capabilities,
        'required_capability_present': (
            required_capability in capabilities
            if required_capability
            else None
        ),
        'administrator_recovery_required': 'administrator_recovery_required' in reasons,
        'worker_runtime_blockers': dispatch_gate.get('blockers') or [],
        'dispatch_eligible': ok,
        'dispatch_gate': dispatch_gate,
        'reasons': reasons,
        'source': f'{LEDGER}/latest_node_state.json',
    }


def l02_resource_gate(required_capability=None):
    return worker_resource_gate(
        ACTIVE_WORKER_DEFAULT, required_capability=required_capability
    )


def research_worker_resource_gate(
    required_capabilities=None,
    required_version=None,
    preferred_nodes=None,
):
    """Select the first healthy, identity-proven worker for research tasks."""
    preferred_nodes = tuple(preferred_nodes or active_worker_nodes())
    attempts = []
    eligible = []
    for node_id in preferred_nodes:
        ok, detail = worker_resource_gate(
            node_id,
            required_capabilities=required_capabilities,
            required_version=required_version,
            task_risk_class='RESEARCH_EXECUTION',
        )
        attempts.append(detail)
        if ok:
            eligible.append((node_id, detail))
    if any(
        (detail.get('dispatch_gate') or {}).get('decision') == 'DEFER_EXTERNAL_BLOCKER'
        and detail.get('administrator_recovery_required') is True
        for detail in attempts
    ):
        return False, {
            'node_id': '',
            'selection_policy': 'external_recovery_before_research_dispatch',
            'preferred_nodes': list(preferred_nodes),
            'attempts': attempts,
            'reasons': ['external_worker_recovery_required'],
            'source': f'{LEDGER}/latest_node_state.json',
        }
    if eligible:
        node_id, detail = eligible[0]
        detail['selection_policy'] = 'capability_then_preference'
        detail['preferred_nodes'] = list(preferred_nodes)
        detail['fallback_used'] = node_id != preferred_nodes[0]
        return True, detail
    return False, {
        'node_id': '',
        'selection_policy': 'capability_then_preference',
        'preferred_nodes': list(preferred_nodes),
        'attempts': attempts,
        'reasons': ['no_eligible_research_worker', 'worker_dispatch_deferred'],
        'source': f'{LEDGER}/latest_node_state.json',
    }

def freqai_matrix_state():
    state = {
        'strategy': FREQAI_STRATEGY,
        'model': FREQAI_MODEL,
        'pairs': {p: {'status': 'missing', 'source': ''} for p in FREQAI_REQUIRED_PAIRS},
        'failures': {},
        'sources': [
            f'{LEDGER}/l02_capability_ledger.json',
            f'{LEDGER}/results.jsonl',
            f'{LEDGER}/execution_quality_ledger.jsonl',
        ],
    }

    cap = read_json_file(f'{LEDGER}/l02_capability_ledger.json', {}) or {}
    p2 = cap.get('p2_005_absorption') if isinstance(cap.get('p2_005_absorption'), dict) else {}
    canaries = p2.get('canary_results') if isinstance(p2.get('canary_results'), dict) else {}
    for key, pair in (('bnb', 'BNB/USDT'), ('btc', 'BTC/USDT'), ('eth', 'ETH/USDT'), ('sol', 'SOL/USDT')):
        rec = canaries.get(key) if isinstance(canaries.get(key), dict) else {}
        if str(rec.get('result') or '').lower() == 'success':
            state['pairs'][pair] = {'status': 'success', 'source': 'l02_capability_ledger.p2_005_absorption.canary_results', 'task_id': rec.get('task_id')}

    for path in (f'{LEDGER}/execution_quality_ledger.jsonl', f'{LEDGER}/results.jsonl'):
        for rec in recent_jsonl_records(path):
            details = rec.get('details') if isinstance(rec.get('details'), dict) else {}
            params = rec.get('params') if isinstance(rec.get('params'), dict) else {}
            actual_strategy = (
                details.get('strategy') or details.get('strategy_class') or
                params.get('strategy') or params.get('strategy_class') or
                rec.get('strategy') or rec.get('strategy_class') or ''
            )
            is_freqai_record = (
                str(actual_strategy) == FREQAI_STRATEGY or
                bool(details.get('freqai_backtest') or rec.get('freqai_backtest') or params.get('freqai_strategy') or details.get('is_freqai') or params.get('is_freqai'))
            )
            if not is_freqai_record:
                continue
            blob = text_blob(rec)
            pair = details.get('pair') or params.get('pair') or rec.get('pair')
            if isinstance(pair, list):
                pair = pair[0] if pair else ''
            pair = str(pair or '')
            if pair not in state['pairs']:
                for p in state['pairs']:
                    if p.lower() in blob:
                        pair = p
                        break
            if pair not in state['pairs']:
                continue
            status = str(rec.get('status') or details.get('result_status') or rec.get('verdict') or '').lower()
            if 'success' in status or 'net_positive' in status or details.get('returncode') == 0:
                state['pairs'][pair] = {'status': 'success', 'source': path, 'task_id': rec.get('task_id'), 'summary': rec.get('summary')}
            elif any(x in status for x in ('fail', 'partial', 'error')) or any(x in blob for x in ('failed', 'error', 'traceback', 'no_backtest_export_file_found')):
                failure_class = classify_freqai_failure(rec)
                state['failures'][pair] = {'status': 'failed', 'failure_class': failure_class, 'source': path, 'task_id': rec.get('task_id'), 'summary': rec.get('summary')}
                if state['pairs'][pair].get('status') != 'success':
                    state['pairs'][pair] = state['failures'][pair]
    gaps = [p for p, v in state['pairs'].items() if v.get('status') != 'success']
    state['gaps'] = gaps
    return state

def freqai_research_candidates():
    market_context = latest_market_context()
    resource_ok, resource_state = l02_resource_gate()
    matrix = freqai_matrix_state()
    activation_state = observer_freqai_activation_state()
    fee_drag_candidate = record_freqai_fee_drag_candidate_once()
    if not resource_ok:
        record_l02_capability_decision(
            'resource_gate_blocked',
            'FreqAI cross-pair research-only activation blocked by L02 resource gate',
            resource_state=resource_state,
            matrix_gaps=matrix.get('gaps', []),
            market_context=market_context,
            activation_state=activation_state,
            fee_drag_candidate=fee_drag_candidate,
        )
        return []
    candidates = []
    fee_drag_task_candidate = freqai_fee_drag_optimization_candidate(activation_state)
    if fee_drag_task_candidate:
        candidates.append(fee_drag_task_candidate)
    for pair in matrix.get('gaps', []):
        failure = matrix.get('failures', {}).get(pair) or {}
        fclass = failure.get('failure_class')
        cold_state = freqai_cold_observe_state(pair)
        if cold_state.get('blocked'):
            if not l02_decision_recorded_today('cold_observe_active_skip', pair):
                record_l02_capability_decision(
                    'cold_observe_active_skip',
                    f'FreqAI {pair} candidate skipped because cold_observe is still active',
                    pair=pair,
                    cold_observe_state=cold_state,
                    failure=failure,
                    matrix_state=matrix,
                )
            continue
        if cold_state.get('status') == 'cold_observe_superseded_by_data_coverage_success':
            if not l02_decision_recorded_today('cold_observe_superseded', pair):
                record_l02_capability_decision(
                    'cold_observe_superseded',
                    f'FreqAI {pair} cold_observe lifted by later data coverage success',
                    pair=pair,
                    cold_observe_state=cold_state,
                    failure=failure,
                )
        if fclass in ('data_gap', 'insufficient_history'):
            pattern_name = f'freqai_crosspair_{fclass}'
            if not failure_pattern_recorded_today(pattern_name, pair):
                record_failure_pattern(
                    pattern_name,
                    f'FreqAI {pair} cross-pair classified as {fclass}; route to data_coverage_precheck/incremental download before any backtest retry',
                    status='mitigated_by_data_coverage_precheck',
                    severity='low',
                    pair=pair,
                    failure=failure,
                    immunity_rule='Data/history gaps must generate coverage precheck or incremental download before any FreqAI cross-pair backtest retry.',
                )
            candidates.append({
                'candidate': 'freqai_data_coverage_precheck',
                'reason': f'FreqAI {pair} evidence gap classified as {fclass}; precheck/download data before retrying backtest',
                'target_pair': pair,
                'timeframe': FREQAI_TIMEFRAME,
                'timerange': FREQAI_TIMERANGE,
                'failure_class': fclass,
                'failure_source': failure.get('source'),
                'activation_state': activation_state,
                'cold_observe_state': cold_state,
            })
            continue
        if fclass == 'pair_unsupported':
            record_l02_capability_decision(
                'cold_observe',
                f'FreqAI {pair} cross-pair held in cold_observe due to pair_unsupported',
                pair=pair,
                failure=failure,
                matrix_state=matrix,
                cold_observe_state=cold_state,
            )
            continue
        if fclass in ('config_gap', 'handler_gap'):
            pattern_name = f'freqai_crosspair_{fclass}'
            if not failure_pattern_recorded_today(pattern_name, pair):
                record_failure_pattern(
                    pattern_name,
                    f'FreqAI {pair} cross-pair blocked by {fclass}; create Hub/Codex repair candidate rather than blind retry',
                    status='codex_candidate' if fclass == 'handler_gap' else 'hub_repair_candidate',
                    severity='medium',
                    pair=pair,
                    failure=failure,
                    immunity_rule='Classify FreqAI cross-pair failures before retry; config/handler gaps become repair candidates, not blind backtests.',
                )
            continue
        candidates.append({
            'candidate': 'freqai_cross_pair_research',
            'reason': f'FreqAI evidence matrix gap for {pair}; run research-only backtest under live_forbidden/deploy_forbidden gates',
            'target_pair': pair,
            'timeframe': FREQAI_TIMEFRAME,
            'timerange': FREQAI_TIMERANGE,
            'matrix_state': matrix.get('pairs', {}).get(pair, {}),
            'activation_state': activation_state,
            'cold_observe_state': cold_state,
        })
    if candidates:
        record_l02_capability_decision(
            'research_candidates_ready',
            f'FreqAI evidence gaps produced {len(candidates)} research-only candidate(s)',
            candidates=candidates,
            resource_state=resource_state,
            market_context=market_context,
            matrix_state=matrix,
            activation_state=activation_state,
            fee_drag_candidate=fee_drag_candidate,
        )
    return candidates

def task_sort_key(task):
    params = task.get('params') if isinstance(task.get('params'), dict) else {}
    source_metric = str(task.get('source_metric') or '')
    is_freqai_research = source_metric.startswith('freqai_') and params.get('research_only') is True
    closes_new_family_wait = source_metric in {
        'bnb_strategy_family_artifact',
        'bnb_strategy_family_data_backfill',
        'bnb_strategy_family_bias_validation',
        'bnb_strategy_family_walk_forward',
    }
    return (
        1 if closes_new_family_wait else 0,
        1 if is_freqai_research else 0,
        int(params.get('priority') or 0),
        str(task.get('task_id') or ''),
    )

def latest_market_context():
    density = latest_jsonl_record(f'{LEDGER}/opportunity_density_ledger.jsonl')
    regime_pb = latest_jsonl_record(f'{LEDGER}/regime_playbook.jsonl')  # L3.5: detector-based regime
    scheduler = read_json_file(f'{LEDGER}/strategy_scheduler.json', {}) or {}
    # Merge detector regime: prefer detector over density-based regime
    detector_regime = regime_pb.get('regime') if regime_pb else None
    detector_bias = regime_pb.get('bias') if regime_pb else None
    return {
        'density_score': density.get('density_score', scheduler.get('density_score')),
        'best_action': density.get('best_action'),
        'tradable': density.get('tradable'),
        'market_state': density.get('state') or scheduler.get('market_state') or 'UNKNOWN_WITH_REASON',
        'regime': detector_regime or density.get('regime') or scheduler.get('current_regime') or 'unknown',
        'regime_bias': detector_bias or 'unknown',
        'regime_confidence': density.get('regime_confidence') or scheduler.get('regime_confidence'),
        'density_timestamp': density.get('timestamp'),
        'evidence_path': density.get('evidence_path') or f'{LEDGER}/opportunity_density_ledger.jsonl',
        'regime_playbook_path': f'{LEDGER}/regime_playbook.jsonl',
        'scheduler_path': f'{LEDGER}/strategy_scheduler.json',
    }

def market_scheduler_action(candidate_key, handler_info, market_context):
    try:
        density = int(market_context.get('density_score') or 0)
    except Exception:
        density = 0
    priority = int(handler_info.get('priority') or 0)
    if handler_info.get('research_only'):
        return 'RESEARCH_ONLY', 'research-only evidence builder; live/deploy explicitly forbidden'
    if priority <= 0:
        return 'ARCHIVE', 'candidate has no executable handler'
    if density <= 40:
        return 'RESEARCH', f'low opportunity density={density}; allow evidence-building only'
    if density <= 60:
        return 'VALIDATE', f'moderate opportunity density={density}; validate before dry-run'
    if priority >= 94:
        return 'DRY_RUN_CANDIDATE', f'elevated opportunity density={density}; dry-run still gated by evidence'
    return 'VALIDATE', f'elevated opportunity density={density}; keep validation path'

# ============================================================
# TASK GENERATION
# ============================================================
def build_task(candidate_key, handler_info, date_tag, market_context=None, candidate=None):
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    ts_suffix = now.strftime('%H%M%S')
    candidate = candidate or {}
    if candidate_key == 'research_development_supply':
        from research_development_supply import validate_request
        planned = candidate.get('planned_task') or {}
        validate_request(planned)
        return planned
    if candidate_key == 'governed_research_program':
        from research_program_controller import validate_registered_task
        planned = candidate.get('planned_task') or {}
        validate_registered_task(planned)
        return planned
    
    task_type = handler_info['task_type']
    priority = handler_info['priority']
    annotation = handler_info.get('annotation', '')
    
    # Build task based on type
    if task_type == 'deepseek_harness_blind_hypothesis':
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '1h'
        strategy = ''
    elif task_type == 'freqtrade_parameter_matrix':
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '5m'
        strategy = 'QuantFabricSampleStrategy'
    elif task_type == 'freqtrade_fee_sensitivity':
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '5m'
        strategy = candidate.get('strategy') or 'QuantFabricSampleStrategy'
    elif task_type in {
        'freqtrade_min_backtest',
        'freqtrade_bias_analysis',
        'freqtrade_walk_forward_validation',
    }:
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '1h'
        strategy = candidate.get('strategy_class') or 'QuantFabricSampleStrategy'
    elif task_type == 'freqai_capability_check':
        pair, tf, strategy = '', '', 'QuantFabricSampleStrategy'
    elif task_type == 'freqtrade_download_sample_data':
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '1h'
        strategy = ''
    elif task_type == 'freqtrade_futures_data_continuity':
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or '1h'
        strategy = ''
    else:
        return None
    
    if handler_info.get('freqai_strategy'):
        pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        tf = candidate.get('timeframe') or FREQAI_TIMEFRAME
        strategy = FREQAI_STRATEGY
    dedup_parts = [candidate_key]
    if handler_info.get('freqai_strategy'):
        dedup_parts.extend([pair_slug(pair), tf, str(candidate.get('timerange') or FREQAI_TIMERANGE)])
    if handler_info.get('regime_repair'):
        dedup_parts.append(
            f"repair_{int(candidate.get('repair_generation') or 1)}"
        )
    if handler_info.get('strategy_family_radar_probe'):
        dedup_parts.extend([
            str(candidate.get('radar_stage') or ''),
            str(candidate.get('radar_window_id') or ''),
        ])
    elif handler_info.get('strategy_artifact'):
        dedup_parts.extend([
            str(candidate.get('candidate_id') or ''),
            str(candidate.get('candidate_stage') or ''),
            str(candidate.get('timerange') or ''),
            str(candidate.get('artifact_sha256') or '')[:16],
            str(candidate.get('contract_sha256') or '')[:16],
            str(candidate.get('mechanism_experiment_sha256') or '')[:16],
            # A bounded metadata observation is authorized by its immutable
            # Worker-release cohort, never by an ever-increasing failed-task
            # counter. Without this branch every failed preflight invents a
            # new dedup identity and the observer becomes a retry storm.
            str(candidate.get('metadata_preflight_retry_cohort_id') or '')
            or str(candidate.get('retry_generation') or 0),
            str(candidate.get('continuity_fingerprint') or '')[:16],
            str(candidate.get('research_input_artifact_revision') or '')[:16],
        ])
    elif handler_info.get('strategy_artifact_data_backfill'):
        dedup_parts.extend([
            str(candidate.get('candidate_id') or ''),
            str(candidate.get('range_fingerprint') or '')[:16],
            str(candidate.get('retry_generation') or 1),
        ])
    elif handler_info.get('strategy_artifact_continuity'):
        dedup_parts.extend([
            str(candidate.get('candidate_id') or ''),
            str(candidate.get('timerange') or ''),
            str(candidate.get('artifact_sha256') or '')[:16],
            str(candidate.get('research_input_artifact_revision') or '')[:16],
        ])
    else:
        dedup_parts.append(date_tag)
    if handler_info.get('fee_sensitivity'):
        dedup_parts.append(str(candidate.get('baseline_lineage_id') or ''))
    dedup_key = str(candidate.get('dedup_key') or '_'.join([p for p in dedup_parts if p]))
    
    worker_target_identity = (
        'capability-routed'
        if handler_info.get('strategy_artifact')
        else candidate.get('target_node') or ACTIVE_WORKER_DEFAULT
    )
    sig_fields = {
        'task_family': task_type,
        'task_source': 'observer_organ_v1',
        'pair': pair, 'timeframe': tf,
        'strategy': strategy,
        'candidate': candidate_key,
        'worker_target': worker_target_identity,
        'priority': priority,
        'date': (
            str(candidate.get('radar_window_id') or '')
            if handler_info.get('strategy_family_radar_probe')
            else date_tag
        ),
        'dedup_key': dedup_key,
        'authorization_scope_id': 'scope-v2-mvp-default-draft-001'
    }
    sig = 'qf:' + hashlib.sha256(json.dumps(sig_fields, sort_keys=True).encode()).hexdigest()[:20]
    market_context = market_context or {}
    scheduler_action, scheduler_reason = market_scheduler_action(candidate_key, handler_info, market_context)
    
    base_params = {
        'governance_signature': sig,
        'governance_signature_fields': sig_fields,
        'generated_by': 'observer_organ_v1',
        'task_source': 'observer_auto_bridge_organ',
        'priority': priority,
        'dedup_key': dedup_key,
        'handler_annotation': annotation,
        'market_scheduler_action': scheduler_action,
        'market_scheduler_reason': scheduler_reason,
        'research_input_artifact_revision': str(
            candidate.get('research_input_artifact_revision') or ''
        ),
        'market_context': market_context,
    }
    if candidate.get('metadata_preflight_observability') is not None:
        base_params['metadata_preflight_retry_cohort_id'] = str(
            candidate.get('metadata_preflight_retry_cohort_id') or ''
        )
    for key in (
        'orchestration_event_id',
        'orchestration_readiness_fingerprint',
        'previous_readiness_fingerprint',
        'reopen_of_task_id',
        'resume_of_task_id',
        'reopen_reason',
        'reopen_generation',
        'recovery_trigger',
        'lineage_key',
        'evidence_sha256',
        'research_input_artifact_revision',
    ):
        if candidate.get(key):
            base_params[key] = candidate[key]
    research_input_artifact = candidate.get('research_input_artifact')
    if isinstance(research_input_artifact, dict):
        base_params['research_input_artifact'] = research_input_artifact
        # A formal research-input artifact changes the task contract: the
        # worker must consume the declared offline input and the receiving
        # side must be able to compare the task's strategy identity.  Keep
        # these fields on every artifact-backed task, not only on the
        # continuity-repair branch, so the common ingestion gate sees one
        # contract across discovery and validation stages.
        strategy_artifact_sha256 = str(
            candidate.get('strategy_artifact_sha256')
            or candidate.get('artifact_sha256')
            or ''
        )
        if strategy_artifact_sha256:
            base_params['strategy_artifact_sha256'] = strategy_artifact_sha256
        base_params['external_fetch_forbidden'] = True
    if handler_info.get('research_only'):
        base_params.update({
            'research_only': True,
            'live_forbidden': True,
            'deploy_forbidden': True,
            'dry_run_forbidden': True,
            'activation_scope': 'research_only',
            'authorization_scope': 'research_only_no_live_no_deploy',
            'resource_gate': (
                'capability-routed latest_node_state '
                'version/package/capability/cpu/memory/disk/current_task'
            ),
            'value_gate': 'freqai_evidence_matrix_gap',
        })
    if task_type == 'deepseek_harness_blind_hypothesis':
        task_params = candidate.get('task_params') if isinstance(candidate.get('task_params'), dict) else {}
        base_params.update(task_params)
        base_params.update({
            'task_family': 'v81_blind_hypothesis_v1',
            'research_axis': 'cross_asset_outcome_blind_mechanism_discovery_v1',
            'value_gate': 'one pre-committed model hypothesis followed by hidden deterministic fast falsification',
            'generated_by': 'v81_information_gain_controller_v1',
        })
    
    if task_type == 'freqtrade_parameter_matrix':
        fee_efficiency = bool(handler_info.get('fee_efficiency_matrix'))
        parameter_probe = bool(handler_info.get('parameter_effectiveness_probe'))
        entry_probe = bool(handler_info.get('entry_quality_probe'))
        regime_probe = bool(handler_info.get('regime_adx_probe'))
        regime_fee_probe = bool(handler_info.get('regime_fee_aware_probe'))
        strategy_family_radar = bool(
            handler_info.get('strategy_family_radar_probe')
        )
        base_params.update({
            'pair': 'BNB/USDT:USDT',
            'pairs': ['BNB/USDT:USDT'],
            'timeframe': '5m',
            'strategy': 'QuantFabricSampleStrategy',
            'days': int(candidate.get('days') or 30),
            'market_type': 'futures',
            'trading_mode': 'futures',
            'margin_mode': 'isolated',
            'exchange': 'binanceusdm',
            'stake_currency': 'USDT',
            'config_profile': 'bnb_usdt_futures_public',
            'mode': 'small_matrix',
            'research_axis': (
                'fee_efficiency_frequency_roi_duration_v1'
                if fee_efficiency
                else 'signal_exit_threshold_roi_stoploss_v1'
            ),
            'task_family': (
                'bnb_fee_efficiency_research_matrix_v1'
                if fee_efficiency
                else 'bnb_signal_exit_research_matrix_v1'
            ),
            'evidence_gate': candidate.get('evidence_gate') or {},
            'success_gates': candidate.get('success_gates') or {},
            'value_gate': (
                '5m Freqtrade net PnL > 0, PF > 1, trades >= 20, and fee/gross >= 0.5'
                if fee_efficiency
                else '5m/15m canonical evidence is net negative and signal_exit_ratio >= 0.5'
            ),
            'pnl_semantics': 'freqtrade_profit_total_abs_is_net_after_fees',
            'parameter_sets': ([
                {
                    'parameter_set_id': 'fee_control_35_68',
                    'roi': {'0': 0.012},
                    'stoploss': -0.05,
                    'sell_rsi': 68,
                    'buy_rsi': 35,
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': 'lower_frequency_30_72',
                    'roi': {'0': 0.015},
                    'stoploss': -0.05,
                    'sell_rsi': 72,
                    'buy_rsi': 30,
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': 'wider_roi_32_76',
                    'roi': {'0': 0.02},
                    'stoploss': -0.06,
                    'sell_rsi': 76,
                    'buy_rsi': 32,
                    'fee': 0.0005,
                    'slippage_assumption': 0.00075,
                },
                {
                    'parameter_set_id': 'quality_duration_28_78',
                    'roi': {'0': 0.025},
                    'stoploss': -0.05,
                    'sell_rsi': 78,
                    'buy_rsi': 28,
                    'fee': 0.0005,
                    'slippage_assumption': 0.001,
                },
            ] if fee_efficiency else [
                {
                    'parameter_set_id': 'control_baseline',
                    'roi': {'0': 0.01},
                    'stoploss': -0.05,
                    'sell_rsi': 65,
                    'buy_rsi': 35,
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': 'signal_exit_68',
                    'roi': {'0': 0.01},
                    'stoploss': -0.05,
                    'sell_rsi': 68,
                    'buy_rsi': 35,
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': 'signal_exit_70',
                    'roi': {'0': 0.012},
                    'stoploss': -0.05,
                    'sell_rsi': 70,
                    'buy_rsi': 35,
                    'fee': 0.0005,
                    'slippage_assumption': 0.001,
                },
                {
                    'parameter_set_id': 'roi_stoploss_guard',
                    'roi': {'0': 0.006},
                    'stoploss': -0.03,
                    'sell_rsi': 68,
                    'buy_rsi': 37,
                    'fee': 0.0005,
                    'slippage_assumption': 0.001,
                },
            ]),
        })
        if parameter_probe:
            base_params.update({
                'research_axis': 'exit_signal_parameter_effectiveness_v1',
                'task_family': 'bnb_exit_signal_parameter_effectiveness_v1',
                'value_gate': 'latest 30-day matrix varied sell_rsi but signal_exit stayed invariant',
                'parameter_effectiveness_probe': True,
                'parameter_sets': [
                    {
                        'parameter_set_id': 'rsi_only_55',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'sell_rsi': 55,
                        'buy_rsi': 35,
                        'exit_signal_mode': 'rsi_only',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': 'rsi_only_65',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'sell_rsi': 65,
                        'buy_rsi': 35,
                        'exit_signal_mode': 'rsi_only',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': 'rsi_only_75',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'sell_rsi': 75,
                        'buy_rsi': 35,
                        'exit_signal_mode': 'rsi_only',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': 'rsi_only_85',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'sell_rsi': 85,
                        'buy_rsi': 35,
                        'exit_signal_mode': 'rsi_only',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                ],
            })
        if entry_probe:
            base_params.update({
                'research_axis': 'entry_quality_buy_signal_v1',
                'task_family': 'bnb_buy_signal_entry_quality_v1',
                'value_gate': 'exit parameter consumption proven and all 30-day variants remain net negative',
                'entry_quality_probe': True,
                'parameter_sets': [
                    {
                        'parameter_set_id': f'{timeframe}_buy_rsi_{buy_rsi}',
                        'timeframe': timeframe,
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': buy_rsi,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_and_rsi',
                        'exit_signal_mode': 'rsi_only',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    }
                    for timeframe in ('5m', '15m')
                    for buy_rsi in (20, 35, 50, 65)
                ],
            })
        if regime_probe:
            base_params.update({
                'timeframe': '15m',
                'research_axis': 'entry_regime_adx_mtf_v1',
                'task_family': 'bnb_entry_regime_adx_mtf_v1',
                'value_gate': 'entry parameter consumption proven, all 30-day variants net negative, and higher-timeframe filters not yet tested',
                'regime_adx_probe': True,
                'data_requirements': {
                    'pair': 'BNB/USDT:USDT',
                    'timeframes': ['15m', '1h', '4h'],
                    'days': int(candidate.get('days') or 30),
                    'auto_download_missing_data': True,
                },
                'parameter_sets': [
                    {
                        'parameter_set_id': '15m_control_buy_rsi_65',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_and_rsi',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': None,
                        'informative_timeframes': [],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_adx20',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_rsi_adx',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': [],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_adx20_1h_regime',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_rsi_adx_1h',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h'],
                        'regime_consensus': 'all',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_adx20_1h_4h_consensus',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_rsi_adx_1h_4h',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h', '4h'],
                        'regime_consensus': 'all',
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                ],
            })
        if regime_fee_probe:
            base_params.update({
                'timeframe': '15m',
                'research_axis': 'entry_regime_fee_aware_v1',
                'task_family': 'bnb_entry_regime_fee_aware_v1',
                'value_gate': 'complete 1h regime source has PF between 0.7 and 1.0 but remains fee-after net negative',
                'regime_fee_aware_probe': True,
                'regime_control_variant': '15m_1h_control_rsi65_adx20',
                'data_requirements': {
                    'pair': 'BNB/USDT:USDT',
                    'timeframes': ['15m', '1h'],
                    'days': int(candidate.get('days') or 30),
                    'auto_download_missing_data': True,
                },
                'parameter_sets': [
                    {
                        'parameter_set_id': '15m_1h_control_rsi65_adx20',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_rsi_adx_1h',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h'],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_1h_ema_cross',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_cross_rsi_adx_1h',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h'],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_1h_close_reclaim',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'close_reclaim_rsi_adx_1h',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h'],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                    {
                        'parameter_set_id': '15m_1h_ema_cross_adx_rising',
                        'timeframe': '15m',
                        'roi': {'0': 0.012},
                        'stoploss': -0.05,
                        'buy_rsi': 65,
                        'sell_rsi': 75,
                        'entry_signal_mode': 'ema_cross_rsi_adx_1h_rising',
                        'exit_signal_mode': 'rsi_only',
                        'adx_threshold': 20,
                        'informative_timeframes': ['1h'],
                        'fee': 0.0005,
                        'slippage_assumption': 0.0005,
                    },
                ],
            })
        if strategy_family_radar:
            radar_stage = str(candidate.get('radar_stage') or 'discovery')
            discovery_parameter_sets = [
                {
                    'parameter_set_id': '15m_parent_control',
                    'strategy_family': 'trend_regime_parent',
                    'timeframe': '15m',
                    'roi': {'0': 0.012},
                    'stoploss': -0.05,
                    'buy_rsi': 65,
                    'sell_rsi': 75,
                    'entry_signal_mode': 'ema_rsi_adx_1h',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 20,
                    'informative_timeframes': ['1h'],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': '15m_breakout_20_1h',
                    'strategy_family': 'donchian_breakout',
                    'timeframe': '15m',
                    'roi': {'0': 0.018},
                    'stoploss': -0.04,
                    'buy_rsi': 55,
                    'sell_rsi': 76,
                    'entry_signal_mode': 'breakout_rsi_adx_1h',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 20,
                    'informative_timeframes': ['1h'],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': '15m_mean_reversion_bb',
                    'strategy_family': 'bollinger_mean_reversion',
                    'timeframe': '15m',
                    'roi': {'0': 0.01},
                    'stoploss': -0.03,
                    'buy_rsi': 30,
                    'sell_rsi': 55,
                    'entry_signal_mode': 'mean_reversion_bb',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 25,
                    'informative_timeframes': [],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': '1h_trend_4h',
                    'strategy_family': 'trend_regime_parent',
                    'timeframe': '1h',
                    'roi': {'0': 0.025},
                    'stoploss': -0.06,
                    'buy_rsi': 58,
                    'sell_rsi': 76,
                    'entry_signal_mode': 'ema_rsi_adx_4h',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 20,
                    'informative_timeframes': ['4h'],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': '1h_breakout_20_4h',
                    'strategy_family': 'donchian_breakout',
                    'timeframe': '1h',
                    'roi': {'0': 0.035},
                    'stoploss': -0.06,
                    'buy_rsi': 55,
                    'sell_rsi': 78,
                    'entry_signal_mode': 'breakout_rsi_adx_4h',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 20,
                    'informative_timeframes': ['4h'],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
                {
                    'parameter_set_id': '1h_mean_reversion_bb',
                    'strategy_family': 'bollinger_mean_reversion',
                    'timeframe': '1h',
                    'roi': {'0': 0.018},
                    'stoploss': -0.04,
                    'buy_rsi': 30,
                    'sell_rsi': 55,
                    'entry_signal_mode': 'mean_reversion_bb',
                    'exit_signal_mode': 'rsi_only',
                    'adx_threshold': 25,
                    'informative_timeframes': [],
                    'fee': 0.0005,
                    'slippage_assumption': 0.0005,
                },
            ]
            parameter_sets = (
                candidate.get('parameter_sets')
                if radar_stage in {
                    'sample_expansion',
                    'full_coverage_recheck',
                    'oos_validation',
                    'temporal_robustness',
                    'temporal_exit_attribution',
                    'temporal_regime_selector',
                }
                else discovery_parameter_sets
            )
            research_axis = {
                'discovery': 'strategy_family_radar_discovery_v1',
                'sample_expansion': (
                    'strategy_family_radar_sample_expansion_v1'
                ),
                'full_coverage_recheck': (
                    'strategy_family_radar_full_coverage_v1'
                ),
                'oos_validation': 'strategy_family_radar_oos_v1',
                'temporal_robustness': (
                    'strategy_family_temporal_robustness_v1'
                ),
                'temporal_exit_attribution': (
                    'strategy_family_radar_temporal_exit_attribution_v1'
                ),
                'temporal_regime_selector': (
                    'strategy_family_temporal_regime_selector_v1'
                ),
            }.get(radar_stage, 'strategy_family_radar_discovery_v1')
            stage_days = {
                'discovery': 92,
                'sample_expansion': 365,
                'full_coverage_recheck': 365,
                'oos_validation': 30,
                'temporal_robustness': 92,
                'temporal_exit_attribution': 182,
                'temporal_regime_selector': 182,
            }.get(radar_stage, 92)
            base_params.update({
                'timeframe': str(candidate.get('timeframe') or '15m'),
                'timerange': candidate.get('timerange'),
                'days': stage_days,
                'research_axis': research_axis,
                'task_family': 'bnb_strategy_family_radar_v1',
                'strategy_family_radar_probe': True,
                'radar_stage': radar_stage,
                'radar_window_id': candidate.get('radar_window_id'),
                'radar_exclusions': {
                    '1m': 'fee/slippage and overfit cost dominate before a parent edge exists',
                    '5m': 'already has fee-drag evidence; current radar seeks a different parent family',
                    '4h_12h_1d': 'insufficient trade thickness in the bounded discovery window',
                    'freqai': 'COLD until deterministic parent evidence exists',
                    'hyperopt': 'unrouted and premature before a family survives OOS',
                },
                'data_requirements': {
                    'pair': DEFAULT_HOT_ASSET,
                    'timeframes': ['15m', '1h', '4h'],
                    'timerange': candidate.get('timerange'),
                    'auto_download_missing_data': True,
                },
                'success_gates': {
                    'minimum_trades_per_variant': (
                        8
                        if radar_stage in {
                            'oos_validation',
                            'temporal_robustness',
                            'temporal_exit_attribution',
                            'temporal_regime_selector',
                        }
                        else 20
                    ),
                    'profit_factor_target': 1.05,
                    'net_pnl_target': 0.0,
                    'max_drawdown_limit': 0.15,
                    'cost_adjusted_net_positive': True,
                    'exit_reason_unknown_ratio_max': 0.05,
                    'discovery_cannot_promote': True,
                    'oos_cannot_open_forward_gate': True,
                },
                'evidence_gate': candidate.get('evidence_gate') or {},
                'value_gate': (
                    'one bounded discovery matrix'
                    if radar_stage == 'discovery'
                    else 'only one thin positive variant on a fixed 365-day window'
                    if radar_stage == 'sample_expansion'
                    else 'one fixed parent rerun after the historical coverage fingerprint changes'
                    if radar_stage == 'full_coverage_recheck'
                    else 'one frozen-parent historical fold; diagnostic only, never OOS or forward evidence'
                    if radar_stage == 'temporal_robustness'
                    else 'one frozen-entry exit-family attribution on the combined failed temporal slice'
                    if radar_stage == 'temporal_exit_attribution'
                    else 'one frozen-parent ADX selector on the combined failed temporal slice'
                    if radar_stage == 'temporal_regime_selector'
                    else 'only discovery-eligible variants on a disjoint OOS window'
                ),
                'parameter_sets': parameter_sets,
            })
    elif task_type == 'freqtrade_fee_sensitivity':
        base_params.update({
            'strategy': strategy,
            'strategy_class': strategy,
            'strategy_artifact_id': candidate.get('strategy_artifact_id'),
            'baseline_lineage_id': candidate.get('baseline_lineage_id'),
            'baseline_total_trades': candidate.get('baseline_total_trades'),
            'baseline_net_pnl': candidate.get('baseline_net_pnl'),
            'baseline_profit_factor': candidate.get('baseline_profit_factor'),
            'baseline_trade_count_tolerance_ratio': 0.10,
            'pair': pair,
            'pairs': [pair],
            'timeframe': tf,
            'timerange': candidate.get('timerange'),
            'market_type': 'futures',
            'trading_mode': 'futures',
            'margin_mode': 'isolated',
            'exchange': 'binanceusdm',
            'stake_currency': 'USDT',
            'config_profile': 'bnb_usdt_futures_public',
            'samples': candidate.get('samples') or [],
            'single_variable': 'fee',
            'research_axis': 'fee_sensitivity_maker_vs_taker_v1',
            'task_family': 'bnb_fee_sensitivity_v1',
            'evidence_gate': candidate.get('evidence_gate') or {},
            'value_gate': (
                'one reproducible parent, two fee samples, no strategy or window change'
            ),
            'research_only': True,
            'live_forbidden': True,
            'deploy_forbidden': True,
            'dry_run_forbidden': True,
        })
    elif handler_info.get('strategy_artifact_continuity'):
        requirements = candidate.get('data_requirements') or {}
        base_params.update({
            'task_family': 'futures_data_continuity_repair_v1',
            'research_axis': 'exact_window_ohlcv_funding_mark_continuity_v1',
            'candidate_id': candidate.get('candidate_id'),
            'candidate_stage': 'data_continuity_repair',
            'repair_generation': int(candidate.get('repair_generation') or 1),
            'strategy_artifact_sha256': candidate.get('artifact_sha256'),
            'strategy_contract_sha256': candidate.get('contract_sha256'),
            'candidate_state_fingerprint': candidate.get('state_fingerprint'),
            'pair': pair,
            'pairs': [pair],
            'timeframe': tf,
            'timerange': candidate.get('timerange'),
            'startup_candle_count': int(
                requirements.get('startup_candle_count_1h') or 240
            ),
            'startup_candle_count_by_timeframe': {
                '1h': int(requirements.get('startup_candle_count_1h') or 240),
            },
            'historical_ranges': requirements.get('historical_ranges') or {},
            'market_type': 'futures',
            'trading_mode': 'futures',
            'margin_mode': 'isolated',
            'exchange': 'binanceusdm',
            'stake_currency': 'USDT',
            'config_profile': 'bnb_usdt_futures_public',
            'required_components': ['ohlcv', 'mark', 'funding'],
            'official_source_repository': 'https://github.com/binance/binance-public-data',
            'official_source_commit': '5c7f3197591c0d54d85dc43066226bc4c671d47a',
            'proof_semantics': 'futures_exact_window_continuity_v1',
            'execution_contract_sha256': candidate.get('execution_contract_sha256'),
            'external_fetch_forbidden': True,
            'post_continuity_action': 'rerun_same_hash_pinned_discovery_once',
            'research_only': True,
            'live_forbidden': True,
            'deploy_forbidden': True,
            'dry_run_forbidden': True,
            'value_gate': 'repair only the exact discovery window; no parameter or artifact change',
        })
    elif handler_info.get('strategy_artifact'):
        artifact_path = Path(str(candidate.get('artifact_path') or ''))
        artifact_content = artifact_path.read_text(encoding='utf-8')
        if not artifact_content.endswith('\n'):
            artifact_content += '\n'
        artifact_sha = hashlib.sha256(
            artifact_content.encode('utf-8')
        ).hexdigest()
        if artifact_sha != str(candidate.get('artifact_sha256') or ''):
            raise ValueError('strategy_family_artifact_hash_drift')
        candidate_stage = str(candidate.get('candidate_stage') or '')
        validation_plan = candidate.get('validation_plan') or {}
        execution_asset = str(candidate.get('hot_asset') or pair)
        research_axis = {
            'discovery': 'strategy_family_artifact_discovery_v1',
            'oos_validation': 'strategy_family_artifact_oos_v1',
            'lookahead_analysis': 'strategy_family_lookahead_analysis_v1',
            'recursive_analysis': 'strategy_family_recursive_analysis_v1',
            'walk_forward': 'strategy_family_frozen_walk_forward_v1',
        }.get(candidate_stage, 'strategy_family_artifact_validation_v1')
        base_params.update({
            'strategy': strategy,
            'strategy_class': strategy,
            'strategy_file_name': artifact_path.name,
            'strategy_file_content': artifact_content,
            'strategy_file_sha256': artifact_sha,
            'strategy_artifact_id': candidate.get('candidate_id'),
            'candidate_id': candidate.get('candidate_id'),
            'candidate_stage': candidate_stage,
            'candidate_contract_path': candidate.get('contract_path'),
            'strategy_contract_sha256': candidate.get('contract_sha256'),
            'candidate_contract_schema': candidate.get('contract_schema_version'),
            'candidate_state_fingerprint': candidate.get('state_fingerprint'),
            'artifact_deploy_scope': 'ephemeral_research_only',
            'pair': pair,
            'pairs': [pair],
            'hot_asset': execution_asset,
            'data_pairs': candidate.get('data_pairs') or [pair],
            'informative_pairs': candidate.get('informative_pairs') or [],
            'feature_sidecars': candidate.get('feature_sidecars') or [],
            'data_requirements': candidate.get('data_requirements') or {},
            'historical_ranges': (
                (candidate.get('data_requirements') or {}).get('historical_ranges')
                or {}
            ),
            'time_boundary_contract': candidate.get('time_boundary_contract') or {},
            'windows': candidate.get('windows') or {},
            'timeframe': tf,
            'informative_timeframes': candidate.get('informative_timeframes') or [],
            'startup_candle_count_by_timeframe': {
                '1h': int((candidate.get('data_requirements') or {}).get('startup_candle_count_1h') or 240),
                '4h': int((candidate.get('data_requirements') or {}).get('startup_candle_count_4h') or 200),
            },
            'timerange': candidate.get('timerange'),
            'market_type': 'futures',
            'trading_mode': 'futures',
            'margin_mode': 'isolated',
            'exchange': 'binanceusdm',
            'stake_currency': 'USDT',
            'config_profile': 'bnb_usdt_futures_public',
            'fee': float(candidate.get('fee') or 0.0005),
            'slippage_assumption': float(candidate.get('slippage_assumption') or 0.0005),
            'stake_amount': float(candidate.get('stake_amount') or 100),
            'max_open_trades': int(candidate.get('max_open_trades') or 1),
            'backtest_cache_policy': 'none',
            'timeout_seconds': 1800,
            'research_axis': research_axis,
            'task_family': (
                'bnb_strategy_family_artifact_v1'
                if execution_asset == DEFAULT_HOT_ASSET
                and candidate_stage in {'discovery', 'oos_validation'}
                else 'bnb_strategy_family_validation_v1'
                if execution_asset == DEFAULT_HOT_ASSET
                else 'asset_strategy_family_artifact_v1'
                if candidate_stage in {'discovery', 'oos_validation'}
                else 'asset_strategy_family_validation_v1'
            ),
            'hypothesis': candidate.get('reason'),
            'declared_novelty': candidate.get('declared_novelty'),
            'parent_failure_cluster': candidate.get('parent_failure_cluster'),
            'generated_by': candidate.get('generated_by'),
            'hypothesis_id': candidate.get('hypothesis_id'),
            'single_innovation': candidate.get('single_innovation'),
            'economic_mechanism': candidate.get('economic_mechanism'),
            'expected_regime': candidate.get('expected_regime'),
            'baseline_lineage_sha256': candidate.get('baseline_lineage_sha256'),
            'feature_tags': candidate.get('feature_tags') or [],
            'orthogonality_score': candidate.get('orthogonality_score'),
            'source_gaps': candidate.get('source_gaps') or [],
            'source_cluster_ids': candidate.get('source_cluster_ids') or [],
            'parent_failure_memory_fingerprint': candidate.get('parent_failure_memory_fingerprint'),
            'knowledge_cutoff': candidate.get('knowledge_cutoff'),
            'oos_seal': candidate.get('oos_seal') or {},
            'trial_budget': candidate.get('trial_budget') or {},
            'sealed_oos_id': candidate.get('sealed_oos_id'),
            'cost_model': candidate.get('cost_model') or {},
            'mechanism_spec_sha256': candidate.get('mechanism_spec_sha256'),
            'mechanism_grammar_version': candidate.get('mechanism_grammar_version'),
            'admission_id': candidate.get('admission_id'),
            'admission_contract_sha256': candidate.get('admission_contract_sha256'),
            'execution_contract_sha256': candidate.get('execution_contract_sha256'),
            'builder_translation_contract_sha256': candidate.get('builder_translation_contract_sha256'),
            'semantic_lineage_sha256': candidate.get('semantic_lineage_sha256'),
            'mechanism_lineage_id': candidate.get('mechanism_lineage_id'),
            'mechanism_experiment_sha256': candidate.get('mechanism_experiment_sha256'),
            'mechanism_family_lineage_sha256': candidate.get('mechanism_family_lineage_sha256'),
            'evidence_independence_class': candidate.get('evidence_independence_class'),
            'replication_of_candidate_id': candidate.get('replication_of_candidate_id'),
            'experiment_type': candidate.get('experiment_type'),
            'parent_candidate_ids': candidate.get('parent_candidate_ids') or [],
            'selection_protocol': candidate.get('selection_protocol'),
            'multiplicity_family_id': candidate.get('multiplicity_family_id'),
            'family_trial_count': candidate.get('family_trial_count'),
            'family_trial_budget': candidate.get('family_trial_budget'),
            'required_market_inputs': candidate.get('required_market_inputs') or [],
            'dependency_readiness_fingerprint': candidate.get('dependency_readiness_fingerprint'),
            'dependency_attempt_count': int(candidate.get('dependency_attempt_count') or 0),
            'continuity_fingerprint': candidate.get('continuity_fingerprint'),
            'post_continuity_rerun': bool(candidate.get('post_continuity_rerun')),
            'success_gates': candidate.get('gates') or {},
            'validation_plan': validation_plan,
            'analysis_kind': (
                'lookahead'
                if candidate_stage == 'lookahead_analysis'
                else 'recursive'
                if candidate_stage == 'recursive_analysis'
                else ''
            ),
            'minimum_trade_amount': int(validation_plan.get('lookahead_minimum_trade_amount') or 8),
            'targeted_trade_amount': int(validation_plan.get('lookahead_targeted_trade_amount') or 20),
            'startup_candles': validation_plan.get('recursive_startup_candles') or [120, 240, 480, 960],
            'max_indicator_variance_pct': float(validation_plan.get('recursive_max_indicator_variance_pct') or 1.0),
            'walk_forward_folds': validation_plan.get('walk_forward_folds') or [],
            'walk_forward_min_passing_folds': int(validation_plan.get('walk_forward_min_passing_folds') or 2),
            'oos_timerange': candidate.get('oos_timerange'),
            'evidence_gate': {
                'source': STRATEGY_FAMILY_CANDIDATE_STATE,
                'state_fingerprint': candidate.get('state_fingerprint'),
                'artifact_sha256': artifact_sha,
                'contract_sha256': candidate.get('contract_sha256'),
                'candidate_stage': candidate_stage,
                'discovery_cannot_promote': True,
                'oos_cannot_open_forward_gate': True,
            },
            'value_gate': (
                'one unseen loadable family, one fixed window, one declared novelty'
                if candidate_stage in {'discovery', 'oos_validation'}
                else 'post-OOS validation stage executes exactly once for the same hash-pinned artifact'
            ),
            'research_only': True,
            'live_forbidden': True,
            'deploy_forbidden': True,
            'dry_run_forbidden': True,
        })
        metadata_contract = lookup_deterministic_validator_metadata_contract(
            candidate.get('candidate_id'), candidate.get('contract_sha256')
        )
        if metadata_contract:
            base_params['deterministic_validator_metadata'] = metadata_contract
        marker_source = candidate.get('metadata_preflight_observability')
        if marker_source is not None:
            metadata_observability = validated_metadata_preflight_observability(
                marker_source
            )
            if not metadata_observability:
                raise ValueError('metadata_preflight_observability_marker_invalid')
            if not metadata_contract:
                raise ValueError('metadata_preflight_observability_contract_missing')
            # This is a one-shot retry fence produced by the candidate engine
            # from an authoritative Worker runtime identity.  It is not a
            # mutable Worker claim and is preserved in the formal task so a
            # later result cannot recreate the same retry.
            base_params['metadata_preflight_observability'] = (
                metadata_observability
            )
    elif task_type == 'freqtrade_min_backtest' and handler_info.get('freqai_strategy'):
        target_pair = candidate.get('target_pair') or pair
        target_tf = candidate.get('timeframe') or FREQAI_TIMEFRAME
        target_timerange = candidate.get('timerange') or FREQAI_TIMERANGE
        parameter_set = candidate.get('parameter_set') if isinstance(candidate.get('parameter_set'), dict) else {}
        base_params.update({
            'strategy': FREQAI_STRATEGY,
            'strategy_class': FREQAI_STRATEGY,
            'pair': target_pair,
            'pairs': [target_pair],
            'timeframe': target_tf,
            'timerange': target_timerange,
            'market_type': 'spot',
            'trading_mode': 'spot',
            'exchange': 'binanceus',
            'endpoint_preference': 'binance_vision',
            'skip_binance_main_api': True,
            'fee': 0.001,
            'stake_amount': 100,
            'max_open_trades': 1,
            'is_freqai': True,
            'freqai_strategy': True,
            'freqai_config': FREQAI_CONFIG,
            'freqai_config_used': FREQAI_CONFIG,
            'freqai_model': FREQAI_MODEL,
            'freqaimodel': FREQAI_MODEL,
            'freqai_aware_precheck': True,
            'value_gate': 'freqai_evidence_matrix_gap',
            'failure_classifier_enabled': True,
            'source_gap': candidate.get('matrix_state') or {},
            'activation_state': candidate.get('activation_state') or {},
            'triggered_by': 'observer_freqai_crosspair_research_only_activation_v1',
        })
        if handler_info.get('fee_drag_optimization'):
            base_params.update({
                'experiment_id': f'freqai-btc-fee-drag-optimization-{date_tag}',
                'optimization_target': 'fee_drag_after_cost',
                'fee_drag_optimization': True,
                'fee_drag_evidence': candidate.get('fee_drag_evidence') or {},
                'parameter_set': parameter_set,
                'parameter_sets': candidate.get('parameter_sets') or [],
                'parameter_set_id': parameter_set.get('parameter_set_id', 'fee_drag_cost_sensitivity_v1'),
                'fee': parameter_set.get('fee', 0.00075),
                'stake_amount': parameter_set.get('stake_amount', 100),
                'max_open_trades': parameter_set.get('max_open_trades', 1),
                'evidence_gate': 'l02_capability_ledger.freqai_evidence_matrix.btc.result contains fee_drag',
                'value_gate': 'BTC FreqAI fee_drag verified; test cost sensitivity before further strategy promotion',
                'handler_limitation_note': 'Current freqtrade_parameter_matrix writes QFMatrix strategies; FreqAI optimization uses freqtrade_min_backtest canary until a native FreqAI matrix handler exists.',
            })
    elif task_type == 'freqtrade_min_backtest':
        base_params.update({
            'strategy': 'QuantFabricSampleStrategy',
            'strategy_class': 'QuantFabricSampleStrategy',
            'pair': 'BNB/USDT:USDT',
            'pairs': ['BNB/USDT:USDT'],
            'timeframe': '1h',
            'timerange': '20260501-20260531',
            'market_type': 'spot',
            'trading_mode': 'spot',
            'exchange': 'binanceus',
            'endpoint_preference': 'binance_vision',
            'skip_binance_main_api': True,
            'fee': 0.001,
            'stake_amount': 100,
            'max_open_trades': 1
        })
        if handler_info.get('workaround'):
            base_params['_workaround_note'] = 'No roi/stoploss → bypasses autocreated_variant'
    elif task_type == 'freqai_capability_check':
        base_params.update({
            'purpose': 'freqai_capability_mvp_probe',
            'check_items': ['freqai_import', 'torch_available', 'data_length_check', 'min_training_chain']
        })
    elif task_type == 'freqtrade_download_sample_data':
        target_pair = candidate.get('target_pair') or 'BNB/USDT:USDT'
        target_tf = candidate.get('timeframe') or '1h'
        target_timerange = candidate.get('timerange') or '20260301-20260601'
        base_params.update({
            'pair': target_pair,
            'pairs': [target_pair],
            'timeframe': target_tf,
            'timeframes': candidate.get('timeframes') or [target_tf],
            'days': 90,
            'timerange': target_timerange,
            'exchange': 'binanceusdm' if handler_info.get('v7_asset_gate') else 'binanceus',
            'endpoint_preference': 'binance_vision',
            'skip_binance_main_api': True,
            'incremental': True,
            'split_mode': True,
            'check_only': candidate_key in {'data_coverage_precheck', 'v7_asset_data_coverage'},
            'purpose': candidate_key,
            'failure_classification_input': candidate.get('failure_class'),
            'activation_state': candidate.get('activation_state') or {},
            'triggered_by': 'observer_freqai_crosspair_research_only_activation_v1' if handler_info.get('freqai_strategy') else 'observer_organ_v1',
        })
        if handler_info.get('v7_asset_gate'):
            v7_historical_ranges = candidate.get('historical_ranges') or {}
            v7_backfill = bool(v7_historical_ranges)
            base_params.update({
                'market_type': 'futures',
                'trading_mode': 'futures',
                'margin_mode': 'isolated',
                'stake_currency': 'USDT',
                'task_family': 'v7_asset_data_coverage_v1',
                'research_axis': 'multi_asset_low_cost_data_gate_v1',
                'lease_id': candidate.get('lease_id'),
                'opportunity_id': candidate.get('opportunity_id'),
                'identity_gate': candidate.get('identity_gate') or {},
                'resource_gate': candidate.get('resource_gate') or {},
                'value_gate': candidate.get('value_gate') or {},
                'route_decision': candidate.get('route_decision') or {},
                'dedup_key': candidate.get('dedup_key') or dedup_key,
                'historical_ranges': v7_historical_ranges,
                'range_fingerprint': candidate.get('range_fingerprint') or '',
                'backfill_mode': 'historical_prepend' if v7_backfill else '',
                'check_only': not v7_backfill,
                'days': sum(
                    (
                        parse_calendar_date(spec['end_date'])
                        - parse_calendar_date(spec['start_date'])
                    ).days + 1
                    for spec in v7_historical_ranges.values()
                ) if v7_backfill else 90,
                'post_coverage_action': 'refresh exact-window readiness; retry the same hash-pinned artifact only after both informative pairs pass',
            })
        if handler_info.get('historical_backfill'):
            historical_ranges = candidate.get('historical_ranges') or {}
            base_params.update({
                'timeframes': candidate.get('timeframes') or ['1h', '4h'],
                'days': sum(
                    (
                        parse_calendar_date(spec['end_date'])
                        - parse_calendar_date(spec['start_date'])
                    ).days + 1
                    for spec in historical_ranges.values()
                ),
                'timerange': candidate.get('timerange'),
                'exchange': 'binanceusdm',
                'market_type': 'futures',
                'trading_mode': 'futures',
                'check_only': False,
                'backfill_mode': 'historical_prepend',
                'historical_ranges': historical_ranges,
                'range_fingerprint': candidate.get('range_fingerprint'),
                'coverage_fingerprint': candidate.get('range_fingerprint'),
                'dedup_key': candidate.get('dedup_key'),
                'evidence_gate': candidate.get('evidence_gate') or {},
                'value_gate': (
                    'close only the 1h parent and 4h informative coverage gap'
                ),
                'post_backfill_action': (
                    'rerun fixed sample_expansion_1h_trend_4h once'
                ),
            })
            if handler_info.get('strategy_artifact_data_backfill'):
                base_params.update({
                    'task_family': 'bnb_strategy_family_data_backfill_v1',
                    'research_axis': 'strategy_family_artifact_data_dependency_v1',
                    'candidate_id': candidate.get('candidate_id'),
                    'candidate_stage': 'data_backfill',
                    'strategy_class': candidate.get('strategy_class'),
                    'strategy_artifact_sha256': candidate.get('artifact_sha256'),
                    'strategy_contract_sha256': candidate.get('contract_sha256'),
                    'candidate_state_fingerprint': candidate.get('state_fingerprint'),
                    'retry_generation': int(candidate.get('retry_generation') or 1),
                    'knowledge_cutoff': candidate.get('knowledge_cutoff'),
                    'feature_sidecars': candidate.get('feature_sidecars') or [],
                    'data_requirements': candidate.get('data_requirements') or {},
                    'time_boundary_contract': candidate.get('time_boundary_contract') or {},
                    'windows': candidate.get('windows') or {},
                    'post_backfill_action': 'retry the same hash-pinned discovery window once',
                    'value_gate': 'actual L02 evidence reported no_data_found for the fixed discovery window',
                })
    
    source_metric = candidate_key
    if (
        handler_info.get('strategy_artifact')
        and str(base_params.get('task_family') or '').startswith('asset_')
    ):
        source_metric = (
            'asset_strategy_family_artifact'
            if str(base_params.get('task_family') or '')
            == 'asset_strategy_family_artifact_v1'
            else 'asset_strategy_family_validation'
        )
    elif (
        handler_info.get('strategy_artifact_continuity')
        and str(base_params.get('pair') or '') != DEFAULT_HOT_ASSET
    ):
        source_metric = 'asset_strategy_family_data_continuity'
    task = {
        'event': 'task_created',
        'task_id': candidate.get('task_id') or f'observer-organ-{candidate_key[:20]}-{pair_slug(pair)[:12]}-{date_tag}-{ts_suffix}',
        'task_type': task_type,
        'target_node': candidate.get('target_node') or ACTIVE_WORKER_DEFAULT,
        'status': 'pending',
        'task_layer': 'money_task' if priority >= 92 else 'growth_task',
        'source_dimension': 'profitability' if priority >= 92 else 'evolution',
        'source_metric': source_metric,
        'mode': 'medium',
        'params': base_params,
        'expected_evidence': [
            'matrix_results',
            'structured_backtest_result',
            'exit_reason_counts',
            'promotion_decision',
            'fee_to_profit_ratio',
        ],
        'live_forbidden': True,
        'dispatch_policy': 'self_operating_watermark',
        'trigger_reason': (
            f'observer_organ_v1: {candidate_key} candidate → '
            f"{candidate.get('target_node') or ACTIVE_WORKER_DEFAULT} capability-routed bridge; "
            f'scheduler={scheduler_action} ({scheduler_reason})'
        ),
        'created_at': now_iso,
        'timestamp': now_iso,
        'cycle_id': 'self_operating_daemon_mvp_001',
        'generation_id': f'organ-v1-{date_tag}-{ts_suffix}',
        'organ_metadata': {
            'version': 'v1',
            'source': 'observer_candidate_bridge_organ',
            'candidate_key': candidate_key,
            'handler_annotated': True,
            'dedup_checked': True
        }
    }
    if candidate_key == 'v81_blind_hypothesis':
        task['require_worker_version'] = 'V1.1.23.81'
        task['required_capabilities'] = [
            'deepseek_harness_blind_hypothesis_v1123_74',
            'deepseek_harness_hypothesis_contract_v2_v1123_74',
            'deepseek_harness_outcome_blind_input_gate_v1123_74',
            'deepseek_harness_compact_blind_packet_v1123_75',
            'deepseek_harness_compact_blind_packet_handler_v1123_77',
            'deepseek_harness_batch_safe_blind_prompt_v1123_78',
            'deepseek_harness_full_stdout_json_capture_v1123_79',
            'deepseek_harness_full_probe_envelope_capture_v1123_81',
        ]
        task['task_risk_class'] = 'RESEARCH_EXECUTION'
        task['expected_evidence'] = [
            'outcome_blind_guard',
            'validation_escrow_sha256',
            'hypothesis_contract_sha256',
            'model_response',
            'usage',
            'model_usage_observable',
        ]
    if handler_info.get('strategy_artifact'):
        stage = str(candidate.get('candidate_stage') or '')
        capability = {
            'discovery': 'min_backtest_custom_strategy_payload_v1123_3',
            'oos_validation': 'min_backtest_custom_strategy_payload_v1123_3',
            'lookahead_analysis': 'freqtrade_lookahead_analysis_v1123_33',
            'recursive_analysis': 'freqtrade_recursive_analysis_v1123_33',
            'walk_forward': 'frozen_walk_forward_validation_v1123_33',
        }.get(stage)
        explicit_capabilities = list(dict.fromkeys(
            candidate.get('required_worker_capabilities') or []
        ))
        explicit_version = candidate.get('required_worker_version')
        if explicit_capabilities or explicit_version:
            task['require_worker_version'] = explicit_version
            task['required_capabilities'] = explicit_capabilities
        elif candidate.get('feature_sidecars'):
            sidecars = candidate.get('feature_sidecars') or []
            policy = str(
                (sidecars[0] if isinstance(sidecars[0], dict) else {}).get(
                    'gap_policy'
                ) or 'strict_fail_closed'
            )
            task['require_worker_version'] = (
                'V1.1.23.82'
                if policy == 'exclude_incomplete_bucket'
                else 'V1.1.23.39'
            )
            task['required_capabilities'] = list(dict.fromkeys([
                'freqtrade_python_module_launcher_v1123_39',
                'futures_microstructure_sidecar_v1123_38',
                'microstructure_source_quality_proof_v1123_38',
                'microstructure_dataset_manifest_sha256_v1123_37',
                *(
                    ['futures_microstructure_sidecar_gap_exclusion_v1123_82']
                    if policy == 'exclude_incomplete_bucket' else []
                ),
                *(
                    ['informative_pair_data_bridge_v1123_34']
                    if candidate.get('needs_informative_pair_bridge') else []
                ),
            ]))
        elif candidate.get('needs_informative_pair_bridge'):
            capability = 'informative_pair_data_bridge_v1123_34'
            task['require_worker_version'] = 'V1.1.23.34'
        else:
            task['require_worker_version'] = 'V1.1.23.33'
        if not task.get('required_capabilities'):
            task['required_capabilities'] = [capability] if capability else []
        metadata_contract = base_params.get('deterministic_validator_metadata')
        if isinstance(metadata_contract, dict):
            task['require_worker_version'] = 'V1.1.23.84'
            task['required_capabilities'] = list(dict.fromkeys([
                *(task.get('required_capabilities') or []),
                'freqtrade_offline_market_metadata_bundle_v1123_83',
                'freqtrade_offline_market_metadata_fail_closed_v1123_83',
                'deterministic_validator_metadata_semantics_v1',
                'freqtrade_offline_market_metadata_filename_contract_v1123_84',
                'freqtrade_offline_market_metadata_preflight_evidence_v1123_84',
            ]))
            task['expected_evidence'] = list(dict.fromkeys([
                *(task.get('expected_evidence') or []),
                'deterministic_validator_metadata',
                'input_dataset_sha256',
            ]))
            metadata_observability = validated_metadata_preflight_observability(
                base_params.get('metadata_preflight_observability')
            )
            if metadata_observability:
                task['require_worker_version'] = (
                    metadata_observability['worker_version']
                )
                task['required_capabilities'] = list(dict.fromkeys([
                    *(task.get('required_capabilities') or []),
                    metadata_observability['capability'],
                ]))
                task['expected_evidence'] = list(dict.fromkeys([
                    *(task.get('expected_evidence') or []),
                    'deterministic_validator_metadata_failure_observation',
                    *(
                        [STAGE_OBSERVATION_EVIDENCE]
                        if requires_stage_evidence(
                            metadata_observability['capability']
                        ) else []
                    ),
                ]))
    if handler_info.get('strategy_artifact_continuity'):
        task['require_worker_version'] = 'V1.1.23.36'
        task['required_capabilities'] = [
            'futures_exact_window_continuity_v1123_35',
            'futures_mark_price_history_v1123_35',
            'futures_funding_history_v1123_35',
            'futures_mark_price_api_gap_repair_v1123_36',
        ]
    if candidate_key == 'data_backfill_historical':
        task['expected_evidence'] = [
            'binance_vision_downloads',
            'historical_ranges',
            'missing_dates',
            'coverage_pct',
            'coverage_fingerprint',
            'backfill_complete',
        ]
    elif candidate_key == 'bnb_strategy_family_data_backfill':
        task['expected_evidence'] = [
            'binance_vision_downloads',
            'historical_ranges',
            'coverage_fingerprint',
            'data_prepare',
            'status_ok',
        ]
    elif candidate_key == 'bnb_strategy_family_data_continuity':
        task['expected_evidence'] = [
            'continuity_proof',
            'ohlcv_sources',
            'mark_sources',
            'funding_sources',
            'strategy_artifact_sha256',
            'strategy_contract_sha256',
            'no_trading_started',
        ]
    elif candidate_key == 'v7_asset_data_coverage':
        task['required_capabilities'] = list(
            ((candidate.get('route_decision') or {}).get('required_capabilities') or [])
        )
        task['expected_evidence'] = [
            'identity_gate',
            'binance_vision_downloads',
            'timeframes',
            'missing_dates',
            'coverage_pct',
            'coverage_fingerprint',
            'backfill_complete',
            'freqtrade_version',
            'no_trading_started',
        ]
    elif candidate_key == 'bnb_fee_sensitivity':
        task['expected_evidence'] = [
            'samples',
            'fee_argument_injected',
            'export_ok',
            'field_completeness',
            'baseline_trade_count_match',
            'structured_backtest_result',
            'exit_reason_counts',
        ]
    elif candidate_key == 'bnb_strategy_family_artifact':
        task['expected_evidence'] = [
            'strategy_file_sha256',
            'strategy_contract_sha256',
            'structured_backtest_result',
            'exit_reason_counts',
            'fee_estimate',
            'profit_factor',
            'max_drawdown',
            'data_prepare',
            'backtest_result_file',
        ]
        if candidate.get('execution_contract_sha256'):
            task['expected_evidence'].extend([
                'admission_id',
                'admission_contract_sha256',
                'execution_contract_sha256',
                'builder_translation_contract_sha256',
                'microstructure_dataset_manifest_sha256',
            ])
    elif candidate_key == 'bnb_strategy_family_bias_validation':
        task['expected_evidence'] = [
            'analysis_kind',
            'analysis_completed',
            'analysis_passed',
            'analysis_classification',
            'strategy_file_sha256',
            'process',
            'ephemeral_artifact_cleanup',
        ]
    elif candidate_key == 'bnb_strategy_family_walk_forward':
        task['expected_evidence'] = [
            'walk_forward_passed',
            'completed_folds',
            'passing_folds',
            'aggregate_net_pnl',
            'folds',
        ]
    metadata_observability = validated_metadata_preflight_observability(
        base_params.get('metadata_preflight_observability')
    )
    if metadata_observability:
        # Per-candidate evidence lists are allowed to specialize ordinary
        # validation output, but they must not erase the release-pinned
        # failure-observation contract that admitted this bounded retry.
        task['expected_evidence'] = list(dict.fromkeys([
            *(task.get('expected_evidence') or []),
            'deterministic_validator_metadata',
            'input_dataset_sha256',
            'deterministic_validator_metadata_failure_observation',
            *(
                [STAGE_OBSERVATION_EVIDENCE]
                if requires_stage_evidence(
                    metadata_observability['capability']
                ) else []
            ),
        ]))
    return task


def validate_regime_adx_task(task):
    """Dependency-free guard matching bnb_regime_adx_mtf_task_v1.schema.json."""
    if task.get('source_metric') not in {
        'bnb_entry_regime_adx_mtf',
        'bnb_entry_regime_adx_mtf_repair',
        'bnb_entry_regime_fee_aware',
        'bnb_strategy_family_radar',
    }:
        return True, []
    errors = []
    params = task.get('params') if isinstance(task.get('params'), dict) else {}
    if task.get('task_type') != 'freqtrade_parameter_matrix':
        errors.append('task_type')
    if task.get('target_node') != ACTIVE_WORKER_DEFAULT:
        errors.append('target_node')
    if params.get('pair') != DEFAULT_HOT_ASSET:
        errors.append('pair')
    if (
        task.get('source_metric') != 'bnb_strategy_family_radar'
        and params.get('timeframe') != '15m'
    ):
        errors.append('timeframe')
    if (
        task.get('source_metric') == 'bnb_strategy_family_radar'
        and params.get('timeframe') not in {'15m', '1h'}
    ):
        errors.append('timeframe')
    if task.get('source_metric') == 'bnb_entry_regime_fee_aware':
        expected_axis = 'entry_regime_fee_aware_v1'
    elif task.get('source_metric') == 'bnb_strategy_family_radar':
        expected_axis = {
            'discovery': 'strategy_family_radar_discovery_v1',
            'sample_expansion': (
                'strategy_family_radar_sample_expansion_v1'
            ),
            'full_coverage_recheck': (
                'strategy_family_radar_full_coverage_v1'
            ),
            'oos_validation': 'strategy_family_radar_oos_v1',
            'temporal_robustness': (
                'strategy_family_temporal_robustness_v1'
            ),
            'temporal_exit_attribution': (
                'strategy_family_radar_temporal_exit_attribution_v1'
            ),
            'temporal_regime_selector': (
                'strategy_family_temporal_regime_selector_v1'
            ),
        }.get(params.get('radar_stage'))
    else:
        expected_axis = 'entry_regime_adx_mtf_v1'
    if params.get('research_axis') != expected_axis:
        errors.append('research_axis')
    for key in ('research_only', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden'):
        if params.get(key) is not True:
            errors.append(key)
    parameter_sets = params.get('parameter_sets')
    expected_count = (
        len(parameter_sets or [])
        if task.get('source_metric') == 'bnb_strategy_family_radar'
        and params.get('radar_stage') in {
            'sample_expansion',
            'full_coverage_recheck',
            'oos_validation',
            'temporal_robustness',
            'temporal_exit_attribution',
            'temporal_regime_selector',
        }
        else 6
        if task.get('source_metric') == 'bnb_strategy_family_radar'
        else 4
    )
    if (
        not isinstance(parameter_sets, list)
        or not parameter_sets
        or len(parameter_sets) != expected_count
    ):
        errors.append('parameter_sets')
    else:
        identifiers = [
            str(item.get('parameter_set_id') or '')
            for item in parameter_sets
        ]
        if len(identifiers) != len(set(identifiers)) or any(
            not value for value in identifiers
        ):
            errors.append('parameter_set_ids')
    return not errors, errors


def validate_data_backfill_task(task):
    """Dependency-free guard matching bnb_data_backfill_historical_task_v1."""
    if task.get('source_metric') != 'data_backfill_historical':
        return True, []
    errors = []
    params = task.get('params') if isinstance(task.get('params'), dict) else {}
    if task.get('task_type') != 'freqtrade_download_sample_data':
        errors.append('task_type')
    if task.get('target_node') != ACTIVE_WORKER_DEFAULT:
        errors.append('target_node')
    if int(params.get('priority') or 0) < 90:
        errors.append('priority')
    if params.get('pair') != DEFAULT_HOT_ASSET:
        errors.append('pair')
    if params.get('market_type') != 'futures':
        errors.append('market_type')
    if set(params.get('timeframes') or []) != {'1h', '4h'}:
        errors.append('timeframes')
    expected_ranges = {
        '1h': {'start_date': '2025-06-01', 'end_date': '2025-12-22'},
        '4h': {'start_date': '2025-05-15', 'end_date': '2026-04-21'},
    }
    if params.get('historical_ranges') != expected_ranges:
        errors.append('historical_ranges')
    if params.get('backfill_mode') != 'historical_prepend':
        errors.append('backfill_mode')
    if params.get('check_only') is not False:
        errors.append('check_only')
    for key in (
        'research_only',
        'live_forbidden',
        'deploy_forbidden',
        'dry_run_forbidden',
    ):
        if params.get(key) is not True:
            errors.append(key)
    if not re.fullmatch(r'[0-9a-f]{64}', str(
        params.get('coverage_fingerprint') or ''
    )):
        errors.append('coverage_fingerprint')
    if len(str(params.get('dedup_key') or '')) < 24:
        errors.append('dedup_key')
    return not errors, errors


# ============================================================
# MAIN
# ============================================================
def refresh_observer_control_inputs():
    """Consume terminal evidence before projecting the next candidate state.

    Reversing this order leaves a one-cycle stale compiler snapshot in which a
    just-observed candidate still appears unobserved and may be dispatched a
    second time.  The absorbers are existing canonical consumers; this helper
    only makes their ordering explicit under the existing observer owner.
    """
    continuity_absorption = refresh_continuity_absorption()
    strategy_backtest_absorption = refresh_strategy_backtest_absorption()
    try:
        v7_candidates = v7_observer_candidates(refresh_state=True)
    except Exception as exc:
        v7_candidates = []
        record_failure_pattern(
            'V7_MARKET_OPPORTUNITY_REFRESH_FAILED',
            'V7 market opportunity state could not refresh; existing BNB flow continues unchanged.',
            status='degraded_non_blocking',
            error=f'{type(exc).__name__}:{exc}',
            immunity_rule='V7 multi-asset candidates fail closed without interrupting the canonical BNB evidence chain.',
        )
    return v7_candidates, continuity_absorption, strategy_backtest_absorption


def bnb_temporal_fold_diagnostic_candidate():
    """One bounded retry per fold: frozen-parent backtest on next incomplete window."""
    radar = read_json_file(f'{LEDGER}/bnb_exploration_radar_state.json', {}) or {}
    tr = radar.get('temporal_robustness') if isinstance(radar, dict) else None
    if not isinstance(tr, dict):
        return None
    if tr.get('classification') != 'IN_PROGRESS':
        return None
    completed = int(tr.get('completed_folds') or 0)
    expected = int(tr.get('expected_folds') or 4)
    if completed >= expected:
        return None
    if completed >= len(TEMPORAL_ROBUSTNESS_WINDOWS):
        return None
    start_date, end_date = TEMPORAL_ROBUSTNESS_WINDOWS[completed]
    fold_timerange = f'{start_date}-{end_date}'
    if _radar_task_active('temporal_robustness', fold_timerange):
        return None
    return {
        'candidate': 'temporal_fold_diagnostic',
        'reason': (
            f'frozen-parent temporal fold {completed+1}/{expected}: '
            f'{fold_timerange} diagnostic only — never OOS or forward evidence'
        ),
        'target_pair': DEFAULT_HOT_ASSET,
        'timeframe': '1h',
        'radar_stage': 'temporal_robustness',
        'timerange': fold_timerange,
        'radar_window_id': fold_timerange,
        'evidence_gate': {
            'source': 'bnb_exploration_radar_state#temporal_robustness',
            'completed_folds': completed,
            'expected_folds': expected,
            'classification': tr.get('classification'),
            'validation_semantics': tr.get('validation_semantics'),
        },
    }

def trusted_program_capacity_budget(tasks):
    # Two bounded evidence copies plus receipt overhead, only for frozen programs.
    if len(tasks) != 1:
        return None
    task = tasks[0]
    params = task.get('params') or {}
    if not params.get('research_program_id'):
        return None
    from research_program_controller import validate_registered_task
    validate_registered_task(task)
    if (task.get('task_type') != 'freqtrade_min_backtest' or task.get('target_node') != 'local-01'
            or params.get('require_trade_cashflows') is not True
            or params.get('research_only') is not True
            or task.get('source_metric') != 'governed_research_program'
            or len(json.dumps(task, ensure_ascii=True).encode('utf-8')) > 1024**2):
        raise ValueError('frozen_program_capacity_envelope_mismatch')
    return {'requested_bytes': 132*1024**2, 'requested_inodes': 256}


def observer_capacity_snapshot(dry_run):
    try:
        from capacity_guard import current_policy, record_observer_sample
        capacity = current_policy() if dry_run else record_observer_sample()
        result = {key: capacity.get(key) for key in (
            'pressure', 'usage_percent', 'inode_usage_percent', 'available_bytes', 'free_inodes',
            'recovery_floor_bytes', 'headroom_to_85_bytes', 'headroom_to_90_bytes', 'maintenance_required')}
        result['growth'] = {key: (capacity.get('growth') or {}).get(key)
                            for key in ('status', 'forecast_72h_bytes', 'sustained_bytes_per_second')}
        result['history_mutation'] = not dry_run
        return result
    except Exception as exc:
        print('capacity_sampler_failed:' + type(exc).__name__, file=sys.stderr)
        return {'pressure': 'UNKNOWN', 'sampler_error': type(exc).__name__,
                'history_mutation': False if dry_run else 'UNKNOWN'}


def main():
    now = datetime.now(timezone.utc)
    date_tag = now.strftime('%Y%m%d')
    # Terminal evidence must enter the canonical projection before any
    # candidate/compiler refresh in this cycle.
    (
        v7_candidates,
        continuity_absorption,
        strategy_backtest_absorption,
    ) = refresh_observer_control_inputs()

    artifact_supply = {
        'status': 'unavailable',
        'reason': 'research_artifact_revision_producer_import_failed',
    }
    if produce_research_artifact_revisions is None:
        import_error = globals().get('_research_artifact_revision_producer_import_error')
        artifact_supply['error'] = (
            f'{type(import_error).__name__}:{import_error}'
            if import_error is not None else 'unknown_import_error'
        )
        record_failure_pattern(
            'RESEARCH_ARTIFACT_REVISION_PRODUCER_UNAVAILABLE',
            'source-to-formal-artifact projection could not load; no artifact-dependent task may be fabricated',
            status='blocked_before_task_creation',
            severity='high',
            error=artifact_supply['error'],
            immunity_rule='A missing artifact producer is visible and fail-closed; existing task admission remains the only task path.',
        )
    else:
        try:
            artifact_supply = produce_research_artifact_revisions(write=True)
        except Exception as exc:
            artifact_supply = {
                'status': 'failed',
                'reason': f'{type(exc).__name__}:{exc}',
                'decisions': [],
            }
            record_failure_pattern(
                'RESEARCH_ARTIFACT_REVISION_PRODUCTION_FAILED',
                'research source-to-artifact revision production failed before reconciliation; no revision-dependent task may be fabricated',
                status='blocked_before_task_creation',
                severity='high',
                error=artifact_supply['reason'],
                immunity_rule='Artifact production errors remain visible and fail closed; they never fall back to worker self-fetch silently.',
            )

    # Artifact publication must precede frontend/candidate refresh so a
    # material source change becomes visible in the same control cycle.
    frontend_refresh = refresh_strategy_research_frontend()

    orchestration = {
        'status': 'unavailable',
        'reason': 'profit_evidence_orchestrator_import_failed',
    }
    if reconcile_profit_evidence is None:
        import_error = globals().get('_profit_evidence_orchestrator_import_error')
        orchestration['error'] = (
            f'{type(import_error).__name__}:{import_error}'
            if import_error is not None else 'unknown_import_error'
        )
        record_failure_pattern(
            'PROFIT_EVIDENCE_ORCHESTRATOR_UNAVAILABLE',
            'admitted lineage reconciliation module could not load; no resume task may be fabricated',
            status='blocked_before_task_creation',
            severity='high',
            error=orchestration['error'],
            immunity_rule='A missing reconciliation capability is visible and fail-closed; it never silently falls back to candidate-only semantics.',
        )
    else:
        try:
            orchestration = reconcile_profit_evidence()
        except Exception as exc:
            orchestration = {
                'status': 'failed',
                'reason': f'{type(exc).__name__}:{exc}',
                'resume_requests': [],
            }
            record_failure_pattern(
                'PROFIT_EVIDENCE_ORCHESTRATION_FAILED',
                'admitted lineage reconciliation failed before candidate admission; existing candidate supply remains fail-closed',
                status='blocked_before_task_creation',
                severity='high',
                error=orchestration['reason'],
                immunity_rule='A reconciliation probe failure must not erase pending lineage or fabricate a resume task.',
            )
    if isinstance(orchestration, dict):
        orchestration['research_artifact_supply'] = artifact_supply
        orchestration['continuity_absorption'] = continuity_absorption
        orchestration['strategy_backtest_absorption'] = strategy_backtest_absorption
    resume_requests = [
        item for item in (orchestration.get('resume_requests') or [])
        if isinstance(item, dict)
    ]
    hot_lane = active_hot_lane()
    if (
        hot_lane
        and os.environ.get('OBSERVER_BRIDGE_IGNORE_HOT_LANE') != '1'
        and not resume_requests
    ):
        record_bridge_event(
            'paused_by_asset_hot_lane',
            'observer candidate bridge paused so HOT asset validation lane is not starved by routine BTC/ETH/SOL tasks',
            hot_lane=hot_lane,
            resume_after=hot_lane.get('expires_at', ''),
            profit_evidence_orchestration=orchestration,
        )
        return {
            'status': 'paused_by_asset_hot_lane',
            'tasks': 0,
            'hot_lane': hot_lane,
            'profit_evidence_orchestration': orchestration,
        }
    
    # 1. Read candidates
    sq_path = f'{LEDGER}/five_dimension_self_question.jsonl'
    self_question = read_json_file(SELF_QUESTION_SNAPSHOT, {}) or {}
    if not self_question:
        self_question = latest_jsonl_record(sq_path)
    candidates = self_question.get('l02_high_value_candidates', [])
    if not isinstance(candidates, list):
        candidates = []
    if resume_requests:
        candidates = resume_requests + candidates
        record_bridge_event(
            'profit_evidence_lineage_resume_candidates',
            'fresh blocker/readiness evidence reopened an admitted lineage; request will use the existing observer validation and ingestion path',
            task_ids=[item.get('task_id') for item in resume_requests],
            candidate_ids=[item.get('candidate_id') for item in resume_requests],
            readiness_fingerprints=[item.get('orchestration_readiness_fingerprint') for item in resume_requests],
        )
    try:
        v81_candidate = v81_observer_candidate()
    except Exception as exc:
        v81_candidate = None
        record_failure_pattern(
            'V81_INFORMATION_GAIN_CONTROLLER_FAILED',
            'V8.1 outcome-blind controller failed before task creation.',
            status='blocked_before_task_creation',
            error=f'{type(exc).__name__}:{exc}',
            immunity_rule='The single observer owner fails closed; no unblinded fallback task may be emitted.',
        )
    if v81_candidate:
        candidates = [v81_candidate] + [
            candidate for candidate in candidates
            if isinstance(candidate, dict)
            and candidate.get('candidate') != 'v81_blind_hypothesis'
        ]
    parameter_effectiveness_bnb = (
        bnb_exit_signal_parameter_effectiveness_candidate()
    )
    entry_quality_bnb = bnb_buy_signal_entry_quality_candidate()
    regime_adx_bnb = bnb_entry_regime_adx_mtf_candidate()
    regime_fee_bnb = bnb_entry_regime_fee_aware_candidate()
    historical_backfill_bnb = bnb_historical_backfill_candidate()
    if candidate_is_already_deduplicated_today(historical_backfill_bnb):
        historical_backfill_bnb = None
    strategy_family_artifact_bnb = refreshed_strategy_family_artifact_candidate(
        frontend_refresh
    )
    strategy_family_radar_bnb = (
        strategy_family_artifact_bnb
        or bnb_temporal_exit_attribution_candidate()
        or bnb_temporal_regime_selector_candidate()
        or bnb_strategy_family_radar_candidate()
    )
    strategy_family_dispatch_wait = (
        None
        if strategy_family_radar_bnb
        else bnb_strategy_family_dispatch_wait_state()
    )
    fee_sensitivity_bnb = bnb_fee_sensitivity_candidate()
    fee_efficiency_bnb = bnb_fee_efficiency_research_candidate()
    targeted_bnb = bnb_signal_exit_research_candidate()
    if parameter_effectiveness_bnb:
        candidates = [parameter_effectiveness_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif entry_quality_bnb:
        candidates = [entry_quality_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif regime_adx_bnb:
        candidates = [regime_adx_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif regime_fee_bnb:
        candidates = [regime_fee_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif historical_backfill_bnb:
        candidates = [historical_backfill_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') not in {
                'parameter_sweep',
                'data_coverage_precheck',
            }
        ]
    elif strategy_family_radar_bnb:
        candidates = [strategy_family_radar_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    temporal_fold_bnb = bnb_temporal_fold_diagnostic_candidate()
    if temporal_fold_bnb:
        candidates = [temporal_fold_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif fee_sensitivity_bnb:
        candidates = [fee_sensitivity_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif fee_efficiency_bnb:
        candidates = [fee_efficiency_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    elif targeted_bnb:
        candidates = [targeted_bnb] + [
            c for c in candidates
            if isinstance(c, dict) and c.get('candidate') != 'parameter_sweep'
        ]
    if bnb_regime_stage_complete():
        retired_candidates = {
            'parameter_sweep',
            'bnb_signal_exit_research_matrix',
            'bnb_fee_efficiency_research_matrix',
            'bnb_exit_signal_parameter_effectiveness',
            'bnb_buy_signal_entry_quality',
        }
        candidates = [
            candidate for candidate in candidates
            if isinstance(candidate, dict)
            and candidate.get('candidate') not in retired_candidates
        ]
        record_bridge_event(
            'prior_bnb_research_axes_retired',
            'a complete regime/ADX matrix exists; prior exit/entry/fee matrices are COLD evidence and cannot re-enter HOT task generation',
            retired_candidates=sorted(retired_candidates),
        )
    activation_state = observer_freqai_activation_state()
    freqai_candidates = (
        freqai_research_candidates() if freqai_hot_allowed() else []
    )
    if not freqai_hot_allowed():
        record_bridge_event(
            'freqai_cold_suppressed',
            'canonical L02 capability network marks FreqAI partial_cold/hot_allowed=false; no FreqAI task enters the BNB HOT lane',
            capability_source=CAPABILITY_NETWORK,
            hot_asset=current_hot_asset(),
        )
    if freqai_candidates:
        existing_keys = {
            (
                str(c.get('candidate') or ''),
                str(c.get('target_pair') or ''),
                str(c.get('timeframe') or ''),
                str(c.get('timerange') or ''),
            )
            for c in candidates if isinstance(c, dict)
        }
        live_activated_candidates = []
        for c in freqai_candidates:
            marker = (
                str(c.get('candidate') or ''),
                str(c.get('target_pair') or ''),
                str(c.get('timeframe') or ''),
                str(c.get('timerange') or ''),
            )
            if marker not in existing_keys:
                live_activated_candidates.append(c)
        if live_activated_candidates and activation_state.get('active'):
            candidates = live_activated_candidates + candidates
            record_bridge_event(
                'live_activated_freqai_candidates_prioritized',
                'FreqAI cross-pair live_activated state consumed by observer main loop; research-only candidates moved ahead of standard candidates before MAX_TASKS truncation',
                activation_state=activation_state,
                candidates=live_activated_candidates,
            )
        else:
            candidates.extend(live_activated_candidates)

    terminal_retired = []
    v7_state = read_json_file(f'{LEDGER}/multi_asset_factory_state_v7.json', {}) or {}
    v7_owns_research_supply = str(v7_state.get('mode') or '').upper() == 'ACTIVE'
    if v7_owns_research_supply or bnb_parent_and_candidate_terminal():
        terminal_axes = {
            'bnb_fee_sensitivity',
            'data_coverage_precheck',
            'freqai_capability_test',
            'parameter_sweep',
            'regime_backtest',
            'strategy_candidate_validation',
        }
        retained = []
        for candidate in candidates:
            key = str(candidate.get('candidate') or '') if isinstance(candidate, dict) else ''
            if key in terminal_axes:
                terminal_retired.append(key)
            else:
                retained.append(candidate)
        candidates = retained
        if terminal_retired:
            record_bridge_event(
                'legacy_generic_research_axes_retired',
                'V7 identity-bearing strategy-family supply owns research; generic sample-strategy axes cannot create renamed duplicate economics.',
                retired_candidates=sorted(set(terminal_retired)),
                v7_owns_research_supply=v7_owns_research_supply,
                task_owner='observer_candidate_bridge',
            )

    if v7_candidates:
        candidates = v7_candidates + candidates
        record_bridge_event(
            'v7_asset_opportunities_consumed',
            'observer consumed root-gated low-cost multi-asset evidence gaps',
            candidates=[
                {
                    'pair': item.get('target_pair'),
                    'opportunity_id': item.get('opportunity_id'),
                    'lease_id': item.get('lease_id'),
                }
                for item in v7_candidates
            ],
        )

    if hot_lane and resume_requests and os.environ.get('OBSERVER_BRIDGE_IGNORE_HOT_LANE') != '1':
        # Resumed admitted work is distinct from routine candidate supply.  It
        # uses the existing validation and safe-ingestion path while hot-lane
        # protection continues to suppress new routine candidates.
        candidates = resume_requests
        record_bridge_event(
            'hot_lane_resume_priority',
            'existing admitted lineage resume requests take the normal safe ingestion path while routine candidate supply remains paused',
            hot_lane=hot_lane,
            task_ids=[item.get('task_id') for item in resume_requests],
        )
    
    if not hot_lane:
        if not dry_run:
            try:
                from research_deterministic_grant import is_current, observe as deterministic_supply
                if is_current(Path('/opt/quant-fabric')):
                    deterministic_supply(Path('/opt/quant-fabric'))
                else:
                    from research_consumer_bootstrap import checked as checked_supply_owner
                    _supply_adapter_path = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py"
                    _supply_adapter_namespace = {'__name__': 'pending_decision_adapter',
                                                 '__file__': _supply_adapter_path}
                    exec(compile(checked_supply_owner(_supply_adapter_path,
                        '84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10', 1048576),
                        _supply_adapter_path, 'exec', dont_inherit=True), _supply_adapter_namespace)
                    proposed = _supply_adapter_namespace['observe']()
                    if proposed:
                        candidates = [proposed] + candidates
                    from research_settlement_relay import reconcile as receive_settlement
                    settlement = receive_settlement()
                    if settlement.get('launched') or settlement.get('status') in {'SUBMISSION_FAILED', 'SUBMISSION_UNKNOWN'}:
                        record_bridge_event('research_settlement_received',
                            'Settled finite research is received by original Hermes governance; submission is not allocation.',
                            settlement=settlement)
            except Exception as exc:
                record_bridge_event('research_development_supply_fail_closed',
                    'Development supply needs same-contract repair; unrelated lanes remain available.',
                    error=f'{type(exc).__name__}:{str(exc)[:300]}')
        try:
            from research_program_controller import observer_candidate
            program_candidate = observer_candidate()
            if program_candidate:
                candidates = [program_candidate] + candidates
        except Exception as exc:
            record_bridge_event('research_program_fail_closed',
                                'Frozen development program needs governance or repair; other lanes remain available.',
                                error=f'{type(exc).__name__}:{str(exc)[:300]}')

    if not candidates:
        if strategy_family_dispatch_wait:
            return {
                'status': 'WAIT_WITH_REASON',
                'tasks': 0,
                'wait_reason': strategy_family_dispatch_wait,
                'strategy_research_frontend': frontend_refresh,
                'profit_evidence_orchestration': orchestration,
            }
        return {
            'status': 'no_candidates',
            'tasks': 0,
            'strategy_research_frontend': frontend_refresh,
            'profit_evidence_orchestration': orchestration,
        }
    
    # 2. Dedup
    bridged, dedup_errors = get_bridged_today()
    market_context = latest_market_context()
    
    # 3. Filter & map
    tasks_to_create = []
    skipped = [
        f'{key}: terminal_parent_cross_day_churn_suppressed'
        for key in sorted(set(terminal_retired))
    ]
    for c in candidates:
        ckey = c.get('candidate', '')
        if ckey not in HANDLER_MAP:
            skipped.append(f'{ckey}: unknown_candidate')
            continue
        
        hi = HANDLER_MAP[ckey]
        if hi['priority'] == 0:
            skipped.append(f'{ckey}: observ_only')
            continue
        
        is_low, reason = is_low_value(ckey, hi)
        if is_low:
            skipped.append(f'{ckey}: {reason}')
            continue
        
        planned_task = build_task(ckey, hi, date_tag, market_context=market_context, candidate=c)
        try:
            pre_emit = annotate_task(planned_task or {})
        except Exception as exc:
            pre_emit = {
                'status': 'REJECT',
                'errors': [f'pre_emit_gate_exception:{type(exc).__name__}:{exc}'],
            }
        if pre_emit.get('status') != 'PASS':
            skipped.append(
                f'{ckey}: hypothesis_pre_emit_rejected:{",".join(pre_emit.get("errors") or [])}'
            )
            record_bridge_event(
                'hypothesis_pre_emit_rejected',
                'observer refused a research task whose artifact or baseline lineage was not executable',
                candidate=ckey,
                gate=pre_emit,
            )
            record_failure_pattern(
                'HYPOTHESIS_REFERENCES_NON_DEPLOYABLE_STRATEGY_ARTIFACT',
                'Research task failed artifact/baseline/timerange/data/export pre-emit validation.',
                status='blocked_before_task_creation',
                candidate=ckey,
                gate=pre_emit,
                immunity_rule='No backtest hypothesis reaches tasks.jsonl without hypothesis_pre_emit_gate_v1 PASS.',
            )
            continue
        task_valid, validation_errors = validate_regime_adx_task(
            planned_task or {}
        )
        if task_valid:
            task_valid, validation_errors = validate_data_backfill_task(
                planned_task or {}
            )
        if not task_valid:
            skipped.append(
                f'{ckey}: task_schema_guard_failed:{",".join(validation_errors)}'
            )
            record_bridge_event(
                'task_schema_guard_failed',
                'observer refused to write an invalid regime/ADX task',
                candidate=ckey,
                errors=validation_errors,
            )
            continue
        dedup_key = (
            ((planned_task or {}).get('params') or {}).get('dedup_key')
            or f'{ckey}_{date_tag}'
        )
        planned_sig = ((planned_task or {}).get('params') or {}).get('governance_signature', '')
        if dedup_key in bridged:
            skipped.append(f'{ckey}: already_bridged')
            continue
        if planned_sig and planned_sig in bridged:
            skipped.append(f'{ckey}: governance_signature_already_bridged')
            continue
        
        task = planned_task
        if task:
            tasks_to_create.append(task)
            bridged.add(dedup_key)
            if planned_sig:
                bridged.add(planned_sig)
    
    # 4. Sort + Limit to MAX.  live_activated FreqAI research-only tasks must
    # not be starved by standard observer candidates when MAX_TASKS_PER_CYCLE=3.
    tasks_to_create = sorted(tasks_to_create, key=task_sort_key, reverse=True)[:MAX_TASKS_PER_CYCLE]

    # Recheck the selected worker immediately before ingestion. Candidate
    # construction already checks it, but this closes the small TOCTOU window
    # between artifact validation and the append-only task write.
    for planned_task in list(tasks_to_create):
        selected_node = str(planned_task.get('target_node') or '')
        if not selected_node:
            continue
        required_capabilities = list(
            planned_task.get('required_capabilities') or []
        )
        required_version = planned_task.get('require_worker_version')
        task_risk_class = str(
            planned_task.get('task_risk_class')
            or classify_task_risk(
                planned_task.get('task_type'),
                planned_task.get('params') or {},
            )
        ).upper()
        resource_ok, final_resource_state = worker_resource_gate(
            selected_node,
            required_capabilities=required_capabilities,
            required_version=required_version,
            task_risk_class=task_risk_class,
        )
        if resource_ok:
            continue
        task_id = str(planned_task.get('task_id') or '')
        tasks_to_create = [
            task for task in tasks_to_create
            if str(task.get('task_id') or '') != task_id
        ]
        skipped.append(
            f"{planned_task.get('source_metric')}: "
            'final_selected_worker_resource_gate_wait'
        )
        record_bridge_event(
            'final_worker_resource_gate_wait',
            'observer withheld a task because its selected worker changed state or became externally blocked',
            task_ids=[task_id],
            selected_node=selected_node,
            required_capabilities=required_capabilities,
            required_worker_version=required_version,
            resource_state=final_resource_state,
        )
    
    if not tasks_to_create:
        if skipped:
            recorded = record_all_filtered_if_changed(
                skipped, dedup_errors, len(bridged)
            )
        else:
            recorded = False
        return {
            'status': 'all_filtered',
            'tasks': 0,
            'skipped': skipped,
            'audit_recorded': recorded,
            'strategy_research_frontend': frontend_refresh,
            'profit_evidence_orchestration': orchestration,
        }
    
    # 5. Inject through the single locked, validated task-ingestion path.
    if os.environ.get('OBSERVER_BRIDGE_DRY_RUN') == '1':
        record_bridge_event(
            'dry_run_planned',
            'observer bridge dry-run planned tasks without writing task ledgers',
            task_ids=[t['task_id'] for t in tasks_to_create],
            candidates=[t['source_metric'] for t in tasks_to_create],
            skipped=skipped,
            market_context=market_context,
        )
        return {
            'status': 'dry_run_planned',
            'tasks': len(tasks_to_create),
            'task_ids': [t['task_id'] for t in tasks_to_create],
            'planned_tasks': tasks_to_create,
            'skipped': skipped,
            'strategy_research_frontend': frontend_refresh,
            'profit_evidence_orchestration': orchestration,
        }
    ingestion = ingest_tasks(
        tasks_to_create,
        source='observer_candidate_bridge_v2',
        protect_hot=True,
        dry_run=False,
        payload_label='observer_candidate_bridge_in_process',
        write_evidence=True,
        capacity_budget=trusted_program_capacity_budget(tasks_to_create),
    )
    ingestion_manifest = ingestion.get('manifest') or {}
    ingestion_errors = list(ingestion_manifest.get('errors') or []) + list(
        ingestion_manifest.get('post_write_confirmation_errors') or []
    )
    ingested_ids = {
        str(item.get('task_id') or '')
        for item in ingestion_manifest.get('ingested') or []
    }
    tasks_to_create = [
        task for task in tasks_to_create
        if str(task.get('task_id') or '') in ingested_ids
    ]
    if ingestion_errors or not tasks_to_create:
        record_failure_pattern(
            'OBSERVER_SAFE_TASK_INGESTION_FAILED',
            'observer candidate passed planning but failed locked task ingestion or post-write confirmation',
            status='blocked_before_dispatch',
            errors=ingestion_errors,
            skipped=ingestion_manifest.get('skipped') or [],
            evidence_path=ingestion.get('evidence_path'),
            immunity_rule='Observer may not bypass safe_task_ingestion or claim a task before both ledgers confirm it.',
        )
        return {
            'status': 'safe_ingestion_failed',
            'tasks': len(tasks_to_create),
            'errors': ingestion_errors,
            'skipped': ingestion_manifest.get('skipped') or [],
            'evidence_path': ingestion.get('evidence_path'),
            'profit_evidence_orchestration': orchestration,
        }
    durable = read_json_file(DEDUP_STATE, {}) or {}
    durable_keys = set(durable.get('keys', [])) if durable.get('date') == date_tag else set()
    for task in tasks_to_create:
        params = task.get('params') if isinstance(task.get('params'), dict) else {}
        durable_keys.add(f"{task.get('source_metric')}_{date_tag}")
        if params.get('dedup_key'):
            durable_keys.add(str(params.get('dedup_key')))
        if params.get('governance_signature'):
            durable_keys.add(str(params.get('governance_signature')))
    write_json_atomic(
        DEDUP_STATE,
        {
            **{
                key: durable[key]
                for key in (
                    'last_all_filtered_signature',
                    'last_all_filtered_at',
                    'last_all_filtered_skipped_count',
                )
                if key in durable
            },
            'event': 'observer_bridge_dedup_state',
            'date': date_tag,
            'updated_at': now.isoformat(),
            'keys': sorted(durable_keys),
            'source': 'tasks_plus_evidence_plus_structured_results',
        },
    )
    
    # 6. Record
    action = {
        'event': 'self_audit_action',
        'action_id': f'A1-observer-organ-bridge-{date_tag}-{now.strftime("%H%M%S")}',
        'action_type': 'A1',
        'dimension': 'evolution',
        'organ': 'observer_candidate_bridge_v1',
        'tasks_created': len(tasks_to_create),
        'task_ids': [t['task_id'] for t in tasks_to_create],
        'candidates': [t['source_metric'] for t in tasks_to_create],
        'skipped': skipped,
        'market_context': market_context,
        'timestamp': now.isoformat()
    }
    action['safe_ingestion_evidence_path'] = ingestion.get('evidence_path')
    append_jsonl(f'{LEDGER}/self_audit_actions.jsonl', action)
    if resume_requests:
        record_bridge_event(
            'profit_evidence_lineage_resume_enqueued',
            'reopened admitted lineage passed the existing observer gates and was written through safe task ingestion',
            task_ids=[task.get('task_id') for task in tasks_to_create],
            readiness_fingerprints=[
                (task.get('params') or {}).get('orchestration_readiness_fingerprint')
                for task in tasks_to_create
            ],
            ingestion_evidence_path=ingestion.get('evidence_path'),
        )
    
    return {
        'status': 'tasks_injected',
        'tasks': len(tasks_to_create),
        'task_ids': [t['task_id'] for t in tasks_to_create],
        'skipped': skipped,
        'strategy_research_frontend': frontend_refresh,
        'profit_evidence_orchestration': orchestration,
    }

if __name__ == '__main__':
    if '--help' in sys.argv or '-h' in sys.argv:
        print('usage: observer_candidate_bridge.py [--dry-run]')
        print('  --dry-run  plan candidates without writing task ledgers')
        raise SystemExit(0)
    if '--dry-run' in sys.argv:
        os.environ['OBSERVER_BRIDGE_DRY_RUN'] = '1'
    dry_run = os.environ.get('OBSERVER_BRIDGE_DRY_RUN') == '1'
    capacity_snapshot = observer_capacity_snapshot(dry_run=dry_run)
    result = main()
    result['capacity'] = capacity_snapshot
    if not dry_run:
        try:
            result['research_lifecycle_truth'] = project_research_lifecycle_truth(
                write=True
            )
        except Exception as exc:
            record_failure_pattern(
                'RESEARCH_LIFECYCLE_TRUTH_PROJECTION_FAILED',
                'observer completed its control action but the read-only lifecycle projection failed',
                status='degraded_non_blocking',
                error=f'{type(exc).__name__}:{exc}',
                immunity_rule='Projection failure is visible and cannot be rewritten as RUNNING.',
            )
            result['research_lifecycle_truth'] = {
                'lifecycle_state': 'UNKNOWN_PROJECTION_FAILED',
                'error': f'{type(exc).__name__}:{exc}',
            }
        result['knowledge_publication'] = {
            'status': 'DEGRADED_LOCAL_PROJECTION', 'canonical': False,
            'reason': 'HELPER_RESULT_INVALID',
        }
        try:
            projected_run = subprocess.run(
                [sys.executable, '-B',
                 '/opt/quant-fabric/10_scripts/observer_knowledge_projection.py',
                 '--apply'],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, timeout=8,
            )
            projected = (json.loads(projected_run.stdout)
                         if len(projected_run.stdout) <= 16384 else {})
            if (projected_run.returncode == 0 and isinstance(projected, dict)
                    and projected.get('status') in {'UPDATED', 'DEDUP_NOOP'}
                    and projected.get('canonical') is False
                    and projected.get('readback_verified') is True
                    and type(projected.get('revision')) is int
                    and 1 <= projected['revision'] <= 1000000000
                    and isinstance(projected.get('sha256'), str)
                    and re.fullmatch(r'[0-9a-f]{64}', projected['sha256'])):
                result['knowledge_publication'] = {
                    key: projected[key]
                    for key in ('status', 'revision', 'sha256',
                                'readback_verified', 'canonical')
                }
            elif projected_run.returncode != 0:
                reason = 'HELPER_FAILED'
                if (isinstance(projected, dict) and projected.get('published') is False
                        and projected.get('canonical') is False
                        and projected.get('status') in {
                            'PROGRAM_REFERENCE_SCOPE', 'PROGRAM_OWNER_OR_BOUNDARY',
                            'PROGRAM_SPEC_HASH_MISMATCH', 'EXACTLY_ONE_ACTIVE_PROGRAM_REQUIRED',
                            'REGISTRY_CONTRACT', 'INPUT_CHANGED_DURING_PROJECTION',
                            'HOST_IDENTITY_CONFLICT', 'WRITER_BUSY',
                            'PUBLICATION_PAIR_MISMATCH', 'PUBLICATION_MANIFEST_CONFLICT',
                            'PUBLICATION_DOCUMENT_CONFLICT', 'MANAGED_HANDOFF_CONTENT_CONFLICT',
                            'PROJECTION_DEADLINE_EXCEEDED', 'PROJECTION_INPUT_OR_IO_FAILURE',
                        }):
                    reason = projected['status']
                result['knowledge_publication']['reason'] = reason
        except subprocess.TimeoutExpired:
            result['knowledge_publication']['reason'] = 'HELPER_TIMEOUT'
        except Exception:
            result['knowledge_publication']['reason'] = 'HELPER_LAUNCH_OR_OUTPUT_FAILED'
        # Publication is an epilogue, independent of research or approval gates.
        # A failed cloud copy never rolls back or replays the completed control action.
        try:
            from qf_knowledge_publication.runtime import PYTHON as publication_python
            cloud = subprocess.run(
                [publication_python,
                 '-B', '-m', 'qf_knowledge_publication.consumer'],
                cwd='/opt/quant-fabric/10_scripts', stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=30,
            )
            receipt = json.loads(cloud.stdout) if len(cloud.stdout) <= 16384 else {}
            if (cloud.returncode != 0 or not isinstance(receipt, dict)
                    or receipt.get('canonical') is not False
                    or receipt.get('status') not in {'WAIT_GOOGLE_OFFLINE_GRANT',
                        'BACKOFF', 'VERIFIED', 'AUTH_OR_ACCESS_FAILURE',
                        'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                        'DEPENDENCY_BLOCKED',
                        'PUBLISH_FAILED', 'CONSUMER_FAILED'}):
                raise ValueError('CLOUD_RECEIPT_INVALID')
            result['knowledge_cloud_publication'] = receipt
        except Exception:
            result['knowledge_cloud_publication'] = {
                'status': 'CONSUMER_FAILED', 'canonical': False,
                'published': False, 'readback_verified': False,
            }
    print(json.dumps(result, indent=2, default=str))
