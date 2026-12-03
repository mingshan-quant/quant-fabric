"""Independent R56 delta probes; authored from the four original failure reports.

No author tests/results and no previous 39/20 suite are imported. No I/O beyond
reading source and writing this probe's report. Both source hashes are pinned.
"""
from copy import deepcopy
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

if not __debug__:
    raise RuntimeError('independent_test_runner_requires_python_without_optimization')

PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument('--module', type=Path, required=True, help='R56 candidate held_rule_adoption.py')
PARSER.add_argument('--baseline', type=Path, required=True, help='PR1056 original held_rule_adoption.py')
PARSER.add_argument('--output', type=Path, default=Path('external_fix_review_result.json'))
ARGS = PARSER.parse_args()
FILES = {'original': ARGS.baseline.resolve(), 'candidate': ARGS.module.resolve()}
PINS = {
    'original': ('git_blob', 'd422f161981f686a8e0f962b2af061e405533727'),
    'candidate': ('sha256', 'bdb636859a9cc40537b6a9224318f9ffd9bf7aeb20f9939ec3c8425b0af13cbd'),
}


def load(name):
    path = FILES[name]
    raw = path.read_bytes()
    kind, expected = PINS[name]
    actual = (hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
              if kind == 'git_blob' else hashlib.sha256(raw).hexdigest())
    assert actual == expected, (name, actual)
    spec = importlib.util.spec_from_file_location('external_review_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


modules = {name: load(name) for name in FILES}
old_rule = dict(rule_id='original', source_sha256='a'*64, parameters={'hold_hours': 24},
                pairs=['BTC/USDT:USDT', 'ETH/USDT:USDT'], timeframe='1h',
                startup_candles=200, starts_at=1, expires_at=50,
                data_requirements=[dict(pair='BNB/USDT:USDT', timeframe='4h', startup_candles=60)])
new_rule = dict(old_rule, rule_id='new', source_sha256='b'*64, parameters={'hold_hours': 12},
                pairs=['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT'], expires_at=500)
trades = [dict(id=i, run_id='original-live-writer', package_sha256='c'*64,
               pair=pair, is_short=False, is_open=True, open_date='2026-12-03T00:00:00Z',
               enter_tag='unchanged-birth-tag', birth_entry_order_ids=[f'entry-{i}'],
               entry_order_ids=[f'entry-{i}'], timeframe=60)
          for i, pair in enumerate(old_rule['pairs'], 1)]
target = dict(scope='account', complete=True, revision=1, as_of=1, expires_at=500,
              legacy_exit_policy='ORIGINAL_RULE', quantities={},
              target_rules_policy=dict(kind='NET_TARGET_DELTA', policy_sha256='d'*64),
              rules=[dict(state='ACTIVE', rule=new_rule)])


def state_for(module):
    state = module.new_state('account')
    for trade in trades:
        state = module.bind_original_trade(state, trade, old_rule, original_binding_sha256='e'*64)
    _, state = module.adopt(state, target, now=100)
    return state


states = {name: state_for(module) for name, module in modules.items()}
key_a = modules['candidate'].trade_key(trades[0])
key_b = modules['candidate'].trade_key(trades[1])
owner = modules['candidate'].rule_digest(old_rule)
policy_a = dict(trade_key=key_a, owner_rule_sha256=owner, policy_sha256='f'*64, action='EXIT')
policy_b = dict(policy_a, trade_key=key_b, policy_sha256='1'*64)
results = []


def run_case(name, current_trades=None, policies=()):
    current_trades = deepcopy(trades if current_trades is None else current_trades)
    outcomes = {}
    for version, module in modules.items():
        inputs = deepcopy((states[version], current_trades, policies))
        state, rows, replacements = deepcopy(inputs)
        try:
            view = module.execution_view(state, rows, now=100, verified_exit_policies=replacements)
            outcomes[version] = dict(status='RETURNED', view=view)
        except Exception as exc:
            outcomes[version] = dict(status='RAISED', exception=type(exc).__name__, reason=str(exc))
        assert (state, rows, replacements) == inputs, (name, version, 'input_mutated')
    return outcomes


def record(name, outcomes, predicate):
    assert predicate(outcomes), (name, outcomes)
    results.append(dict(name=name, result='PASS', observations=outcomes))


def modes(view):
    return {route['trade_key']: route['mode'] for route in view['exits']}


def entries(view):
    return sorted(pair for row in view['entries'] for pair in row['pairs'])


def healthy(outcome):
    return (outcome['status'] == 'RETURNED'
            and modes(outcome['view']) == {key_a: 'ORIGINAL_EXIT', key_b: 'ORIGINAL_EXIT'}
            and entries(outcome['view']) == ['SOL/USDT:USDT']
            and not outcome['view']['unknown_owners'])


baseline = run_case('baseline')
record('baseline_original_exits_after_original_expiry', baseline,
       lambda o: healthy(o['original']) and healthy(o['candidate']))
baseline_fields = ('entries', 'exits', 'target_positions', 'unknown_owners', 'data_requests')
assert {k: baseline['original']['view'][k] for k in baseline_fields} == {
    k: baseline['candidate']['view'][k] for k in baseline_fields}

# Exact four original cases: first three preserve both original exits.
for name, policies in (
    ('owner_mismatch', [dict(policy_a, owner_rule_sha256='0'*64)]),
    ('bad_policy_pin', [dict(policy_a, policy_sha256='invalid')]),
    ('conflicting_policy_rows', [policy_a, dict(policy_a, policy_sha256='2'*64)]),
):
    observed = run_case(name, policies=policies)
    record(name, observed, lambda o: o['original']['status'] == 'RAISED'
           and healthy(o['candidate']) and len(o['candidate']['view']['policy_errors']) == 1)

bad_frame = deepcopy(trades)
bad_frame[0]['timeframe'] = 'bad-frame'
observed = run_case('bad_trade_timeframe', current_trades=bad_frame)
record('bad_trade_timeframe_localizes_data_failure', observed,
       lambda o: o['original']['status'] == 'RAISED' and o['candidate']['status'] == 'RETURNED'
       and modes(o['candidate']['view']) == {key_b: 'ORIGINAL_EXIT'}
       and len(o['candidate']['view']['unknown_owners']) == 1
       and len(o['candidate']['view']['data_errors']) == 1
       and entries(o['candidate']['view']) == ['SOL/USDT:USDT'])

# A healthy alternative for the other trade must remain exactly usable.
mixed = run_case('bad_a_good_b', policies=[dict(policy_a, policy_sha256='bad'), policy_b])
record('bad_policy_does_not_discard_other_valid_replacement', mixed,
       lambda o: o['candidate']['status'] == 'RETURNED'
       and modes(o['candidate']['view']) == {key_a: 'ORIGINAL_EXIT', key_b: 'VERIFIED_POLICY_EXIT'}
       and o['candidate']['view']['exits'][1]['policy'] == policy_b
       and not o['candidate']['view']['unknown_owners'])

# Order invariance: neither first-wins nor last-wins may grant an alternative.
left = run_case('conflict_ab', policies=[policy_a, dict(policy_a, action='HOLD')])
right = run_case('conflict_ba', policies=[dict(policy_a, action='HOLD'), policy_a])
record('policy_conflict_reorder_has_no_winner', dict(left=left, right=right),
       lambda o: healthy(o['left']['candidate']) and healthy(o['right']['candidate'])
       and o['left']['candidate']['view'] == o['right']['candidate']['view'])

# Malformed object/fields remain observations; they do not become policy authority.
malformed = run_case('unkeyed_policies', policies=[None, [], {}, dict(policy_a, trade_key=[])])
record('unkeyed_malformed_policies_are_local_errors', malformed,
       lambda o: healthy(o['candidate']) and len(o['candidate']['view']['policy_errors']) == 4)

for value in (1, 'true', None):
    malformed_trade = deepcopy(trades)
    malformed_trade[0]['is_open'] = value
    observed = run_case('malformed_is_open_' + str(value), current_trades=malformed_trade)
    record('is_open_' + repr(value) + '_does_not_grant_entry_or_exit_authority', observed,
           lambda o: o['candidate']['status'] == 'RETURNED'
           and modes(o['candidate']['view']) == {key_b: 'ORIGINAL_EXIT'}
           and len(o['candidate']['view']['unknown_owners']) == 1
           and entries(o['candidate']['view']) == ['SOL/USDT:USDT'])

for field in ('run_id', 'id'):
    malformed_trade = deepcopy(trades)
    del malformed_trade[0][field]
    observed = run_case('missing_' + field, current_trades=malformed_trade)
    record('missing_' + field + '_does_not_erase_healthy_route_or_unlock_pair', observed,
           lambda o: o['candidate']['status'] == 'RETURNED'
           and modes(o['candidate']['view']) == {key_b: 'ORIGINAL_EXIT'}
           and len(o['candidate']['view']['unknown_owners']) == 1
           and entries(o['candidate']['view']) == ['SOL/USDT:USDT'])

valid = run_case('valid_policy', policies=[policy_a])
record('valid_policy_and_complete_market_union_unchanged', valid,
       lambda o: o['original']['status'] == o['candidate']['status'] == 'RETURNED'
       and {k: o['original']['view'][k] for k in baseline_fields} == {
           k: o['candidate']['view'][k] for k in baseline_fields}
       and sorted({r['pair'] for r in o['candidate']['view']['data_requests']}) ==
       ['BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT'])

report = dict(scope='OFFLINE_FROZEN_DELTA_NONCONSTRUCTOR_REVIEW',
              candidate_sha256=PINS['candidate'][1],
              original_pr_head='98eb5c83fcd4f76e87ebf7025cb030ad885529f0',
              original_blob=PINS['original'][1],
              passed=len(results), failed=0, verdict='GO_FOR_THIS_PURE_MODULE_DELTA_ONLY',
              source_claims=[
                  'https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371161830',
                  'https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371465392'],
              results=results,
              limitations=['Does not exercise production callers, native runtime, order guards or live adoption.',
                           'Malformed rows without any recoverable pair remain unknown_owners; account gating is the existing caller responsibility.',
                           'State and target are already authenticated inputs; this patch is not a state/schema validator.'])
report['test_script_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
out = ARGS.output.resolve()
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(passed=len(results), failed=0, verdict=report['verdict'],
                     candidate_sha256=PINS['candidate'][1], report=str(out)), ensure_ascii=False))
