"""Development pool forward plan: the pinned forward analysis plan and terminal target, their bindings to the frozen
pool, the coarse packet and the fine analysis result, and the last rebalance point with the terminal sides.  Plans and
terminals are built here as JSON text; no engine, venue, account, order or credential is touched."""
import copy
import json
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError, canonical, sha256

STRATEGY = 'a' * 64
FINITE = 'b' * 64
MANIFEST = 'c' * 64
PACKET_SHA = 'd' * 64
RECEIPT = 'e' * 64
INPUT_IDENTITY = '1' * 64
WINDOW = '20261101-20261201'
DECISION = 1_800_000_000_000
EXECUTABLE = DECISION + 3_600_000
POOL = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT']
PLAN_ERROR = '^live_development_forward_plan_binding$'
TERMINAL_ERROR = '^live_development_forward_terminal_binding$'
PIN_ERROR = '^live_development_pool_original_sha256$'
REQUEST_FIELDS = ('finite_plan_id', 'finite_request_id', 'finite_source_sha256', 'finite_last_execution_ms',
                  'packet_sha256', 'strategy_sha256', 'strategy_class', 'terminal_target_sha256')


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def scenario(*, decision=None, terminal=None, fields=None, plan=None, freeze=None, result=None, diagnostics=None,
             packet=None, plan_text=None, terminal_text=None):
    """Every binding holds unless a change is applied at the named stage."""
    target = {'schema': 'qf.expression-forward-terminal-target-research.v1', 'packet_sha256': PACKET_SHA,
              'receipt_sha256': RECEIPT, 'input_identity_sha256': INPUT_IDENTITY,
              'decision_candle_open_ms': DECISION, 'executable_open_ms': EXECUTABLE,
              'long': ['BTCUSDT', 'SOLUSDT'], 'short': ['ETHUSDT', 'XRPUSDT']}
    target.update(decision or {})
    terminal_doc = dict(target, identity_sha256=sha256(canonical(target)))
    terminal_doc.update(terminal or {})
    terminal_original = encode(terminal_doc) if terminal_text is None else terminal_text(terminal_doc)
    request_values = {'finite_plan_id': 'finite-plan-1', 'finite_request_id': 'finite-request-1',
                      'finite_source_sha256': FINITE, 'finite_last_execution_ms': EXECUTABLE,
                      'packet_sha256': PACKET_SHA, 'strategy_sha256': STRATEGY, 'strategy_class': 'ForwardStrategy',
                      'terminal_target_sha256': terminal_doc['identity_sha256']}
    request_values.update(fields or {})
    request = dict(schema='qf.fine-analysis-forward-request-research.v1', **request_values)
    plan_doc = dict(request_values, schema='qf.fine-analysis-plan.v5-forward-research',
                    request_id=sha256(encode(request).encode()), input_version='pool-v3', timerange=WINDOW,
                    source_manifest_sha256=MANIFEST, fee_multiplier=2)
    plan_doc.update(plan or {})
    plan_original = encode(plan_doc) if plan_text is None else plan_text(plan_doc)
    pin = sha256(plan_original.encode())
    frozen = {'pool_forward_plan_sha256': pin, 'pool_forward_terminal_sha256': sha256(terminal_original.encode()),
              'pool_input_version': 'pool-v3', 'pool_packet_sha256': PACKET_SHA}
    frozen.update(freeze or {})
    outcome = {'analysis_request_id': plan_doc['request_id'], 'source_code': {'manifest_sha256': MANIFEST},
               'analysis_plan_id': pin,
               'candidate_hash': sha256(canonical({'schema': 'qf.fine-analysis-candidate.v1', 'plan_id': pin}))}
    outcome.update(result or {})
    diag = {'plan_original': plan_original, 'terminal_original': terminal_original, 'strategy': 'ForwardStrategy'}
    diag.update(diagnostics or {})
    first = {'decision_candle_open_ms': DECISION - 86_400_000, 'executable_open_ms': EXECUTABLE - 86_400_000,
             'long': ['XRPUSDT'], 'short': ['BTCUSDT']}
    last = {'decision_candle_open_ms': DECISION, 'executable_open_ms': EXECUTABLE, 'long': ['XRPUSDT'],
            'short': ['SOLUSDT'], 'note': 'kept'}
    coarse = {'rebalance_points': [first, last], 'pool': list(POOL), 'coarse_original_receipt': RECEIPT}
    coarse.update(packet or {})
    return frozen, diag, coarse, outcome, plan_doc, terminal_doc


DAY = 86_400_000
EARLIER = {'decision_candle_open_ms': DECISION - 2 * DAY, 'executable_open_ms': EXECUTABLE - 2 * DAY,
           'long': ['SOLUSDT'], 'short': ['ETHUSDT']}


def three_points(values):
    values[2]['rebalance_points'].insert(0, dict(EARLIER))
    return values


def run(values, strategy_sha256=STRATEGY, window=WINDOW):
    frozen, diag, coarse, outcome = values[:4]
    return L._forward_pool_plan(frozen, diag, coarse, outcome, strategy_sha256, window)


