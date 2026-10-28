"""Root writer CANDIDATE tested with synthetic paths/SQLite; no Root IO/start."""
import ast
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import test_not_selected_retention as fixture
from producer.contract_v1 import canonical,sha256

CANDIDATE=Path(__file__).resolve().parents[1]/'.r41-handoff/root-writer-candidate/adopt_short_native.py'


class RootWriter(unittest.TestCase):
    tearDown=fixture.NotSelected.tearDown
    make=fixture.NotSelected.make

    def setUp(self):
        fixture.NotSelected.setUp(self)
        spec=importlib.util.spec_from_file_location('r41_root_writer_candidate',CANDIDATE)
        self.m=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.m)
        m=self.m
        m.ROOT=CANDIDATE.parents[2];m.EVENT=self.root
        m.BASE=self.consumer.directory;m.CONFIG=self.root/'native_runtime.json'
        m.NEW=self.digest;m.NEW_RUN='dry-synthetic-r41'
        original_read=m.read_file
        # Actual original boundary checks, using this fixture's real owner.
        # No test claims that running as a local user proves Root authorization.
        m.read_file=lambda p,maximum=50000,owner=None:original_read(
            p,maximum=maximum,owner=m.os.geteuid() if owner is None else owner)
        self.old=canonical({'selected_package_sha256':'f'*64,'limits':{'release_root':'frozen'},
                            'preflight':{'run_id':'previous'}})
        self.new=canonical({'selected_package_sha256':self.digest,'limits':{'release_root':'frozen'},
                            'preflight':{'run_id':m.NEW_RUN}})
        m.CONFIG.write_bytes(self.old);m.CONFIG.chmod(0o600)
        self.runrow=(m.NEW_RUN,'PREPARED','2026-10-24T16:00:00Z',b'{"fixed":"record"}')
        with self.consumer.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.digest,*self.runrow))
        self.inventory=self.root/'writers.json'
        self.inventory_value={'schema_version':1,'lock_protocol':m.SELECTION_LOCK_PROTOCOL,
            'consumer_db':str(self.consumer.db),'selection_files':[str(m.CONFIG)],
            'writers':[{'source_path':str(CANDIDATE),'source_sha256':sha256(CANDIDATE.read_bytes()),
                        'entrypoint':'stage04'}],'review_ref':'SYNTHETIC_ALL_WRITERS_NOT_ROOT_ADOPTION'}
        self.bind_inventory()

    def bind_inventory(self):
        self.inventory.write_bytes(canonical(self.inventory_value));self.inventory.chmod(0o600)
        self.m.SELECTION_WRITER_INVENTORY=self.inventory
        self.m.SELECTION_WRITER_INVENTORY_SHA256=sha256(self.inventory.read_bytes())

    def publish(self):
        return self.m.publish_selection_config_cas(self.new,sha256(self.old),self.runrow)

    def test_actual_consumer_lock_held_at_config_replace_and_released_before_next_transaction(self):
        m=self.m;replace=m.os.replace;checked=[]
        def probe(*args):
            with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None) as c:
                with self.assertRaises(sqlite3.OperationalError):c.execute('BEGIN IMMEDIATE')
            checked.append(True);return replace(*args)
        with patch.object(m.os,'replace',probe):receipt=self.publish()
        self.assertEqual(checked,[True]);self.assertEqual(m.CONFIG.read_bytes(),self.new)
        self.assertEqual(receipt['phase'],'SELECTION_CONFIG_PUBLISHED_NOT_CHILD_STARTED')
        self.assertEqual(receipt['old_config_sha256'],sha256(self.old))
        self.assertEqual(receipt['new_config_sha256'],sha256(self.new))
        self.assertFalse(receipt['live'])
        # The original later stage04 BEGIN IMMEDIATE must not self-deadlock.
        with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None) as c:
            c.execute('BEGIN IMMEDIATE');c.rollback()

    def test_missing_changed_or_unknown_writer_cannot_publish(self):
        self.m.SELECTION_WRITER_INVENTORY=None
        with self.assertRaisesRegex(RuntimeError,'HANDSHAKE_REQUIRED'):self.publish()
        self.bind_inventory();self.inventory_value['writers'][0]['source_sha256']='0'*64
        self.bind_inventory()
        with self.assertRaisesRegex(RuntimeError,'SOURCE_CHANGED'):self.publish()
        self.inventory_value['writers'][0]['source_sha256']=sha256(CANDIDATE.read_bytes())
        self.inventory_value['writers'][0]['entrypoint']='other_entry'
        self.bind_inventory()
        with self.assertRaisesRegex(RuntimeError,'NOT_REVIEWED'):self.publish()
        self.assertEqual(self.m.CONFIG.read_bytes(),self.old)

    def test_stale_config_or_run_is_rejected_without_publication(self):
        self.m.CONFIG.write_bytes(self.old+b'\n')
        with self.assertRaisesRegex(RuntimeError,'CONFIG_CAS_CHANGED'):self.publish()
        self.m.CONFIG.write_bytes(self.old)
        with self.consumer.connect() as c:c.execute("UPDATE runs SET status='UNKNOWN' WHERE digest=?",(self.digest,))
        with self.assertRaisesRegex(RuntimeError,'PREPARED_ROW_CHANGED'):self.publish()
        self.assertEqual(self.m.CONFIG.read_bytes(),self.old)

    def test_other_live_run_and_foreign_schema_are_rejected(self):
        with self.consumer.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('e'*64,'other','RUNNING','old',b'{}'))
        with self.assertRaisesRegex(RuntimeError,'OTHER_SLOT_CHANGED'):self.publish()
        with self.assertRaisesRegex(RuntimeError,'FIXED_SCHEMA'):
            self.m.publish_selection_config_cas(canonical({'selected_package_sha256':self.digest}),
                                              sha256(self.old),self.runrow)
        self.assertEqual(self.m.CONFIG.read_bytes(),self.old)

    def test_crash_before_replace_preserves_original_and_pending_copy(self):
        with patch.object(self.m.os,'replace',side_effect=RuntimeError('synthetic before replace')):
            with self.assertRaisesRegex(RuntimeError,'synthetic before'):self.publish()
        self.assertEqual(self.m.CONFIG.read_bytes(),self.old)
        pending=self.m.CONFIG.parent/'native_runtime.r40.c52157ffaba1.candidate.tmp'
        self.assertEqual(pending.read_bytes(),self.new)
        with self.assertRaises(FileExistsError):self.publish()

    def test_crash_after_replace_is_unknown_and_does_not_rewrite_or_start(self):
        original=self.m.os.replace
        def crash(*a):original(*a);raise RuntimeError('synthetic after replace')
        with patch.object(self.m.os,'replace',crash):
            with self.assertRaisesRegex(RuntimeError,'synthetic after'):self.publish()
        self.assertEqual(self.m.CONFIG.read_bytes(),self.new)
        with self.assertRaisesRegex(RuntimeError,'CONFIG_CAS_CHANGED'):self.publish()
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.digest,)).fetchone()[0],'PREPARED')

    def test_stage04_reuses_original_outer_slot_lock_and_publishes_before_child_start(self):
        tree=ast.parse(CANDIDATE.read_bytes())
        stage=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='stage04')
        source=ast.get_source_segment(CANDIDATE.read_text(),stage)
        self.assertLess(source.index('selection_writer_guard()'),source.index('context()'))
        self.assertLess(source.index('lock = lock_slot()'),source.index('publish_selection_config_cas('))
        self.assertLess(source.index('publish_selection_config_cas('),source.index('subprocess.run(plan'))
        self.assertLess(source.index('subprocess.run(plan'),source.index("connection.execute('BEGIN IMMEDIATE')"))
        # The helper contains no bot/service command, callback, or arbitrary path.
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='publish_selection_config_cas')
        body=ast.get_source_segment(CANDIDATE.read_text(),fn)
        self.assertNotIn('subprocess.',body);self.assertNotIn('systemctl',body)


if __name__=='__main__':unittest.main(verbosity=2)
