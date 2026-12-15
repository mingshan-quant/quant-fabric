"""Native recovery reads its cold JSON, databases and configuration in bounds.

native_recovery_v1._parse takes at most 50000 bytes and refuses a repeated
key, a non-finite constant and a value whose re-encoding passes 50000
bytes.  _logical_database hashes a database only when it is a plain file
owned by the expected user, with one link and no group or world write, at
most 128 schema rows, plain table and column names and each record at most
16000000 encoded bytes; a missing database is accepted only when optional
and without journal files.  _cas_configuration replaces the configuration
only while it is unchanged at the start and at the tail, only for a proof
change, and reads the new bytes back.  Temporary files only; no Root, mount,
service, key, network or order.
"""
import copy
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from executor import freqtrade_native_supervisor as N, native_recovery_v1 as R  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402
from test_native_supervisor import limits  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def refused(self, reason, call, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), reason)


class ColdJson(Base):
    def test_raw_is_bytes_of_at_most_50000(self):
        value = {'a': 'x' * (50000 - len(b'{"a":""}'))}
        raw = json.dumps(value, separators=(',', ':')).encode()
        self.assertEqual(len(raw), 50000)
        self.assertEqual(R._parse(raw), value)
        self.refused('native_recovery_json_raw_bound', R._parse, raw[:-2] + b'x"}')
        self.refused('native_recovery_json_raw_bound', R._parse, raw.decode())
        self.refused('native_recovery_json_raw_bound', R._parse, bytearray(b'{}'))

    def test_repeated_keys_and_non_finite_constants_are_refused(self):
        self.refused('native_recovery_duplicate_json_key', R._parse, b'{"a":1,"a":1}')
        self.refused('native_recovery_duplicate_json_key', R._parse, b'[{"b":{"c":1,"c":2}}]')
        for constant in (b'NaN', b'Infinity', b'-Infinity'):
            with self.subTest(constant=constant):
                self.refused('native_recovery_nonfinite_json', R._parse, b'{"a":' + constant + b'}')
        self.assertEqual(R._parse(b'{"a":1,"b":{"a":2}}'), {'a': 1, 'b': {'a': 2}})

    def test_value_is_bounded_after_re_encoding(self):
        # 1e9 is three raw bytes and twelve once encoded as 1000000000.0.
        def raw(pad):
            return b'[' + b','.join([b'1e9'] * 3845) + b',"' + b'x' * pad + b'"]'
        self.assertEqual(len(R.encoded(R._parse(raw(11)))), 50000)
        self.assertLess(len(raw(12)), 20000)
        self.assertEqual(len(R.encoded(json.loads(raw(12)))), 50001)
        self.refused('native_recovery_json_value_bound', R._parse, raw(12))


