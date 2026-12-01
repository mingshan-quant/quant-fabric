"""Derived page-rank decisions. Pass the exact arrays used by the bound, committed receipt.

This reference leaves the original page trial, null test and queue untouched. It persists only
one rebuildable projection (names, IDs and receipt hashes). For large books use it to benchmark
the original-order greedy decision against the all-at-once oracle, not as a throughput estimate.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import run_research_block as R


def rank_scope(output, values):
    evidence = output['attempt']['actual_evaluation']
    libraries = dict(factory=R.A.__file__, vector_screen=R.V.__file__, research_batch=R.B.__file__)
    sources = {k: hashlib.sha256(Path(v).read_bytes()).hexdigest() for k, v in libraries.items()}
    if evidence['sources'] != sources or evidence['numpy_version'] != np.__version__:
        raise ValueError('projection_evaluator_differs')
    policy = evidence['policy']
    ms, opn, close, qvol, funding, known = values
    arrays = dict(clock=ms, open=opn, close=close, quote_volume=qvol, cost_known=known, high=None, low=None)
    actual = {key: R.A._array_evidence(value) for key, value in arrays.items()}
    actual_funding = [[R.A._array_evidence(col) for col in coin] for coin in funding]
    if evidence['arrays'] != actual or evidence['funding'] != actual_funding:
        raise ValueError('projection_replay_inputs_differ')
    # Transactional/Monte Carlo settings do not change the signed rank vector. Bind the whole
    # remaining geometry, source identities, symbols and the actual arrays instead of a page name.
    geometry = {k: v for k, v in policy.items() if k not in {
        'draws', 'seed', 'alpha', 'fdr', 'early_not', 'keep_null'}}
    definition = {k: v for k, v in evidence.items() if k not in {'ordered_expressions', 'policy'}}
    scope = R._sha(dict(definition, policy=geometry, window=output['window'], rank_projection=1))
    return scope, geometry


def rank_vectors(values, policy):
    ms, opn, close, qvol, funding, known = values
    panel = R.A.Panel(ms, opn, close, qvol, funding, cost_known=known)
    rows = np.unique(np.concatenate([
        np.arange(policy['start'], policy['end'] - r + 1, r) for r in policy['rebalances']]))
    keep = max(1, policy['div_cells'] // opn.shape[1])
    rows = rows if len(rows) <= keep else rows[np.unique(np.linspace(0, len(rows) - 1, keep).astype(np.int64))]
    eligible = R.V.eligible(opn, qvol)[rows]
    return lambda expr: R.A.Diversity.prepare(panel.eval(expr)[rows], eligible)


def project_page(values, output, policy, reps, known_ids):
    vector = rank_vectors(values, policy)
    coordinate_rows = {}
    for row in output['rows']:
        coordinate_rows.setdefault(row['expr'], []).append(row)
    samples = {expr: vector(expr) for expr in coordinate_rows}
    best = dict.fromkeys(samples, (None, None))

    # Previous-page matrices exist only one chunk at a time. Persisting names keeps the
    # projection small and allows a rebuild from the original bytes on the same frozen panel.
    for pos in range(0, len(reps), 16):
        previous = R.A.Diversity(policy['rho_max'])
        for expr in reps[pos:pos + 16]:
            previous.add(*vector(expr), expr)
        for expr, xy in samples.items():
            rho, representative = previous.check(*xy)
            if rho is not None and (best[expr][0] is None or rho > best[expr][0]):
                best[expr] = (rho, representative)

    current = R.A.Diversity(policy['rho_max'])
    accepted, ids, redundant, undefined = [], [], {}, []
    seen = set(reps)
    for expr, xy in samples.items():
        if expr in seen:
            redundant[expr] = {'representative': expr, 'reason': 'SAME_EXPRESSION'}
            continue
        rho, representative = best[expr]
        other_rho, other_name = current.check(*xy)
        if other_rho is not None and (rho is None or other_rho > rho):
            rho, representative = other_rho, other_name
        if rho is not None and rho > policy['rho_max']:
            redundant[expr] = {'representative': representative, 'rho': rho}
            continue
        ranks, valid = xy
        if rho is None and (reps or accepted or np.count_nonzero(valid) < 3
                            or np.var(ranks[valid.astype(bool)], dtype=np.float64) <= 1e-9):
            undefined.append(expr)
        # Mirror the original factory's ordered greedy admission, including its undefined-correlation
        # behavior, for an exact comparison. Undefined is reported; this is not scientific independence.
        current.add(*xy, expr)
        accepted.append(expr)
        ids.extend(r['id'] for r in coordinate_rows[expr] if r['status'] == 'COMPLETE' and r['id'] not in known_ids)
    return dict(representatives=accepted, complete_member_ids=ids, redundant=redundant,
                correlation_undefined=undefined)


def persist_prefix(state, lines, load_inputs, target):
    """Replay a consecutive committed journal prefix. target is a disposable derived projection."""
    state, target = Path(state), Path(target)
    implementations = [Path(name).read_bytes() for name in (__file__, R.__file__, R.A.__file__, R.V.__file__, R.B.__file__)]
    engine = R._sha(dict(sources=[hashlib.sha256(raw).hexdigest() for raw in implementations],
                         numpy_version=np.__version__, format=1))
    cache = dict(prefix=[], scopes={}, projection_engine=engine)
    verified_cache = False
    if target.exists():
        try:
            seal = json.loads(target.read_bytes())
            if (R._sha(seal['projection']) == seal['sha256']
                    and seal['projection'].get('projection_engine') == engine):
                cache = seal['projection']
                verified_cache = True
        except (KeyError, ValueError, TypeError):
            pass  # A derived cache can always be reconstructed from the journal.
    initial_length = len(cache['prefix'])
    pins = [[r['block_id'], r['receipt_sha256']] for r in lines]
    # The caller holds the block runner's existing lock and passes its complete current prefix.
    # A changed or shorter journal invalidates the projection. Source ownership remains with original records.
    rebuild = pins[:len(cache['prefix'])] != cache['prefix']
    if rebuild:
        cache = dict(prefix=[], scopes={}, projection_engine=engine)
    for row in lines[len(cache['prefix']):]:
        source = [row['block_id'], row['receipt_sha256']]
        if row['status'] == 'DONE' and row['spec']['schemas']['tool'] == 'QF_ALPHA_FACTORY_V1':
            receipt = json.loads(R.bound_receipt_bytes(state, row))
            if receipt['output'].get('schema') != 'QF_ALPHA_FACTORY_V1':
                raise ValueError('projection_receipt_schema_differs')
            output = receipt['output']
            values = load_inputs(row['spec'], output)
            scope, policy = rank_scope(output, values)
            prior = cache['scopes'].setdefault(scope, [])
            reps = [expr for page in prior for expr in page['representatives']]
            known = {i for page in prior for i in page['complete_member_ids']}
            page = project_page(values, output, policy, reps, known)
            page['source'] = source
            prior.append(page)
        cache['prefix'].append(source)
    if not target.exists() or len(lines) != initial_length or rebuild or not verified_cache:
        R.P.atomic(target, dict(projection=cache, sha256=R._sha(cache)))
    return cache
