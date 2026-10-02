"""Real atomic-write/lock and functional rollback, entirely in a temporary root."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'runtime/hub'))
spec = importlib.util.spec_from_file_location('deploy_r72', REPO / 'scripts/deploy_r72_notice_fix.py')
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)

class Deployment(unittest.TestCase):
    def test_apply_replay_and_functional_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            state = root / 'state'; state.mkdir()
            candidate = root / '07_installers/r72'; candidate.mkdir(parents=True)
            report = root / '04_reports/r72'
            target = root / '10_scripts/example.py'; target.parent.mkdir()
            old = b'value = 1\n'; new = b'value = 2\n'
            target.write_bytes(old); target.chmod(0o640)
            (candidate / 'example.py').write_bytes(new)
            files = {'example.py': ('10_scripts/example.py', deployment.digest(old), deployment.digest(new))}
            with patch.object(deployment, 'ROOT', root), patch.object(deployment, 'STATE', state), \
                    patch.object(deployment, 'FILES', files):
                applied = deployment.run(candidate, report)
                namespace = {}; exec(target.read_bytes(), namespace)
                self.assertEqual(namespace['value'], 2)
                self.assertEqual(target.stat().st_mode & 0o777, 0o640)
                first = (report / 'deployment.json').read_bytes()
                self.assertEqual(deployment.run(candidate, report)['status'], 'DEDUP_NOOP')
                self.assertEqual((report / 'deployment.json').read_bytes(), first)
                deployment.run(candidate, report, rollback=True)
                namespace = {}; exec(target.read_bytes(), namespace)
                self.assertEqual(namespace['value'], 1)
                self.assertEqual(target.read_bytes(), old)
                self.assertEqual(applied['changes'][0]['before'], deployment.digest(old))

    def test_preimage_drift_and_busy_lock_do_not_modify(self):
        from qf_knowledge_publication.publisher import writer
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); state = root / 'state'; state.mkdir()
            candidate = root / '07_installers/r72'; candidate.mkdir(parents=True)
            target = root / '10_scripts/example.py'; target.parent.mkdir()
            target.write_bytes(b'value = 3\n'); (candidate / 'example.py').write_bytes(b'value = 2\n')
            with patch.object(deployment, 'ROOT', root), patch.object(deployment, 'STATE', state), \
                    patch.object(deployment, 'FILES', {'example.py': ('10_scripts/example.py', 'bad', deployment.digest(b'value = 2\n'))}):
                with self.assertRaisesRegex(ValueError, 'PREIMAGE_CHANGED'):
                    deployment.run(candidate, root / '04_reports/r72')
                with writer(state), self.assertRaisesRegex(Exception, 'WRITER_BUSY'):
                    deployment.run(candidate, root / '04_reports/r72')
            self.assertEqual(target.read_bytes(), b'value = 3\n')

    def test_reviewed_candidate_mutation_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); state = root / 'state'; state.mkdir()
            candidate = root / '07_installers/r72'; candidate.mkdir(parents=True)
            target = root / '10_scripts/example.py'; target.parent.mkdir()
            old = b'value = 1\n'; target.write_bytes(old)
            (candidate / 'example.py').write_bytes(b'value = 999\n')
            files = {'example.py': ('10_scripts/example.py', deployment.digest(old), deployment.digest(b'value = 2\n'))}
            with patch.object(deployment, 'ROOT', root), patch.object(deployment, 'STATE', state), \
                    patch.object(deployment, 'FILES', files):
                with self.assertRaisesRegex(ValueError, 'REVIEWED_CANDIDATE_MISMATCH'):
                    deployment.run(candidate, root / '04_reports/r72')
            self.assertEqual(target.read_bytes(), old)

if __name__ == '__main__':
    unittest.main()
