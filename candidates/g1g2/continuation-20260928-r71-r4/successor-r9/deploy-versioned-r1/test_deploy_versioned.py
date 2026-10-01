"""Offline fault injection. Writes only beside this file; no Hub calls.

Service/rename transaction tests are simulations, not Linux acceptance.
The Linux-only primitive test uses the exact pinned renameat2 implementation.
"""
from contextlib import contextmanager, redirect_stderr
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
R9 = HERE.parent
COUNTERS = {'blocked_network': 0, 'blocked_process': 0, 'outside_write': 0}


def guard(event, args):
    if event.startswith('socket.'):
        COUNTERS['blocked_network'] += 1
        raise RuntimeError('offline_tests_no_network')
    if event in {'subprocess.Popen', 'os.system', 'os.fork', 'os.posix_spawn'}:
        COUNTERS['blocked_process'] += 1
        raise RuntimeError('offline_tests_no_subprocess')
    if event == 'open':
        path, mode, flags = args
        if isinstance(path, (str, bytes)) and ((mode and any(c in mode for c in 'wax+')) or
                flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            if not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                COUNTERS['outside_write'] += 1
                raise RuntimeError('test_write_outside_scope')
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename', 'os.link', 'os.symlink'}:
        for path in args[:2] if event in {'os.rename', 'os.link', 'os.symlink'} else args[:1]:
            if isinstance(path, (str, bytes)) and not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                COUNTERS['outside_write'] += 1
                raise RuntimeError('test_mutation_outside_scope')


sys.addaudithook(guard)
import deploy_versioned as D
import pins as P
import probe_current as B
D.load_release(HERE / 'candidate-manifest.json')


class ModelOps:
    def __init__(self, directory, failures=(), write_failures=(), initial='old'):
        self.journal = D.Journal(directory)
        self.state = initial
        self.stage = 'old' if initial == 'new' else None
        self.events = []
        self.failures = set(failures)
        self.write_failures = set(write_failures)
        self.services = 'active'
        self.locked = False
        self.exchanges = 0
        self.qualified = []
        original = self.journal.record
        def record(name, value):
            self.events.append('receipt:' + name)
            if name in self.write_failures:
                self.write_failures.remove(name)
                with patch.object(D, 'create', side_effect=OSError('disk-full:' + name)):
                    return original(name, value)
            return original(name, value)
        self.journal.record = record

    def event(self, name):
        self.events.append(name)
        if name in self.failures:
            self.failures.remove(name)
            raise OSError('injected:' + name)

    def stop(self):
        self.event('stop-before')
        self.services = 'inactive'
        self.event('stop-after')

    @contextmanager
    def inner_fence(self):
        self.event('inner-enter')
        self.locked = True
        try:
            yield
        finally:
            self.events.append('inner-exit')
            self.locked = False

    def drained(self):
        self.event('drained')
        D.require(self.locked and self.services == 'inactive', 'model_not_fenced')

    def prepare(self):
        self.event('prepare-before')
        self.stage = 'partial'
        self.event('prepare-partial')
        self.stage = 'new'
        for point in ('prepare-stage', 'prepare-helper1', 'prepare-helper2', 'prepare-fixture'):
            self.event(point)

    def exchange(self, state, label):
        self.drained()
        self.event('exchange-before:' + label)
        D.require((self.state, self.stage) == (('old', 'new') if state == 'new' else ('new', 'old')),
                  'model_pair_drift')
        self.state, self.stage = self.stage, self.state
        self.exchanges += 1
        self.event('exchange-after:' + label)

    def probe(self, state, label):
        self.drained()
        D.require(self.state == state, 'probe_wrong_state')
        self.event('probe:' + label)
        self.qualified.append(state)

    def verify(self, state):
        D.require(self.state == state, 'model_baseline_unknown')
        self.event('verify:' + state)

    def rollback(self):
        self.drained()
        self.event('rollback-before')
        D.require(self.state in ('old', 'new'), 'model_unknown_no_change')
        if self.state == 'new':
            D.require(self.stage == 'old', 'model_staged_old_unknown')
            self.state, self.stage = 'old', 'new'
        self.event('rollback-after')

    def resume(self):
        self.event('resume-before')
        self.services = 'partial'
        self.event('resume-partial')
        self.services = 'active'
        self.event('resume-after')
        return {'services': 'SIMULATED_ALL_ACTIVE'}

    def facts(self):
        return {'simulation': True, 'state': self.state, 'stage': self.stage, 'services': self.services}


RUN = None


class Tests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix=self._testMethodName + '-', dir=RUN))

    def model(self, failures=(), write_failures=(), initial='old', recovering=False):
        directory = Path(tempfile.mkdtemp(prefix='case-', dir=self.directory))
        ops = ModelOps(directory, failures, write_failures, initial)
        stream = io.StringIO()
        with redirect_stderr(stream):
            result, code = D.transact(ops, recovering)
        return ops, result, code, stream.getvalue()

    def test_frozen_inputs_and_exact_local_helpers(self):
        result = D.local_check(R9)
        self.assertEqual(result['source_count'], 53)
        self.assertFalse(result['historical_replay_rerun'])

    def test_drift_receipt_rejected_before_actions(self):
        source = R9 / 'hub-qualified-replay-r3/versioned-integration-r2/qualification-01'
        for name in P.RECEIPTS:
            shutil.copyfile(source / name, self.directory / name)
        (self.directory / 'summary.json').write_bytes(b'{}\n')
        with self.assertRaisesRegex(RuntimeError, 'hash_drift'):
            D.qualify_receipts(self.directory)

    def test_snapshot_missing_extra_mutated_file(self):
        source = R9 / 'hub-versioned-source/snapshot'
        copied = self.directory / 'snapshot'
        shutil.copytree(source, copied)
        extra = copied / '10_scripts/extra.py'
        extra.write_bytes(b'')
        with self.assertRaisesRegex(RuntimeError, 'snapshot_extra'):
            D.snapshot(copied)
        extra.unlink()
        victim = copied / P.SUPPLY
        victim.write_bytes(b'drift')
        with self.assertRaisesRegex(RuntimeError, 'hash_drift'):
            D.snapshot(copied)

    def test_normal_old_new_old_new_behavior_and_lock_lifetime(self):
        ops, result, code, _ = self.model()
        self.assertEqual(code, 0)
        self.assertEqual(ops.qualified, ['old', 'new', 'old', 'new'])
        self.assertEqual((ops.state, ops.stage, ops.services), ('new', 'old', 'active'))
        self.assertFalse(result['production_acceptance'])
        self.assertEqual(ops.events[-1], 'inner-exit')
        self.assertLess(ops.events.index('receipt:summary.json'), ops.events.index('inner-exit'))

    def test_faults_between_every_step_restore_known_old(self):
        points = ['stop-before', 'stop-after', 'inner-enter', 'drained', 'probe:old-before',
                  'prepare-before', 'prepare-partial', 'prepare-stage', 'prepare-helper1',
                  'prepare-helper2', 'prepare-fixture', 'verify:new',
                  'resume-before', 'resume-partial', 'resume-after']
        for label in ('new-drill', 'old-rollback', 'new-final'):
            points.extend(['exchange-before:' + label, 'exchange-after:' + label, 'probe:' + label])
        for point in points:
            with self.subTest(point=point):
                ops, result, code, _ = self.model([point])
                self.assertEqual(code, 1)
                self.assertEqual(result['status'], 'FAILED_BASELINE_RESTORED')
                self.assertEqual((ops.state, ops.services), ('old', 'active'))
                self.assertFalse(result['production_acceptance'])

    def test_failing_rollback_no_false_restoration(self):
        ops, result, code, _ = self.model(['probe:new-drill', 'rollback-before'])
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
        self.assertEqual((ops.state, ops.services), ('new', 'inactive'))
        self.assertNotIn('resume-before', ops.events)

    def test_recovery_diagnostic_failure_does_not_strand_known_old_services(self):
        ops, result, code, _ = self.model(['probe:new-drill', 'probe:failure-recovery'])
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'FAILED_BASELINE_RESTORED')
        self.assertEqual((ops.state, ops.services), ('old', 'active'))
        self.assertIsNotNone(result['recovery_probe_error'])
        self.assertFalse(result['production_acceptance'])

    def test_unknown_baseline_not_changed_or_restarted(self):
        ops, result, code, _ = self.model(initial='unknown', recovering=True)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(ops.state, 'unknown')
        self.assertEqual(ops.services, 'inactive')

    def test_partial_restart_refenced_before_exchange_recovery(self):
        ops, result, _, _ = self.model(['resume-partial'])
        start = ops.events.index('resume-partial')
        self.assertLess(ops.events.index('stop-after', start), ops.events.index('rollback-before'))
        self.assertEqual(result['status'], 'FAILED_BASELINE_RESTORED')

    def test_explicit_recovery_uses_old_and_does_not_redeploy(self):
        ops, result, code, _ = self.model(initial='new', recovering=True)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'RECOVERED_OLD_NOT_ACCEPTED')
        self.assertEqual((ops.state, ops.stage), ('old', 'new'))
        self.assertEqual(ops.exchanges, 0)
        self.assertEqual(ops.qualified, ['old'])

    def test_success_receipt_write_failures_trigger_rollback(self):
        for name in ('restoration.json', 'summary.json'):
            with self.subTest(name=name):
                ops, result, code, stderr = self.model(write_failures=[name])
                self.assertEqual(code, 1)
                self.assertEqual((ops.state, ops.services), ('old', 'active'))
                self.assertNotEqual(result['status'], 'CODE_MIGRATED_NOT_ACCEPTED')
                self.assertIn('receipt_write_failed', stderr)
                self.assertIn('value', json.loads(stderr.splitlines()[0]))

    def test_failure_receipt_write_errors_do_not_skip_recovery(self):
        ops, result, code, stderr = self.model(['probe:new-drill'], ['failure.json', 'failure-restoration.json'])
        self.assertEqual((ops.state, ops.services), ('old', 'active'))
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(len(stderr.splitlines()), 2)

    def test_every_receipt_write_failure_retained_without_circular_json(self):
        ops, result, code, stderr = self.model(['probe:new-drill'],
            ['failure.json', 'failure-restoration.json', 'failure-summary.json'])
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'RECEIPT_FAILED_RECOVERY_REQUIRED')
        self.assertEqual((ops.state, ops.services), ('old', 'active'))
        json.dumps(result)
        self.assertEqual(len(stderr.splitlines()), 3)

    def test_exclusive_receipt_preserves_original(self):
        path = self.directory / 'summary.json'
        D.create(path, b'original')
        journal = D.Journal(self.directory)
        stream = io.StringIO()
        with redirect_stderr(stream), self.assertRaises(FileExistsError):
            journal.record('summary.json', {'replacement': True})
        self.assertEqual(path.read_bytes(), b'original')
        self.assertIn('replacement', stream.getvalue())

    def test_symlink_and_hardlink_refused(self):
        path = self.directory / 'source'
        path.write_bytes(b'bytes')
        alias = self.directory / 'alias'
        alias.symlink_to(path)
        with self.assertRaisesRegex(RuntimeError, 'nonphysical'):
            D.read(alias)
        alias.unlink()
        os.link(path, alias)
        with self.assertRaisesRegex(RuntimeError, 'not_single_regular'):
            D.read(path)

    def test_additive_no_overwrite_and_metadata(self):
        source = self.directory / 'source'
        source.write_bytes(b'new helper')
        destination = self.directory / 'live'
        pin = D.sha(source)
        info = source.stat()
        self.assertEqual(D.install_additive(source, destination, self.directory / 'stage', pin, info), 'ADDED_NO_OVERWRITE')
        self.assertEqual(destination.stat().st_nlink, 1)
        self.assertEqual(destination.read_bytes(), source.read_bytes())
        self.assertEqual(D.install_additive(source, destination, self.directory / 'stage', pin, info), 'EXACT_ALREADY_PRESENT')
        destination.write_bytes(b'other owner')
        with self.assertRaisesRegex(RuntimeError, 'hash_drift'):
            D.install_additive(source, destination, self.directory / 'stage', pin, info)
        self.assertEqual(destination.read_bytes(), b'other owner')

    def test_additive_destination_race_does_not_clobber(self):
        source = self.directory / 'source'
        source.write_bytes(b'new')
        destination = self.directory / 'live'
        def raced(*args, **kwargs):
            destination.write_bytes(b'raced owner')
            raise FileExistsError('race')
        with patch.object(os, 'link', side_effect=raced), self.assertRaises(FileExistsError):
            D.install_additive(source, destination, self.directory / 'stage', D.sha(source), source.stat())
        self.assertEqual(destination.read_bytes(), b'raced owner')
        self.assertFalse((self.directory / 'stage').exists())

    def pair_fixture(self):
        scripts = self.directory / '10_scripts'
        scripts.mkdir()
        live = self.directory / P.SUPPLY
        stage = self.directory / 'staged.py'
        live.write_bytes(b'old')
        stage.write_bytes(b'new')
        return live, stage

    def test_real_primitive_no_sequential_fallback_on_mac(self):
        if sys.platform == 'linux':
            self.skipTest('Linux primitive covered separately')
        live, stage = self.pair_fixture()
        config = self.directory / '09_configs'
        config.mkdir()
        (config / 'research_programs_v1.json').write_bytes(b'{}')
        atomic = D.load(R9 / 'versioned-integration-r2/atomic_code_exchange.py', P.ATOMIC_SHA, 'test_atomic')
        with self.assertRaisesRegex(RuntimeError, 'linux_renameat2_required'):
            atomic.exchange(self.directory, stage, live_sha256=D.sha(live), staged_sha256=D.sha(stage),
                            registry_sha256=D.sha(config / 'research_programs_v1.json'))
        self.assertEqual((live.read_bytes(), stage.read_bytes()), (b'old', b'new'))

    @unittest.skipUnless(sys.platform == 'linux', 'NOT_TESTED on macOS: actual Linux renameat2')
    def test_real_linux_exchange_roundtrip(self):
        live, stage = self.pair_fixture()
        config = self.directory / '09_configs'
        config.mkdir()
        registry = config / 'research_programs_v1.json'
        registry.write_bytes(b'{}')
        atomic = D.load(R9 / 'versioned-integration-r2/atomic_code_exchange.py', P.ATOMIC_SHA, 'test_atomic')
        before = (live.stat().st_ino, stage.stat().st_ino)
        for left, right in ((b'old', b'new'), (b'new', b'old'), (b'old', b'new')):
            atomic.exchange(self.directory, stage, live_sha256=D.digest(left), staged_sha256=D.digest(right),
                            registry_sha256=D.sha(registry))
        self.assertEqual((live.read_bytes(), stage.read_bytes()), (b'new', b'old'))
        self.assertEqual((live.stat().st_ino, stage.stat().st_ino), before[::-1])

    def test_post_exchange_fsync_exception_inspects_actual_pair(self):
        live, stage = self.pair_fixture()
        live.write_bytes(b'new')
        stage.write_bytes(b'old')
        def simulated_exchange(*args, **kwargs):
            # Deliberately a model, not a claim of Linux atomicity.
            a, b = live.read_bytes(), stage.read_bytes()
            live.write_bytes(b)
            stage.write_bytes(a)
            raise OSError('directory fsync after rename')
        atomic = SimpleNamespace(exchange=simulated_exchange)
        with patch.multiple(P, OLD=D.digest(b'old'), NEW=D.digest(b'new')):
            D.recover_code(self.directory, stage, atomic, 'registry-pin')
        self.assertEqual((live.read_bytes(), stage.read_bytes()), (b'old', b'new'))

    def test_unknown_pair_never_calls_exchange(self):
        live, stage = self.pair_fixture()
        atomic = SimpleNamespace(exchange=lambda *a, **k: self.fail('must not exchange'))
        for left, right in ((b'unknown', b'old'), (b'new', b'unknown')):
            live.write_bytes(left)
            stage.write_bytes(right)
            with patch.multiple(P, OLD=D.digest(b'old'), NEW=D.digest(b'new')):
                with self.assertRaisesRegex(RuntimeError, 'unknown'):
                    D.recover_code(self.directory, stage, atomic, 'unused')
            self.assertEqual((live.read_bytes(), stage.read_bytes()), (left, right))

    def test_known_old_partial_stage_retained_no_exchange(self):
        live, stage = self.pair_fixture()
        stage.write_bytes(b'partial')
        atomic = SimpleNamespace(exchange=lambda *a, **k: self.fail('must not exchange'))
        with patch.multiple(P, OLD=D.digest(b'old'), NEW=D.digest(b'new')):
            D.recover_code(self.directory, stage, atomic, 'unused')
        self.assertEqual((live.read_bytes(), stage.read_bytes()), (b'old', b'partial'))

    def test_concurrent_current_database_writes_survive_code_recovery(self):
        database = self.directory / 'current.sqlite'
        with sqlite3.connect(database) as writer:
            writer.execute('CREATE TABLE writes (value TEXT)')
            writer.execute("INSERT INTO writes VALUES ('preexisting')")
        inode = database.stat().st_ino
        ops = ModelOps(self.directory, ['probe:new-drill'])
        old = ops.rollback
        def rollback():
            with sqlite3.connect(database) as writer:
                writer.execute("INSERT INTO writes VALUES ('current-unrelated-write')")
            old()
        ops.rollback = rollback
        result, code = D.transact(ops)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'FAILED_BASELINE_RESTORED')
        with sqlite3.connect(database) as reader:
            self.assertEqual(reader.execute('SELECT value FROM writes').fetchall(),
                             [('preexisting',), ('current-unrelated-write',)])
        self.assertEqual(inode, database.stat().st_ino)

    def test_original_lock_helper_inode_replacement_detected(self):
        helper = D.load(R9.parent / 'governance-final-r4/governance_window.py', P.G_SHA, 'test_fence')
        lock = self.directory / 'existing.lock'
        lock.write_bytes(b'')
        with helper.existing_locks([lock]) as check:
            check()
            replacement = self.directory / 'replacement'
            replacement.write_bytes(b'')
            os.replace(replacement, lock)
            with self.assertRaisesRegex(ValueError, 'existing_lock_replaced'):
                check()

    def test_missing_lock_never_created(self):
        helper = D.load(R9.parent / 'governance-final-r4/governance_window.py', P.G_SHA, 'test_fence')
        lock = self.directory / 'absent.lock'
        with self.assertRaises(FileNotFoundError), helper.existing_locks([lock]):
            self.fail('missing existing lock accepted')
        self.assertFalse(lock.exists())

    def test_service_read_error_preserves_all_other_units(self):
        window = object.__new__(D.Window)
        seen = []
        def systemctl(command, unit, *args, **kwargs):
            seen.append(unit)
            if unit == P.UNITS[0]:
                raise OSError('readback failed')
            return 'ActiveState=active\nSubState=running\nMainPID=123\n'
        window.H = SimpleNamespace(systemctl=systemctl)
        values = window.service_facts()
        self.assertEqual(seen, P.UNITS)
        self.assertFalse(D.healthy(values))
        self.assertEqual(sum(row.get('ActiveState') == 'active' for row in values.values()), 3)

    def test_bad_pid_or_missing_unit_not_healthy(self):
        values = {name: {'ActiveState': 'active', 'SubState': 'running', 'MainPID': '4'} for name in P.UNITS}
        self.assertTrue(D.healthy(values))
        for pid in ('0', '1', '-5', 'unknown', None):
            values[P.UNITS[0]]['MainPID'] = pid
            self.assertFalse(D.healthy(values))
        values.pop(P.UNITS[0])
        self.assertFalse(D.healthy(values))

    def test_request_fixture_digest_and_no_live_policy_write(self):
        root = self.directory / 'root'
        original = R9 / 'handoff-r9-settlement-20260929/sources' / P.POLICY_DIR
        base = root / P.POLICY_DIR
        shutil.copytree(original, base)
        # Only the descriptor-retargeting shape is under test. This download
        # does not include actual old07 initial-material, so label the stub.
        (base / 'initial-material.json').write_bytes(D.encoded({'FIXTURE_ONLY': True,
            'policy_sha256': 'stub', 'policy_reference': {'path': P.POLICY, 'sha256': 'stub'}}))
        window = object.__new__(D.Window)
        window.run = self.directory / 'run'
        window.run.mkdir()
        window.journal = D.Journal(window.run)
        pins = {str(p): D.sha(p) for p in base.rglob('*') if p.is_file()}
        with patch.multiple(P, ROOT=root, TARGET=R9 / 'versioned-integration-r2'):
            window.prepare_fixture()
        fixture = window.run / 'request-fixture'
        policy = json.loads((fixture / 'policy.json').read_bytes())
        descriptor = json.loads((fixture / 'initial-material.json').read_bytes())
        actual_digest = hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(actual_digest, descriptor['policy_sha256'])
        self.assertEqual(descriptor['policy_reference']['sha256'], D.sha(fixture / 'policy.json'))
        self.assertFalse((root / P.PROBE_DIR).exists())
        self.assertEqual(pins, {path: D.sha(Path(path)) for path in pins})

    def test_real_present_finite_probe_errors_and_pure_bounds_not_authority(self):
        # Unreviewed current bytes only test this probe's interface assumptions.
        # They are NOT frozen/approved by this check or the wrapper manifest.
        root = self.directory / 'root'
        shutil.copytree(R9 / 'hub-versioned-source/snapshot/10_scripts', root / '10_scripts')
        for path in {*P.REPLACEMENTS, *P.ADDITIONS}:
            shutil.copyfile(D.candidate_source(path, R9 / 'versioned-integration-r2',
                                             R9 / 'allocation-integration-r1'), root / path)
        (root / P.PROBE_DIR).mkdir(parents=True)
        policy_path = R9 / 'handoff-r9-settlement-20260929/sources' / P.POLICY
        policy = json.loads(policy_path.read_bytes())
        policy['policy_id'] = P.PROBE_ID
        policy.pop('operational_allocation', None)
        previous = set(sys.modules)
        try:
            with patch.object(sys, 'path', [str(root / '10_scripts'), *sys.path]), patch.dict(os.environ, {'QF_ROOT': str(root)}), patch.object(P, 'ROOT', root):
                supply = importlib.import_module('research_development_supply')
                versions = importlib.import_module('research_supply_versions')
                report = B.finite_checks(supply, versions, policy)
                self.assertEqual(report['positive_signature_or_registration'], 'NOT_TESTED_NOT_PERFORMED')
                self.assertEqual(len(report['source_pins']), 17)
        finally:
            for name in set(sys.modules) - previous:
                module = sys.modules[name]
                if str(getattr(module, '__file__', '')).startswith(str(root)):
                    del sys.modules[name]

    def test_exact_final_seven_no_bulk_dependencies(self):
        refs = {**P.REPLACEMENTS, **P.ADDITIONS}
        self.assertEqual(set(refs), set(P.REPLACEMENTS) | set(P.ADDITIONS))
        self.assertEqual((len(P.REPLACEMENTS), len(P.ADDITIONS)), (4, 3))
        self.assertEqual(refs[P.SUPPLY], 'ea400864e6bc4c54b710fd94f7fb33f73f0f5b796c2e654160f2f419a4b69aca')
        self.assertNotEqual(refs[P.SUPPLY], P.R2_NEW)

    def test_pending_manifest_cannot_apply_even_with_correct_pin(self):
        manifest = HERE / 'candidate-manifest.pending.json'
        with self.assertRaisesRegex(RuntimeError, 'final_candidate_review_pending_no_deploy'):
            D.load_release(manifest, D.sha(manifest), production=True)

    def test_production_requires_explicit_manifest_digest(self):
        with self.assertRaisesRegex(RuntimeError, 'explicit_manifest_sha256'):
            D.load_release(HERE / 'candidate-manifest.pending.json', production=True)

    def test_manifest_cannot_extend_named_file_scope(self):
        value = json.loads((HERE / 'candidate-manifest.pending.json').read_bytes())
        value['replacements']['10_scripts/other.py'] = '0' * 64
        path = self.directory / 'foreign-scope.json'
        path.write_bytes(D.encoded(value))
        with self.assertRaisesRegex(RuntimeError, 'release_exact_seven_only'):
            D.load_release(path)

    def test_mixed_four_file_crash_recovery_at_every_boundary(self):
        paths = list(P.REPLACEMENTS)
        before = {p: D.digest(('old:' + p).encode()) for p in paths}
        after = {p: D.digest(('new:' + p).encode()) for p in paths}
        for count in range(5):
            with self.subTest(completed_exchanges=count):
                root = self.directory / str(count)
                (root / '10_scripts').mkdir(parents=True)
                run = root / 'run'
                run.mkdir()
                for i, path in enumerate(paths):
                    (root / path).write_bytes((('new:' if i < count else 'old:') + path).encode())
                    D.stage_path(run, path).write_bytes((('old:' if i < count else 'new:') + path).encode())
                calls = []
                def exchange(root, run, path, atomic, state, registry_pin):
                    calls.append(path)
                    live, staged = root / path, D.stage_path(run, path)
                    a, b = live.read_bytes(), staged.read_bytes()
                    live.write_bytes(b); staged.write_bytes(a)
                with patch.multiple(P, BEFORE=before, REPLACEMENTS=after), patch.object(D, 'exchange_named', side_effect=exchange):
                    D.recover_set(root, run, None, 'unused')
                    self.assertTrue(all(s == 'old' for s in D.inspect_code_set(root, run).values()))
                self.assertEqual(calls, list(reversed(paths[:count])))
                self.assertTrue(all((root / p).read_bytes() == ('old:' + p).encode() for p in paths))

    def test_unknown_member_blocks_entire_recovery_before_first_exchange(self):
        paths = list(P.REPLACEMENTS)
        (self.directory / '10_scripts').mkdir()
        before, after = {}, {}
        for path in paths:
            old, new = ('old:' + path).encode(), ('new:' + path).encode()
            before[path], after[path] = D.digest(old), D.digest(new)
            (self.directory / path).write_bytes(new)
            D.stage_path(self.directory, path).write_bytes(old)
        (self.directory / paths[-1]).write_bytes(b'foreign')
        with patch.multiple(P, BEFORE=before, REPLACEMENTS=after), patch.object(D, 'exchange_named') as exchange:
            with self.assertRaisesRegex(RuntimeError, 'unknown_live'):
                D.recover_set(self.directory, self.directory, None, 'unused')
            exchange.assert_not_called()
        self.assertEqual((self.directory / paths[0]).read_bytes(), ('new:' + paths[0]).encode())

    def test_probe_does_not_run_historical_replay_or_observer(self):
        import ast
        tree = ast.parse((HERE / 'probe_current.py').read_text())
        calls = {ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
        self.assertNotIn('replay.main', calls)
        self.assertNotIn('replay.replay_in_view', calls)
        self.assertNotIn('supply.observer_candidate', calls)
        self.assertNotIn('supply.received_proposal', calls)
        self.assertIn('interface.build_request', calls)
        self.assertIn('versions.terminal_if_current', calls)

    def test_bwrap_current_sources_readonly_no_custody_overlay(self):
        root = self.directory / 'root'
        (root / '10_scripts').mkdir(parents=True)
        (root / P.SUPPLY).write_bytes(b'old')
        window = SimpleNamespace(sources={P.SUPPLY: P.OLD}, run=self.directory)
        with patch.object(P, 'ROOT', root), patch.object(os, 'readlink', return_value='ns:host'):
            command = D.sandbox_command(window, 'old')
        for flag in ('--ro-bind', '--unshare-net', '--unshare-pid', '--remount-ro', '--cap-drop'):
            self.assertIn(flag, command)
        self.assertNotIn('--bind', command)
        self.assertNotIn(str(root / P.CUSTODY / '10_scripts'), command)
        self.assertIn(str(root / P.SUPPLY), command)

    def test_all_readonly_rejections_are_exact_not_any_exception(self):
        def wrong():
            raise ValueError('wrong')
        with self.assertRaisesRegex(RuntimeError, 'unexpected_rejection'):
            B.rejected(wrong, ValueError, 'right')
        with self.assertRaisesRegex(RuntimeError, 'expected_rejection_missing'):
            B.rejected(lambda: None, ValueError, 'right')


if __name__ == '__main__':
    RUN = Path(tempfile.mkdtemp(prefix='offline-tests-', dir=HERE))
    files = list((R9 / 'versioned-integration-r2/10_scripts').glob('*.py'))
    files += [R9 / 'run_versioned_probe_r9_r3.py', R9.parent / 'site_window_checked.py',
              R9.parent / 'governance-final-r4/governance_window.py']
    protected = {str(path): D.sha(path) for path in files}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    unchanged = protected == {str(path): D.sha(path) for path in files}
    report = {'status': 'LOCAL_TESTS_PASSED_NOT_PRODUCTION_ACCEPTANCE' if result.wasSuccessful() and unchanged else 'LOCAL_TESTS_FAILED',
              'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'skipped': [(str(test), reason) for test, reason in result.skipped],
              'host_platform': sys.platform, 'protected_sources_unchanged': unchanged,
              'audit': COUNTERS, 'hub_calls': 0, 'real_systemd_bwrap_production_run': 'NOT_TESTED',
              'details': stream.getvalue()}
    D.create(RUN / 'results.json', D.encoded(report))
    D.create(RUN / 'raw-output.txt', stream.getvalue().encode())
    print(stream.getvalue())
    print(json.dumps({'report': str(RUN / 'results.json'), **{k: v for k, v in report.items() if k != 'details'}}, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)
