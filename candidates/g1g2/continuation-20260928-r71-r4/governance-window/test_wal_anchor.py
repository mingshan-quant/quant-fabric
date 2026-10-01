import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('window', Path(__file__).with_name('governance_window.py'))
window = importlib.util.module_from_spec(spec)
spec.loader.exec_module(window)


class ReadAnchorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        (self.root / '14_ledgers').mkdir()
        self.db = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('CREATE TABLE proof(value INTEGER)')
            c.execute('INSERT INTO proof VALUES(1)')
        c.close()

    def tearDown(self):
        self.temp.cleanup()

    def test_retains_sidecars_and_allows_live_reader_and_writer(self):
        with window.canonical_read_anchor(self.root):
            self.assertTrue(Path(str(self.db) + '-shm').is_file())
            self.assertTrue(Path(str(self.db) + '-wal').is_file())
            with sqlite3.connect(self.db) as writer:
                writer.execute('INSERT INTO proof VALUES(2)')
            writer.close()
            with sqlite3.connect(self.db.as_uri() + '?mode=ro', uri=True) as reader:
                self.assertEqual(reader.execute('SELECT sum(value) FROM proof').fetchone(), (3,))
                with self.assertRaises(sqlite3.OperationalError):
                    reader.execute('DELETE FROM proof')
            reader.close()

    def test_failure_closes_anchor_without_canonical_mutation(self):
        with self.assertRaisesRegex(RuntimeError, 'child_failed'):
            with window.canonical_read_anchor(self.root):
                raise RuntimeError('child_failed')
        with sqlite3.connect(self.db) as reader:
            self.assertEqual(reader.execute('SELECT sum(value) FROM proof').fetchone(), (1,))
            self.assertEqual(reader.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0], 0)
        reader.close()

    def test_missing_database_not_created(self):
        self.db.unlink()
        with self.assertRaises(FileNotFoundError):
            with window.canonical_read_anchor(self.root):
                self.fail('missing database accepted')
        self.assertFalse(self.db.exists())


if __name__ == '__main__':
    unittest.main()
