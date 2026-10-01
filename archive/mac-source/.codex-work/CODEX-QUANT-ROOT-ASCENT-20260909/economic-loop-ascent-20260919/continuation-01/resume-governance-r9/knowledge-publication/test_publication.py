"""Offline synthetic tests of the small existing-knowledge successor helper."""
import io as streamio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DENIED = []


def boundary(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system'}:
        DENIED.append(event)
        raise RuntimeError('test_external_action_denied')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if str(path).startswith('/opt/quant-fabric') or path.name == '.env':
            DENIED.append(str(path))
            raise RuntimeError('test_protected_read_denied')
        mode, flags = args[1], args[2]
        write = (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if write and not path.is_relative_to(HERE):
            DENIED.append(str(path))
            raise RuntimeError('test_out_of_scope_write_denied')


sys.addaudithook(boundary)
import publish_r9_knowledge as H
C = HERE.parents[1]
IO = H.module(C.parent / 'program_activation.py', 'tested_io')
FACTS = H.module(C / 'operations/candidate/10_scripts/mission_live_facts.py', 'tested_facts')
NOW = datetime(2026, 9, 20, 7, tzinfo=timezone.utc)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix='fixture-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.c = self.root / H.C_REL
        self.n = self.c / 'resume-governance-r9'
        self.n.mkdir(parents=True)
        self.closeout = self.n / 'closeout.json'
        self.refs = self.n / 'references.json'
        self.value = {
            'mission': H.MISSION, 'at': NOW.isoformat(), 'state': 'PARTIAL',
            'actual_changes': 'Synthetic test only; native review unsigned due turns.',
            'next_receiver_and_action': 'Existing consumer; independent completion in progress.',
            'economic_result': {'status': 'NOT_CLAIMED'},
            'acceptance_reference': {'status': 'PARTIAL', 'signed': False},
            'necessary_owner_decision': 'No new authority asserted.',
            'whole_mission_complete': False}
        self.write(self.closeout, self.value)
        refs = {}
        for name in ('authority', 'delivery', 'native_review'):
            p = self.c / (name + '.json')
            self.write(p, {'fixture': name, 'synthetic': True})
            refs[name] = {'path': p.name, 'sha256': IO.sha(p.read_bytes())}
        self.write(self.refs, refs)
        d = self.root / '04_reports' / H.MISSION
        self.index = d / 'knowledge/delivery-checkpoint.json'
        (d / 'knowledge/runtime').mkdir(parents=True)
        entries = []
        for role in ('source_record', 'coordination', 'native_approval', 'google_upload', 'mac_mirror'):
            p = d / 'knowledge-closure-historical' / (role + '.json')
            self.write(p, {'historical_fixture': role})
            entries.append({'role': role, 'path': str(p.relative_to(d)),
                            'sha256': IO.sha(p.read_bytes()), 'recorded_at': NOW.isoformat()})
        self.write(self.index, {'schema': 'mission-knowledge-index/v1', 'mission': H.MISSION,
                                'entries': entries})
        self.before = self.index.read_bytes()
        self.dest = d / H.DESTINATION

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(IO.encoded(value))

    def prepare(self):
        return H.prepare(self.c, self.closeout, self.refs, IO, FACTS, remote_c=self.c)

    def commit(self, bundle):
        return H.commit(self.root, bundle, IO, FACTS, now=NOW)

    def test_prepare_only_and_idempotent_exact_bytes(self):
        bundle = self.prepare()
        inventory = {p.name: p.read_bytes() for p in bundle.iterdir()}
        self.assertEqual(self.prepare(), bundle)
        self.assertEqual(inventory, {p.name: p.read_bytes() for p in bundle.iterdir()})
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(self.dest.exists())
        self.assertNotIn('r9_context', sys.modules)

    def test_real_schema_cas_and_historical_roles_preserved(self):
        bundle = self.prepare()
        receipt = self.commit(bundle)
        after = H.load(self.index)
        old = H.parsed(self.before)
        self.assertEqual([x for x in after['entries'] if x['role'] not in H.MAPPING],
                         [x for x in old['entries'] if x['role'] not in H.MAPPING])
        self.assertEqual((self.dest / 'delivery-checkpoint.preimage.json').read_bytes(), self.before)
        self.assertEqual(receipt['after_sha256'], IO.sha(self.index.read_bytes()))
        self.assertEqual(receipt['readbacks'], H.PENDING)
        self.assertFalse(receipt['independent_acceptance'])
        coordination = {}
        checked = FACTS.knowledge_records(self.root, lambda p, limit: p.read_bytes(), {}, coordination, NOW)
        self.assertEqual(checked['status'], 'EXPLICIT_REFERENCES')
        self.assertTrue(all(e['status'] == 'HASH_BOUND_RECORD_NOT_LIVE_PROBE' for e in checked['records']))
        self.assertEqual(coordination['claims']['state'], 'PARTIAL')

    def test_partial_unsigned_is_not_promoted(self):
        bundle = self.prepare()
        value = H.load(bundle / 'coordination.json')
        self.assertEqual(value['acceptance_reference'], {'status': 'PARTIAL', 'signed': False})
        self.assertEqual(value['economic_result'], {'status': 'NOT_CLAIMED'})
        self.assertFalse(value['whole_mission_complete'])
        self.assertEqual(value['readbacks'], H.PENDING)

    def test_known_coordination_limits_are_enforced(self):
        for invalid in (['not a string'], 'x' * 1001, 'control\ncharacter'):
            with self.subTest(invalid_type=type(invalid).__name__):
                self.value['actual_changes'] = invalid
                self.write(self.closeout, self.value)
                with self.assertRaisesRegex(ValueError, 'coordination_field_contract'):
                    self.prepare()
        self.assertFalse((self.c / H.KP_REL / 'prepared').exists())

    def test_missing_actual_input_is_not_fabricated(self):
        self.closeout.unlink()
        with self.assertRaises(FileNotFoundError):
            self.prepare()
        self.assertFalse((self.c / H.KP_REL / 'prepared').exists())

    def test_wrong_mission_completion_or_naive_timestamp_refused(self):
        for key, value in [('mission', 'OTHER'), ('whole_mission_complete', True), ('at', '2026-09-20T07:00:00')]:
            original = self.value[key]
            self.value[key] = value
            self.write(self.closeout, self.value)
            with self.assertRaises(ValueError):
                self.prepare()
            self.value[key] = original

    def test_bad_reference_hash_and_escape_refused(self):
        refs = H.load(self.refs)
        original = refs['authority'].copy()
        for ref in [{'path': '../outside.json', 'sha256': '0' * 64},
                    {'path': '/tmp/outside.json', 'sha256': '0' * 64},
                    dict(original, sha256='0' * 64)]:
            refs['authority'] = ref
            self.write(self.refs, refs)
            with self.assertRaises(ValueError):
                self.prepare()
        self.assertFalse((self.c / H.KP_REL / 'prepared').exists())

    def test_reference_changed_after_prepare_refused(self):
        bundle = self.prepare()
        self.write(self.c / 'authority.json', {'changed': True})
        with self.assertRaisesRegex(ValueError, 'frozen_reference_mismatch'):
            self.commit(bundle)
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(self.dest.exists())

    def test_frozen_bundle_conflict_is_not_overwritten(self):
        bundle = self.prepare()
        p = bundle / 'coordination.json'
        p.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'immutable_receipt_conflict'):
            self.prepare()
        self.assertEqual(p.read_bytes(), b'foreign')

    def test_bundle_tamper_refused_before_index_write(self):
        bundle = self.prepare()
        self.write(bundle / 'source-reference.json', {'tampered': True})
        with self.assertRaisesRegex(ValueError, 'frozen_reference_mismatch'):
            self.commit(bundle)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.index.read_bytes(), self.before)

    def test_existing_destination_never_overwritten(self):
        bundle = self.prepare()
        self.commit(bundle)
        before = self.index.read_bytes()
        receipts = {p.name: p.read_bytes() for p in self.dest.iterdir()}
        with self.assertRaisesRegex(ValueError, 'destination_exists_reconcile'):
            self.commit(bundle)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertEqual(receipts, {p.name: p.read_bytes() for p in self.dest.iterdir()})

    def test_cas_race_preserves_foreign_index_and_stops(self):
        bundle = self.prepare()
        original = IO.replace_checked
        foreign = dict(H.parsed(self.before), entries=[])
        foreign_bytes = IO.encoded(foreign)
        def race(path, before, after):
            path.write_bytes(foreign_bytes)
            return original(path, before, after)
        with patch.object(IO, 'replace_checked', race), self.assertRaisesRegex(ValueError, 'compare_and_swap'):
            self.commit(bundle)
        self.assertEqual(self.index.read_bytes(), foreign_bytes)
        self.assertFalse((self.dest / 'receipt.json').exists())
        with self.assertRaisesRegex(ValueError, 'destination_exists_reconcile'):
            self.commit(bundle)

    def test_duplicate_old_role_refused(self):
        bundle = self.prepare()
        old = H.parsed(self.before)
        old['entries'].append(old['entries'][0])
        self.write(self.index, old)
        before = self.index.read_bytes()
        with self.assertRaisesRegex(ValueError, 'duplicate_old_role'):
            self.commit(bundle)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertFalse(self.dest.exists())

    def test_unverified_preserved_role_and_future_source_refused(self):
        bundle = self.prepare()
        old = H.parsed(self.before)
        old['entries'][-1]['sha256'] = '0' * 64
        self.write(self.index, old)
        with self.assertRaisesRegex(ValueError, 'knowledge_records_contract'):
            self.commit(bundle)
        self.assertFalse(self.dest.exists())
        self.index.write_bytes(self.before)
        with self.assertRaisesRegex(ValueError, 'coordination_contract'):
            H.commit(self.root, bundle, IO, FACTS, now=NOW.replace(hour=6))
        self.assertFalse(self.dest.exists())

    def test_post_cas_receipt_loss_never_republishes(self):
        bundle = self.prepare()
        original = IO.frozen
        def loss(path, raw):
            if path == self.dest / 'receipt.json':
                raise RuntimeError('injected_receipt_loss')
            return original(path, raw)
        with patch.object(IO, 'frozen', loss), self.assertRaisesRegex(RuntimeError, 'injected_receipt_loss'):
            self.commit(bundle)
        published = self.index.read_bytes()
        self.assertNotEqual(published, self.before)
        with self.assertRaisesRegex(ValueError, 'destination_exists_reconcile'):
            self.commit(bundle)
        self.assertEqual(self.index.read_bytes(), published)

    def test_duplicate_json_and_unknown_index_role_refused(self):
        with self.assertRaisesRegex(ValueError, 'duplicate_json_key'):
            H.parsed(b'{"mission":1,"mission":2}')
        bundle = self.prepare()
        old = H.parsed(self.before)
        old['entries'][-1]['role'] = 'made_up'
        self.write(self.index, old)
        with self.assertRaisesRegex(ValueError, 'knowledge_records_contract'):
            self.commit(bundle)
        self.assertFalse(self.dest.exists())

    def test_default_cli_never_loads_transport(self):
        def local_module(path, name):
            self.assertNotEqual(path.name, 'context.py')
            return IO if name == 'r9_io' else FACTS
        with patch.object(H, 'HERE', self.c / H.KP_REL), patch.object(H, 'module', local_module), \
                patch.object(sys, 'argv', ['helper', '--closeout', str(self.closeout), '--references', str(self.refs)]), \
                patch('sys.stdout', new_callable=streamio.StringIO) as output:
            H.main()
        self.assertEqual(json.loads(output.getvalue())['status'], 'LOCAL_PREPARED_NOT_PUBLISHED')
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(self.dest.exists())

    def test_explicit_publish_adapter_uses_existing_context_only(self):
        bundle = H.prepare(self.c, self.closeout, self.refs, IO, FACTS)
        context = SimpleNamespace(B=self.c, REMOTE=str(H.REMOTE_C),
                                  stage_files=Mock(return_value={'synthetic_stage': True}),
                                  run=Mock(return_value={'synthetic_receipt': True}))
        self.assertEqual(H.publish(self.c, bundle, context, IO), {'synthetic_receipt': True})
        paths = context.stage_files.call_args.args[0]
        self.assertEqual(len(paths), 6)
        self.assertTrue(all(p.is_relative_to(self.c / H.KP_REL) for p in paths))
        code, timeout = context.run.call_args.args
        compile(code, '<prepared-remote-code-not-executed>', 'exec')
        self.assertIn('program_activation.py', code)
        self.assertIn('mission_live_facts.py', code)
        self.assertEqual(timeout, 60)
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(self.dest.exists())


