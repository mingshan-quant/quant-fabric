"""The real Owner read script waits for a writer, but terminates inside its process."""
import fcntl
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
READ = runpy.run_path(str(ROOT / 'deploy/owner_r187/R187_MINI_OWNER_SWITCH_DRAFT.py'))['READ_CORE']


class OwnerReadLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root / 'state').mkdir()
        (self.root / 'producer').mkdir()
        (self.root / 'producer/supply_core.py').write_text(
            "import json\ndef state_locked(root): return json.loads((root/'state/value.json').read_text())\n"
            "def canonical(value): return json.dumps(value).encode()\n")
        (self.root / 'psutil.py').write_text('def process_iter(fields): return []\n')
        (self.root / 'NODE_SOURCE_MANIFEST.json').write_text('{"source_commit":"fixture"}')
        (self.root / 'state/research_control.json').write_text('{}')
        self.value = self.root / 'state/value.json'
        self.value.write_text('{"supply":{"jobs":[]},"action":"before"}')
        self.lock = (self.root / 'state/.core-write.lock').open('w+b')
        self.addCleanup(self.lock.close); fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.code = READ.replace("Path('/qf/runtime')", 'Path(' + repr(str(self.root)) + ')')

    def reader(self):
        p = subprocess.Popen([sys.executable, '-B', '-c', self.code], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        def finish():
            if p.poll() is None: p.kill()
            p.communicate()
        self.addCleanup(finish)
        return p

    def test_writer_finishes_then_reader_observes_committed_value(self):
        p = self.reader(); time.sleep(0.25)
        self.assertIsNone(p.poll())
        self.value.write_text('{"supply":{"jobs":[]},"action":"committed"}')
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        out, err = p.communicate(timeout=5)
        self.assertEqual(p.returncode, 0, err)
        self.assertEqual(json.loads(out)['action'], 'committed')
        self.assertEqual(self.value.read_text(), '{"supply":{"jobs":[]},"action":"committed"}')

    def test_held_writer_expires_inside_reader_without_parent_kill(self):
        p = self.reader(); out, err = p.communicate(timeout=18)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(out, '')
        self.assertIn('CORE_READ_TIMEOUT', err)
        self.assertIsNotNone(p.poll())
        fcntl.flock(self.lock, fcntl.LOCK_UN)


if __name__ == '__main__': unittest.main()
