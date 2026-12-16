"""Ordinary account rule panel reuse: when a rule's panel evaluation result may be reused within one analysis of a
closed public snapshot, and how the reused result is made read-only.  The strategy, its panel evaluation and the
frames are small stand-ins; no account, venue, order, credential or real control file is touched."""
from types import MappingProxyType, SimpleNamespace
import unittest

from executor import account_native_ordinary as O

PAIRS = ('BTC/USDT:USDT', 'ETH/USDT:USDT')
FORWARD = sorted(O._FORWARD_PANEL_SOURCES)[0]
FROZEN = sorted(O._FROZEN_PANEL_REUSE_SOURCES)[0]


class Frame:
    def __init__(self, value):
        self.value = value

    def equals(self, other):
        return self.value == other.value


class Strategy:
    _panel_evaluation_cache = None

    def __init__(self, provider, expression='close', pairs=PAIRS):
        self.panel_spec = SimpleNamespace(pairs=list(pairs), expression=expression)
        self.dp = provider
        self.calls = []
        self.store_cache = True

    def _evaluate_panel(self, peers, clocks, funding):
        self.calls.append((tuple(peers), tuple(clocks), funding))
        result = {'rows': [len(self.calls), {'nested': [1, 2]}], 'pair': (3, [4])}
        if self.store_cache:
            self._panel_evaluation_cache = (self.panel_spec, tuple(clocks),
                                            tuple(Frame(frame.value) for frame in peers.values()), result)
        return result


def peers(*values):
    return {pair: Frame(value) for pair, value in zip(PAIRS, values or (1, 2))}


def provider(reuse=True, pairs=PAIRS, rows=True):
    data = O.RuleDataProvider(SimpleNamespace(timeframe='1h', candle_type='futures', frames={}), pairs, 'live',
                              reuse_closed_panel=reuse)
    if rows:
        data.bind_closed_panel({pair: [(0, 1, 2, 3)] for pair in pairs})
    return data


class ReadonlyPanelResult(unittest.TestCase):
    def test_mappings_and_lists_become_read_only_all_the_way_down(self):
        value = {'a': [1, {'b': [2, 3]}], 'c': {'d': 4}}
        result = O._readonly_panel_result(value)
        self.assertIsInstance(result, MappingProxyType)
        self.assertEqual(result['a'][0], 1)
        self.assertIsInstance(result['a'], tuple)
        self.assertIsInstance(result['a'][1], MappingProxyType)
        self.assertEqual(result['a'][1]['b'], (2, 3))
        self.assertIsInstance(result['c'], MappingProxyType)
        with self.assertRaises(TypeError):
            result['c']['d'] = 5
        value['c']['d'] = 9
        self.assertEqual(result['c']['d'], 4)

    def test_other_values_are_returned_as_they_are(self):
        marker = object()
        inner = [1]
        for value in (1, 'text', None, marker, (1, inner)):
            with self.subTest(value=value):
                self.assertIs(O._readonly_panel_result(value), value)

    def test_a_top_level_list_becomes_a_tuple(self):
        self.assertEqual(O._readonly_panel_result([[1], {'a': 1}]), ((1,), MappingProxyType({'a': 1})))


