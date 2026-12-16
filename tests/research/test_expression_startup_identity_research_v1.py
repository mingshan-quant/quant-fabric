import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from producer import expression_startup_identity_research_v1 as B
from qf.research.expression import renderer_research_v1 as Renderer
from producer import fine_analysis_plan_v4_research as Plan


class BindingTest(unittest.TestCase):
    def test_real_code_filename_and_packet_binding(self):
        with tempfile.TemporaryDirectory() as name:
            source = Path(name).resolve()/'strategy.py'
            source.write_text('class Strategy:\n def __init__(self):\n  self.startup_candle_count=168\n')
            scope = {}; exec(compile(source.read_bytes(), str(source), 'exec'), scope)
            strategy = scope['Strategy']()
            pairs = tuple(f'COIN{i}/USDT:USDT' for i in range(30))
            strategy.panel_spec = SimpleNamespace(warmup_hours=168, expression='expr', rebalance_hours=168, pairs=pairs, quantile=.2, min_n=30, first_execution_ms=1, last_execution_ms=2)
            receipt = json.dumps({'effective_ids':['q'], 'output':{'rows':[{'id':'q','expr':'expr','rebalance':168,'quantile':.2}]}, 'spec':{'params':{'quantile':.2},'min_n':30}}).encode()
            packet = json.dumps({'pool':[f'COIN{i}USDT' for i in range(30)],'expression':'expr','period_hours':168,'question_id':'q','coarse_original_receipt':hashlib.sha256(receipt).hexdigest(),'rebalance_points':[{'executable_open_ms':1},{'executable_open_ms':2}]}).encode()
            args = dict(strategy=strategy, source_path=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), packet_bytes=packet, packet_sha256=hashlib.sha256(packet).hexdigest(), receipt_bytes=receipt)
            self.assertEqual(B.bind_loaded_strategy(**args)['startup_hours'], 168)
            strategy.startup_candle_count = 173
            self.assertEqual(B.bind_loaded_strategy(**args, effective_startup=173)['startup_hours'], 168)
            with self.assertRaisesRegex(ValueError, 'startup_instance_changed'):
                B.bind_loaded_strategy(**args, effective_startup=183)
            strategy.startup_candle_count = 167
            with self.assertRaisesRegex(ValueError, 'startup_instance_changed'): B.bind_loaded_strategy(**args)
            strategy.startup_candle_count = 168
            for field, changed in (('quantile', .9), ('min_n', 1), ('first_execution_ms', 0), ('last_execution_ms', 3)):
                old = getattr(strategy.panel_spec, field);setattr(strategy.panel_spec, field, changed)
                with self.assertRaisesRegex(ValueError, 'startup_instance_changed'): B.bind_loaded_strategy(**args)
                setattr(strategy.panel_spec, field, old)
            with self.assertRaisesRegex(ValueError, 'startup_instance_changed'): B.bind_loaded_strategy(**dict(args, receipt_bytes=b'{}'))
            with self.assertRaisesRegex(ValueError, 'startup_packet_changed'): B.bind_loaded_strategy(**dict(args, packet_bytes=b'{}'))
            source.write_text(source.read_text()+'# changed\n')
            with self.assertRaisesRegex(ValueError, 'startup_source_changed'): B.bind_loaded_strategy(**args)


class ForwardBindingTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        symbols = [f'COIN{i:02d}USDT' for i in range(30)]
        finite_spec = {
            'expression': 'delta(trades,24)',
            'pairs': tuple(f'{symbol[:-4]}/USDT:USDT' for symbol in symbols),
            'rebalance_hours': 24, 'quantile': .2, 'min_n': 30,
            'first_execution_ms': 3_600_000, 'last_execution_ms': 90_000_000,
        }
        self.finite = ('''from types import SimpleNamespace
class QFExpressionPanel:
    def __init__(self):
        self.startup_candle_count = 24
        self.panel_spec = SimpleNamespace(warmup_hours=24, **self.panel_specification)

    def populate_exit_trend(self, dataframe, metadata):
        return dataframe

''' + f'QFExpressionPanel.panel_specification = {finite_spec!r}' + '''

class QFResearch1234567890123456(QFExpressionPanel):
    pass

class QFThinNR1234567890123456(QFResearch1234567890123456):
    pass
''').encode()
        self.finite_sha = hashlib.sha256(self.finite).hexdigest()
        self.forward = Renderer.render_forward_from_finite(self.finite, self.finite_sha)
        self.source = self.root / 'forward.py'
        self.source.write_bytes(self.forward['source'].encode())
        scope = {}
        exec(compile(self.source.read_bytes(), str(self.source), 'exec'), scope)
        self.strategy = scope[self.forward['strategy_class']]()
        self.receipt = json.dumps({
            'effective_ids': ['q'],
            'output': {'rows': [{'id': 'q', 'expr': finite_spec['expression'], 'rebalance': 24, 'quantile': .2}]},
            'spec': {'params': {'quantile': .2}, 'min_n': 30},
        }).encode()
        self.packet = {
            'pool': symbols, 'expression': finite_spec['expression'], 'period_hours': 24, 'question_id': 'q',
            'coarse_original_receipt': hashlib.sha256(self.receipt).hexdigest(),
            'rebalance_points': [{'executable_open_ms': 3_600_000}, {'executable_open_ms': 90_000_000}],
        }

    def _binding_args(self):
        byte_packet = json.dumps(self.packet).encode()
        return dict(strategy=self.strategy, source_path=self.source,
                    source_sha256=self.forward['source_sha256'], packet_bytes=byte_packet,
                    packet_sha256=hashlib.sha256(byte_packet).hexdigest(), receipt_bytes=self.receipt)

    def test_only_new_binding_accepts_derived_class(self):
        args = self._binding_args()
        with self.assertRaisesRegex(ValueError, 'startup_instance_changed'):
            B.bind_loaded_strategy(**args)
        bound = B.bind_loaded_forward_strategy(**args, finite_source_bytes=self.finite,
                                               finite_source_sha256=self.finite_sha)
        self.assertEqual(bound['schema'], 'qf.expression-forward-startup-binding-research.v1')
        self.assertEqual(bound['finite_source_sha256'], self.finite_sha)
        self.assertEqual(bound['finite_last_execution_ms'], 90_000_000)
        self.assertEqual(bound['qualification'], 'NOT_GRANTED')

        self.strategy.__class__.__name__ = 'Alias'
        with self.assertRaisesRegex(ValueError, 'startup_instance_changed'):
            B.bind_loaded_forward_strategy(**args, finite_source_bytes=self.finite,
                                           finite_source_sha256=self.finite_sha)
        self.strategy.__class__.__name__ = self.forward['strategy_class']

        with self.assertRaisesRegex(ValueError, 'forward_finite_source_changed'):
            B.bind_loaded_forward_strategy(**args, finite_source_bytes=self.finite + b'\n',
                                           finite_source_sha256=self.finite_sha)
        self.packet['rebalance_points'][-1]['executable_open_ms'] += 86_400_000
        with self.assertRaisesRegex(ValueError, 'startup_instance_changed'):
            B.bind_loaded_forward_strategy(**self._binding_args(), finite_source_bytes=self.finite,
                                           finite_source_sha256=self.finite_sha)

    def test_rejects_ambiguous_finite_shape(self):
        for changed in (
            self.finite.replace(b'90000000', b'90000001'),
            self.finite.replace(b'\n    pass\n', b'\n    startup_candle_count = 1\n'),
            self.finite.replace(b'\n\nclass QFResearch', b'; QFExpressionPanel.panel_specification = {}\n\nclass QFResearch'),
        ):
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ValueError, 'forward_finite_'):
                    Renderer.render_forward_from_finite(changed, hashlib.sha256(changed).hexdigest())

    def test_forward_plan_keeps_native_provenance_and_changes_identity(self):
        args = self._binding_args()
        packet_path = self.root / 'freeze' / 'coarse-books' / args['packet_sha256'] / 'PACKET.json'
        packet_path.parent.mkdir(parents=True)
        packet_path.write_bytes(args['packet_bytes'])
        finite_identity = {
            'schema': 'qf.fine-analysis-plan.v3', 'packet_sha256': args['packet_sha256'],
            'strategy_sha256': self.finite_sha, 'request_id': 'old-request', 'terminal_record_id': 'old-terminal',
            'profile': 'NR1234567890123456', 'timerange': 'old-window', 'economic_timerange': 'old-economic-window',
            'fee_multiplier': 2,
        }
        finite = {'identity': finite_identity, 'plan_id': 'legacy-plan', 'strategy_source': self.finite.decode()}
        files = {path: {'sha256': 'a' * 64} for path in (
            'producer/fine_analysis_plan_v4_research.py', 'producer/fine_analysis_plan_v1.py',
            'producer/fine_analysis_bridge.py', 'producer/freqai_research.py',
            'producer/expression_preheat_research_v1.py', 'producer/expression_startup_identity_research_v1.py',
            'producer/expression_closed_comparison_research_v1.py', 'tools/alpha_factory.py', 'tools/vec_panel_screen.py',
            'producer/expression_renderer_research_v1.py',
            'producer/expression_dynamic_research_v1.py',
        )}
        loaded = {'loaded_files': files, 'manifest_sha256': 'b' * 64}
        target = {'identity_sha256': 'f' * 64, 'executable_open_ms': 90_000_000}
        with (patch.object(Plan.Legacy.R, 'loaded_execution', return_value=loaded),
              patch.object(Plan.Legacy.R, 'local_context', return_value={}),
              patch.object(Plan.Legacy, 'prepare', return_value=finite),
              patch.object(Plan, '_forward_terminal_target', return_value=target)):
            old = Plan.prepare(self.root, 'experiment', 'version', runner=None)
            new = Plan.prepare_forward(self.root, 'experiment', 'version', runner=None)
            self.assertEqual(new, Plan.prepare_forward(self.root, 'experiment', 'version', runner=None))
            self.assertEqual(old, Plan.prepare(self.root, 'experiment', 'version', runner=None))
            self.assertNotEqual(old['plan_id'], new['plan_id'])
            self.assertNotEqual(old['identity']['request_id'], new['identity']['request_id'])
            self.assertEqual(new['identity']['finite_plan_id'], old['plan_id'])
            self.assertEqual(new['identity']['strategy_sha256'], self.forward['source_sha256'])
            self.assertEqual(new['identity']['forward_renderer_sha256'], 'a' * 64)
            self.assertEqual(new['identity']['forward_terminal_reader_sha256'], 'a' * 64)
            self.assertEqual(new['identity']['terminal_target_sha256'], target['identity_sha256'])
            self.assertEqual(new['terminal_target'], target)
            self.assertEqual(new['identity']['source_manifest_sha256'], loaded['manifest_sha256'])
            self.assertEqual(new['identity']['fee_multiplier'], 2)
            self.assertEqual(new['identity']['timerange'], old['identity']['timerange'])
            self.assertEqual((new['writer'], new['qualification']), ('NOT_CONNECTED', 'NOT_GRANTED'))
            del files['producer/expression_renderer_research_v1.py']
            with self.assertRaisesRegex(ValueError, 'forward_loaded_sources_missing'):
                Plan.prepare_forward(self.root, 'experiment', 'version', runner=None)
            self.assertEqual(old, Plan.prepare(self.root, 'experiment', 'version', runner=None))


if __name__ == '__main__': unittest.main()
