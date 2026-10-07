"""Real pinned kernel in a temporary root; no production/API/service execution."""
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import apply_governance_5984_correction as writer

HERE = Path(__file__).resolve().parent
KERNEL_SOURCE = HERE.parents[2] / 'runtime/hub/v8_canonical_kernel.py'
DEPLOYED_CHECK = writer.deployed_api


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=HERE))).resolve()
        self.root = self.base / 'root'
        (self.root / '14_ledgers').mkdir(parents=True)
        self.kernel = writer.load_checked(KERNEL_SOURCE, writer.KERNEL_SHA, 'isolated_real_kernel')
        self.helper = writer.load_checked(HERE / 'prepare_governance_5984_correction.py', writer.HELPER_SHA, 'isolated_helper')
        self.helper.LEDGER = str(self.root / '14_ledgers/tasks.jsonl')
        self.fixture_raw = writer.checked(HERE / 'governance-5984-5985-5987-canonical-projections.json', writer.ORIGINALS_SHA)
        self.originals = json.loads(self.fixture_raw)
        (self.base / 'governance-5984-5985-5987-canonical-projections.json').write_bytes(self.fixture_raw)
        self.lock = self.root / '14_ledgers/task_claim.lock'
        self.lock.touch()
        self.kernel.initialize(self.root)
        self.dbpath = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        with closing(sqlite3.connect(self.dbpath)) as db, db:
            for seq, item in self.originals.items():
                value = json.loads(item['raw_utf8'])
                db.execute('INSERT INTO commits(commit_seq,command_id,commit_sha256,created_at) VALUES(?,?,?,?)',
                           (int(seq), 'original-' + seq, value['_v8_commit_sha256'], value['timestamp']))
                ordinal = 1 if seq == '5984' else 0
                db.execute('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json,projected_at) VALUES(?,?,?,?,?,?,?)',
                           (seq + ':' + str(ordinal), int(seq), ordinal, self.helper.LEDGER,
                            item['sha256'], item['raw_utf8'], value['timestamp']))
        Path(self.helper.LEDGER).write_text(''.join(r['raw_utf8'] + '\n' for r in self.originals.values()))
        self.original_ledger = Path(self.helper.LEDGER).read_bytes()
        self.stack.enter_context(patch.multiple(writer, ROOT=self.root, TASK_CLAIM_LOCK=self.lock))
        self.load = self.stack.enter_context(patch.object(writer, 'load_checked', side_effect=lambda p, h, n: self.kernel if h == writer.KERNEL_SHA else self.helper))
        self.deployed = self.stack.enter_context(patch.object(writer, 'deployed_api', return_value={'both_api_sources': writer.API_SHA}))
        self.clock = self.stack.enter_context(patch.object(writer, 'datetime'))
        self.clock.now.return_value = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
        self.wrapper_sha = writer.sha(writer.read(Path(writer.__file__).resolve()))
        self.review = {'schema': 'qf_governance_5984_correction_writer_review_v1', 'verdict': 'PASS',
                       'independent': True, 'reviewer': 'isolated-test-review-not-production',
                       'reviewer_thread_id': writer.REVIEWER_THREAD,
                       'wrapper_sha256': self.wrapper_sha, 'helper_sha256': writer.HELPER_SHA,
                       'kernel_sha256': writer.KERNEL_SHA, 'canonical_originals_sha256': writer.ORIGINALS_SHA,
                       'required_deployed_api_sha256': writer.API_SHA,
                       'scope': 'restore_previously_accepted_5984_terminal_projection_only'}
        self.reviewpath = self.base / 'test-review.json'
        self.reviewpath.write_bytes(writer.canonical(self.review))
        self.review_sha = writer.sha(self.reviewpath.read_bytes())

    def apply(self):
        return writer.apply_once(self.base, self.reviewpath, self.review_sha)

    def new_count(self):
        with closing(sqlite3.connect(self.dbpath)) as db:
            return db.execute('SELECT count(*) FROM commands WHERE command_id=?', (self.helper.COMMAND_ID,)).fetchone()[0]

    def receipts(self):
        return [json.loads(p.read_text()) for p in (self.base / 'governance-5984-correction-writer').glob('*.result.json')]

    def test_real_kernel_keyword_and_exact_single_projection(self):
        self.assertIn('precommit_check', writer.inspect.signature(self.kernel.submit_command).parameters)
        self.assertNotIn('pre_commit', writer.inspect.signature(self.kernel.submit_command).parameters)
        result = self.apply()
        self.assertEqual(result['commit_seq'], 5988)
        self.assertFalse(result['idempotent'])
        self.assertEqual(self.new_count(), 1)
        raw = Path(self.helper.LEDGER).read_bytes()
        self.assertTrue(raw.startswith(self.original_ledger))
        self.assertEqual(len(raw.splitlines()), 4)
        corrected = json.loads(raw.splitlines()[-1])
        self.assertEqual(corrected['result_id'], self.helper.RESULT_ID)
        self.assertEqual(corrected['result_fence_status'], 'lease_fence_match')
        self.assertFalse(corrected['canonical_correction']['new_execution'])
        self.assertFalse((self.root / '14_ledgers/results.jsonl').exists())

    def test_replay_uses_persistent_time_and_original_command(self):
        first = self.apply()
        intent_path = self.base / 'governance-5984-correction-writer/intent.json'
        before_intent = intent_path.read_bytes()
        before_ledger = Path(self.helper.LEDGER).read_bytes()
        self.clock.now.return_value = datetime(2026, 10, 8, 12, 0, tzinfo=timezone.utc)
        second = self.apply()
        self.assertTrue(second['idempotent'])
        self.assertEqual(first['commit_seq'], second['commit_seq'])
        self.assertEqual(first['commit_sha256'], second['commit_sha256'])
        self.assertEqual(intent_path.read_bytes(), before_intent)
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), before_ledger)
        self.assertEqual(len(self.receipts()), 2)

    def test_guard_called_inside_transaction_with_existing_flock(self):
        guard = self.helper.guard_precommit
        calls = []
        def verify(db):
            self.assertTrue(db.in_transaction)
            fd = self.lock.open('r+b')
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                fd.close()
            calls.append(True)
            return guard(db)
        with patch.object(self.helper, 'guard_precommit', side_effect=verify):
            self.apply()
            self.apply()
        self.assertEqual(calls, [True])

    def test_changed_current_head_refuses_transaction(self):
        current = json.loads(self.originals['5987']['raw_utf8'])
        current['timestamp'] = '2026-10-07T11:59:00+00:00'
        with closing(sqlite3.connect(self.dbpath)) as db, db:
            db.execute('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json) VALUES(?,?,?,?,?,?)',
                       ('5990:0', 5990, 0, self.helper.LEDGER, 'changed', json.dumps(current)))
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.new_count(), 0)
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), self.original_ledger)
        self.assertEqual(self.receipts()[0]['status'], 'FAILED_OR_OUTCOME_UNCERTAIN')

    def test_pending_projection_even_without_new_head_is_preserved_not_replayed(self):
        with patch.object(self.kernel, 'project_pending', side_effect=RuntimeError('isolated_projection_failure')):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertEqual(self.new_count(), 1)
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), self.original_ledger)
        with patch.object(self.kernel, 'submit_command') as submit:
            with self.assertRaises(writer.PendingCorrection):
                self.apply()
        submit.assert_not_called()
        self.assertEqual(self.new_count(), 1)
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), self.original_ledger)
        refused = [r for r in self.receipts() if r['status'] == 'ACCEPTED_PENDING_PROJECTION_PRESERVED']
        self.assertEqual(len(refused), 1)
        self.assertEqual(refused[0]['commit_seq'], 5988)
        self.assertTrue(refused[0]['unresolved_projection'])

    def newer_claim(self):
        record = json.loads(self.originals['5987']['raw_utf8'])
        record = {k: v for k, v in record.items() if not k.startswith('_v8_')}
        record.update(status='running', claim_id='independent-new-claim',
                      worker_generation='independent-new-generation',
                      timestamp='2026-10-07T12:01:00+00:00')
        return self.kernel.submit_command('isolated-new-claim', 'isolated-test',
            [(Path(self.helper.LEDGER), record)], root=self.root)

    def canonical_rows(self):
        with closing(sqlite3.connect(self.dbpath)) as db:
            return [db.execute('SELECT * FROM ' + table + ' ORDER BY 1').fetchall()
                    for table in ('commands', 'commits', 'outbox')]

    def test_pending_correction_cannot_shadow_projected_new_claim(self):
        with patch.object(self.kernel, 'project_pending', side_effect=RuntimeError('isolated-failure')):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.newer_claim()
        before = Path(self.helper.LEDGER).read_bytes()
        rows = self.canonical_rows()
        with patch.object(self.kernel, 'submit_command') as submit:
            with self.assertRaises(writer.PendingCorrection):
                self.apply()
        submit.assert_not_called()
        self.assertEqual(self.canonical_rows(), rows)
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), before)
        self.assertEqual(json.loads(before.splitlines()[-1])['claim_id'], 'independent-new-claim')
        self.assertEqual(self.new_count(), 1)

    def test_already_projected_replay_after_new_claim_is_kernel_free_noop(self):
        first = self.apply()
        self.newer_claim()
        before = Path(self.helper.LEDGER).read_bytes()
        rows = self.canonical_rows()
        with patch.object(self.kernel, 'submit_command') as submit:
            replay = self.apply()
        submit.assert_not_called()
        self.assertEqual(replay['replay_state'], 'ALREADY_PROJECTED_NOOP')
        self.assertEqual(replay['commit_sha256'], first['commit_sha256'])
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), before)
        self.assertEqual(self.canonical_rows(), rows)

    def test_append_before_marker_failure_also_refuses_auto_replay(self):
        append = self.kernel._append_projection
        def appended_then_failed(*args):
            append(*args)
            raise RuntimeError('isolated-marker-gap')
        with patch.object(self.kernel, '_append_projection', side_effect=appended_then_failed):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.newer_claim()
        before = Path(self.helper.LEDGER).read_bytes()
        rows = self.canonical_rows()
        with self.assertRaises(writer.PendingCorrection):
            self.apply()
        self.assertEqual(Path(self.helper.LEDGER).read_bytes(), before)
        self.assertEqual(self.canonical_rows(), rows)

    def test_replay_validates_stored_command_and_projection_bytes(self):
        self.apply()
        for table, column in (('commands', 'payload_json'), ('commands', 'payload_sha256'),
                              ('outbox', 'payload_json'), ('outbox', 'payload_sha256'),
                              ('commits', 'commit_sha256')):
            with self.subTest(table=table, column=column):
                where = "commit_seq=5988" if table == 'outbox' else "command_id=?"
                params = () if table == 'outbox' else (self.helper.COMMAND_ID,)
                with closing(sqlite3.connect(self.dbpath)) as db, db:
                    original = db.execute(f'SELECT {column} FROM {table} WHERE {where}', params).fetchone()[0]
                    changed = '{}' if column == 'payload_json' else 'changed'
                    db.execute(f'UPDATE {table} SET {column}=? WHERE {where}', (changed, *params))
                before = Path(self.helper.LEDGER).read_bytes()
                with patch.object(self.kernel, 'submit_command') as submit:
                    with self.assertRaisesRegex(ValueError, 'stored_'):
                        self.apply()
                submit.assert_not_called()
                self.assertEqual(Path(self.helper.LEDGER).read_bytes(), before)
                with closing(sqlite3.connect(self.dbpath)) as db, db:
                    db.execute(f'UPDATE {table} SET {column}=? WHERE {where}', (original, *params))

    def test_api_not_deployed_no_intent_or_submission(self):
        self.deployed.side_effect = ValueError('api_loaded_old_owner')
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.new_count(), 0)
        self.assertFalse((self.base / 'governance-5984-correction-writer/intent.json').exists())
        self.assertEqual(len(self.receipts()), 1)

    def test_review_identity_mismatch_refuses_before_loader(self):
        self.review['required_deployed_api_sha256'] = 'old-api'
        self.reviewpath.write_bytes(writer.canonical(self.review))
        self.review_sha = writer.sha(self.reviewpath.read_bytes())
        with self.assertRaisesRegex(ValueError, 'review_binding'):
            self.apply()
        self.load.assert_not_called()
        self.assertEqual(self.new_count(), 0)

    def test_busy_original_lock_fails_without_wait_or_submit(self):
        with writer.claim_lock(self.lock):
            with self.assertRaises(BlockingIOError):
                self.apply()
        self.assertEqual(self.new_count(), 0)

    def test_tampered_canonical_bytes_refused(self):
        path = self.base / 'governance-5984-5985-5987-canonical-projections.json'
        path.write_bytes(self.fixture_raw + b'\n')
        with self.assertRaisesRegex(ValueError, 'source_hash'):
            self.apply()
        self.assertEqual(self.new_count(), 0)

    def test_changed_persistent_intent_cannot_make_a_second_command(self):
        self.apply()
        path = self.base / 'governance-5984-correction-writer/intent.json'
        value = json.loads(path.read_bytes())
        value['prepared_sha256'] = 'changed'
        path.write_bytes(writer.canonical(value))
        with self.assertRaisesRegex(ValueError, 'intent_conflict'):
            self.apply()
        self.assertEqual(self.new_count(), 1)

    def test_installer_command_is_not_supported(self):
        prepared = self.helper.prepare(self.originals['5984']['raw_utf8'].encode(),
                                       self.originals['5987']['raw_utf8'].encode(), corrected_at='2026-10-07T12:00:00+00:00')
        prepared['command_id'] = 'installer-409-recovery'
        with self.assertRaisesRegex(ValueError, 'fixed_correction'):
            writer.submit_exact(self.kernel, self.helper, prepared, self.root)
        self.assertEqual(self.new_count(), 0)

    def test_explicit_apply_required_before_any_io(self):
        with patch.object(writer.sys, 'argv', ['wrapper', '--review', str(self.reviewpath), '--review-sha256', self.review_sha]):
            with self.assertRaisesRegex(ValueError, 'explicit_apply'):
                writer.main()
        self.assertFalse((self.base / 'governance-5984-correction-writer').exists())

    def test_original_helper_bytes_unchanged(self):
        self.assertEqual(writer.sha(writer.read(HERE / 'prepare_governance_5984_correction.py')), writer.HELPER_SHA)

    def test_deployed_disk_bytes_do_not_qualify_old_loaded_owner(self):
        owner = {'entrypoints': {str(writer.MAIN): writer.API_SHA},
                 'import_modules': {'main': {'sha256': writer.API_SHA}}}
        old = b'\0'.join([b'python', str(writer.BOOT).encode(), b'--owner-scope', str(writer.OWNER).encode(),
                          b'--owner-scope-sha256', b'old-owner', b'--entry', str(writer.MAIN).encode()])
        response = type('Response', (), {'returncode': 0, 'stdout': b'MainPID=100\nActiveState=active\nSubState=running\n'})()
        with patch.object(writer, 'checked', return_value=writer.canonical(owner)), patch.object(writer, 'read', return_value=old), patch.object(writer.subprocess, 'run', return_value=response):
            with self.assertRaisesRegex(ValueError, 'loaded_old_owner'):
                DEPLOYED_CHECK()

    def test_both_current_api_loaded_bindings_required(self):
        owner = {'entrypoints': {str(writer.MAIN): writer.API_SHA},
                 'import_modules': {'main': {'sha256': writer.API_SHA}}}
        def proc_read(path, limit):
            entry = writer.MAIN if path.parent.name == '100' else writer.ROOT / '06_services/cloud-hub-api/venv/bin/uvicorn'
            return b'\0'.join([b'python', str(writer.BOOT).encode(), b'--owner-scope', str(writer.OWNER).encode(),
                               b'--owner-scope-sha256', writer.OWNER_SHA.encode(), b'--entry', str(entry).encode()])
        def show(args, **kwargs):
            pid = '100' if args[2] == 'cloud-hub-api.service' else '101'
            return type('Response', (), {'returncode': 0, 'stdout': ('MainPID=' + pid + '\nActiveState=active\nSubState=running\n').encode()})()
        with patch.object(writer, 'checked', return_value=writer.canonical(owner)), patch.object(writer, 'read', side_effect=proc_read), patch.object(writer.subprocess, 'run', side_effect=show) as commands:
            self.assertEqual(len(DEPLOYED_CHECK()), 2)
            self.assertEqual(commands.call_count, 2)

    def test_wrong_independent_reviewer_identity_refused(self):
        self.review['reviewer_thread_id'] = 'unrelated-reviewer'
        raw = writer.canonical(self.review)
        with self.assertRaisesRegex(ValueError, 'review_binding'):
            writer.freeze_review(raw, writer.sha(raw), self.wrapper_sha)


if __name__ == '__main__':
    unittest.main()
