"""Local-only inverse CAS materialization and isolated behavioral proof.

No context import, SSH, staging, production operation or scheduler modification.
Use the existing receipt-safe helper with an explicit reverse plan and mode apply.
The rollback stage is separate: its helper preimage must retain candidate bytes,
not collide with the forward deployment's original-byte preimage directory.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import resource
import shutil
import signal
import sys
import tempfile
import unittest
from unittest import mock

D = Path(__file__).resolve().parent
B = D.parent
N = B.parent
R = Path('/opt/quant-fabric')
STAGE = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/live-preflight-20260913/report/deployment/rollback-stage'
HELPER = N.parent/'research-operating-20260913/deployment-recovery/deploy_hub_delta.py'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def publish(path, data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode()
    if path.exists():
        assert path.read_bytes() == raw, 'existing artifact conflict'
    else:
        with path.open('xb') as handle:
            handle.write(raw)


def materialize():
    manifest = json.loads((B/'integration-manifest.json').read_bytes())
    files = []
    for row in manifest['files']:
        target = str(Path(row['production_path']).relative_to(R))
        assert target in {'10_scripts/'+n+'.py' for n in
                          ('reporting_snapshot','reporting_dimensions','operating_report')}
        assert sha(B/row['preimage']) == row['before_sha256']
        assert sha(B/row['candidate']) == row['after_sha256']
        source = Path('sources')/target
        local = D/'rollback-stage'/source
        local.parent.mkdir(parents=True, exist_ok=True)
        if local.exists():
            assert sha(local) == row['before_sha256']
        else:
            shutil.copyfile(B/row['preimage'], local)
        files.append({'target': target, 'source': str(source),
                      'before_sha256': row['after_sha256'], 'after_sha256': row['before_sha256']})
    assert len(files) == 3 and len({r['target'] for r in files}) == 3
    today = 'qf-daily-20260913-bj0600'
    plan = {'batch': 'report-three-bundle-compatible-inverse-20260913',
        'root_pointer_sha256': sha(N/'originals/current_root_package.json'),
        'existing_locks': ['/run/lock/quant-fabric-daily-report-v6.lock',
            '/run/lock/quant-fabric-canonical-control-cycle.lock',
            str(R/'14_ledgers/.owner_attention_delivery.lock'),
            str(R/'04_reports/operating_daily'/today/'generation.lock'),
            str(R/'04_reports/operating_daily'/today/'delivery.lock')],
        'files': files, 'intended_mode': 'apply', 'direction': 'CANDIDATE_TO_TESTED_PREIMAGE',
        'qualified_stage_root': str(STAGE),
        'source_resolution': '<qualified_stage_root>/<files.source>',
        'lock_date_bjt': '2026-09-13', 'requires_requalification_on_date_or_root_or_source_drift': True,
        'preserve_all_sealed_reports': True, 'compatible_with_candidate_seals': True,
        'compatibility_proof': 'report/verification/20260913T142615977988Z/raw-tests.log',
        'helper_sha256': sha(HELPER)}
    publish(D/'inverse-plan.json', plan)
    return plan


class InverseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=D)
        self.home = Path(self.tmp.name)
        self.root, self.stage = self.home/'root', self.home/'stage'
        self.stage.mkdir()
        with T.bundle() as b:
            T.fixture(self.root, b.s)
        shutil.copyfile(N/'originals/current_root_package.json', self.root/'00_root_seed/current_root_package.json')
        for row in PLAN['files']:
            shutil.copyfile(B/'candidate'/row['target'], self.root/row['target'])
            p = self.stage/row['source']; p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(D/'rollback-stage'/row['source'], p)
        self.locks = [self.home/('existing-lock-'+str(i)) for i in range(5)]
        for p in self.locks:
            p.touch()
        self.plan = dict(PLAN, existing_locks=[str(p) for p in self.locks], qualified_stage_root=str(self.stage))

    def tearDown(self):
        self.tmp.cleanup()

    def assert_hashes(self, column):
        for row in PLAN['files']:
            self.assertEqual(sha(self.root/row['target']), row[column])

    def test_inverse_apply_reads_candidate_seal_and_preserves_all_sealed_bytes(self):
        with T.bundle(str(self.root)) as b:
            report = b.r.generate(self.root, end=T.END, now=T.END+T.timedelta(seconds=16),
                                 collector=lambda root, **kw: T.snapshot(b, root))
            folder = b.r.directory(self.root, T.END)
        sealed = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        with self.assertRaises(AssertionError):
            H.apply(self.root, self.stage, self.plan, 'restore-before-first-new-seal')
        H.apply(self.root, self.stage, self.plan, 'dry-run')
        self.assert_hashes('before_sha256')
        H.apply(self.root, self.stage, self.plan, 'apply')
        self.assert_hashes('after_sha256')
        with T.bundle(str(self.root)) as b:
            self.assertEqual(b.r.read_ready(folder, T.END)[0], report)
            rows, source = b.s.read_canonical(self.root, T.END)
            self.assertEqual(source['status'], 'READ')
        self.assertEqual(sealed, {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()})
        for row in PLAN['files']:
            self.assertEqual(sha(self.stage/'preimage'/row['target']), row['before_sha256'])

    def test_any_live_cas_conflict_refuses_before_any_bundle_write(self):
        p = self.root/PLAN['files'][1]['target']
        p.write_bytes(p.read_bytes()+b'\n# isolated foreign write\n')
        before = {r['target']: sha(self.root/r['target']) for r in PLAN['files']}
        with self.assertRaises(AssertionError):
            H.apply(self.root, self.stage, self.plan, 'apply')
        self.assertEqual(before, {r['target']: sha(self.root/r['target']) for r in PLAN['files']})

    def test_existing_busy_lock_refuses_entire_bundle(self):
        with self.locks[2].open('r') as lock:
            H.fcntl.flock(lock, H.fcntl.LOCK_EX|H.fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                H.apply(self.root, self.stage, self.plan, 'apply')
        self.assert_hashes('before_sha256')

    def test_mid_bundle_failure_recovers_candidate_exactly(self):
        atomic = H.atomic
        count = [0]
        def failing(*args):
            count[0] += 1
            if count[0] == 2:
                raise OSError('isolated second replace failure')
            return atomic(*args)
        with mock.patch.object(H, 'atomic', side_effect=failing):
            with self.assertRaises(OSError):
                H.apply(self.root, self.stage, self.plan, 'apply')
        self.assert_hashes('before_sha256')
        self.assertFalse((self.stage/(self.plan['batch']+'-apply-receipt.json')).exists())


def main():
    global PLAN, H, T
    resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024, 16*1024*1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    signal.signal(signal.SIGALRM, lambda *args: (_ for _ in ()).throw(TimeoutError('LOCAL_TEST_WALL_LIMIT')))
    signal.alarm(35)
    PLAN = materialize()
    H = module('existing_report_inverse_CAS', HELPER)
    T = module('existing_report_behavior_fixtures', B/'tests/test_report_closure.py')
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InverseTests))
    signal.alarm(0)
    log = D/'inverse-tests.log'
    with log.open('x') as handle:
        handle.write(output.getvalue())
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'pass': result.wasSuccessful(), 'raw_tests_sha256': sha(log), 'plan_sha256': sha(D/'inverse-plan.json'),
        'helper_source': str(HELPER), 'helper_sha256': sha(HELPER),
        'single_process': True, 'production_writes': False, 'remote_execution': False,
        'test_kind': 'ACTUAL_HELPER_EXPLICIT_INVERSE_APPLY_SYNTHETIC_SEAL_BEHAVIOR',
        'limits': {'cpu_seconds':25, 'wall_seconds':35, 'file_size_bytes':16777216, 'file_descriptors':128},
        'peak_rss_bytes': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024)}
    publish(D/'inverse-tests.json', receipt)
    print(output.getvalue(), end='')
    print(json.dumps(receipt))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
