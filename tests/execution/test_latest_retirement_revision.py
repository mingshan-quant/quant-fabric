"""Live retirement revisions: the latest stored revision for one writer run is read back as revision, retirement
digest, signed text and execution time.  An in-memory SQLite table only; no file, process, account, venue or order is
touched."""
import sqlite3
import unittest

from executor import live_retirement_v1 as R

TABLE = '''CREATE TABLE live_retirement_revisions (
    writer_run_id TEXT NOT NULL, revision INTEGER NOT NULL, retirement_sha256 TEXT NOT NULL,
    signed TEXT NOT NULL, execute_at TEXT NOT NULL, PRIMARY KEY(writer_run_id,revision))'''


class LatestRetirement(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(':memory:')
        self.addCleanup(self.connection.close)
        self.connection.execute(TABLE)

    def add(self, run, revision, execute_at='2026-12-20T00:00:00Z'):
        row = (run, revision, '%064x' % revision, '{"revision":%d}' % revision, execute_at)
        self.connection.execute('INSERT INTO live_retirement_revisions VALUES (?,?,?,?,?)', row)
        return row[1:]

    def latest(self, run='run-a'):
        return R._latest_retirement(self.connection, run)

    def test_no_revision_reads_as_none(self):
        self.assertIsNone(self.latest())
        self.add('run-b', 1)
        self.assertIsNone(self.latest())

    def test_the_one_revision_is_returned_in_column_order(self):
        row = self.add('run-a', 1, '2026-12-21T09:00:00Z')
        self.assertEqual(self.latest(), row)
        self.assertEqual(self.latest(), (1, '%064x' % 1, '{"revision":1}', '2026-12-21T09:00:00Z'))

    def test_the_highest_revision_wins_by_number_not_by_insertion_or_text(self):
        for revision in (2, 10, 9, 1):
            self.add('run-a', revision)
        self.assertEqual(self.latest(), (10, '%064x' % 10, '{"revision":10}', '2026-12-20T00:00:00Z'))

    def test_only_the_named_run_is_read(self):
        self.add('run-a', 1)
        self.add('run-b', 5)
        self.add('run-a', 2)
        self.add('run-c', 7)
        self.assertEqual(self.latest()[0], 2)
        self.assertEqual(self.latest('run-b')[0], 5)
        self.assertEqual(self.latest('run-c')[0], 7)
        self.assertIsNone(self.latest('run'))
        self.assertIsNone(self.latest('run-%'))
        self.assertIsNone(self.latest('run-a '))
        self.assertIsNone(self.latest('RUN-A'))
        self.add(' run-a ', 8)
        self.assertEqual(self.latest()[0], 2)
        self.assertEqual(self.latest(' run-a ')[0], 8)

    def test_the_run_is_passed_as_a_parameter(self):
        self.add('run-a', 3)
        self.add("x' OR '1'='1", 9)
        self.assertEqual(self.latest()[0], 3)
        self.assertEqual(self.latest("x' OR '1'='1")[0], 9)

    def test_one_row_is_returned_as_a_tuple(self):
        for revision in (1, 2, 3):
            self.add('run-a', revision)
        latest = self.latest()
        self.assertIs(type(latest), tuple)
        self.assertEqual(len(latest), 4)

    def test_reading_writes_nothing(self):
        self.add('run-a', 1)
        before = self.connection.total_changes
        self.latest()
        self.assertEqual(self.connection.total_changes, before)
        self.assertEqual(self.connection.execute('SELECT count(*) FROM live_retirement_revisions').fetchone(), (1,))


if __name__ == '__main__':
    unittest.main()