class Accepted(unittest.TestCase):
    def test_a_bound_plan_returns_the_plan_and_the_last_point_with_terminal_sides(self):
        values = scenario()
        before = copy.deepcopy(values[:4])
        plan, point = run(values)
        self.assertEqual(plan, values[4])
        self.assertEqual(point, {'decision_candle_open_ms': DECISION, 'executable_open_ms': EXECUTABLE,
                                 'long': ['BTCUSDT', 'SOLUSDT'], 'short': ['ETHUSDT', 'XRPUSDT'], 'note': 'kept'})
        self.assertEqual(values[:4], before)

    def test_the_plan_id_digest_uses_the_research_separators(self):
        compact = lambda doc: json.dumps(doc, sort_keys=True, separators=(',', ':'))
        with self.assertRaisesRegex(ContractError, PLAN_ERROR):
            run(scenario(plan_text=compact))
        unsorted = lambda doc: json.dumps(dict(reversed(list(doc.items()))))
        with self.assertRaisesRegex(ContractError, PLAN_ERROR):
            run(scenario(plan_text=unsorted))

    def test_the_terminal_text_only_needs_its_pin(self):
        compact = lambda doc: json.dumps(doc, separators=(',', ':'))
        plan, point = run(scenario(terminal_text=compact))
        self.assertEqual(point['long'], ['BTCUSDT', 'SOLUSDT'])

    def test_the_last_of_three_points_is_used(self):
        plan, point = run(three_points(scenario()))
        self.assertEqual(point, {'decision_candle_open_ms': DECISION, 'executable_open_ms': EXECUTABLE,
                                 'long': ['BTCUSDT', 'SOLUSDT'], 'short': ['ETHUSDT', 'XRPUSDT'], 'note': 'kept'})

    def test_one_long_and_one_short_is_enough(self):
        plan, point = run(scenario(decision={'long': ['ETHUSDT'], 'short': ['BTCUSDT']}))
        self.assertEqual((point['long'], point['short']), (['ETHUSDT'], ['BTCUSDT']))


class Pins(unittest.TestCase):
    def test_both_originals_must_match_their_frozen_pins(self):
        for key in ('pool_forward_plan_sha256', 'pool_forward_terminal_sha256'):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ContractError, PIN_ERROR):
                    run(scenario(freeze={key: '0' * 64}))
        for key in ('plan_original', 'terminal_original'):
            with self.subTest(key=key):
                values = scenario()
                values[1][key] += ' '
                with self.assertRaisesRegex(ContractError, PIN_ERROR):
                    run(values)
                values = scenario()
                values[1][key] = values[1][key].encode()
                with self.assertRaisesRegex(ContractError, PIN_ERROR):
                    run(values)

    def test_originals_are_strict_json(self):
        duplicate = lambda doc: encode(doc)[:-1] + ', "schema": "again"}'
        with self.assertRaisesRegex(ContractError, '^live_development_pool_duplicate_key$'):
            run(scenario(plan_text=duplicate))
        with self.assertRaisesRegex(ContractError, '^live_development_pool_duplicate_key$'):
            run(scenario(terminal_text=duplicate))


class PlanBinding(unittest.TestCase):
    def refused(self, values, **kwargs):
        with self.assertRaisesRegex(ContractError, PLAN_ERROR):
            run(values, **kwargs)

    def test_the_schema(self):
        self.refused(scenario(plan={'schema': 'qf.fine-analysis-plan.v4'}))

    def test_the_request_id_is_the_digest_of_the_request_and_the_result_request(self):
        self.refused(scenario(plan={'request_id': '0' * 64}))
        self.refused(scenario(result={'analysis_request_id': '0' * 64}))
        for key in REQUEST_FIELDS:
            with self.subTest(key=key):
                values = scenario()
                bad = scenario(plan={key: values[4][key] + 1 if type(values[4][key]) is int else values[4][key] + 'x'})
                bad[3]['analysis_request_id'] = bad[4]['request_id']
                self.refused(bad)

    def test_the_request_schema_is_part_of_the_digest(self):
        values = scenario()
        request = dict(schema='qf.fine-analysis-request-research.v1', **{k: values[4][k] for k in REQUEST_FIELDS})
        other = sha256(encode(request).encode())
        bad = scenario(plan={'request_id': other}, result={'analysis_request_id': other})
        self.refused(bad)

    def test_the_strategy_digest_and_class(self):
        self.refused(scenario(), strategy_sha256='9' * 64)
        self.refused(scenario(diagnostics={'strategy': 'OtherStrategy'}))

    def test_the_input_version_window_and_packet(self):
        self.refused(scenario(freeze={'pool_input_version': 'pool-v2'}))
        self.refused(scenario(), window='20261102-20261201')
        self.refused(scenario(freeze={'pool_packet_sha256': '9' * 64}))

    def test_the_finite_source_is_a_digest_other_than_the_strategy(self):
        for value in ('B' * 64, 'b' * 63, 7):
            with self.subTest(value=value):
                self.refused(scenario(fields={'finite_source_sha256': value}))
        self.refused(scenario(fields={'finite_source_sha256': STRATEGY}))

    def test_the_source_manifest_is_a_digest_bound_to_the_result(self):
        self.refused(scenario(plan={'source_manifest_sha256': 'C' * 64},
                              result={'source_code': {'manifest_sha256': 'C' * 64}}))
        self.refused(scenario(result={'source_code': {'manifest_sha256': '9' * 64}}))

    def test_the_fee_multiplier_is_the_integer_two(self):
        for value in (1, 3, 2.0, True):
            with self.subTest(value=value):
                self.refused(scenario(plan={'fee_multiplier': value}))

    def test_the_result_names_this_plan_and_its_candidate(self):
        self.refused(scenario(result={'analysis_plan_id': '9' * 64}))
        self.refused(scenario(result={'candidate_hash': '9' * 64}))
        values = scenario()
        wrong = sha256(canonical({'schema': 'qf.fine-analysis-candidate.v2', 'plan_id': values[0]['pool_forward_plan_sha256']}))
        self.refused(scenario(result={'candidate_hash': wrong}))


