"""Exercise actual old-hash staged replacement and interrupted update resume locally."""
from datetime import datetime, timezone, timedelta
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import update_staged_f3 as u

HERE = Path(__file__).resolve().parent

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.tmp.name)
        self.target = self.root / 'staged'; self.target.mkdir()
        self.payload = self.root / 'payload'; self.payload.mkdir()
        self.old = {n: ('original-' + n).encode() for n in u.OLD}
        self.new = {n: (('original-' if n in ('cgroup_v1.py', 'SOURCE_PINS.json') else 'updated-') + n).encode() for n in u.OLD}
        self.new['DELIVERY_FREEZE.json'] = json.dumps(dict(files={n: dict(bytes=len(v), sha256=u.digest(v)) for n, v in self.new.items() if n != 'DELIVERY_FREEZE.json'})).encode()
        for n in u.OLD:
            u.write_new(self.target / n, self.old[n]); u.write_new(self.payload / n, self.new[n])
        self.patch = patch.object(u, 'OLD', {n: u.digest(v) for n, v in self.old.items()}); self.patch.start()
    def tearDown(self): self.patch.stop(); self.tmp.cleanup()
    def run_update(self, hook=None): return u.update(self.target, self.payload, u.digest(self.new['DELIVERY_FREEZE.json']), hook)
    def test_inplace_update_preserves_five_originals_and_reentry(self):
        self.run_update(); self.run_update()
        for n in u.OLD:
            self.assertEqual(u.read(self.target / n), self.new[n])
            self.assertEqual(u.read(self.target / 'f3-preimage' / n), self.old[n])
    def test_wrong_original_hash_refused_without_changes(self):
        (self.target / 'control_support.py').write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'original_five_hash'): self.run_update()
        self.assertFalse((self.target / 'f3-staged-update.intent.json').exists())
    def test_partial_update_resumes_with_exact_intent_and_originals(self):
        def fail(n):
            if n == 'RUNTIME_PINS.json': raise OSError('injected interrupted staged update')
        with self.assertRaises(OSError): self.run_update(fail)
        self.assertEqual(u.read(self.target / 'control_support.py'), self.new['control_support.py'])
        self.assertEqual(u.read(self.target / 'RUNTIME_PINS.json'), self.old['RUNTIME_PINS.json'])
        self.run_update()
        self.assertEqual(u.read(self.target / 'DELIVERY_FREEZE.json'), self.new['DELIVERY_FREEZE.json'])
    def test_last_moment_drift_refused_and_preserved(self):
        def drift(n): (self.target / n).write_bytes(b'foreign concurrent writer')
        with self.assertRaisesRegex(ValueError, 'changed_before_replace'): self.run_update(drift)
        self.assertEqual(u.read(self.target / 'control_support.py'), b'foreign concurrent writer')
        self.assertEqual(u.read(self.target / 'f3-preimage/control_support.py'), self.old['control_support.py'])

if __name__ == '__main__':
    stream = io.StringIO(); r = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    out = dict(utc=datetime.now(timezone.utc).isoformat(), jst=datetime.now(timezone(timedelta(hours=9))).isoformat(),
               tests=r.testsRun, failures=len(r.failures), errors=len(r.errors), transcript=stream.getvalue(),
               actual_local_files=True, production_control_executed=False, Gateway_or_DB_operations=0)
    with (HERE / ('F3_STAGED_UPDATE_TESTS.json' if r.wasSuccessful() else 'F3_STAGED_UPDATE_FAILURE.json')).open('x') as f:
        json.dump(out, f, indent=2); f.write('\n')
    print(json.dumps(out)); raise SystemExit(not r.wasSuccessful())
