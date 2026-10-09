"""Narrow pure/isolated tests. All dispatch subprocesses are denied or mocked."""
import copy
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import d_once as d
import collect as collector


class Tests(unittest.TestCase):
    def setUp(self):
        # Synthetic identity is confined to this in-memory test fixture.
        self.assertEqual(d.GENERATION, 'ecc31737e15047e3b30515d6ea3a8657')
        self.addCleanup(patch.stopall)
        patch.object(d, 'GENERATION', 'f'*32).start()
        patch.object(d.subprocess, 'run', side_effect=AssertionError('NO_REAL_SUBPROCESS')).start()

    def node(self):
        return {'timestamp': datetime.now(timezone.utc).isoformat(), 'worker_version': d.VERSION,
                'package_hash': d.PACKAGE, 'runtime_source_hash': d.WORKER_SOURCE,
                'manifest_identity_hash': d.MANIFEST_ID, 'runtime_instance_id': d.GENERATION,
                'canonical_authoritative': True, 'current_task': '', 'current_claim_id': ''}

    def response(self):
        return d.functions((BASE/'original_profile_once.py').read_bytes(), ('command', 'accepted'),
                           dict(vars(d)), 'original_profile_once.py')

    def wire(self, dry):
        r = {'event': 'safe_task_ingestion', 'dry_run': dry, 'payload': str(d.BASE/d.INPUT),
             'source': d.SOURCE, 'errors': [], 'post_write_confirmation_errors': [],
             'ingested': [{'task_id': d.TASK}], 'skipped': [],
             'canonical_transaction': None, 'post_write_confirmations': []}
        if not dry:
            r.update(canonical_transaction={'commit_seq': 10, 'command_type': 'task_ingestion',
                'commit_sha256': 'a'*64, 'projection': {'errors': []}},
                post_write_confirmations=[{'task_id': d.TASK, 'ok': True, 'canonical_found': True}])
        return r

    def test_exact_seed_and_input(self):
        actual = d.exact_payload((BASE/'INPUT.json').read_bytes(), (BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())
        self.assertEqual(actual['params'], json.loads((BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())['params'])
        bad = copy.deepcopy(actual); bad['params']['no_model_call'] = False
        with self.assertRaises(ValueError):
            d.exact_payload(d.encode(bad), (BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())

        self.assertEqual(actual['task_id'], 'qf-worker165-D-readonly-20261009-001')
        deps = json.loads((BASE/'DEPENDENCIES.json').read_bytes())
        self.assertEqual(deps['fixed_generation'], 'ecc31737e15047e3b30515d6ea3a8657')
        import build_binding as binding
        raw = (BASE/'ACTIVATION_ORIGINAL.json').read_bytes()
        self.assertEqual(d.sha(raw), binding.ACTUAL_SHA)
        actual_receipt = json.loads(raw)
        observed = binding.verify_activation(actual_receipt)
        self.assertEqual(observed['worker']['runtime_instance_id'], deps['fixed_generation'])
        for key in ('runtime_instance_id', 'worker_generation', 'package_hash',
                    'runtime_source_hash', 'manifest_identity_hash'):
            with self.subTest(receipt_field=key), self.assertRaises(ValueError):
                bad_receipt = copy.deepcopy(actual_receipt)
                bad_receipt['worker'][key] = 'wrong'
                binding.verify_activation(bad_receipt)
        lineage = json.loads((BASE/'REPAIR_LINEAGE.json').read_bytes())
        self.assertEqual(lineage['new_task_id'], actual['task_id'])
        self.assertFalse(lineage['retry_of_old_task'])
        self.assertEqual(lineage['old_task_id'], 'qf-worker164-D-readonly-20261009-001')
        self.assertEqual(lineage['old_terminal'], 'failed')
        for absent in ('REVIEW.json', 'dryrun.intent.json', 'ingest.intent.json'):
            self.assertFalse((BASE/absent).exists())

    def test_fresh_four_identity_and_generation(self):
        self.assertEqual(d.fresh(self.node())['generation'], d.GENERATION)
        for key in ('worker_version', 'package_hash', 'runtime_source_hash', 'manifest_identity_hash', 'runtime_instance_id'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                node = self.node(); node[key] = 'wrong'; d.fresh(node)

        for unbound in (None, '', 'not-a-generation', '6394497aa9ea43a284bc9cf375392ead'):
            with self.subTest(unbound=unbound), patch.object(d, 'GENERATION', unbound), \
                 patch.object(d, 'original_common') as common, patch.object(d, 'no_prior') as prior:
                operations = (d.main, collector.main, lambda: d.fresh(self.node()),
                              lambda: d.snapshot(None), lambda: d.invoke(None, {}, 'dryrun', 'a'*64),
                              lambda: d.invoke(None, {}, 'ingest', 'a'*64),
                              lambda: d.validate_material(None, 'a'*64),
                              lambda: collector.collect(None, 'a'*64, True))
                for operation in operations:
                    with self.assertRaisesRegex(ValueError, '^NOT_READY_GENERATION$'):
                        operation()
                common.assert_not_called(); prior.assert_not_called()
                d.subprocess.run.assert_not_called()

    def test_busy_stale_future_generation_conflict(self):
        for key, value in (('current_task', 'original-governance'), ('current_claim_id', 'existing'),
                           ('canonical_authoritative', False), ('worker_generation', 'old'),
                           ('timestamp', (datetime.now(timezone.utc)-timedelta(seconds=121)).isoformat()),
                           ('timestamp', (datetime.now(timezone.utc)+timedelta(seconds=10)).isoformat())):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                node = self.node(); node[key] = value; d.fresh(node)

    def test_both_response_phases(self):
        for dry in (True, False):
            _, commit = self.response()['accepted'](d.encode({'manifest': self.wire(dry)}), dry)
            self.assertEqual(commit, None if dry else 10)

    def test_response_refusals(self):
        for dry in (True, False):
            for key, value in (('dry_run', not dry), ('payload', '/other'), ('source', 'old010'),
                               ('errors', ['failure']), ('skipped', [{}]), ('ingested', [])):
                with self.subTest(dry=dry, key=key), self.assertRaises((ValueError, KeyError)):
                    wire = self.wire(dry); wire[key] = value
                    self.response()['accepted'](d.encode({'manifest': wire}), dry)

    def test_ingest_missing_confirmation(self):
        wire = self.wire(False); wire['post_write_confirmations'] = []
        with self.assertRaises(ValueError):
            self.response()['accepted'](d.encode({'manifest': wire}), False)

    def test_existing_task_after_many_substring_rows(self):
        db = sqlite3.connect(':memory:'); db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE outbox(ledger_path TEXT, payload_json TEXT)')
        db.executemany('INSERT INTO outbox VALUES(?,?)', [(str(d.ROOT/'14_ledgers/tasks.jsonl'), json.dumps({'task_id': d.TASK+'x'}))]*120)
        self.assertFalse(d.existing_task(db))
        db.execute('INSERT INTO outbox VALUES(?,?)', (str(d.ROOT/'14_ledgers/tasks.jsonl'), json.dumps({'task_id': d.TASK})))
        self.assertTrue(d.existing_task(db)); db.close()

    def common(self, directory):
        old = BASE.parents[1]/'worker163-candidate/maintenance010_common.py'
        spec = importlib.util.spec_from_file_location('test_original_common', old)
        c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
        c.TASK = d.TASK
        def db():
            conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
            conn.execute('CREATE TABLE commits(commit_seq INTEGER)'); conn.execute('INSERT INTO commits VALUES(9)')
            conn.execute('CREATE TABLE outbox(ledger_path TEXT, payload_json TEXT)')
            return conn
        c.database = db
        (directory/'INPUT.json').write_bytes((BASE/'INPUT.json').read_bytes())
        return c

    def test_timeout_keeps_intent_and_prevents_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            def denied(*args, **kwargs):
                self.assertTrue((base/'dryrun.intent.json').is_file())
                raise subprocess.TimeoutExpired('mock-only', 120)
            with patch.object(d, 'BASE', base), patch.object(d, 'snapshot', return_value={'worker': {'generation': d.GENERATION}}), patch.object(d.subprocess, 'run', side_effect=denied) as call:
                result = d.invoke(c, {'command': lambda *args: ['NEVER_EXECUTED']}, 'dryrun', 'a'*64)
                self.assertEqual(result['state'], 'UNKNOWN_RECONCILE_NO_RETRY')
                with self.assertRaises(ValueError): d.invoke(c, {}, 'dryrun', 'a'*64)
                self.assertEqual(call.call_count, 1)

    def test_busy_before_intent_no_call(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            with patch.object(d, 'BASE', base), patch.object(d, 'snapshot', side_effect=ValueError('busy')), patch.object(d.subprocess, 'run') as call:
                with self.assertRaises(ValueError): d.invoke(c, {}, 'dryrun', 'a'*64)
                self.assertFalse((base/'dryrun.intent.json').exists()); call.assert_not_called()

    def test_ingest_without_dryrun_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            with patch.object(d, 'BASE', base), patch.object(d.subprocess, 'run') as call:
                with self.assertRaises(FileNotFoundError): d.invoke(c, {}, 'ingest', 'a'*64)
                call.assert_not_called(); self.assertFalse((base/'ingest.intent.json').exists())

    def test_plain_intent_occupancy_and_symlink_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base/'ingest.intent.json').symlink_to(base/'missing')
            with self.assertRaises(ValueError): d.no_prior(base, 'ingest')

    def test_unknown_collect_requires_explicit_reconcile(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            (base/'DIAGNOSTIC_TASK.NOT_ISSUED.json').write_bytes((BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())
            raw = d.encode({'task_id': d.TASK, 'mode': 'ingest', 'worker': {'generation': d.GENERATION},
                            'pre_call_canonical_ceiling': 9, 'input_sha256': d.sha((base/'INPUT.json').read_bytes())})
            (base/'ingest.intent.json').write_bytes(raw)
            with patch.object(d, 'BASE', base), patch.object(d.subprocess, 'run') as call:
                with self.assertRaisesRegex(ValueError, 'unknown_requires_explicit'):
                    collector.collect(c, d.sha(raw), False)
                call.assert_not_called()

    def test_unknown_collect_no_rows_never_means_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            (base/'DIAGNOSTIC_TASK.NOT_ISSUED.json').write_bytes((BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes())
            raw = d.encode({'task_id': d.TASK, 'mode': 'ingest', 'worker': {'generation': d.GENERATION},
                            'pre_call_canonical_ceiling': 9, 'input_sha256': d.sha((base/'INPUT.json').read_bytes())})
            (base/'ingest.intent.json').write_bytes(raw)
            with patch.object(d, 'BASE', base), patch.object(d, 'OLD', BASE.parents[1]/'worker163-candidate'), patch.object(d.subprocess, 'run') as call:
                value = collector.collect(c, d.sha(raw), True)
                self.assertEqual(value['reconciliation'], 'NOT_FOUND_NOT_PROOF_OF_NO_EFFECT')
                self.assertTrue(value['no_redispatch_authorized']); call.assert_not_called()

    def test_original_hash_bound_evidence_reader(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); c = self.common(base)
            raw = (BASE.parents[1]/'worker163-candidate/collect_maintenance010_r2.py').read_bytes()
            import os, stat
            reader = d.functions(raw, ('read_small_report',),
                {'c': c, 'Path': Path, 'json': json, 'os': os, 'stat': stat}, 'original_reader')['read_small_report']
            path = base/'report.json'; body = b'{"task_id":"synthetic"}'
            path.write_bytes(body)
            self.assertEqual(reader(path, d.sha(body), len(body)), body)
            with self.assertRaises(ValueError): reader(path, '0'*64, len(body))
            link = base/'link.json'; link.symlink_to(path)
            with self.assertRaises(ValueError): reader(link, d.sha(body), len(body))


if __name__ == '__main__':
    unittest.main(verbosity=2)
