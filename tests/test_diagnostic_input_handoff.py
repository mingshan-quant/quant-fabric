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
from qf.research.fine import fine_analysis_bridge as bridge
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

    def queued_receipt(self):
        target = self.shared_source()
        packet = S.load(self.root/'freeze/coarse-books'/self.req['packet_sha256']/'PACKET.json')
        spec = S.load(target)["spec"]
        target.unlink()
        block, fingerprint = packet['coarse_original_block'], '7'*64
        attempt = dict(block_id=block, attempt_id='6'*64, input_fingerprint=fingerprint)
        proof = dict(block_id=block, attempt_start=attempt, input_fingerprint=fingerprint,
                     spec=spec, status='DONE')
        body = S.canonical(dict(proof, effective_ids=['8'*64]))
        self.row = dict(proof, receipt_sha256=S.digest(body), wait_reason=None)
        packet.update(coarse_original_receipt=S.digest(body), input_source=fingerprint, question_id='8'*64)
        raw = S.canonical(packet)
        book = self.root/'freeze/coarse-books'/S.digest(raw)
        S.exclusive(book/'PACKET.json', raw)
        self.origin = book/'RECEIPT.json'
        S.exclusive(self.origin, body, single_link=True)
        self.log = target.parent.parent/'blocks.jsonl'
        S.exclusive(self.log, S.canonical(self.row)+b'\n', single_link=True)
        del self.req['request_id']
        self.req.update(packet_sha256=book.name)
        self.req['request_id'] = bridge.F.digest(self.req)
        self.original.update(packet_sha256=book.name, request_id=self.req['request_id'])
        S.atomic(self.request, self.req)
        S.atomic(self.selection, bridge._request_selection(self.root, self.req, 30)[1])
        return target

    def test_missing_copy_from_bound_book_then_restart(self):
        target = self.queued_receipt()
        before = self.log.read_bytes(), self.slot.read_bytes(), S.state_locked(self.root)
        with patch('producer.expression_pit_lineage_v1.project_activity', return_value=b'projection') as project:
            with patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='0'):
                self.assertFalse(self.plan()['ready'])
            with patch.object(S, 'jobs', return_value=[dict(stage='FINE_ANALYSIS', analysis_request_id=self.req['request_id'])]):
                self.assertFalse(self.plan()['ready'])
            self.assertFalse(target.exists())
            plan = self.plan()
            self.assertTrue(plan['ready'])
            self.assertTrue(plan['identity']['analysis_only'])
            self.assertEqual(target.read_bytes(), self.origin.read_bytes())
            inode = target.stat().st_ino
            self.assertEqual(plan, self.plan())
            self.assertEqual(target.stat().st_ino, inode)
            project.assert_called_once()
        self.assertEqual((self.log.read_bytes(), self.slot.read_bytes(), S.state_locked(self.root)), before)

    def test_interrupted_after_bound_copy_can_resume_without_replacing_it(self):
        target = self.queued_receipt()
        journal = self.log.read_bytes()
        with patch('producer.expression_pit_lineage_v1.project_activity', side_effect=OSError('interrupted')):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                self.plan()
        self.assertEqual(target.read_bytes(), self.origin.read_bytes())
        inode = target.stat().st_ino
        self.assertFalse((self.root/'freeze/fine-analysis-inputs'/self.request.name).exists())
        with patch('producer.expression_pit_lineage_v1.project_activity', return_value=b'projection'):
            self.assertTrue(self.plan()['identity']['analysis_only'])
        self.assertEqual((target.stat().st_ino, self.log.read_bytes()), (inode, journal))

    def test_missing_outside_frozen_selection_stays_pending(self):
        target = self.queued_receipt()
        other = dict(self.row, block_id='b'*64, receipt_sha256='3'*64)
        for rows in ([other], [other, self.row], [dict(self.row, status='FAILED')]):
            self.log.write_bytes(b''.join(S.canonical(r)+b'\n' for r in rows))
            self.assertFalse(self.plan()['ready'])
            self.assertFalse(target.exists())
        self.log.write_bytes(S.canonical(dict(self.row, attempt_outcome='INTERRUPTED'))+b'\n')
        self.assertFalse(self.plan()['ready'])
        self.assertFalse(target.exists())
        self.log.write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'fine_bridge_state_boundary'):
            self.plan()
        self.assertFalse(target.exists())
        self.log.write_bytes(S.canonical(self.row)+b'\n')
        self.origin.unlink()
        self.assertFalse(self.plan()['ready'])
        self.assertFalse(target.exists())

    def test_missing_rejects_changed_identity_or_evidence_before_copy(self):
        target = self.queued_receipt()
        for field in ('receipt_sha256', 'input_fingerprint', 'attempt_start', 'spec'):
            with self.subTest(field=field):
                self.log.write_bytes(S.canonical(dict(self.row, **{field: 'f'*64}))+b'\n')
                with self.assertRaises(ValueError):
                    self.plan()
                self.assertFalse(target.exists())
        changed = dict(self.row['spec'], fee_bps=999)
        self.assertNotEqual(changed, self.row['spec'])
        old = {k: v for k, v in self.row.items() if k != 'attempt_start'}
        for row in (dict(self.row, spec=changed), old):
            self.log.write_bytes(S.canonical(row)+b'\n')
            with self.assertRaisesRegex(ValueError, 'diagnostic_receipt_identity'):
                self.plan()
            self.assertFalse(target.exists())
        self.log.write_bytes(S.canonical(self.row)+b'\n')
        saved = self.origin.read_bytes()
        self.origin.write_bytes(saved+b' ')
        with self.assertRaises(ValueError):
            self.plan()
        self.origin.write_bytes(saved)
        S.atomic(self.request, dict(self.req, experiment_id='tampered'))
        with self.assertRaises(ValueError):
            self.plan()
        self.assertFalse(target.exists())

    def test_missing_rejects_rebound_book_with_invalid_lineage(self):
        target = self.queued_receipt()
        packet, proof = S.load(self.origin.with_name('PACKET.json')), S.load(self.origin)
        for fields, inputs in ((dict(uncommitted_receipt_sha256='1'*64), {}),
                               (dict(effective_ids=['9'*64]), {}),
                               ({}, dict(input_source='a'*64))):
            with self.subTest(fields=fields, inputs=inputs):
                data = S.canonical(dict(proof, **fields))
                pin = S.digest(data)
                raw = S.canonical(dict(packet, coarse_original_receipt=pin, **inputs))
                book = self.origin.parent.parent/S.digest(raw)
                S.exclusive(book/'PACKET.json', raw)
                S.exclusive(book/'RECEIPT.json', data)
                self.log.write_bytes(S.canonical(dict(self.row, receipt_sha256=pin))+b'\n')
                del self.req['request_id']
                self.req.update(packet_sha256=book.name)
                self.req['request_id'] = bridge.F.digest(self.req)
                S.atomic(self.request, self.req)
                S.atomic(self.selection, bridge._request_selection(self.root, self.req, 30)[1])
                with self.assertRaisesRegex(ValueError, 'diagnostic_receipt_identity'):
                    self.plan()
                self.assertFalse(target.exists())

    def test_missing_rejects_links_and_conflicting_writer(self):
        target = self.queued_receipt()
        saved = self.origin.with_suffix('.saved')
        self.origin.rename(saved)
        self.origin.symlink_to(saved)
        with self.assertRaises((ValueError, OSError)):
            self.plan()
        self.origin.unlink()
        os.link(saved, self.origin)
        with self.assertRaises((ValueError, OSError)):
            self.plan()
        self.origin.unlink()
        saved.rename(self.origin)
        self.assertFalse(target.exists())
        original = S.exclusive
        def compete(path, raw, **kw):
            if path == target:
                target.write_bytes(b'conflict')
            return original(path, raw, **kw)
        with patch.object(S, 'exclusive', side_effect=compete), self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(target.read_bytes(), b'conflict')
        self.assertFalse((self.root/'freeze/fine-analysis-inputs'/self.request.name).exists())

    def test_received_work_wins_over_earlier_missing_book(self):
        target = self.queued_receipt()
        self.origin.write_bytes(b'invalid')
        body = dict(self.req, terminal_record_id='2'*64)
        del body['request_id']
        packet = S.load(self.origin.with_name('PACKET.json'))
        existing = target.parent/('b'*64+'.json')
        S.exclusive(existing, S.canonical(dict(spec=self.row['spec'])))
        packet.update(coarse_original_block='b'*64, coarse_original_receipt=S.file_hash(existing))
        raw = S.canonical(packet)
        body['packet_sha256'] = S.digest(raw)
        S.exclusive(self.origin.parent.parent/body['packet_sha256']/'PACKET.json', raw)
        body['request_id'] = bridge.F.digest(body)
        selection, proof = bridge._request_selection(self.root, body, 30)
        S.atomic(selection, proof)
        S.atomic(self.request.with_name('2'*64+'.json'), body)
        self.req.update(body)
        self.original.update({k: body[k] for k in ('terminal_record_id', 'packet_sha256', 'request_id')})
        with patch('producer.expression_pit_lineage_v1.project_activity', return_value=b'projection'):
            plan = self.plan()
        self.assertTrue(plan['ready'])
        self.assertEqual(plan['identity']['expression_analysis_originals']['request_id'], body['request_id'])
        self.assertFalse(target.exists())

    def test_journal_change_between_selection_and_copy_is_rejected(self):
        target = self.queued_receipt()
        read = bridge._small_regular_file
        def change(path, limit):
            data = read(path, limit)
            if path == self.origin:
                self.log.write_bytes(self.log.read_bytes()+b'{}\n')
            return data
        with patch.object(bridge, '_small_regular_file', side_effect=change), self.assertRaises(ValueError):
            self.plan()
        self.assertFalse(target.exists())
