"""Decision funding uses the bound millisecond pages, with no endpoint event."""
import copy
import unittest
from qf.research.expression import generic_analysis_child_v1 as child


class PanelFunding(unittest.TestCase):
    def setUp(self):
        self.pair = 'AAA/USDT:USDT'
        self.hour = 3600000
        self.end = 3*self.hour
        self.index = 'a'*64
        self.packet = dict(pool=['AAAUSDT'], data_start_ms=0, data_end_ms=self.end,
                           exact_funding_index_sha256=self.index)
        row = dict(start_ms=0, end_ms=self.end, time_resolution_contract='EXACT_MS_V1',
                   archive_parent=dict(index=dict(sha256=self.index)))
        self.binding = dict(data_root='/fixture', pairs={self.pair: row})
        self.events = {self.pair: [(self.hour-1, 0.01, 10), (self.hour, -0.01, 11),
                                   (self.hour+1, 0.02, 12)]}

    def provider(self):
        return child.panel_provider(self.packet, '/fixture', self.binding, self.events)

    def test_before_equal_after_and_coverage(self):
        provider = self.provider()
        first = provider(self.pair, self.hour)
        self.assertEqual(list(first['events']), self.events[self.pair][:1])
        self.assertEqual(first['known'].tolist(), [True])
        first['known'].iloc[0] = False
        second = provider(self.pair, self.hour*2)
        self.assertEqual(list(second['events']), self.events[self.pair])
        self.assertEqual(second['known'].tolist(), [True, True])
        self.assertEqual([t.value // 1000000 for t in second['known'].index], [0, self.hour])
        for end in (0, self.end+1, self.end+self.hour, True):
            with self.assertRaises(ValueError):
                provider(self.pair, end)
        with self.assertRaises(ValueError):
            provider('OTHER', self.hour)

    def test_partial_mismatched_and_aggregated_sources_refused(self):
        for mutate in ('pair', 'root', 'index', 'interval', 'clock', 'missing'):
            with self.subTest(mutate=mutate):
                binding = copy.deepcopy(self.binding)
                record = binding['pairs'][self.pair]
                events = self.events
                if mutate == 'root':
                    binding['data_root'] += '-other'
                elif mutate == 'pair':
                    binding['pairs']['other'] = record
                elif mutate == 'index':
                    record['archive_parent']['index']['sha256'] = 'b'*64
                elif mutate == 'interval':
                    record['end_ms'] -= self.hour
                elif mutate == 'clock':
                    record.pop('time_resolution_contract')
                else:
                    events = {}
                with self.assertRaises(ValueError):
                    child.panel_provider(self.packet, '/fixture', binding, events)

    def test_rebuild_requires_pinned_inputs_and_identical_fee_binding(self):
        import hashlib
        import json
        from pathlib import Path
        import sys
        import tempfile
        import types
        from unittest.mock import patch
        digest = lambda raw: hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp).resolve()
            root = data / 'producer'
            root.mkdir()
            helper = root / 'funding_source_lineage_v1.py'
            helper.write_bytes(b'')
            lineage = types.SimpleNamespace(__file__=str(helper))
            (data / 'MANIFEST.json').write_bytes(b'{}')
            binding = dict(self.binding, data_root=str(data))
            source = (f'def make_binding(*a, **kw): return {binding!r}\n'
                      f'def load_events(*a, **kw): return {self.events!r}\n').encode()
            (root / 'research_funding_clock.py').write_bytes(source)
            encoded = json.dumps(binding, sort_keys=True, separators=(',', ':')).encode()
            pins = dict(clock=digest(source), lineage=digest(b''),
                        manifest=digest(b'{}'), binding=digest(encoded))
            contract = dict(source_root=str(data), data_root=str(data), funding_pins=pins)
            with patch.dict(sys.modules, {'producer.funding_source_lineage_v1': lineage}):
                get = child.bound_panel(self.packet, contract)
                self.assertEqual(get(self.pair, self.hour)['events'], tuple(self.events[self.pair][:1]))
                for name in pins:
                    with self.subTest(name=name), self.assertRaises(ValueError):
                        child.bound_panel(self.packet, dict(contract, funding_pins={**pins, name: '0'*64}))
                for invalid in (None, {}, dict(pins, unexpected=True)):
                    with self.assertRaises(ValueError):
                        child.bound_panel(self.packet, dict(contract, funding_pins=invalid))
