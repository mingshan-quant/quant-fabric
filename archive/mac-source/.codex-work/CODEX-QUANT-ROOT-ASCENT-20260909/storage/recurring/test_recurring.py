#!/usr/bin/env python3
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import cache_maintenance as cm
import capacity_sampling as cs


def load_entry():
    spec = importlib.util.spec_from_file_location('weekly_entry', HERE / 'maintenance_retention_v2.proposed.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def proof(path, previous=None, root=None):
    return {'safe': True, 'proof_id': 'fixture-proof', 'control_generation': 'fixture-generation',
            'target': str(path), 'status': 'SAFE_TO_MUTATE'}


@contextlib.contextmanager
def lock(*args):
    yield types.SimpleNamespace(poll=lambda: None)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.patcher = patch.object(cm, 'CACHE', self.cache)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.repo = self.cache / 'alinux3-os-0123456789abcdef'
        self.data = self.repo / 'repodata'
        self.data.mkdir(parents=True)
        self.source = self.data / 'primary.xml.gz'
        self.source.write_bytes(b'synthetic source whose hash is checked, not parsed as market data')
        self.index = self.data / 'repomd.xml'
        self.index.write_text('<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
                              '<location href="repodata/primary.xml.gz"/><checksum type="sha256">' +
                              hashlib.sha256(self.source.read_bytes()).hexdigest() + '</checksum></data></repomd>')
        self.target = self.cache / 'alinux3-os.solv'
        self.target.write_bytes(b'synthetic dnf derivative')
        os.utime(self.target, (time.time() - cm.MIN_AGE - 5,) * 2)

    def manifest(self):
        return cm.plan(self.root, proof_fn=proof)

    def policy(self):
        return {'schema': 'weekly-cache-policy-v1', 'enabled': True, 'approved_by_role': 'Main',
                'identity': cm.IDENTITY, 'cache_classes': list(cm.CLASSES),
                'approved_unix': time.time() - 5, 'expires_unix': time.time() + 3600,
                'engine_sha256': hashlib.sha256(Path(cm.__file__).read_bytes()).hexdigest(),
                'recovery_reviewed': True, 'audit_cache_release': True}

    def mutate(self, item=None, proof_fn=proof, hook=None):
        item = item or self.manifest()['items'][0]
        self.quarantine = self.cache / '.qf-retention-fixture'
        self.quarantine.mkdir(exist_ok=True)
        self.receipt_path = self.root / 'fixture.receipt.jsonl'
        with self.receipt_path.open('a') as receipt:
            return cm.mutate_item(item, receipt, self.quarantine, self.root, cm.Budget(), proof_fn, hook)

    def test_precise_source_backed_class(self):
        result = self.manifest()
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['cache_class'], 'DNF_SOLV')
        self.assertEqual(len(result['items'][0]['sources']), 2)

    def test_logs_xml_packages_databases_vpn_never_eligible(self):
        for name in ('packages.db', 'repomd.xml', 'journal.log', 'x-ui.db', 'pkg.rpm', 'UNKNOWN.solv'):
            candidate = self.cache / name
            candidate.write_bytes(b'preserve')
            self.assertIsNone(cm.cache_class(candidate))
        self.assertEqual(len(self.manifest()['items']), 1)

    def test_directory_age_cannot_release_content(self):
        os.utime(self.cache, (1, 1))
        os.utime(self.target, None)
        self.assertEqual(self.manifest()['items'], [])

    def test_checksum_mismatch_preserved(self):
        self.source.write_bytes(b'corrupt')
        self.assertEqual(self.manifest()['items'], [])
        self.assertTrue(self.target.exists())

    def test_missing_source_preserved(self):
        self.source.unlink()
        self.assertEqual(self.manifest()['items'], [])

    def test_ambiguous_repo_preserved(self):
        (self.cache / 'alinux3-os-fedcba9876543210').mkdir()
        self.assertEqual(self.manifest()['items'], [])

    def test_source_path_escape_preserved(self):
        self.index.write_text(self.index.read_text().replace('repodata/primary.xml.gz', '../outside.gz'))
        self.assertEqual(self.manifest()['items'], [])

    def test_symlink_candidate_preserved(self):
        self.target.unlink()
        self.target.symlink_to(self.source)
        self.assertEqual(self.manifest()['items'], [])

    def test_hardlink_candidate_preserved(self):
        os.link(self.target, self.cache / 'other')
        self.assertEqual(self.manifest()['items'], [])

    def test_unknown_consumer_preserved(self):
        result = cm.plan(self.root, proof_fn=lambda *a, **k: {'safe': False, 'unknown_count': 1})
        self.assertEqual(result['items'], [])

    def test_success_preimage_receipt_before_unlink(self):
        self.assertGreater(self.mutate(), 0)
        self.assertFalse(self.target.exists())
        events = [json.loads(x) for x in self.receipt_path.read_text().splitlines()]
        self.assertEqual([e['event'] for e in events], ['PRE_DELETE', 'CLAIM_VERIFIED', 'DELETED'])
        self.assertTrue(self.source.exists())
        self.assertTrue(self.index.exists())

    def test_drift_rejected_before_claim(self):
        item = self.manifest()['items'][0]
        self.target.write_bytes(b'replaced')
        with self.assertRaisesRegex(RuntimeError, 'target_drift'):
            self.mutate(item)
        self.assertTrue(self.target.exists())

    def test_source_drift_rejected_before_claim(self):
        item = self.manifest()['items'][0]
        self.source.write_bytes(b'source replaced')
        with self.assertRaisesRegex(RuntimeError, 'recovery_source_drift'):
            self.mutate(item)
        self.assertTrue(self.target.exists())

    def test_control_generation_race_blocks(self):
        with self.assertRaisesRegex(RuntimeError, 'revalidation_blocked'):
            self.mutate(proof_fn=lambda *a, **k: {'safe': False, 'control_unchanged': False})
        self.assertTrue(self.target.exists())

    def test_last_moment_replacement_restored_without_delete(self):
        def replace(path):
            other = self.root / 'replacement'
            other.write_bytes(b'new replacement must survive')
            os.replace(other, path)
        with self.assertRaisesRegex(RuntimeError, 'atomic_claim_identity_race'):
            self.mutate(hook=replace)
        self.assertEqual(self.target.read_bytes(), b'new replacement must survive')

    def test_last_moment_symlink_never_deletes_referent(self):
        def replace(path):
            path.unlink()
            path.symlink_to(self.source)
        with self.assertRaises(RuntimeError):
            self.mutate(hook=replace)
        self.assertTrue(self.source.exists())
        self.assertTrue(any(p.is_symlink() for p in self.quarantine.iterdir()))

    def test_consumer_appears_after_claim_restores(self):
        def late(path, **kw):
            return {'safe': '.qf-retention-' not in str(path)}
        original = self.target.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'claimed_file_has_consumer'):
            self.mutate(proof_fn=late)
        self.assertEqual(self.target.read_bytes(), original)

    def test_receipt_failure_before_mutation(self):
        with patch.object(cm, 'append_event', side_effect=OSError('full disk')):
            with self.assertRaises(OSError):
                self.mutate()
        self.assertTrue(self.target.exists())

    def test_restore_never_overwrites_concurrent_file(self):
        claim = self.cache / 'claim'
        claim.write_bytes(b'old')
        original = self.target.read_bytes()
        with self.assertRaises(FileExistsError):
            cm.restore_claim(claim, self.target, hashlib.sha256(b'old').hexdigest(), cm.Budget())
        self.assertEqual(self.target.read_bytes(), original)
        self.assertTrue(claim.exists())

    def test_restore_exact_hash(self):
        claim = self.cache / 'claim'
        original = self.target.read_bytes()
        os.rename(self.target, claim)
        cm.restore_claim(claim, self.target, hashlib.sha256(original).hexdigest(), cm.Budget())
        self.assertEqual(self.target.read_bytes(), original)
        self.assertFalse(claim.exists())

    def test_restore_wrong_hash_preserved(self):
        claim = self.cache / 'claim'
        os.rename(self.target, claim)
        with self.assertRaisesRegex(RuntimeError, 'hash_mismatch'):
            cm.restore_claim(claim, self.target, '0' * 64, cm.Budget())
        self.assertTrue(claim.exists())

    def test_main_is_sufficient_approval(self):
        cm.authorized(self.policy())

    def test_expiry_code_scope_and_class_fail_closed(self):
        for key, bad in (('expires_unix', 1), ('engine_sha256', '0' * 64),
                         ('cache_classes', ['CACHE']), ('approved_by_role', 'Scheduler')):
            policy = self.policy()
            policy[key] = bad
            with self.assertRaises(RuntimeError):
                cm.authorized(policy)

    def test_repeat_cycle_noop_and_no_second_scheduler(self):
        shared = types.SimpleNamespace(mutation_lock=lock)
        with patch.dict(sys.modules, pre_mutation_consumer_proof=shared), patch.object(cm, 'identity', return_value=cm.IDENTITY), patch.object(cm, 'producer_lock', lock):
            first = cm.run_cycle(self.policy(), self.root, proof)
            second = cm.run_cycle(self.policy(), self.root, proof)
        self.assertEqual(first['status'], 'COMPLETE')
        self.assertEqual(second['status'], 'NOOP_INTERVAL')
        self.assertEqual(len(list((self.root / '04_reports/maintenance_retention_v2').glob('*.receipt.jsonl'))), 1)

    def test_stale_quarantine_blocks_new_cycle(self):
        (self.cache / '.qf-retention-stale').mkdir()
        with patch.dict(sys.modules, pre_mutation_consumer_proof=types.SimpleNamespace(mutation_lock=lock)), patch.object(cm, 'identity', return_value=cm.IDENTITY):
            with self.assertRaisesRegex(RuntimeError, 'requires_restore_review'):
                cm.run_cycle(self.policy(), self.root, proof)

    def test_exact_manifest_changes_block_all_mutation(self):
        reviewed = self.manifest()
        reviewed['identity'] = cm.IDENTITY
        self.target.write_bytes(b'changed after main review')
        with patch.dict(sys.modules, pre_mutation_consumer_proof=types.SimpleNamespace(mutation_lock=lock)), patch.object(cm, 'identity', return_value=cm.IDENTITY), patch.object(cm, 'producer_lock', lock):
            with self.assertRaisesRegex(RuntimeError, 'reviewed_manifest_drift'):
                cm.run_cycle(self.policy(), self.root, proof, reviewed)
        self.assertTrue(self.target.exists())

    def test_exact_manifest_subset_executes(self):
        reviewed = self.manifest()
        reviewed['identity'] = cm.IDENTITY
        with patch.dict(sys.modules, pre_mutation_consumer_proof=types.SimpleNamespace(mutation_lock=lock)), patch.object(cm, 'identity', return_value=cm.IDENTITY), patch.object(cm, 'producer_lock', lock):
            result = cm.run_cycle(self.policy(), self.root, proof, reviewed)
        self.assertGreater(result['allocated_candidate_bytes_removed'], 0)

    def test_receipt_driven_crash_restore_is_idempotent(self):
        item = self.manifest()['items'][0]
        run_id = 'a' * 32
        directory = self.root / '04_reports/maintenance_retention_v2'
        directory.mkdir(parents=True)
        quarantine = self.cache / ('.qf-retention-' + run_id)
        quarantine.mkdir()
        claim = quarantine / (item['id'] + '.claimed')
        os.rename(self.target, claim)
        receipt = directory / (run_id + '.receipt.jsonl')
        receipt.write_text(json.dumps({'event': 'PRE_DELETE', 'item': item, 'claim': str(claim)}) + '\n')
        with patch.dict(sys.modules, pre_mutation_consumer_proof=types.SimpleNamespace(mutation_lock=lock)), patch.object(cm, 'identity', return_value=cm.IDENTITY), patch.object(cm, 'producer_lock', lock):
            first = cm.restore_receipt(receipt, self.policy(), self.root, proof)
            second = cm.restore_receipt(receipt, self.policy(), self.root, proof)
        self.assertEqual(first['paths'], [str(self.target)])
        self.assertEqual(second['paths'], [])
        self.assertTrue(self.target.exists())

    def test_native_lock_failure_preserves_all_cache(self):
        with patch.dict(sys.modules, pre_mutation_consumer_proof=types.SimpleNamespace(mutation_lock=lock)), patch.object(cm, 'identity', return_value=cm.IDENTITY), patch.object(cm, 'producer_lock', side_effect=RuntimeError('native lock held')):
            with self.assertRaisesRegex(RuntimeError, 'native lock held'):
                cm.run_cycle(self.policy(), self.root, proof)
        self.assertTrue(self.target.exists())

    def test_hash_work_budget(self):
        budget = cm.Budget()
        with self.assertRaisesRegex(RuntimeError, 'bounded_work_exhausted'):
            budget.check(cm.MAX_HASH_BYTES + 1)

    def test_timeout_reaps_descendants_holding_pipes(self):
        code = 'import subprocess,sys; subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"])'
        started = time.monotonic()
        with patch.object(cm, 'PROOF_CODE', code), patch.object(cm, 'PROOF_TIMEOUT', 0.1):
            with self.assertRaises(subprocess.TimeoutExpired):
                cm.freshproof(self.target, root=self.root)
        self.assertLess(time.monotonic() - started, 4)

    def test_no_args_weekly_calls_automatic_engine(self):
        module = load_entry()
        policy = self.root / '09_configs/weekly_cache_retention_policy.json'
        policy.parent.mkdir(parents=True)
        policy.write_text(json.dumps(self.policy()))
        with patch.object(module, 'ROOT', self.root), patch.object(module, 'identity'), patch.object(module, 'observer_hook', return_value={}), patch.object(module, 'run_cycle', return_value={'status': 'COMPLETE'}) as run, patch.object(sys, 'argv', ['retention']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(module.main(), 0)
            run.assert_called_once()

    def test_explicit_audit_has_no_writes(self):
        module = load_entry()
        with patch.object(module, 'ROOT', self.root), patch.object(module, 'identity'), patch.object(module, 'observer_hook', return_value={}) as observer, patch.object(Path, 'mkdir', side_effect=AssertionError('write')), patch.object(sys, 'argv', ['retention', '--mode', 'audit']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(module.main(), 0)
        observer.assert_called_once_with(self.root, persist=False)


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        state = self.root / '09_configs/hermes/state.db'
        state.parent.mkdir(parents=True)
        state.write_bytes(b'fixture-state')
        self.current = {'at': 1000000, 'total_bytes': 100 * 1024**3, 'used_bytes': 50 * 1024**3,
                        'available_bytes': 50 * 1024**3, 'reserved_bytes': 0, 'inodes': 1000000, 'free_inodes': 900000}

    def hook(self, **kw):
        with patch.object(cs, 'sample', return_value=dict(self.current)):
            return cs.observer_hook(self.root, **kw)

    def test_default_unknown_reservation_blocks_expansion(self):
        self.assertIn('pending_recovery_reservation_unknown', self.hook()['admission_blockers'])

    def test_sampling_throttled_and_persisted(self):
        self.hook(pending_bytes=0)
        path = self.root / '04_reports/maintenance_retention_v2/capacity_samples.json'
        old = path.read_bytes()
        self.current['at'] += 20
        self.hook(pending_bytes=0)
        self.assertEqual(path.read_bytes(), old)
        self.current['at'] += 300
        self.hook(pending_bytes=0)
        self.assertEqual(len(json.loads(path.read_text())['samples']), 2)

    def test_corrupt_history_preserved_and_fail_closed(self):
        path = self.root / '04_reports/maintenance_retention_v2/capacity_samples.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'corrupt')
        self.assertFalse(self.hook(pending_bytes=0)['admission_allowed'])
        self.assertEqual(path.read_bytes(), b'corrupt')

    def test_inode_growth_measured(self):
        self.hook(pending_bytes=0)
        self.current['at'] += 3600
        self.current['free_inodes'] -= 100
        result = self.hook(pending_bytes=0)
        self.assertGreater(result['observed_peak_inode_growth_per_second'], 0)
        self.assertGreater(result['conservative_72h_inode_growth_reserve'], 0)

    def test_future_time_or_mount_change_abstains(self):
        self.hook(pending_bytes=0)
        self.current['at'] -= 10
        self.assertFalse(self.hook(pending_bytes=0)['admission_allowed'])

    def test_history_calibrates_after_six_hours(self):
        for i in range(8):
            result = self.hook(pending_bytes=0)
            self.current['at'] += 3600
        self.assertTrue(result['history_calibrated'])
        self.assertTrue(result['admission_allowed'])


class BundleTests(unittest.TestCase):
    def test_both_preimage_patches_apply_to_exact_proposal(self):
        for label, preimage in (('live', 'maintenance_retention_v2.live.py'),
                                ('audit-only-proposal', 'maintenance_retention_v2.proposed.py')):
            with tempfile.TemporaryDirectory(dir=HERE) as tmp:
                root = Path(tmp)
                entry = root / '09_configs/hermes/scripts/maintenance_retention_v2.py'
                entry.parent.mkdir(parents=True)
                (root / '10_scripts').mkdir()
                entry.write_bytes((HERE.parent / preimage).read_bytes())
                result = subprocess.run(['patch', '-p1', '-d', str(root)],
                                        input=(HERE / ('automatic-retention-from-' + label + '.patch')).read_text(),
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(entry.read_bytes(), (HERE / 'maintenance_retention_v2.proposed.py').read_bytes())
                for name in ('cache_maintenance.py', 'capacity_sampling.py'):
                    self.assertEqual((root / '10_scripts' / name).read_bytes(), (HERE / name).read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