class LogicalDatabase(Base):
    def make(self, name='ledger.sqlite3', sql=('CREATE TABLE held(id TEXT PRIMARY KEY, state TEXT)',), rows=()):
        path = self.root / name
        with sqlite3.connect(path) as c:
            for statement in sql:
                c.execute(statement)
            for statement, params in rows:
                c.execute(statement, params)
        path.chmod(0o600)
        return path

    def test_physical_file_owner_link_and_mode(self):
        path = self.make()
        self.assertEqual(R._logical_database(path, os.getuid())['tables'], {'held': 0})
        self.refused('native_recovery_database_physical_owner_bound', R._logical_database, path, os.getuid() + 1)
        for mode in (0o620, 0o602):
            with self.subTest(mode=oct(mode)):
                path.chmod(mode)
                self.refused('native_recovery_database_physical_owner_bound', R._logical_database, path, os.getuid())
        path.chmod(0o640)
        self.assertEqual(R._logical_database(path, os.getuid())['tables'], {'held': 0})
        path.chmod(0o600)
        second = self.root / 'second.sqlite3'
        os.link(path, second)
        self.refused('native_recovery_database_physical_owner_bound', R._logical_database, path, os.getuid())
        second.unlink()
        folder = self.root / 'folder.sqlite3'
        folder.mkdir()
        self.refused('native_recovery_database_physical_owner_bound', R._logical_database, folder, os.getuid())
        link = self.root / 'link.sqlite3'
        link.symlink_to(path)
        self.refused('native_recovery_database_physical_owner_bound', R._logical_database, link, os.getuid())

    def test_missing_database(self):
        path = self.root / 'absent.sqlite3'
        self.refused('native_recovery_required_database_missing', R._logical_database, path, os.getuid())
        self.assertEqual(R._logical_database(path, os.getuid(), optional=True), {'absent': True})
        for suffix in ('-wal', '-shm', '-journal'):
            with self.subTest(suffix=suffix):
                side = Path(str(path) + suffix)
                side.write_bytes(b'')
                self.refused('native_recovery_required_database_missing', R._logical_database, path, os.getuid(),
                             optional=True)
                side.unlink()
        dangling = self.root / 'dangling.sqlite3'
        dangling.symlink_to(self.root / 'nowhere')
        self.assertRaises(FileNotFoundError, R._logical_database, dangling, os.getuid(), optional=True)

    def test_at_most_128_schema_rows(self):
        path = self.make(sql=[f'CREATE TABLE t{n}(a TEXT)' for n in range(128)])
        self.assertEqual(len(R._logical_database(path, os.getuid())['tables']), 128)
        with sqlite3.connect(path) as c:
            c.execute('CREATE INDEX t0_a ON t0(a)')
        self.refused('native_recovery_database_schema_bound', R._logical_database, path, os.getuid())

    def test_table_and_column_names_are_plain(self):
        path = self.make(name='table.sqlite3', sql=['CREATE TABLE "a-b"(a TEXT)'])
        self.refused('native_recovery_database_table_name', R._logical_database, path, os.getuid())
        path = self.make(name='column.sqlite3', sql=['CREATE TABLE ab("a b" TEXT)'])
        self.refused('native_recovery_database_column_name', R._logical_database, path, os.getuid())
        path = self.make(name='view.sqlite3', sql=['CREATE TABLE ab(a TEXT)', 'CREATE VIEW "v-w" AS SELECT a FROM ab'])
        self.assertEqual(R._logical_database(path, os.getuid())['tables'], {'ab': 0})

    def test_each_record_is_at_most_16000000_encoded_bytes(self):
        # A control character is one stored byte and six encoded ones.
        count = (16_000_000 - 4) // 6
        path = self.make(sql=['CREATE TABLE big(a TEXT)'], rows=[('INSERT INTO big VALUES(?)', ('\x01' * count,))])
        self.assertEqual(len(R.encoded(['\x01' * count])), 16_000_000)
        self.assertEqual(R._logical_database(path, os.getuid())['tables'], {'big': 1})
        with sqlite3.connect(path) as c:
            c.execute('UPDATE big SET a=?', ('\x01' * (count + 1),))
        self.refused('native_recovery_database_record_bound', R._logical_database, path, os.getuid())

    def test_hash_reads_rows_in_column_order_not_insert_order(self):
        rows = [('a', 'UNKNOWN'), ('b', 'ORDER_KNOWN'), ('c', 'SETTLED')]
        first = self.make(name='first.sqlite3', rows=[('INSERT INTO held VALUES(?,?)', r) for r in rows])
        second = self.make(name='second.sqlite3', rows=[('INSERT INTO held VALUES(?,?)', r) for r in rows[::-1]])
        self.assertEqual(R._logical_database(first, os.getuid()), R._logical_database(second, os.getuid()))
        blob = self.make(name='blob.sqlite3', sql=['CREATE TABLE held(id BLOB, state TEXT)'],
                         rows=[('INSERT INTO held VALUES(?,?)', (b'a', 'UNKNOWN'))])
        text = self.make(name='text.sqlite3', sql=['CREATE TABLE held(id BLOB, state TEXT)'],
                         rows=[('INSERT INTO held VALUES(?,?)', ('61', 'UNKNOWN'))])
        self.assertNotEqual(R._logical_database(blob, os.getuid())['logical_sha256'],
                            R._logical_database(text, os.getuid())['logical_sha256'])


class ConfigurationSwap(Base):
    def setUp(self):
        super().setUp()
        self.cfg = {'selected_package_sha256': '1' * 64, 'limits': asdict(limits()), 'preflight': {'observed_at': 'OLD'}}
        self.config = self.root / 'native_runtime.json'
        self.before = N._json(self.cfg)
        self.config.write_bytes(self.before)
        patcher = patch.object(N, 'CONFIG', self.config)
        patcher.start()
        self.addCleanup(patcher.stop)

    def reads(self, *values):
        # Root ownership is checked by the real reader; here only bytes matter.
        values = list(values)
        return patch.object(N, '_read', side_effect=lambda path: values.pop(0) if values else path.read_bytes())

    def fresh(self):
        cfg = copy.deepcopy(self.cfg)
        cfg['preflight'] = {'observed_at': 'NEW'}
        cfg['limits']['local_preflight_sha256'] = 'e' * 64
        return cfg

    def leftovers(self):
        return sorted(p.name for p in self.root.iterdir() if p.name != self.config.name)

    def test_a_proof_change_replaces_the_configuration(self):
        cfg = self.fresh()
        with self.reads():
            R._cas_configuration(self.before, cfg)
        self.assertEqual(self.config.read_bytes(), N._json(cfg))
        self.assertEqual(self.leftovers(), [])

    def test_configuration_changed_before_the_swap(self):
        self.config.write_bytes(self.before + b' ')
        with self.reads():
            self.refused('native_recovery_configuration_cas_changed', R._cas_configuration, self.before, self.fresh())
        self.assertEqual(self.config.read_bytes(), self.before + b' ')

    def test_economic_or_deployment_change_is_refused(self):
        for key, value in (('selected_package_sha256', '2' * 64), ('memory_bytes', 1), ('release_root', '/x')):
            with self.subTest(key=key):
                cfg = self.fresh()
                (cfg if key == 'selected_package_sha256' else cfg['limits'])[key] = value
                with self.reads():
                    self.refused('native_recovery_configuration_cas_economic_change', R._cas_configuration,
                                 self.before, cfg)
                self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual(self.leftovers(), [])

    def test_configuration_changed_at_the_tail(self):
        with self.reads(self.before, self.before + b' '):
            self.refused('native_recovery_configuration_cas_changed_at_tail', R._cas_configuration,
                         self.before, self.fresh())
        self.assertEqual(self.config.read_bytes(), self.before)

    def test_new_configuration_is_read_back(self):
        with self.reads(self.before, self.before, b'{}'):
            self.refused('native_recovery_configuration_cas_readback', R._cas_configuration, self.before, self.fresh())


if __name__ == '__main__':
    unittest.main()
