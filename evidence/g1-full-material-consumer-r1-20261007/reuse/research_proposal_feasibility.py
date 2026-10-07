"""Conservative, data-free impossibility proof for the existing validated DSL.

No hypothesis rewrite, observed hit-rate threshold or economic criterion. Unknown
remains eligible for the existing materializer. Call only after DSL validation.
"""
import hashlib
import json
import math
from typing import NamedTuple

CONTRACT = 'research_entry_impossibility_v1'
UNKNOWN = frozenset((False, True))
FALSE = frozenset((False,))


class Bound(NamedTuple):
    lower: float = -math.inf
    upper: float = math.inf


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(',', ':'), allow_nan=False)


def _finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return float(value)


def _transform(bound, row, prior):
    op = row.get('op')
    lo, hi = bound
    if op == 'abs':
        return Bound(0.0 if lo <= 0 <= hi else min(abs(lo), abs(hi)),
                     max(abs(lo), abs(hi))), 'absolute_value_range'
    if op == 'rolling_std':
        # sqrt variance is >=0 or NaN, never a negative real. Lag adds NaN.
        return Bound(0.0, math.inf), 'standard_deviation_nonnegative_or_missing'
    if op == 'clip':
        lower, upper = row.get('lower'), row.get('upper')
        if ((lower is not None and _finite(lower) is None)
                or (upper is not None and _finite(upper) is None)):
            return Bound(), 'unmodeled_clip_operand'
        lower = -math.inf if lower is None else float(lower)
        upper = math.inf if upper is None else float(upper)
        if lower > upper:
            return Bound(), 'unmodeled_clip_bounds'
        return Bound(min(max(lo, lower), upper), min(max(hi, lower), upper)), 'clip_clamps_nonmissing_values'
    if op == 'rolling_mean':
        # Sliding add/sub rounding and signed-zero behavior are implementation
        # dependent. This bounded revision deliberately proves no mean range.
        return Bound(), 'rolling_mean_unknown_float_roundoff'
    if op == 'multiply':
        if row.get('feature'):
            other = prior.get(row['feature'], Bound())
        else:
            scalar = _finite(row.get('value'))
            if scalar is None:
                return Bound(), 'unmodeled_multiply_operand'
            other = Bound(scalar, scalar)
        if lo == hi == 0 or other.lower == other.upper == 0:
            return Bound(0.0, 0.0), 'zero_product_or_missing'
        nonnegative = (lo >= 0 and other.lower >= 0) or (hi <= 0 and other.upper <= 0)
        nonpositive = (lo >= 0 and other.upper <= 0) or (hi <= 0 and other.lower >= 0)
        return Bound(0.0 if nonnegative else -math.inf,
                     0.0 if nonpositive else math.inf), 'multiply_sign_only'
    # Difference/return/z-score/log may cross zero. Never inherit an earlier
    # nonnegative bound through an unmodeled transform.
    return Bound(), 'unknown_transform_range:' + str(op)


def _json_bound(bound):
    return {'lower': bound.lower if math.isfinite(bound.lower) else None,
            'upper': bound.upper if math.isfinite(bound.upper) else None,
            'missing_possible': True}