class ReuseForwardPanel(unittest.TestCase):
    def setUp(self):
        self.provider = provider()
        self.strategy = Strategy(self.provider)

    def test_a_repeated_evaluation_returns_the_frozen_first_result(self):
        with O._reuse_forward_panel(self.strategy, self.provider):
            first = self.strategy._evaluate_panel(peers(), [10, 20], None)
            second = self.strategy._evaluate_panel(peers(), [10, 20], None)
            third = self.strategy._evaluate_panel(peers(), (10, 20), None)
        self.assertEqual(len(self.strategy.calls), 1)
        self.assertIsInstance(first, dict)
        self.assertIsInstance(second, MappingProxyType)
        self.assertIs(third, second)
        self.assertEqual(second['rows'], (1, MappingProxyType({'nested': (1, 2)})))
        self.assertNotIn('_evaluate_panel', vars(self.strategy))

    def test_a_new_clock_or_changed_frame_is_evaluated_again(self):
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            self.strategy._evaluate_panel(peers(), [10, 21], None)
            self.strategy._evaluate_panel(peers(1, 3), [10, 21], None)
            again = self.strategy._evaluate_panel(peers(1, 3), [10, 21], None)
        self.assertEqual(len(self.strategy.calls), 3)
        self.assertEqual(again['rows'][0], 3)

    def test_a_cleared_or_replaced_cache_is_not_trusted(self):
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            self.strategy._panel_evaluation_cache = None
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            cache = self.strategy._panel_evaluation_cache
            self.strategy._panel_evaluation_cache = cache[:3] + (cache[3],)
            self.strategy._evaluate_panel(peers(), [10, 20], None)
        self.assertEqual(len(self.strategy.calls), 3)

    def test_a_cache_that_does_not_hold_the_result_is_not_reused(self):
        original = Strategy._evaluate_panel

        def other_result(strategy, peers, clocks, funding):
            result = original(strategy, peers, clocks, funding)
            strategy._panel_evaluation_cache = strategy._panel_evaluation_cache[:3] + (dict(result),)
            return result
        Strategy._evaluate_panel = other_result
        self.addCleanup(setattr, Strategy, '_evaluate_panel', original)
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            self.strategy._evaluate_panel(peers(), [10, 20], None)
        self.assertEqual(len(self.strategy.calls), 2)

    def test_no_cache_means_no_reuse(self):
        self.strategy.store_cache = False
        with O._reuse_forward_panel(self.strategy, self.provider):
            for _ in range(3):
                result = self.strategy._evaluate_panel(peers(), [10, 20], None)
        self.assertEqual(len(self.strategy.calls), 3)
        self.assertIsInstance(result, dict)

    def test_a_cache_with_fewer_frames_is_not_reused(self):
        original = Strategy._evaluate_panel

        def short(strategy, peers, clocks, funding):
            result = original(strategy, peers, clocks, funding)
            spec, at, frames, value = strategy._panel_evaluation_cache
            strategy._panel_evaluation_cache = (spec, at, frames[:1], value)
            return result
        Strategy._evaluate_panel = short
        self.addCleanup(setattr, Strategy, '_evaluate_panel', original)
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            self.strategy._evaluate_panel(peers(), [10, 20], None)
        self.assertEqual(len(self.strategy.calls), 2)

    def test_changes_during_the_analysis_bypass_and_drop_the_cache(self):
        cases = {
            'funding': lambda s, p: {'funding': 'rates'},
            'spec': lambda s, p: setattr(s, 'panel_spec', SimpleNamespace(pairs=list(PAIRS), expression='close')),
            'provider': lambda s, p: setattr(s, 'dp', provider()),
            'rows': lambda s, p: p.bind_closed_panel({pair: [(0, 1, 2, 3)] for pair in PAIRS}),
            'peers': lambda s, p: {'peers': {PAIRS[1]: Frame(1), PAIRS[0]: Frame(1)}},
            'empty funding': lambda s, p: {'funding': {}},
        }
        for name, change in cases.items():
            with self.subTest(name=name):
                data = provider()
                strategy = Strategy(data)
                with O._reuse_forward_panel(strategy, data):
                    strategy._evaluate_panel(peers(1, 1), [10, 20], None)
                    extra = change(strategy, data) or {}
                    strategy._evaluate_panel(extra.get('peers', peers(1, 1)), [10, 20], extra.get('funding'))
                    self.assertEqual(len(strategy.calls), 2)
                    if name in ('funding', 'peers', 'empty funding'):
                        strategy._evaluate_panel(peers(1, 1), [10, 20], None)
                        self.assertEqual(len(strategy.calls), 3)

    def test_a_bypass_forgets_the_cache_even_when_the_strategy_kept_it(self):
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.strategy._evaluate_panel(peers(), [10, 20], None)
            self.strategy.store_cache = False
            self.strategy._evaluate_panel(peers(), [10, 20], 'rates')
            self.strategy.store_cache = True
            result = self.strategy._evaluate_panel(peers(), [10, 20], None)
        self.assertEqual(len(self.strategy.calls), 3)
        self.assertIsInstance(result, dict)

    def test_reuse_is_off_when_not_safe(self):
        cases = {
            'other provider type': (type('Other', (O.RuleDataProvider,), {})(SimpleNamespace(), PAIRS, 'live',
                                                                             reuse_closed_panel=True), 'close', PAIRS),
            'reuse disabled': (provider(reuse=False), 'close', PAIRS),
            'other pairs': (provider(), 'close', PAIRS[::-1]),
            'fewer pairs': (provider(), 'close', PAIRS[:1]),
            'funding expression': (provider(), 'rank(funding_rate_last)', PAIRS),
        }
        for name, (data, expression, pairs) in cases.items():
            with self.subTest(name=name):
                strategy = Strategy(data, expression=expression, pairs=pairs)
                with O._reuse_forward_panel(strategy, data):
                    self.assertNotIn('_evaluate_panel', vars(strategy))
                    strategy._evaluate_panel(peers(), [10, 20], None)
                    strategy._evaluate_panel(peers(), [10, 20], None)
                self.assertEqual(len(strategy.calls), 2)

    def test_a_strategy_with_its_own_evaluation_is_left_alone(self):
        own = lambda peers, clocks, funding: 'own'
        self.strategy._evaluate_panel = own
        with O._reuse_forward_panel(self.strategy, self.provider):
            self.assertIs(self.strategy._evaluate_panel, own)
        self.assertIs(self.strategy._evaluate_panel, own)

    def test_the_wrapper_is_removed_even_on_error(self):
        with self.assertRaises(RuntimeError):
            with O._reuse_forward_panel(self.strategy, self.provider):
                self.assertIn('_evaluate_panel', vars(self.strategy))
                raise RuntimeError('stop')
        self.assertNotIn('_evaluate_panel', vars(self.strategy))


