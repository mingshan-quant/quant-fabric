"""Only the actual timezone dependency delta, in disposable local roots."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

BASE = Path(__file__).resolve().parent
PARENT = BASE.parent/'worker-d-io-deployment-preparation/bootstrap-binding-delta'
OLD = PARENT/'prepared/local-worker-client_windows_v1.1.23.164.zip'
NEW = BASE/'prepared/local-worker-client_windows_v1.1.23.165.zip'
RECORDS = []


class TestTimezone(unittest.TestCase):
    def run_case(self, mode):
        scratch = BASE/'test-work'
        scratch.mkdir(exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=scratch) as temp:
                root = Path(temp)
                with zipfile.ZipFile(OLD if mode == 'old' else NEW) as archive:
                    for name in archive.namelist():
                        if name.startswith('qf_d_storage/'):
                            target = root/name
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(archive.read(name))
                wheel = root/'qf_d_storage/tzdata-2026.4-py2.py3-none-any.whl'
                if mode in ('missing', 'normal_preferred'):
                    wheel.unlink()
                elif mode == 'corrupt':
                    data = bytearray(wheel.read_bytes()); data[20] ^= 1; wheel.write_bytes(data)
                elif mode in ('symlink', 'hardlink'):
                    other = root/'original-wheel'; wheel.rename(other)
                    if mode == 'symlink': wheel.symlink_to(other)
                    else: os.link(other, wheel)
                elif mode == 'v2_tamper':
                    target = root/'qf_d_storage/storage_v2.py'
                    target.write_bytes(target.read_bytes()+b'\n# simulated byte drift\n')
                run = subprocess.run([sys.executable, '-I', '-S', '-B', str(BASE/'probe_no_tzpath.py'),
                                      str(root), mode], capture_output=True, timeout=10)
                RECORDS.append({'case': mode, 'exit_code': run.returncode,
                                'stdout': run.stdout.decode(), 'stderr': run.stderr.decode()})
                self.assertEqual(run.returncode, 0, run.stderr.decode())
        finally:
            scratch.rmdir()

    def test_old164_reproduces_no_tzdata_failure(self): self.run_case('old')
    def test_new165_import_history_and06_boundary(self): self.run_case('new')
    def test_missing_wheel_no_utc_fallback(self): self.run_case('missing')
    def test_corrupt_wheel_rejected(self): self.run_case('corrupt')
    def test_symlink_rejected(self): self.run_case('symlink')
    def test_hardlink_rejected(self): self.run_case('hardlink')
    def test_original_v2_hash_pin_still_enforced(self): self.run_case('v2_tamper')
    def test_normal_zoneinfo_preserved(self): self.run_case('normal_preferred')

    def test_package_minimality_and_fixed_policy(self):
        with zipfile.ZipFile(OLD) as old, zipfile.ZipFile(NEW) as new:
            changed = sorted(name for name in old.namelist() if old.read(name) != new.read(name))
            self.assertEqual(changed, ['local_worker_client.py', 'qf_d_readonly_bootstrap.py',
                'qf_d_storage/consumer.py', 'qf_d_storage/storage_v2.py'])
            before = old.read('local_worker_client.py')
            self.assertEqual(new.read('local_worker_client.py'), before.replace(b'VERSION = "1.1.23.164"', b'VERSION = "1.1.23.165"'))
            a = ast.parse(old.read('qf_d_storage/storage_v2.py'))
            b = ast.parse(new.read('qf_d_storage/storage_v2.py'))
            functions = lambda tree: [ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)]
            self.assertEqual(functions(a), functions(b))
            self.assertEqual(len(new.namelist()), 88)

    def test_manifest_closure_and_license(self):
        manifest = json.loads((BASE/'prepared/local-worker-client_windows_v1.1.23.165_manifest.json').read_bytes())
        with zipfile.ZipFile(NEW) as archive:
            self.assertLessEqual(len(manifest['files']), 256)
            for row in manifest['files']:
                raw = archive.read(row['path'])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row['sha256'])
                self.assertEqual(len(raw), row['size_bytes'])
            self.assertIn(b'Apache-2.0', archive.read('qf_d_storage/THIRD_PARTY_TZDATA.txt'))
        with zipfile.ZipFile(BASE/'sources/tzdata-2026.4-py2.py3-none-any.whl') as wheel:
            self.assertTrue(wheel.read('tzdata-2026.4.dist-info/licenses/LICENSE'))
            self.assertTrue(wheel.read('tzdata-2026.4.dist-info/licenses/licenses/LICENSE_APACHE'))


if __name__ == '__main__':
    program = unittest.main(verbosity=2, exit=False)
    print(json.dumps({'isolated_cases': RECORDS}))
    raise SystemExit(0 if program.result.wasSuccessful() else 1)
