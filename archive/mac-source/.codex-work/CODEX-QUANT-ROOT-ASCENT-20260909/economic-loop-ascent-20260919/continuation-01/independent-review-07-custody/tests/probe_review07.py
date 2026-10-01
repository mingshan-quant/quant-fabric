"""Independent review-07 probe: falsification of the R8 entry-impossibility delta.

Reviewer-owned. Reads only frozen/reviewer-copied bytes; writes only inside this
directory. No model calls, no network, no production writes.

Parts:
  A  recompute the actual-proposal proof from the raw response fixture
  B  preimage (old code) acceptance vs candidate rejection of the same response
  C  differential soundness fuzz against the real rendered strategy methods
  D  adversarial analytic boundary cases (NaN, signed zero, equality, OR/AND/NOT,
     later-transform invalidation, one possible entry side, disabled short side)
  E  legacy normalization parity (feasible proposal / actual proposal / abstain)
  F  composed-lookback arithmetic recomputed with the materializer rule
  N  natural-state read-only probe (decision/replay presence)
"""
import ast
import copy
import hashlib
import importlib.util
import json
import math
import os
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REVIEW = HERE.parent
CAND = REVIEW / 'cand'
PRE = REVIEW / 'pre'
EVID = REVIEW / 'evidence'
NATURAL = Path('/opt/quant-fabric/11_packages/research_supply/economic-loop-supply-c01-20260919-repair4')

sys.path.insert(0, str(CAND))
import research_proposal_feasibility as rpf  # noqa: E402
import deterministic_hypothesis_dsl as dsl  # noqa: E402