class ReuseFrozenPanel(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.original = self.evaluate
        self.namespace = {'evaluate_panel': self.original}
        exec('def populate_indicators(self, frame, metadata):\n    return evaluate_panel\n', self.namespace)
        self.provider = provider()
        strategy_type = type('Rule', (Strategy,), {'populate_indicators': self.namespace['populate_indicators']})
        self.strategy = strategy_type(self.provider)

    def evaluate(self, spec, peers, clocks, *, funding=None):
        self.calls.append((spec, tuple(peers), tuple(clocks), funding))
        return {'rows': [len(self.calls)]}

    def test_a_forward_source_uses_the_forward_reuse(self):
        with O._reuse_frozen_panel({'strategy_sha256': FORWARD}, self.strategy, self.provider):
            self.assertIn('_evaluate_panel', vars(self.strategy))
            self.assertIs(self.namespace['evaluate_panel'], self.original)
        self.assertNotIn('_evaluate_panel', vars(self.strategy))

    def test_a_forward_source_without_rows_for_every_pair_is_not_reused(self):
        self.provider.bind_closed_panel({PAIRS[0]: [(0, 1, 2, 3)]})
        for source in (FORWARD, FROZEN):
            with self.subTest(source=source):
                with O._reuse_frozen_panel({'strategy_sha256': source}, self.strategy, self.provider):
                    self.assertNotIn('_evaluate_panel', vars(self.strategy))
                    self.assertIs(self.namespace['evaluate_panel'], self.original)

    def test_an_unlisted_source_is_not_reused(self):
        with O._reuse_frozen_panel({'strategy_sha256': 'f' * 64}, self.strategy, self.provider):
            self.assertNotIn('_evaluate_panel', vars(self.strategy))
            self.assertIs(self.namespace['evaluate_panel'], self.original)

    def test_a_frozen_source_reuses_the_first_read_only_rows_for_the_same_clocks(self):
        spec = self.strategy.panel_spec
        with O._reuse_frozen_panel({'strategy_sha256': FROZEN}, self.strategy, self.provider):
            evaluate = self.namespace['evaluate_panel']
            self.assertIsNot(evaluate, self.original)
            first = evaluate(spec, peers(), [10, 20])
            second = evaluate(spec, peers(5, 6), (10, 20))
            other = evaluate(spec, peers(), [10, 21])
            back = evaluate(spec, peers(), [10, 20])
        self.assertIs(self.namespace['evaluate_panel'], self.original)
        self.assertIsInstance(first, MappingProxyType)
        self.assertIs(second, first)
        self.assertIs(back, first)
        self.assertEqual(other, {'rows': [2]})
        self.assertIsInstance(other, dict)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[0], (spec, PAIRS, (10, 20), None))

    def test_a_frozen_source_bypasses_other_inputs(self):
        spec = self.strategy.panel_spec
        with O._reuse_frozen_panel({'strategy_sha256': FROZEN}, self.strategy, self.provider):
            evaluate = self.namespace['evaluate_panel']
            evaluate(spec, peers(), [10, 20], funding='rates')
            evaluate(SimpleNamespace(pairs=list(PAIRS), expression='close'), peers(), [10, 20])
            evaluate(spec, {PAIRS[1]: Frame(2), PAIRS[0]: Frame(1)}, [10, 20])
            self.assertEqual(len(self.calls), 3)
            self.assertEqual(self.calls[0][3], 'rates')
            first = evaluate(spec, peers(), [10, 20])
            self.assertIsInstance(first, MappingProxyType)
            self.assertIs(evaluate(spec, peers(), [10, 20]), first)
        self.assertEqual(len(self.calls), 4)

    def test_an_empty_funding_mapping_is_not_the_cached_unfunded_result(self):
        spec = self.strategy.panel_spec
        with O._reuse_frozen_panel({'strategy_sha256': FROZEN}, self.strategy, self.provider):
            evaluate = self.namespace['evaluate_panel']
            first = evaluate(spec, peers(), [10, 20])
            empty = {}
            funded = evaluate(spec, peers(), [10, 20], funding=empty)
            self.assertIs(evaluate(spec, peers(), [10, 20]), first)
        self.assertEqual(funded, {'rows': [2]})
        self.assertIsNot(funded, first)
        self.assertEqual(len(self.calls), 2)
        self.assertIs(self.calls[1][3], empty)

    def test_the_original_evaluation_is_restored_on_error(self):
        with self.assertRaises(RuntimeError):
            with O._reuse_frozen_panel({'strategy_sha256': FROZEN}, self.strategy, self.provider):
                raise RuntimeError('stop')
        self.assertIs(self.namespace['evaluate_panel'], self.original)


if __name__ == '__main__':
    unittest.main()