class TerminalBinding(unittest.TestCase):
    def refused(self, values):
        with self.assertRaisesRegex(ContractError, TERMINAL_ERROR):
            run(values)

    def test_the_decision_has_exactly_the_listed_fields(self):
        self.refused(scenario(decision={'extra': 1}))
        values = scenario()
        target = {k: v for k, v in values[5].items() if k not in ('identity_sha256', 'input_identity_sha256')}
        target['identity_sha256'] = sha256(canonical(target))
        missing = scenario(terminal_text=lambda _: encode(target),
                           fields={'terminal_target_sha256': target['identity_sha256']})
        self.assertNotIn('input_identity_sha256', json.loads(missing[1]['terminal_original']))
        self.assertEqual(missing[4]['terminal_target_sha256'], target['identity_sha256'])
        self.refused(missing)

    def test_the_schema(self):
        self.refused(scenario(decision={'schema': 'qf.expression-terminal-target-research.v1'}))

    def test_the_identity_is_the_decision_digest_named_by_the_plan(self):
        self.refused(scenario(terminal={'identity_sha256': '9' * 64}, fields={'terminal_target_sha256': '9' * 64}))
        self.refused(scenario(fields={'terminal_target_sha256': '9' * 64}))
        correct = scenario()[5]['identity_sha256']
        self.refused(scenario(terminal={'identity_sha256': '9' * 64}, fields={'terminal_target_sha256': correct}))

    def test_the_input_identity_is_a_digest(self):
        self.refused(scenario(decision={'input_identity_sha256': 'X' * 64}))

    def test_the_packet_and_receipt(self):
        self.refused(scenario(decision={'packet_sha256': '9' * 64}))
        self.refused(scenario(decision={'receipt_sha256': '9' * 64}))
        self.refused(scenario(packet={'coarse_original_receipt': '9' * 64}))

    def test_the_times_are_the_last_rebalance_point_and_the_finite_end(self):
        self.refused(scenario(decision={'decision_candle_open_ms': DECISION - 86_400_000}))
        self.refused(scenario(decision={'executable_open_ms': EXECUTABLE + 1},
                              fields={'finite_last_execution_ms': EXECUTABLE + 1}))
        self.refused(scenario(fields={'finite_last_execution_ms': EXECUTABLE - 1}))
        values = scenario()
        values[2]['rebalance_points'].reverse()
        self.refused(values)
        middle = {'decision_candle_open_ms': DECISION - DAY, 'executable_open_ms': EXECUTABLE - DAY}
        self.refused(three_points(scenario(decision=middle, fields={'finite_last_execution_ms': EXECUTABLE - DAY})))

    def test_the_sides_are_non_empty_equal_length_lists_of_distinct_pool_symbols(self):
        for long, short in ((['BTCUSDT'], 'ETHUSDT'), ('BTCUSDT', ['ETHUSDT']), ([], []),
                            (['BTCUSDT'], {'ETHUSDT': 1}), ({'BTCUSDT': 1}, ['ETHUSDT']),
                            (['BTCUSDT', 'SOLUSDT'], ['ETHUSDT']), (['BTCUSDT'], ['BTCUSDT']),
                            (['BTCUSDT', 'BTCUSDT'], ['ETHUSDT', 'XRPUSDT']),
                            (['BTCUSDT', 'SOLUSDT'], ['ETHUSDT', 'ETHUSDT']), (['ADAUSDT'], ['ETHUSDT'])):
            with self.subTest(long=long, short=short):
                self.refused(scenario(decision={'long': long, 'short': short}))
        self.refused(scenario(packet={'pool': ['BTCUSDT', 'ETHUSDT', 'SOLUSDT']}))


if __name__ == '__main__':
    unittest.main()