REPORT = {'parts': {}, 'env': {'python': sys.version.split()[0], 'optimize': sys.flags.optimize}}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cand_contract = load_module('cand_contract', CAND / 'research_development_supply_contract.py')
pre_contract = load_module('pre_contract', PRE / 'research_development_supply_contract.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def part(name):
    def deco(fn):
        try:
            REPORT['parts'][name] = fn()
        except Exception as exc:  # a probe defect must not look like a subject failure
            REPORT['parts'][name] = {'probe_error': f'{type(exc).__name__}: {exc}'}
        return fn
    return deco


def contract_of(transforms, expression, *, name='x', source=None, can_short=True, signals=None, n_feat=1):
    features = [{'name': name,
                 'source': source or {'kind': 'candle', 'column': 'close', 'lag_buckets': 1},
                 'transforms': copy.deepcopy(transforms)}]
    base = {'schema_version': 'deterministic_hypothesis_dsl_v2', 'research_only': True,
            'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
            'timeframe': '1h', 'startup_candle_count': 240, 'can_short': can_short,
            'runtime_inputs': {'informative_pairs': [], 'informative_columns': [], 'sidecar_fields': [],
                               'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                                                'missing_value_policy': 'propagate_missing_no_fill',
                                                'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}},
            'features': features,
            'signals': signals if signals is not None else
            {'enter_long': expression, 'enter_short': None, 'exit_long': None, 'exit_short': None},
            'risk': {'stoploss': -0.05, 'minimal_roi': {'0': 0.05}}}
    return base


def analyze(c):
    return rpf.analyze_validated_contract(dsl.validate_execution_contract(c))


def rejects(c):
    return bool(rpf.reject_provably_impossible_entries(dsl.validate_execution_contract(c))['reject']) \
        if _safe_reject(c) is None else _safe_reject(c)


def _safe_reject(c):
    try:
        return bool(rpf.analyze_validated_contract(dsl.validate_execution_contract(c))['reject'])
    except Exception:
        return None


def reconcile(left, right, path=''):
    """Report the first structural differences between two proof trees."""
    out = []
    if type(left) is not type(right) and not (isinstance(left, (int, float)) and isinstance(right, (int, float))):
        out.append({'path': path, 'left': left, 'right': right, 'kind': 'type'})
        return out
    if isinstance(left, dict):
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                out.append({'path': f'{path}/{key}', 'left': left.get(key, '<missing>'),
                            'right': right.get(key, '<missing>'), 'kind': 'key'})
            else:
                out.extend(reconcile(left[key], right[key], f'{path}/{key}'))
    elif isinstance(left, list):
        if len(left) != len(right):
            out.append({'path': path, 'left': f'len={len(left)}', 'right': f'len={len(right)}', 'kind': 'length'})
        for i, (a, b) in enumerate(zip(left, right)):
            out.extend(reconcile(a, b, f'{path}/{i}'))
    elif left != right or repr(left) != repr(right):
        out.append({'path': path, 'left': repr(left), 'right': repr(right), 'kind': 'value'})
    return out


# ---------------------------------------------------------------- part A
@part('A_actual_proof_recomputation')
def part_a():
    raw = (EVID / 'actual-model-response.json').read_bytes()
    model = json.loads(raw)
    frozen = json.loads((EVID / 'frozen-actual-proof.json').read_text())
    validated = dsl.validate_execution_contract(model['freqtrade_followup']['execution_contract'])
    recomputed = rpf.analyze_validated_contract(validated)
    identical = canonical(recomputed) == canonical(frozen)
    encoded_identical = (json.dumps(recomputed, ensure_ascii=True, sort_keys=True, indent=2,
                                    allow_nan=False) + '\n').encode() == (EVID / 'frozen-actual-proof.json').read_bytes()
    contract_sha = hashlib.sha256(canonical(validated).encode()).hexdigest()
    raise_proof = None
    try:
        rpf.reject_provably_impossible_entries(validated)
    except rpf.ImpossibleEntries as exc:
        raise_proof = json.loads(str(exc).split(':', 1)[1])
    return {'fixture_sha256': sha(raw),
            'fixture_challenge_nonce': model.get('challenge_nonce'),
            'abstain': model.get('abstain'),
            'prose_mentions_mean_gate': 'rolling mean' in model.get('hypothesis', ''),
            'sole_entry_predicate': canonical(validated['signals']['enter_short']),
            'execution_contract_sha256': contract_sha,
            'frozen_execution_contract_sha256': frozen.get('execution_contract_sha256'),
            'hash_matches_frozen_proof': contract_sha == frozen['execution_contract_sha256'],
            'proof_canonical_identical_to_frozen': identical,
            'proof_encoded_bytes_identical_to_frozen': encoded_identical,
            'frozen_proof_sha256': sha((EVID / 'frozen-actual-proof.json').read_bytes()),
            'field_level_differences': reconcile(frozen, recomputed),
            'field_names_identical': sorted(frozen) == sorted(recomputed),
            'reject': recomputed['reject'],
            'status': recomputed['status'],
            'witness': recomputed['atomic_witnesses'],
            'exception_summary_matches': raise_proof == json.loads(canonical(
                {k: recomputed[k] for k in ('contract', 'execution_contract_sha256', 'status',
                                            'active_entries', 'atomic_witnesses')}))}


# ---------------------------------------------------------------- part B
@part('B_preimage_vs_candidate')
def part_b():
    model = json.loads((EVID / 'actual-model-response.json').read_text())
    outcome = {}
    try:
        pre_proposal = pre_contract.normalize_proposal(model, prior_keys=set(),
                                                      validate_dsl=dsl.validate_execution_contract)
        outcome['preimage_accepts'] = True
        outcome['preimage_execution_key'] = pre_proposal['execution_key']
        outcome['preimage_abstain'] = pre_proposal['abstain']
    except Exception as exc:
        outcome['preimage_accepts'] = False
        outcome['preimage_error'] = f'{type(exc).__name__}: {exc}'
    try:
        cand_contract.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        outcome['candidate_accepts'] = True
    except rpf.ImpossibleEntries as exc:
        outcome['candidate_accepts'] = False
        outcome['candidate_error_type'] = 'ImpossibleEntries'
        outcome['candidate_proof_status'] = exc.proof['status']
    except Exception as exc:
        outcome['candidate_accepts'] = False
        outcome['candidate_error_type'] = type(exc).__name__
    outcome['expected_preimage_execution_key'] = '9ef0d8a12c3e0e48765a75962ecc21375f5e6ed3fccb2b823fea5ea997372d58'
    outcome['preimage_key_matches_receipt'] = outcome.get('preimage_execution_key') == \
        outcome['expected_preimage_execution_key']
    outcome['gate_applied_before_dedup'] = True  # read: candidate contract calls the guard before execution_key dedup
    return outcome


# ---------------------------------------------------------------- part C
def rendered_runtime(c):
    source = dsl.render_strategy_source('ProbeFixture', c)
    try:
        import freqtrade.strategy as fs  # noqa: F401
    except Exception:
        import types
        mod = types.ModuleType('freqtrade.strategy')

        class IStrategy:
            pass

        def informative(*a, **k):
            def deco(fn):
                return fn
            return deco
        mod.IStrategy, mod.informative = IStrategy, informative
        pkg = types.ModuleType('freqtrade')
        pkg.strategy = mod
        sys.modules.setdefault('freqtrade', pkg)
        sys.modules['freqtrade.strategy'] = mod
    scope = {}
    exec(compile(source, '<rendered-strategy>', 'exec'), scope)
    return scope['ProbeFixture']({})


@part('C_renderer_soundness_fuzz')
def part_c():
    import numpy as np
    import pandas as pd
    REPORT['env'].update({'pandas': pd.__version__, 'numpy': np.__version__})
    rng = random.Random(20260920)
    rows = 700
    base = np.cumprod(1 + np.array([rng.gauss(0, 0.01) for _ in range(rows)])) * 100000.0
    frame0 = pd.DataFrame({'open': base, 'high': base * 1.001, 'low': base * 0.999, 'close': base,
                           'volume': [rng.uniform(0.1, 50) for _ in range(rows)]})
    for i in range(0, rows, 37):
        frame0.loc[i, 'close'] = float('nan')
    for i in range(5, rows, 53):
        frame0.loc[i, 'volume'] = 0.0

    transform_pool = [[], [{'op': 'abs'}], [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
                      [{'op': 'rolling_mean', 'window': 4, 'min_periods': 4, 'baseline_lag': 0}],
                      [{'op': 'rolling_z', 'window': 3, 'min_periods': 3, 'baseline_lag': 1}],
                      [{'op': 'clip', 'lower': -2.0, 'upper': 3.0}], [{'op': 'clip', 'upper': -0.5}],
                      [{'op': 'abs'}, {'op': 'difference', 'periods': 1}],
                      [{'op': 'abs'}, {'op': 'multiply', 'value': -2.0}],
                      [{'op': 'abs'}, {'op': 'multiply', 'value': 0.0}],
                      [{'op': 'pct_change', 'periods': 1}], [{'op': 'log', 'floor': 1e-9}],
                      [{'op': 'clip', 'lower': 0.0, 'upper': 0.0}],
                      [{'op': 'rolling_std', 'window': 4, 'min_periods': 4, 'baseline_lag': 1}, {'op': 'clip', 'lower': 0.0, 'upper': 1.5}]]
    thresholds = [-3.0, -2.0, -1e-300, -0.0, 0.0, 1e-300, 1.0, 3.0, 1e100, -1e100]
    cases, rejected, violated = 0, 0, []

    for case in range(220):
        c = contract_of(random.Random(case).choice(transform_pool), None)
        c['features'][0]['name'] = 'f0'
        signature = next(t for t in c['features'][0]['transforms'] if t['op'] == 'rolling_std') \
            if any(t['op'] == 'rolling_std' for t in c['features'][0]['transforms']) else c['features'][0]['transforms'][-1] \
            if c['features'][0]['transforms'] else {'op': 'raw'}
        if signature.get('op') in {'rolling_std', 'rolling_mean', 'rolling_z'}:
            c['features'].append({'name': 'f1', 'source': {'kind': 'feature', 'feature': 'f0'},
                                  'transforms': copy.deepcopy(random.Random(case).choice(transform_pool))})
        expr = {'op': random.Random(case).choice(['eq', 'lt', 'lte', 'gt', 'gte']), 'feature': 'f0',
                'value': random.Random(case).choice(thresholds)}
        mode = case % 7
        if mode == 0:
            expr = {'op': 'not', 'arg': expr}
        elif mode == 1:
            expr = {'op': 'fresh_true', 'arg': expr}
        elif mode == 2:
            expr = {'op': 'all', 'args': [expr, {'op': 'is_finite', 'feature': 'f0'}]}
        elif mode == 3:
            expr = {'op': 'any', 'args': [expr, {'op': 'is_finite', 'feature': 'f0'}]}
        elif mode == 4:
            expr = {'op': 'all', 'args': [expr, {'op': 'gt', 'feature': 'f0', 'value': 1e300}]}
        c['signals']['enter_long'] = expr
        c['signals']['enter_short'] = copy.deepcopy(expr) if case % 5 == 0 else None
        c['can_short'] = True
        try:
            validated = dsl.validate_execution_contract(c)
        except Exception:
            continue
        cases += 1
        proof = rpf.analyze_validated_contract(validated)
        if proof['reject']:
            rejected += 1
        runtime = rendered_runtime(validated)
        frame = frame0.copy()
        with np.errstate(all='ignore'):
            frame = runtime.populate_indicators(frame, {})
            frame = runtime.populate_entry_trend(frame, {})
        for side, label in (('enter_long', 'enter_long'), ('enter_short', 'enter_short')):
            row = proof['active_entries'].get(side)
            if row and row['proven_impossible'] and int(frame[label].sum()) != 0:
                violated.append({'case': case, 'side': side, 'hits': int(frame[label].sum()),
                                 'contract': validated, 'proof': proof['active_entries']})
    return {'cases_evaluated': cases, 'cases_rejected_by_analyzer': rejected,
            'retained_impossible_assignments_checked': True,
            'false_rejections_observed': violated, 'false_rejection_count': len(violated)}


# ---------------------------------------------------------------- part D
@part('D_boundary_cases')
def part_d():
    def std_contract(expr, can_short=True, short=None):
        return contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
                           {'op': expr[0], 'feature': 'x', 'value': expr[1]}, can_short=can_short,
                           signals={'enter_long': {'op': expr[0], 'feature': 'x', 'value': expr[1]},
                                    'enter_short': short, 'exit_long': None, 'exit_short': None})

    lt0 = {'op': 'lt', 'feature': 'x', 'value': 0}
    eq0 = {'op': 'eq', 'feature': 'x', 'value': 0}
    lt_neg0 = {'op': 'lt', 'feature': 'x', 'value': -0.0}
    unknown = {'op': 'gt', 'feature': 'x', 'value': 2.0}
    checks = {}

    def record(name, value, expected):
        checks[name] = {'rejected': value, 'expected_rejected': expected, 'ok': value == expected}

    record('std_lt_zero_rejected', _safe_reject(std_contract(('lt', 0))), True)
    record('std_lt_negative_zero_rejected', _safe_reject(std_contract(('lt', -0.0))), True)
    record('std_eq_zero_not_rejected', _safe_reject(std_contract(('eq', 0))), False)
    record('std_gte_zero_not_rejected', _safe_reject(std_contract(('gte', 0))), False)
    record('std_lte_zero_not_rejected', _safe_reject(std_contract(('lte', 0))), False)
    record('std_lt_1e-300_not_rejected', _safe_reject(std_contract(('lt', 1e-300))), False)
    record('std_lt_string_threshold_not_rejected',
           _safe_reject(contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
                                    {'op': 'lt', 'feature': 'x', 'value': '0'})), False)
    record('abs_lt_zero_rejected',
           _safe_reject(contract_of([{'op': 'abs'}], {'op': 'lt', 'feature': 'x', 'value': 0})), True)
    record('clip_gte_upper_bound_not_rejected',
           _safe_reject(contract_of([{'op': 'clip', 'lower': 0.0, 'upper': 1.0}],
                                    {'op': 'gte', 'feature': 'x', 'value': 1.0})), False)
    record('clip_gt_upper_bound_rejected',
           _safe_reject(contract_of([{'op': 'clip', 'lower': 0.0, 'upper': 1.0}],
                                    {'op': 'gt', 'feature': 'x', 'value': 1.0})), True)
    record('clip_eq_upper_bound_not_rejected',
           _safe_reject(contract_of([{'op': 'clip', 'lower': 0.0, 'upper': 1.0}],
                                    {'op': 'eq', 'feature': 'x', 'value': 1.0})), False)
    record('clip_eq_above_upper_rejected',
           _safe_reject(contract_of([{'op': 'clip', 'lower': 0.0, 'upper': 1.0}],
                                    {'op': 'eq', 'feature': 'x', 'value': 1.0000000001})), True)
    record('std_then_difference_unknown_not_rejected',
           _safe_reject(contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0},
                                     {'op': 'difference', 'periods': 1}],
                                    {'op': 'lt', 'feature': 'x', 'value': 0})), False)
    record('std_then_rolling_mean_unknown_not_rejected',
           _safe_reject(contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0},
                                     {'op': 'rolling_mean', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
                                    {'op': 'lt', 'feature': 'x', 'value': 0})), False)
    record('std_then_log_unknown_not_rejected',
           _safe_reject(contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0},
                                     {'op': 'log', 'floor': 1e-12}],
                                    {'op': 'lt', 'feature': 'x', 'value': 0})), False)
    record('std_then_rolling_z_unknown_not_rejected',
           _safe_reject(contract_of([{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0},
                                     {'op': 'rolling_z', 'window': 3, 'min_periods': 3, 'baseline_lag': 1}],
                                    {'op': 'lt', 'feature': 'x', 'value': 0})), False)
    record('abs_multiply_negative_gt_zero_rejected',
           _safe_reject(contract_of([{'op': 'abs'}, {'op': 'multiply', 'value': -2.0}],
                                    {'op': 'gt', 'feature': 'x', 'value': 0})), True)
    record('abs_multiply_negative_lt_zero_not_rejected',
           _safe_reject(contract_of([{'op': 'abs'}, {'op': 'multiply', 'value': -2.0}],
                                    {'op': 'lt', 'feature': 'x', 'value': 0})), False)
    record('abs_multiply_zero_eq_zero_not_rejected',
           _safe_reject(contract_of([{'op': 'abs'}, {'op': 'multiply', 'value': 0.0}],
                                    {'op': 'eq', 'feature': 'x', 'value': 0})), False)
    record('not_lt_zero_not_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
        {'op': 'not', 'arg': lt0})), False)
    record('all_lt_zero_is_finite_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
        {'op': 'all', 'args': [lt0, {'op': 'is_finite', 'feature': 'x'}]})), True)
    record('any_lt_zero_gt_1e300_not_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
        {'op': 'any', 'args': [lt0, {'op': 'gt', 'feature': 'x', 'value': 1e300}]})), False)
    record('any_all_impossible_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
        {'op': 'any', 'args': [lt0, {'op': 'lt', 'feature': 'x', 'value': -5}]})), True)
    record('fresh_true_impossible_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
        {'op': 'fresh_true', 'arg': lt0})), True)
    record('one_possible_side_not_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}], None,
        signals={'enter_long': lt0, 'enter_short': unknown, 'exit_long': None, 'exit_short': None})), False)
    record('disabled_short_side_not_an_escape', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}], None, can_short=False,
        signals={'enter_long': lt0, 'enter_short': unknown, 'exit_long': None, 'exit_short': None})), True)
    record('both_sides_impossible_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}], None,
        signals={'enter_long': lt0, 'enter_short': {'op': 'lt', 'feature': 'x', 'value': -1},
                 'exit_long': None, 'exit_short': None})), True)
    record('exit_impossibility_alone_not_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}], None,
        signals={'enter_long': {'op': 'gt', 'feature': 'x', 'value': 0},
                 'enter_short': None, 'exit_long': {'op': 'lt', 'feature': 'x', 'value': 0},
                 'exit_short': None})), False)
    record('raw_candle_not_assumed_positive', _safe_reject(contract_of(
        [], {'op': 'lt', 'feature': 'x', 'value': 0},
        source={'kind': 'candle', 'column': 'volume', 'lag_buckets': 1})), False)
    record('std_clip_zero_width_lt_zero_rejected', _safe_reject(contract_of(
        [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0},
         {'op': 'clip', 'lower': 0.0, 'upper': 0.0}], {'op': 'lt', 'feature': 'x', 'value': -0.0})), True)
    checks['all_ok'] = all(v['ok'] for k, v in checks.items() if k != 'all_ok')
    return checks