if __name__ == '__main__':
    paths = [Path(H.__file__), Path(__file__), Path(IO.__file__), Path(FACTS.__file__),
             C / 'publish_continuation_knowledge.py', C / 'context.py',
             C.parent.parent / 'research-operating-20260913/context.py']
    pins = {str(p): IO.sha(p.read_bytes()) for p in paths}
    output = streamio.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(PublicationTests))
    report = {'kind': 'OFFLINE_BUILDER_PREPARE_ONLY_NOT_ACCEPTANCE', 'optimize': sys.flags.optimize,
              'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'skipped': len(result.skipped), 'passed': result.wasSuccessful(), 'source_hashes': pins,
              'source_drift': [str(p) for p in paths if IO.sha(p.read_bytes()) != pins[str(p)]],
              'denied_boundary_attempts': DENIED, 'network_calls': 0, 'production_writes': 0,
              'model_calls': 0, 'google_writes': 0, 'log': output.getvalue()}
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-O' + str(sys.flags.optimize)
    receipt = HERE / 'test-runs' / (name + '.json')
    IO.frozen(receipt, IO.encoded(report))
    print(output.getvalue())
    print(json.dumps({'receipt': str(receipt), 'sha256': IO.sha(receipt.read_bytes())}))
    raise SystemExit(not result.wasSuccessful() or bool(report['source_drift']) or bool(DENIED))
