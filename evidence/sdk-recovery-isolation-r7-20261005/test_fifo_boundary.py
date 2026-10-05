import ast
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import tempfile
import unittest

class FifoBoundary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tree = ast.parse(Path(__file__).with_name('hub_canonical_accept.py').read_text())
        body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'copy_snapshot']
        namespace = dict(Path=Path, hashlib=hashlib, json=json, os=os, stat=stat, tempfile=tempfile)
        exec(compile(ast.Module(body=body, type_ignores=[]), 'candidate-copy-only', 'exec'), namespace)
        self.copy = namespace['copy_snapshot']
        self.source = self.root / 'source.json'
        self.source.write_bytes(b'{"synthetic":"snapshot"}\n')
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
    def test_fifo_without_writer_refused_without_blocking(self):
        destination = self.root / 'fifo.json'
        os.mkfifo(destination)
        old = signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('FIFO blocked')))
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        try:
            with self.assertRaisesRegex(ValueError, 'destination conflict'):
                self.copy(self.source, destination, self.digest)
            self.assertTrue(stat.S_ISFIFO(destination.stat().st_mode))
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
    def test_existing_regular_identical_bytes_preserved(self):
        destination = self.root / 'regular.json'
        destination.write_bytes(self.source.read_bytes())
        before = destination.stat().st_ino
        self.copy(self.source, destination, self.digest)
        self.assertEqual(destination.stat().st_ino, before)
        self.assertEqual(destination.read_bytes(), self.source.read_bytes())

if __name__ == '__main__':
    unittest.main()