def _predicate(node, bounds, path, witnesses):
    op = node.get('op')
    if op in {'all', 'any'}:
        children = [_predicate(child, bounds, path + '/args/' + str(i), witnesses)
                    for i, child in enumerate(node['args'])]
        if not children:
            return UNKNOWN
        if op == 'all':
            possible_true = all(True in child for child in children)
            possible_false = any(False in child for child in children)
        else:
            possible_true = any(True in child for child in children)
            possible_false = all(False in child for child in children)
        return frozenset(v for v, possible in ((True, possible_true), (False, possible_false)) if possible)
    if op == 'not':
        # NaN comparison is False; NOT(False) is True in the actual renderer.
        return frozenset(not v for v in _predicate(node['arg'], bounds, path + '/arg', witnesses))
    if op == 'fresh_true':
        child = _predicate(node['arg'], bounds, path + '/arg', witnesses)
        # Even always-true child can fire at first row; temporal correlation is
        # not proved here. False is always possible for the rising-edge wrapper.
        return UNKNOWN if True in child else FALSE
    if op == 'is_finite':
        return UNKNOWN
    threshold = _finite(node.get('value'))
    if threshold is None:
        # DSL's float coercion is broader than this analyzer. Be conservative.
        return UNKNOWN
    bound = bounds.get(node.get('feature'), Bound())
    lo, hi = bound
    impossible = {'lt': lo >= threshold, 'lte': lo > threshold,
                  'gt': hi <= threshold, 'gte': hi < threshold,
                  'eq': threshold < lo or threshold > hi}.get(op, False)
    if not impossible:
        return UNKNOWN
    witnesses.append({'path': path, 'feature': node['feature'], 'op': op,
                      'threshold': threshold, 'bound': _json_bound(bound),
                      'reason': 'no_nonmissing_value_can_satisfy;NaN_comparison_is_false'})
    return FALSE


def analyze_validated_contract(contract):
    """Overapproximate entry truth sets; never claim UNKNOWN is feasible/profitable.

    Caller must use existing validate_execution_contract first, preserving its
    bounded shape/ordering validation. No data or outcomes are consulted.
    """
    bounds, features = {}, {}
    for row in contract['features']:
        source = row['source']
        bound = bounds.get(source.get('feature'), Bound()) if source.get('kind') == 'feature' else Bound()
        derivation = [{'rule': 'prior_feature_range' if source.get('kind') == 'feature' else 'source_range_unknown',
                       'bound': _json_bound(bound)}]
        for i, transform in enumerate(row.get('transforms') or []):
            bound, rule = _transform(bound, transform, bounds)
            derivation.append({'transform_index': i, 'rule': rule, 'bound': _json_bound(bound)})
        bounds[row['name']] = bound
        features[row['name']] = {'bound': _json_bound(bound), 'derivation': derivation}
    signals, entries, witnesses = contract['signals'], {}, []
    for side in ('enter_long', 'enter_short'):
        if signals.get(side) is None or (side == 'enter_short' and not bool(contract.get('can_short', True))):
            continue
        truths = _predicate(signals[side], bounds, '/signals/' + side, witnesses)
        entries[side] = {'possible_truth_values': sorted(truths), 'proven_impossible': True not in truths}
    rejected = bool(entries) and all(x['proven_impossible'] for x in entries.values())
    return {'contract': CONTRACT,
            'execution_contract_sha256': hashlib.sha256(_canonical(contract).encode()).hexdigest(),
            'hash_scope': 'validated_execution_contract_sorted_ascii_compact_json',
            'status': 'PROVABLY_IMPOSSIBLE_ALL_ACTIVE_ENTRIES' if rejected else 'NOT_PROVEN_IMPOSSIBLE',
            'reject': rejected, 'active_entries': entries, 'features': features,
            'atomic_witnesses': witnesses, 'no_outcome_or_observed_hit_rate_used': True,
            'independent_mechanism_or_economic_claim': False}


class ImpossibleEntries(ValueError):
    def __init__(self, proof):
        self.proof = proof
        summary = {key: proof[key] for key in ('contract', 'execution_contract_sha256', 'status', 'active_entries', 'atomic_witnesses')}
        super().__init__('proposal_provably_impossible_entries:' + _canonical(summary))


def normalization_failure_record(exc, *, detail=None):
    """Preserve the existing reason field plus complete machine-checkable proof."""
    result = {'status': 'PROPOSAL_REJECTED', 'reason': str(exc)[:500]}
    if isinstance(exc, ImpossibleEntries):
        result['proposal_feasibility'] = json.loads(_canonical(exc.proof))
    if isinstance(detail, dict) and detail:
        result['rejection_detail'] = {str(k): v for k, v in list(detail.items())[:12]}
    return result


def reject_provably_impossible_entries(validated_contract):
    proof = analyze_validated_contract(validated_contract)
    if proof['reject']:
        raise ImpossibleEntries(proof)
    return proof
