#!/usr/bin/env python3
"""Independent R58 counterexamples; synthetic inputs, real frozen functions.

No exchange calls or credentials.  --source-root points at the candidate tree;
--original-root points at the pinned main source files, not a prose summary.
"""
import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--original-root', type=Path, required=True)
    args = parser.parse_args()
    root, original = args.source_root.resolve(), args.original_root.resolve()
    sys.path.insert(0, str(root))
    import numpy as np
    from core.producer import development_funnel as F
    from tools import vec_panel_screen as V
    old = load('original_vec', original / 'tools/vec_panel_screen.py')
    result = {'scope': 'SYNTHETIC_REPLAY_NOT_FIELD_OR_PROFIT', 'checks': [], 'sources': {}}
    for prefix, base, paths in (
        ('candidate', root, ['core/producer/development_funnel.py', 'tools/vec_panel_screen.py']),
        ('original', original, ['tools/vec_panel_screen.py', 'tools/run_research_block.py']),
    ):
        for path in paths:
            result['sources'][prefix + '/' + path] = digest((base / path).read_bytes())

    def check(name, condition, observed=None):
        result['checks'].append({'name': name, 'pass': bool(condition), 'observed': observed})

    def record(family='momentum', size=3, status='DONE', reason=None, null=None):
        spec = {'capital': 100., 'window': ['2025-01-01', '2025-04-01'], 'pool': ['A', 'B'],
                'generator': family, 'schemas': {'tool': 'QF_ALPHA_FACTORY_V1'}}
        rows = [{'id': digest((family + str(i)).encode()), 'expr': 'expr_' + str(i), 'family': family,
                 'rebalance': 24, 'quantile': .2, 'status': 'COMPLETE', 'redundancy': 'NEW',
                 'net_usdt': float(size-i)} for i in range(size)]
        fam = {'family': family, 'status': 'SCREENED', 'best': {'id': rows[0]['id']},
               'p': None, 'verdict': 'UNKNOWN', 'survives_fdr': False}
        if null is not None:
            fam['null'] = null
        data = {'block_id': digest(family.encode()), 'spec': spec, 'input_fingerprint': digest(b'input'),
                'status': status, 'wait_reason': reason, 'effective_ids': [],
                'output': {'schema': 'QF_ALPHA_FACTORY_V1', 'rows': rows, 'families': [fam], 'draws': 9}}
        raw = json.dumps(data, sort_keys=True).encode()
        line = {key: data[key] for key in ('block_id', 'spec', 'input_fingerprint', 'status', 'wait_reason')}
        line.update(receipt_sha256=digest(raw), p=None, finished_utc='2026-12-03T00:00:00Z')
        return line, raw

    # Execute the exact original classification branch. Loader/data seams are
    # synthetic; run_block itself is compiled unchanged from the pinned source.
    source = (original / 'tools/run_research_block.py').read_text()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'run_block')
    factory_result = {'tool_status': 'SCREENED', 'tool': {'schema': 'QF_ALPHA_FACTORY_V1'},
                      'verdict': 'UNKNOWN', 'p': None, 'effective_ids': []}
    namespace = {'inputs_of': lambda *a: ('input', None, {}), 'kline_extra_options': lambda *a: {},
                 'EXACT_FUNDING_MARKS': 'exact', 'run_alpha': lambda *a, **k: factory_result,
                 'WAITS': {}, '_null_result_fingerprint': lambda x: 'wrapped-' + x, 'ALPHA': .05}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<pinned-main-run_block>', 'exec'), namespace)
    attempt = namespace['run_block'](None, record()[0]['spec'], {}, None)
    check('original_main_complete_rows_can_wait_on_unknown_null', attempt[1:3] == ('WAIT', 'VERDICT_UNKNOWN'), attempt[:4])
    selected = F.select_for_fine([record(status=attempt[1], reason=attempt[2])], per_family_k=3)
    check('statistical_wait_does_not_recreate_dev_gate', len(selected['current']) == 3, selected)
    check('selected_dev_is_not_economic_qualification', all(r['qualification'] == 'NOT_GRANTED' for r in selected['current']))
    wait = F.select_for_fine([record(status='WAIT', reason='SYMBOLS')], per_family_k=3)
    check('actual_missing_inputs_not_treated_as_completed', not wait['current'], wait)

    row = {'id': digest(b'best'), 'net_usdt': 2.}
    score = F.family_tail_score(row, {'best': {'id': row['id']}, 'p': .1, 'p_upper_bound': True,
                                    'p_low': .01, 'p_high': .1}, 99)
    check('upper_p_bound_not_collapsed_to_exact', score.get('p_lower') == .01 and score.get('p_upper') == .1, score)
    other = F.family_tail_score(dict(row, id=digest(b'not-best')),
                               {'best': {'id': row['id']}, 'p': .01}, 99)
    check('best_family_p_not_inherited_by_other_coordinate', other['status'] == 'UNKNOWN', other)
    missing = F.family_tail_score(row, {'null': [0., None]}, 9)
    check('unseen_draws_count_as_possible_exceedances', missing.get('p_lower') == .1 and missing.get('p_upper') == .9, missing)

    all_rows = [record(), record('reversal')]
    used = []
    for _ in range(3):
        batch = F.select_for_fine(all_rows, per_family_k=1, delivered=used)
        used.extend(r['question_id'] for r in batch['current'])
    exhausted = F.select_for_fine(all_rows, per_family_k=1, delivered=used)
    check('k_is_dispatch_size_not_lifetime_cutoff', len(set(used)) == 6 and not exhausted['current'], used)
    dup = F.select_for_fine([record(), record()], per_family_k=20)
    check('repeat_receipt_does_not_create_new_question', len(dup['current']) == 3, dup['counts'])
    line, raw = record()
    line = dict(line, input_fingerprint=digest(b'wrong'))
    bad = F.select_for_fine([(line, raw), record('reversal')], per_family_k=3)
    check('bad_binding_isolated_from_valid_family', len(bad['current']) == 3 and len(bad['receipt_errors']) == 1, bad['receipt_errors'])

    pin = digest(b'filters')
    def filters(*_):
        return dict(source_sha256=pin, valid_from_ms=0, valid_until_ms=10**15,
                    step_size='.001', min_qty='.001', min_notional='5')
    legs = [dict(time_ms=1, column=0, quantity=.01, price=100., kind='EXIT'),
            dict(time_ms=1, column=0, quantity=-.01, price=100., kind='ENTRY')]
    audited = F.audit_order_filters(legs, ['A'], filters)
    check('charged_close_reopen_legs_not_erased_before_filter_audit', audited['status'] == 'UNKNOWN', audited)
    zero = F.audit_order_filters([dict(legs[0], quantity=0.)], ['A'], lambda *_: None)
    check('true_zero_delta_needs_no_order', zero['status'] == 'PASS_MODEL_AMOUNTS' and zero['checked_orders'] == 0, zero)
    offstep = F.audit_order_filters([dict(legs[0], quantity=.1001)], ['A'], filters)
    check('does_not_round_target_up_to_force_order', offstep['status'] == 'UNKNOWN', offstep)
    future = F.audit_order_filters([dict(legs[0], quantity=.1)], ['A'], lambda *_: dict(filters(), valid_from_ms=2))
    check('future_exchange_filter_not_reused_in_past', future['status'] == 'UNKNOWN', future)

    # Same frozen old implementation vs new implementation, rather than a
    # second reconstruction of accounting. Optional trace must be observational.
    T, N = 97, 4
    ms = np.arange(T, dtype=np.int64) * V.HOUR
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    for trend in (False, True):
        opn = np.full((T, N), 100.)
        if trend:
            opn[:, 0] = np.linspace(100., 104., T)
            opn[:, 3] = np.linspace(100., 108., T)
        sig = np.tile(np.arange(N, dtype=float), (T, 1))
        if trend:
            sig[48:] *= -1
        known = np.ones_like(opn, dtype=bool)
        funding = [empty, empty, empty, (np.array([25*V.HOUR]), np.array([.001]), np.array([100.]))]
        for fee in (0., 10., 30.):
            stats_old, stats_new, orders = {}, {}, []
            kw = dict(kind='mom', L=1, skip=0, R=24, q=.25, start=0, end=96,
                      capital=1000., fee_bps=fee, min_n=2, sig=sig, ok=known,
                      cost_known=known, verified_settlement_marks=True, fees=V.TURNOVER)
            inputs = (ms, opn, opn.copy(), np.ones_like(opn), funding)
            original_out = old.run(*inputs, stats=stats_old, **kw)
            out = V.run(*inputs, stats=stats_new, order_trace=orders, **kw)
            check(f'trace_preserves_original_trend{trend}_fee{fee}', original_out == out and all(stats_new[k] == v for k,v in stats_old.items()))
            cost = sum(abs(o['quantity']) * o['price'] * fee/1e4 for o in orders)
            conserved = (abs(cost-stats_new['fees_usdt']) < 1e-9 and
                         abs(out[0] - (stats_new['gross_usdt']-stats_new['fees_usdt']-stats_new['funding_paid_usdt'])) < 1e-9)
            check(f'actual_model_trace_cost_conserves_trend{trend}_fee{fee}', conserved)

    result['passed'] = sum(c['pass'] for c in result['checks'])
    result['total'] = len(result['checks'])
    result['status'] = 'PASS' if result['passed'] == result['total'] else 'FAIL'
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
