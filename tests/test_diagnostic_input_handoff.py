"""The diagnostic handoff must never substitute for an ordinary research profile."""
import copy
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / sub) for sub in ('', 'tests', 'core/producer', 'producer', 'tools')]
import continuing_plan as C
import input_versions as I
import supply_core as S
from producer import fine_analysis_bridge as bridge
from tests.test_r55_node_research_config import configuration
from tests import test_r55_native_fresh_catalogue as fixtures


def profile(value):
    return dict(value=value, sha256=S.digest(S.canonical(value) + b'\n'))


class Handoff(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root = fixture.root
        ordinary = dict(configuration(), schema_version=2, training_clock='FIXED_CLOSED_UTC_WINDOW',
                        minimum_training_days=6, training_interval='20260111-20260117', preheat_hours=240)
        self.first = profile(ordinary)
        self.queue = dict(schema='fixed_development_queue_v1', profiles=[self.first])
        self.slot = self.root / C.NODE_RESEARCH_PATH
        S.atomic(self.slot, self.queue)
        old = copy.deepcopy(I.current(self.root))
        old['manifest']['identity'].update(research_configuration=self.first,
                                           reviewed_profile_order=[self.first['sha256']])
        descriptor = dict(schema='qf.expression-research-source.v3', experiment_id='coarse-panel-'+'c'*64,
                          packet_sha256='d'*64, coarse_state='freeze/coarse', template_path='freeze/template.py',
                          funding_index_path='freeze/index.json', expression='ts_rank(trades,168)',
                          activity_path='freeze/activity.gz', activity_sha256='e'*64,
                          activity_manifest_path='freeze/pit/manifest.json', activity_manifest_sha256='f'*64,
                          activity_config_path='freeze/original-config.json', activity_config_sha256='1'*64)
        self.value = dict(ordinary, training_interval='20260115-20260228', reserved_intervals=['20270101-20270120'],
                          preheat_hours=312, fee_per_side=.0035, coordinates=[], funding_time_contract='EXACT_MS_V1',
                          funding_archive_index_sha256='b'*64, research_expression_generic=descriptor)
        self.terminal = '1'*64
        body = dict(terminal_record_id=self.terminal, fee_multiplier=2, trades=30, economic_qualification='NOT_GRANTED',
                    experiment_id=descriptor['experiment_id'], packet_sha256=descriptor['packet_sha256'])
        self.req = dict(body, request_id=bridge.F.digest(body))
        self.selection, proof = bridge._request_selection(self.root, self.req, 30)
        self.request = self.selection.with_name(self.terminal+'.json')
        S.exclusive(self.request, S.canonical(self.req)+b'\n')
        S.exclusive(self.selection, S.canonical(proof)+b'\n')
        self.original = dict(request_id=self.req['request_id'], terminal_record_id=self.terminal,
                             packet_sha256=body['packet_sha256'], sources={}, config={})
        for p in (patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='1'),
                  patch.object(I, 'current', return_value=old),
                  patch.object(bridge, 'request_for_terminal', return_value=self.req),
                  patch.object(I, 'expression_analysis_originals', return_value=self.original)):
            p.start()
            self.addCleanup(p.stop)

    def plan(self):
        return I.make_native_plan(self.root, allow_auto_tail=True)

    def test_exhausted_queue_only_and_no_adoption(self):
        before = self.slot.read_bytes(), S.state_locked(self.root)
        self.assertFalse(self.plan()['ready'])
        for _ in range(2):
            self.assertEqual(I.stage_analysis_input(self.root, self.value), self.req['request_id'])
        plan = self.plan()
        self.assertEqual(plan, self.plan())
        self.assertTrue(plan['identity']['analysis_only'])
        self.assertEqual(plan['identity']['research_configuration'], profile(self.value))
        self.assertNotIn('reviewed_profile_order', plan['identity'])
        for path in (self.selection, self.request):
            self.assertEqual(plan['identity']['sources'][str(path.relative_to(self.root))], S.file_hash(path))
        self.assertEqual((self.slot.read_bytes(), S.state_locked(self.root)), before)
        with self.assertRaisesRegex(ValueError, 'analysis_input_adoption_forbidden'):
            I.publish(self.root, plan, {})
        with patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='0'):
            self.assertFalse(self.plan()['ready'])
            with self.assertRaises(ValueError):
                I.stage_analysis_input(self.root, self.value)

    def test_normal_successor_has_priority_even_if_diagnostic_broken(self):
        I.stage_analysis_input(self.root, self.value)
        self.selection.unlink()
        second = profile(dict(self.first['value'], training_interval='20260112-20260118'))
        S.atomic(self.slot, dict(self.queue, profiles=[self.first, second]))
        plan = self.plan()
        self.assertEqual(plan['identity']['research_configuration'], second)
        self.assertNotIn('analysis_only', plan['identity'])

    def test_stale_request_receipt_packet_and_relabel_rejected(self):
        I.stage_analysis_input(self.root, self.value)
        staged = self.root/'freeze/fine-analysis-inputs'/(self.terminal+'.json')
        for path in (self.selection, self.request, staged):
            old = path.read_bytes()
            with self.subTest(path=path.name):
                path.write_bytes(old+b' ')
                with self.assertRaises(ValueError):
                    self.plan()
                path.write_bytes(old)
        with self.assertRaisesRegex(ValueError, 'diagnostic_packet_changed'):
            v = copy.deepcopy(self.value)
            v['research_expression_generic']['packet_sha256'] = 'f'*64
            I.stage_analysis_input(self.root, v)
        with self.assertRaisesRegex(ValueError, 'diagnostic_original_changed'):
            self.original['request_id'] = '9'*64
            I.stage_analysis_input(self.root, self.value)

    def test_seen_request_never_gets_another_plan(self):
        I.stage_analysis_input(self.root, self.value)
        with patch.object(S, 'jobs', return_value=[dict(stage='FINE_ANALYSIS', analysis_request_id=self.req['request_id'])]):
            self.assertFalse(self.plan()['ready'])

    def test_resident_reads_complete_handoff_without_replacing_queue(self):
        digest = bridge.require_request_selection(self.root, self.req, minimum_trades=30)
        binding = dict(configuration=self.value, request_id=self.req['request_id'], selection_sha256=digest)
        staged = self.root/'freeze/fine-analysis-inputs'/(self.terminal+'.json')
        S.exclusive(staged, S.canonical(binding)+b'\n')
        before = self.slot.read_bytes()
        plan = self.plan()
        self.assertTrue(plan['ready'])
        self.assertTrue(plan['identity']['analysis_only'])
        self.assertEqual(self.slot.read_bytes(), before)
        self.assertEqual(plan['identity']['expression_analysis_originals']['request_id'], self.req['request_id'])

    def test_misbound_candidate_and_symlink_rejected(self):
        I.stage_analysis_input(self.root, self.value)
        staged = self.root/'freeze/fine-analysis-inputs'/(self.terminal+'.json')
        saved = staged.with_suffix('.saved')
        staged.rename(saved)
        staged.symlink_to(saved)
        with self.assertRaises((OSError, ValueError)):
            self.plan()
        staged.unlink()
        binding = S.load(saved)
        for key in ('request_id', 'selection_sha256'):
            S.atomic(staged, dict(binding, **{key: '3'*64}))
            with self.assertRaisesRegex(ValueError, 'diagnostic_input_changed'):
                self.plan()

    def shared_source(self):
        source = self.root/'freeze/fine-analysis-sources'
        spec = dict(window=['2026-01-15T00:00:00Z', '2026-02-28T00:00:00Z'], fee_bps=35,
                    warmup_hours=312, pool=['S'+str(n)+'USDT' for n in range(30)])
        receipt = source/'coarse/receipts'/('a'*64+'.json')
        S.exclusive(receipt, S.canonical(dict(spec=spec)))
        packet = dict(coarse_original_block='a'*64, coarse_original_receipt=S.file_hash(receipt),
                      pool=spec['pool'], source_fee_per_side=.0035, selection_scope='DEVELOPMENT_FINE_ONLY',
                      expression='ts_rank(trades,168)', exact_funding_index_sha256='b'*64,
                      rebalance_points=[dict(executable_open_ms=1768435200000)])
        raw = S.canonical(packet)
        pin = S.digest(raw)
        S.exclusive(self.root/'freeze/coarse-books'/pin/'PACKET.json', raw)
        self.req.pop('request_id')
        self.req.update(selection_scope=packet['selection_scope'], packet_sha256=pin)
        self.req['request_id'] = bridge.F.digest(self.req)
        self.original.update(packet_sha256=pin, request_id=self.req['request_id'])
        S.atomic(self.request, self.req)
        S.atomic(self.selection, bridge._request_selection(self.root, self.req, 30)[1])
        S.exclusive(source/'pit/manifest.json', b'{}')
        S.atomic(source/'coarse-config.json', self.queue)
        return receipt

    def test_shared_sources_prepare_once_after_exhaustion(self):
        self.shared_source()
        before = self.slot.read_bytes(), S.state_locked(self.root)
        with patch('producer.expression_pit_lineage_v1.project_activity', return_value=b'projection') as rebuild:
            with patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='0'):
                self.assertFalse(self.plan()['ready'])
            with patch.object(S, 'jobs', return_value=[dict(stage='FINE_ANALYSIS', analysis_request_id=self.req['request_id'])]):
                self.assertFalse(self.plan()['ready'])
            rebuild.assert_not_called()
            plan = self.plan()
            self.assertEqual(plan, self.plan())
            rebuild.assert_called_once()
        config = plan['identity']['research_configuration']['value']
        self.assertTrue(plan['identity']['analysis_only'])
        self.assertEqual(config['training_interval'], '20260115-20260228')
        self.assertEqual(config['research_expression_generic']['activity_sha256'], S.digest(b'projection'))
        self.assertEqual((self.slot.read_bytes(), S.state_locked(self.root)), before)

    def test_missing_and_changed_coarse_receipt_never_stage(self):
        receipt = self.shared_source()
        receipt.unlink()
        self.assertFalse(self.plan()['ready'])
        receipt.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'diagnostic_receipt_changed'):
            self.plan()
        self.assertFalse((self.root/'freeze/fine-analysis-inputs'/self.request.name).exists())
