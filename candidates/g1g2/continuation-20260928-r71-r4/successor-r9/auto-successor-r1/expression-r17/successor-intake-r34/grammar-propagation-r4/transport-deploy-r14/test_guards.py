"""Isolated predicate/recovery evidence only, never qualified deployment coverage."""
from contextlib import ExitStack, redirect_stderr
from datetime import datetime, timezone
import ast
import fcntl
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import audit as A


class Predicates(unittest.TestCase):
    def test_exact_retained_V2_reconstruction_is_not_acceptance(self):
        result = A.inspect()
        self.assertEqual(result['offline_V2_reconstruction'], 'PASS_NOT_AUTHORITY')
        self.assertFalse(result['deployed'])
        self.assertEqual(result['status'], 'BLOCKED_NO_QUALIFIED_DEPLOYER')

    def test_empty_actor_original_rejects_without_loading_authority(self):
        C = A.original_common()
        with tempfile.TemporaryDirectory(dir=A.HERE) as tmp:
            root = Path(tmp)
            path = root / 'empty.json'
            path.write_bytes(b'{}')
            with patch.object(C, 'ROOT', root), patch.object(C, 'module') as load:
                with self.assertRaisesRegex(ValueError, 'actor_shape'):
                    C.acceptance(None, {'path': 'empty.json', 'sha256': C.sha(b'{}')}, path)
                load.assert_not_called()

    def test_wrong_actor_rejected_from_recorded_event_projection(self):
        # Historical real Registry event bytes, modified ONLY as a negative input.
        event = json.loads(A.read(A.R4 / 'deployment/accepted/registry-event.json'))
        event['reviewed_by'] = 'OpenAI Codex'
        with self.assertRaisesRegex(ValueError, 'wrong_actor'):
            A.actor_projection(event)

    def test_wrong_receipt_hash_original_rejects_before_authority(self):
        C = A.original_common()
        actor = A.R4 / 'deployment/accepted/actor-receipt.json'
        with patch.object(C, 'ROOT', A.R4), patch.object(C, 'module') as load:
            with self.assertRaisesRegex(ValueError, 'reference_pin'):
                C.acceptance(None, {'path': str(actor.relative_to(A.R4)), 'sha256': '0' * 64}, actor)
            load.assert_not_called()

    def test_empty_missing_resource_rejected(self):
        with self.assertRaisesRegex(ValueError, 'resource_missing'):
            A.window('MISSING_REQUIRES_SEPARATE_TRANSPORT_DELEGATION', datetime.now(timezone.utc))

    def test_future_resource_rejected(self):
        with self.assertRaisesRegex(ValueError, 'resource_window'):
            A.window({'created_at': '2026-10-02T00:00:00Z', 'expires_at': '2026-10-03T00:00:00Z'},
                     datetime(2026, 10, 1, tzinfo=timezone.utc))

    def test_expired_resource_and_naive_dates_rejected(self):
        for value in (
            {'created_at': '2026-09-29T00:00:00Z', 'expires_at': '2026-10-01T00:00:00Z'},
            {'created_at': '2026-09-29T00:00:00', 'expires_at': '2026-10-03T00:00:00'},
        ):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'resource_window'):
                A.window(value, datetime(2026, 10, 1, tzinfo=timezone.utc))

    def test_original_launcher_CAS_wrong_hash_and_duplicate_prefix(self):
        C = A.module(A.R4 / 'deployment/contracts.py', A.PINS['deployment/contracts.py'])
        for body, pin in ((b'', C.sha(b'')), (b'old', '0' * 64), (b'old old', C.sha(b'old old'))):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, 'launcher_CAS'):
                C.launcher_replacement(body, pin, 'old', 'new')
        before = b'head old --entry immutable tail'
        self.assertEqual(C.launcher_replacement(before, C.sha(before), 'old', 'new'),
                         b'head new --entry immutable tail')

    def test_original_four_locks_and_floor_are_unchanged(self):
        tree = ast.parse(A.read(A.R4 / 'deployment/deploy.py', A.PINS['deployment/deploy.py']))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'lock_paths')
        namespace = {'Path': Path, 'ROOT': A.HUB}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<original-locks>', 'exec'), namespace)
        self.assertEqual(namespace['lock_paths'](), (
            Path('/run/lock/quant-fabric-research-observer.lock'),
            A.HUB / '14_ledgers/.research_development_supply.lock',
            A.HUB / '14_ledgers/.research_program_admission.lock',
            A.HUB / '09_configs/research_settlement_receiver_state/.lock'))

    def test_initial_reuse_does_not_call_reopen_admission_or_runtime_gate(self):
        supply = ast.parse(A.read(A.R12 / 'candidate/research_development_supply.py'))
        observer = next(n for n in supply.body if isinstance(n, ast.FunctionDef) and n.name == 'observer_candidate')
        branch = next(n for n in ast.walk(observer) if isinstance(n, ast.If)
                      and ast.unparse(n.test) == 'initial is not None and (not rounds or previous_rejection)')
        self.assertIn('bind_prospective_initial_transport', ast.unparse(branch))
        self.assertNotIn('material_reopen_admission_enabled', ast.unparse(branch))
        tree = ast.parse(A.read(A.R4 / 'closure-r12/preimage/10_scripts/research_development_material_reopen.py'))
        initial = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'initial_material')
        self.assertNotIn('admission_authority', ast.unparse(initial))
        migration = ast.parse(A.read(A.R12 / 'candidate/research_supply_migration.py'))
        marker = next(n for n in migration.body if isinstance(n, ast.FunctionDef) and n.name == 'initial_transport_marker')
        self.assertNotIn('runtime', ast.unparse(marker))


