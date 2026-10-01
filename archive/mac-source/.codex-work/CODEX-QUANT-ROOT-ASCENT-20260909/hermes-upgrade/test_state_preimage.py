import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from state_preimage import snapshot, restore

BASE = Path(__file__).resolve().parent

class PreimageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-state-', dir=BASE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        (self.home / 'cron').mkdir()
        (self.home / 'cron/jobs.json').write_text('{"jobs": [{"enabled": false}]}')
        with sqlite3.connect(self.home / 'state.db') as db:
            db.execute('CREATE TABLE fixture (value TEXT)')
            db.execute("INSERT INTO fixture VALUES ('before')")

    def test_snapshot_and_restore_preserve_absence_and_rows(self):
        pre = self.root / 'pre'
        snapshot(self.home, pre)
        with sqlite3.connect(self.home / 'state.db') as db:
            db.execute("UPDATE fixture SET value='after'")
        (self.home / 'kanban.db').write_bytes(b'candidate-created-file')
        (self.home / 'cron/jobs.json').write_text('{"jobs": []}')
        restore(self.home, pre, self.root / 'quarantine')
        with sqlite3.connect(self.home / 'state.db') as db:
            self.assertEqual(db.execute('SELECT value FROM fixture').fetchone(), ('before',))
        self.assertFalse((self.home / 'kanban.db').exists())
        self.assertTrue((self.root / 'quarantine/kanban.db').exists())
        self.assertFalse(json.loads((self.home / 'cron/jobs.json').read_text())['jobs'][0]['enabled'])

    def test_tamper_refused_before_live_changes(self):
        pre = self.root / 'pre'
        snapshot(self.home, pre)
        (pre / 'cron/jobs.json').write_text('tampered')
        with self.assertRaisesRegex(AssertionError, 'hash mismatch'):
            restore(self.home, pre, self.root / 'quarantine')
        self.assertFalse((self.root / 'quarantine').exists())

    def test_symlink_refused(self):
        (self.home / 'kanban.db').symlink_to('/etc/passwd')
        with self.assertRaises(AssertionError):
            snapshot(self.home, self.root / 'pre')

    def test_wal_rows_are_in_backed_up_database(self):
        db = sqlite3.connect(self.home / 'state.db')
        self.addCleanup(db.close)
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("INSERT INTO fixture VALUES ('wal-row')")
        db.commit()
        pre = self.root / 'pre'
        snapshot(self.home, pre)
        with sqlite3.connect(pre / 'state.db') as restored:
            self.assertEqual(restored.execute('SELECT COUNT(*) FROM fixture').fetchone(), (2,))

if __name__ == '__main__':
    unittest.main(verbosity=2)