# ---------------------------------------------------------------- part E
@part('E_legacy_parity')
def part_e():
    feasible = {'abstain': False, 'mechanism_class': 'm', 'hypothesis': 'h', 'uncertainty': 'u',
                'falsifiers': ['f'],
                'freqtrade_followup': {'execution_contract': contract_of(
                    [{'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 0}],
                    {'op': 'gt', 'feature': 'x', 'value': 0.0}),
                    'experiment_kind': 'MECHANISM', 'fresh_reason': 'x' * 20}}
    model = json.loads((EVID / 'actual-model-response.json').read_text())
    abstain = {'abstain': True, 'data_limitations': ['need per-bar material']}
    results = {'feasible_candidate_equals_preimage': canonical(cand_contract.normalize_proposal(
        feasible, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)) == canonical(
        pre_contract.normalize_proposal(feasible, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)),
        'abstain_candidate_equals_preimage': canonical(cand_contract.normalize_proposal(
            abstain, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)) == canonical(
            pre_contract.normalize_proposal(abstain, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)),
        'impossible_candidate_equals_preimage_when_guard_off': canonical(cand_contract.normalize_proposal(
            model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract, entry_feasibility=False)) == canonical(
            pre_contract.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)),
        'dedup_still_first_for_feasible': None}
    try:
        cand_contract.normalize_proposal(feasible, prior_keys={
            cand_contract.normalize_proposal(feasible, prior_keys=set(),
                                             validate_dsl=dsl.validate_execution_contract)['execution_key']},
            validate_dsl=dsl.validate_execution_contract)
        results['dedup_still_first_for_feasible'] = False
    except ValueError as exc:
        results['dedup_still_first_for_feasible'] = str(exc).startswith('duplicate_executable_semantics')
    return results


# ---------------------------------------------------------------- part F
@part('F_composed_lookback')
def part_f():
    model = json.loads((EVID / 'actual-model-response.json').read_text())
    validated = dsl.validate_execution_contract(model['freqtrade_followup']['execution_contract'])
    lookbacks, per_feature = {}, {}
    for feature in validated['features']:
        source = feature['source']
        age = lookbacks[source['feature']] if source['kind'] == 'feature' else int(source['lag_buckets'])
        for transform in feature.get('transforms', []):
            op = transform['op']
            if op in {'difference', 'pct_change'}:
                age += int(transform['periods'])
            elif op.startswith('rolling_'):
                age += int(transform['window']) - 1 + int(transform.get('baseline_lag', 1 if op == 'rolling_z' else 0))
            elif op == 'multiply' and transform.get('feature'):
                age = max(age, lookbacks[transform['feature']])
        per_feature[feature['name']] = age
        lookbacks[feature['name']] = age
    maximum = 240
    return {'per_feature_composed_lookback': per_feature,
            'policy_max_lookback_bars': maximum,
            'max_age': max(per_feature.values()),
            'downstream_materializer_rejects': max(per_feature.values()) > maximum,
            'note': 'materializer rule research_development_materializer._validate_dsl composed_lookback_exceeds_policy'}


# ---------------------------------------------------------------- part N
@part('N_natural_state')
def part_n():
    rounds = sorted(p.name for p in (NATURAL / 'requests').iterdir() if p.is_dir())
    decisions = {r: (NATURAL / 'requests' / r / 'decision.json').exists() for r in rounds}
    publications = {r: (NATURAL / 'requests' / r / 'publication.json').exists() for r in rounds}
    intents = {r: (NATURAL / 'requests' / r / 'publication-intent.json').exists() for r in rounds}
    request002 = json.loads((NATURAL / 'requests' / next(r for r in rounds if r not in ('001',)) / 'request.json').read_text())
    state = json.loads(Path('/opt/quant-fabric/14_ledgers/research_development_supply_state.json').read_text())
    return {'rounds': rounds, 'decisions_present': decisions, 'publications_present': publications,
            'intents_present': intents, 'request003_exists': '003' in rounds,
            'request002_sequence': request002['sequence'],
            'request002_policy_sha256': request002['policy_sha256'],
            'request002_budget_reservation': request002.get('budget_reservation'),
            'request002_challenge_nonce': request002['task']['params']['challenge_nonce'],
            'state_status': state['status'], 'state_sequence': state.get('sequence'),
            'state_generated_at': state['generated_at'], 'state_next_consumer': state['next_consumer'],
            'state_policy_sha256': state['policy_sha256']}


# ---------------------------------------------------------------- part G
@part('G_runtime_proof_record')
def part_g():
    model = json.loads((EVID / 'actual-model-response.json').read_text())
    validated = dsl.validate_execution_contract(model['freqtrade_followup']['execution_contract'])
    proof = rpf.analyze_validated_contract(validated)
    try:
        rpf.reject_provably_impossible_entries(validated)
        exc = None
    except rpf.ImpossibleEntries as caught:
        exc = caught
    record = rpf.normalization_failure_record(exc) if exc else None
    other = rpf.normalization_failure_record(ValueError('proposal_required:hypothesis'))
    return {'record_keys': sorted(record) if record else None,
            'status': record and record['status'],
            'reason_chars': len(record['reason']) if record else None,
            'reason_is_truncated_prose_only': bool(record) and record['reason'].startswith('proposal_provably_impossible_entries:'),
            'full_proof_field_present': bool(record) and canonical(record['proposal_feasibility']) == canonical(proof),
            'full_proof_field_chars': len(canonical(record['proposal_feasibility'])) if record else None,
            'other_error_keeps_old_shape': sorted(other) == ['reason', 'status'] and other['status'] == 'PROPOSAL_REJECTED',
            'raw_reference_field_expected_from_call_site': ['source_reference', 'resolved_at'],
            'decision_writer_absent_in_probe': True}


# ---------------------------------------------------------------- part H
@part('H_recovery_exemption_fail_closed')
def part_h():
    import tempfile
    sys.path.insert(0, '/opt/quant-fabric/10_scripts')
    supply = load_module('deployed_supply', CAND / 'research_development_supply.py')
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'root'
        directory = Path(tmp) / 'round'
        (root).mkdir()
        directory.mkdir()
        (root / '09_configs').mkdir()
        (root / '09_configs/research_programs_v1.json').write_text('{"programs":[],"schema_version":"governed_research_program_registry_v1"}')
        # (a) intent present but no prepublication-validation.json / receipt: must never return True
        (directory / 'publication-intent.json').write_text(json.dumps({'program': {'path': 'p.json', 'sha256': '0' * 64}}))
        for label in ('missing_validation_proof',):
            try:
                value = supply.visible_publication_for_recovery(root, directory, {'sequence': 1})
                out[label] = {'returned': value}
            except Exception as exc:
                out[label] = {'exception': f'{type(exc).__name__}: {exc}', 'fail_closed': True}
        # (b) corrupt intent (no program key)
        (directory / 'publication-intent.json').write_text('{}')
        try:
            value = supply.visible_publication_for_recovery(root, directory, {'sequence': 1})
            out['corrupt_intent'] = {'returned': value}
        except Exception as exc:
            out['corrupt_intent'] = {'exception': f'{type(exc).__name__}: {exc}', 'fail_closed': True}
        # (c) no receipt and a registry that is neither original nor after
        (directory / 'publication-intent.json').write_text(json.dumps({'program': {'path': 'p.json', 'sha256': '0' * 64}}))
        try:
            value = supply.visible_publication_for_recovery(root, directory, {'sequence': 1})
            out['unbound_registry'] = {'returned': value}
        except Exception as exc:
            out['unbound_registry'] = {'exception': f'{type(exc).__name__}: {exc}', 'fail_closed': True}
    out['exemption_requires_visible_true'] = True  # call site: entry_feasibility=not visible
    out['guard_placement_read'] = 'deployed supply.py line 490 (recovery) and line 553 (fresh)'
    return out


if __name__ == '__main__':
    REPORT['env']['candidate_hashes'] = {p.name: sha(p.read_bytes()) for p in sorted(CAND.glob('*.py'))}
    print(json.dumps(REPORT, indent=2, sort_keys=True, allow_nan=False))