class Recovery(unittest.TestCase):
    def fixture(self, stack):
        tmp = stack.enter_context(tempfile.TemporaryDirectory(dir=A.HERE))
        root = Path(tmp)
        R = A.retained()
        R.OUT = root / 'custody'
        R.OUT.mkdir()
        calls = []
        R.stop_owners = lambda: calls.append('stop/drain (simulated)')
        R.command = lambda *a: calls.append(a)
        R.owner_readiness_budget = lambda: 90
        R.start_owners_serialized = lambda seconds: calls.append(('restart (simulated)', seconds)) or {'status': 'ok'}
        target = root / 'source.py'
        target.write_bytes(b'original')
        target.chmod(0o640)
        registry = root / 'registry.json'
        registry.write_bytes(b'original-registry')
        history = root / 'history.jsonl'
        history.write_bytes(b'first\n')
        db = root / 'ongoing.sqlite3'
        with sqlite3.connect(db) as conn:
            conn.execute('CREATE TABLE ongoing (id INTEGER PRIMARY KEY)')
            conn.execute('INSERT INTO ongoing VALUES (1)')
        locks = []
        for i in range(4):
            stream = stack.enter_context((root / ('established-lock-' + str(i))).open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locks.append(stream)
        return root, R, calls, target, registry, history, db, locks

    def recover(self, R, target, registry, started=True):
        U = types.SimpleNamespace(raw=R.raw)
        with redirect_stderr(io.StringIO()):
            return A.original_guarded_recovery()(U, R, {target: (b'original', 0o640)} if started else {},
                {target: b'installed'}, registry, b'original-registry', b'installed-registry',
                started, KeyboardInterrupt('isolated interruption'))

    def test_abrupt_child_interruption_recovers_without_DB_or_history_restore(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, locks = self.fixture(stack)
            # Hard process exit after original durable atomic replacement.
            script = ('import audit,os,sys; from pathlib import Path; '
                      'r=audit.retained(); r.atomic(Path(sys.argv[1]),b"installed",0o640); os._exit(23)')
            p = subprocess.run([sys.executable, '-B', '-c', script, str(target)], cwd=A.HERE,
                               capture_output=True, timeout=15)
            self.assertEqual(p.returncode, 23, p.stderr.decode())
            self.assertEqual(target.read_bytes(), b'installed')
            # Ongoing writes after the interrupted install must survive rollback.
            with sqlite3.connect(db) as conn:
                conn.execute('INSERT INTO ongoing VALUES (2)')
            with history.open('ab') as stream:
                stream.write(b'later-history\n')
            db_before, history_before = db.read_bytes(), history.read_bytes()
            R.atomic(registry, b'installed-registry')
            result = self.recover(R, target, registry)
            self.assertEqual(result['status'], 'AFFECTED_CODE_AND_OWNERS_RESTORED')
            self.assertFalse(result['database_restored'])
            self.assertEqual(target.read_bytes(), b'original')
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)
            self.assertEqual(registry.read_bytes(), b'original-registry')
            self.assertEqual(db.read_bytes(), db_before)
            self.assertEqual(history.read_bytes(), history_before)
            self.assertIn(('restart (simulated)', 90), calls)
            self.assertEqual(len(locks), 4)

    def test_later_registry_writer_refuses_all_restore_and_restart(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, _ = self.fixture(stack)
            R.atomic(target, b'installed', 0o640)
            R.atomic(registry, b'LATER_WRITER')
            prior_restore = R.restore_files
            result = self.recover(R, target, registry)
            self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
            self.assertIn('rollback_registry_later_writer', result['recovery_errors']['restore'])
            self.assertEqual(target.read_bytes(), b'installed')
            self.assertEqual(registry.read_bytes(), b'LATER_WRITER')
            self.assertFalse(any(isinstance(c, tuple) and c[0] == 'restart (simulated)' for c in calls))
            self.assertIs(R.restore_files, prior_restore)

    def test_later_source_writer_refuses_registry_rewind(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, _ = self.fixture(stack)
            R.atomic(target, b'LATER_SOURCE', 0o640)
            R.atomic(registry, b'installed-registry')
            result = self.recover(R, target, registry)
            self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
            self.assertIn('rollback_only_owned_bytes', result['recovery_errors']['restore'])
            self.assertEqual(target.read_bytes(), b'LATER_SOURCE')
            self.assertEqual(registry.read_bytes(), b'installed-registry')

    def test_all_owned_targets_checked_before_any_rollback_write(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, _ = self.fixture(stack)
            second = root / 'second.py'
            second.write_bytes(b'LATER_SOURCE')
            R.atomic(target, b'installed', 0o640)
            R.atomic(registry, b'installed-registry')
            old = {target: (b'original', 0o640), second: (b'second-original', 0o600)}
            changed = {target: b'installed', second: b'second-installed'}
            U = types.SimpleNamespace(raw=R.raw)
            with redirect_stderr(io.StringIO()):
                result = A.original_guarded_recovery()(U, R, old, changed, registry,
                    b'original-registry', b'installed-registry', True, InterruptedError())
            self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
            self.assertEqual(target.read_bytes(), b'installed')
            self.assertEqual(second.read_bytes(), b'LATER_SOURCE')
            self.assertEqual(registry.read_bytes(), b'installed-registry')

    def test_failed_redrain_does_not_restore_files_or_restart(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, _ = self.fixture(stack)
            R.atomic(target, b'installed', 0o640)
            R.atomic(registry, b'installed-registry')
            def failed_stop():
                raise RuntimeError('isolated failed redrain')
            R.stop_owners = failed_stop
            result = self.recover(R, target, registry)
            self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
            self.assertIn('stop', result['recovery_errors'])
            self.assertEqual(target.read_bytes(), b'installed')
            self.assertEqual(registry.read_bytes(), b'installed-registry')
            self.assertEqual(calls, [])

    def test_drain_interruption_before_writes_restores_owners_only(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, _ = self.fixture(stack)
            before = {p: p.read_bytes() for p in (target, registry, history, db)}
            result = self.recover(R, target, registry, started=False)
            self.assertEqual(result['status'], 'AFFECTED_CODE_AND_OWNERS_RESTORED')
            self.assertEqual({p: p.read_bytes() for p in before}, before)
            self.assertIn(('restart (simulated)', 90), calls)

    def test_lock_contention_fails_closed(self):
        with ExitStack() as stack:
            root, R, calls, target, registry, history, db, locks = self.fixture(stack)
            script = ('import fcntl,sys; f=open(sys.argv[1],"a"); '
                      'fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)')
            for stream in locks:
                p = subprocess.run([sys.executable, '-B', '-c', script, stream.name],
                                   capture_output=True, timeout=10)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(b'BlockingIOError', p.stderr)
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
