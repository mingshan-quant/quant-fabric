"""Real SQLite/flock exclusion at hold; no systemd, venue or business keys."""
from contextlib import ExitStack, closing
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SOURCE=Path(__file__).resolve().parents[1]


def operator():
    path=SOURCE/'deploy/owner_r187/OWNER_R187_R166_SPLIT_DRAFT.py'
    spec=importlib.util.spec_from_file_location('isolated_hold',path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


def contender(root,kind,pipe):
    from executor.live_selection_v1 import selection_lock
    value=operator();root=Path(root)
    paths={'single':root/'14_ledgers/research_live_consumer_v1/single_bot.lock',
           'transition':root/'09_configs/research_executor_v1/live_transition.lock'}
    pipe.send('attempting')
    try:
        with ExitStack()as locks:
            if kind in ('selection','rotation'):locks.enter_context(selection_lock(root))
            if kind=='rotation':kind='single'
            if kind in paths:locks.enter_context(value.existing_lock(paths[kind]))
            pipe.send('acquired');pipe.recv()
    except Exception as error:pipe.send(type(error).__name__)
    finally:pipe.close()


@unittest.skipUnless(os.geteuid()==0,'real protected Root lock test runs in isolated ARM container')
class CutoverRotationLocks(unittest.TestCase):
    def setUp(self):
        from executor.live_selection_v1 import selection_lock
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name).resolve();self.o=operator();o=self.o
        o.HOME=self.root;o.ROOT=self.root/'14_ledgers/research_live_consumer_v1'
        o.CFGDIR=self.root/'09_configs/research_executor_v1'
        o.ROOT.mkdir(parents=True);o.CFGDIR.mkdir(parents=True)
        db=self.root/'14_ledgers/research_consumer_v1/consumer.sqlite3'
        db.parent.mkdir(parents=True);sqlite3.connect(db).close()
        for path in (o.ROOT/'single_bot.lock',o.CFGDIR/'live_transition.lock'):
            path.touch(mode=0o600)
        self.work=self.root/'work';self.work.mkdir()
        self.db=o.ROOT/'consumer.sqlite3';raw=o.wire({'original':'run binding'})
        with sqlite3.connect(self.db)as c:
            c.execute('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB)')
            c.execute('INSERT INTO runs VALUES (?,?,?,?,?)',('a'*64,'live-test','RUNNING','original',raw))
            c.execute('CREATE TABLE account_gate_intents(scope TEXT,state TEXT)')
        self.p={'before_post':True,'D':{'selection_lock':selection_lock},
            'm':{'old_run_id':'live-test','old_package_sha256':'a'*64,
                'old_record_sha256':o.sha(raw),'account_scope':'isolated-test'},
            'consumer':SimpleNamespace(connect=lambda:o.sql(self.db)),
            'work':self.work,'public':{},'oldbase':self.root/'old',
            'oldrec':{},'R':Mock(),'old':Mock(),'post_possible':False,
            'api_adoption_requested':False}
        self.p['old']._inspect.side_effect=lambda unit: (
            None if unit==o.PARENT else {'ActiveState':'active','MainPID':'23'})
        self.original_old_flat=o.old_flat
        for name in ('preimages_equal','old_flat','venue_flat','window','wait_gate_pause'):
            self.enterContext(patch.object(o,name))
        self.fence=self.enterContext(patch.object(o,'arm_start_fence'))
        self.event=self.enterContext(patch.object(o,'event',side_effect=lambda work,name,value:
            (work/(name+'.json')).write_text(json.dumps(value))))
        self.stop=self.enterContext(patch.object(o,'command',return_value=b''))

    def start(self,kind):
        parent,child=multiprocessing.get_context('spawn').Pipe()
        process=multiprocessing.get_context('spawn').Process(
            target=contender,args=(str(self.root),kind,child));process.start();child.close()
        def cleanup():
            if process.is_alive():process.terminate()
            process.join(5);parent.close()
        self.addCleanup(cleanup)
        self.assertTrue(parent.poll(5));self.assertEqual(parent.recv(),'attempting')
        return process,parent

    def test_inflight_rotation_refuses_before_intent_fence_or_parent_stop(self):
        process,pipe=self.start('rotation')
        self.assertTrue(pipe.poll(5));self.assertEqual(pipe.recv(),'acquired')
        with self.assertRaises(sqlite3.OperationalError):
            with self.o.hold_before_post(self.p):self.fail('hold entered')
        self.event.assert_not_called();self.fence.assert_not_called();self.stop.assert_not_called()
        self.assertTrue(process.is_alive());self.assertEqual(list(self.work.iterdir()),[])

    def test_busy_single_writer_releases_selection_without_stopping_parent(self):
        process,pipe=self.start('single')
        self.assertTrue(pipe.poll(5));self.assertEqual(pipe.recv(),'acquired')
        with self.assertRaises(BlockingIOError):
            with self.o.hold_before_post(self.p):self.fail('hold entered')
        self.event.assert_not_called();self.fence.assert_not_called();self.stop.assert_not_called()
        probe,p=self.start('selection');self.assertTrue(p.poll(5));self.assertEqual(p.recv(),'acquired')
        self.assertTrue(process.is_alive());p.send('release');probe.join(5)

    def test_parent_stops_before_rotation_can_mutate_and_locks_do_not_span_post(self):
        def stop(argv,timeout):
            self.assertEqual(argv,['/usr/bin/systemctl','stop',self.o.PARENT])
            process,pipe=self.start('rotation')
            self.assertFalse(pipe.poll(.25),'rotation entered while hold was stopping Parent')
            process.terminate();process.join(5);self.assertFalse(process.is_alive())
            return b''
        self.stop.side_effect=stop
        with self.o.hold_before_post(self.p):
            probe,p=self.start('rotation');self.assertTrue(p.poll(5));self.assertEqual(p.recv(),'acquired')
            p.send('release');probe.join(5)
            transition,t=self.start('transition')
            self.assertTrue(t.poll(5));self.assertEqual(t.recv(),'BlockingIOError');transition.join(5)
        self.stop.assert_called_once();self.fence.assert_called_once()
        self.assertTrue((self.work/'BEFORE_POST_PARENT_HELD.json').is_file())

    def test_missing_child_never_yields_post_and_preserves_failure(self):
        self.p['old']._inspect.return_value=None;self.p['old']._inspect.side_effect=None
        with self.assertRaisesRegex(RuntimeError,'OLD_CHILD_MANAGEMENT_NOT_ACTIVE'):
            with self.o.hold_before_post(self.p):self.fail('POST entered')
        failure=json.loads((self.work/'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json').read_text())
        self.assertIs(failure['old_parent_auto_restart'],False)
        self.assertFalse((self.work/'BEFORE_POST_PARENT_HELD.json').exists())
        self.stop.assert_called_once();self.fence.assert_called_once()

    def test_late_entry_intent_keeps_old_child_and_never_allows_post(self):
        state=self.p['oldbase']/'state'
        state.mkdir(parents=True)
        worker=state/'entry_attempts.sqlite3'
        with closing(sqlite3.connect(worker)) as c, c:
            c.execute('CREATE TABLE account_native_requests(phase TEXT)')
            c.execute('CREATE TABLE live_wire_v1(state TEXT)')
        self.p['old'].limits.uid=os.geteuid()
        self.p['D']['collect_native']=Mock(return_value={
            'trades': [], 'orders': [], 'snapshot_sha256': 'b'*64,
        })
        self.o.old_flat.side_effect=self.original_old_flat

        # The first snapshots are flat. A dispatch that was already in flight
        # leaves an unresolved attempt while the child acknowledges the gate.
        def acknowledge_pause(*args):
            self.p['R']._gate_closed.assert_called_once()
            with closing(sqlite3.connect(worker)) as c, c:
                c.execute("INSERT INTO account_native_requests VALUES ('CREATE_ATTEMPTED')")
        self.o.wait_gate_pause.side_effect=acknowledge_pause
        with self.assertRaisesRegex(RuntimeError,'WORKER_PENDING_DEFER'):
            with self.o.hold_before_post(self.p):
                self.fail('POST entered with an unresolved original order')
        self.stop.assert_called_once_with(['/usr/bin/systemctl','stop',self.o.PARENT],120)
        self.assertEqual(self.o.old_flat.call_count,2)
        self.assertFalse((self.work/'BEFORE_POST_PARENT_HELD.json').exists())
        failure=json.loads((self.work/'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json').read_text())
        self.assertIs(failure['possible_post'],False)
        self.assertIs(failure['old_parent_auto_restart'],False)
        with closing(sqlite3.connect(worker)) as c:
            self.assertEqual(c.execute('SELECT phase FROM account_native_requests').fetchall(),[('CREATE_ATTEMPTED',)])

    def test_parent_lock_error_marking_run_unverified_stops_before_held_or_post(self):
        def stopped_parent_failure(*args):
            with sqlite3.connect(self.db)as c:c.execute("UPDATE runs SET status='UNVERIFIED'")
            return b''
        self.stop.side_effect=stopped_parent_failure
        with self.assertRaisesRegex(RuntimeError,'RUN_ROW_CHANGED_INSPECT'):
            with self.o.hold_before_post(self.p):self.fail('POST entered')
        with sqlite3.connect(self.db)as c:
            self.assertEqual(c.execute('SELECT status FROM runs').fetchone(),('UNVERIFIED',))
        self.assertFalse((self.work/'BEFORE_POST_PARENT_HELD.json').exists())
        failure=json.loads((self.work/'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json').read_text())
        self.assertIs(failure['possible_post'],False)
        self.stop.assert_called_once();self.fence.assert_called_once()


if __name__=='__main__':unittest.main()
