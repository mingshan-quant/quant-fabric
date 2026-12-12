"""Real SQLite/flock exclusion at hold; no systemd, venue or business keys."""
from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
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
        self.original_wait_gate_pause=o.wait_gate_pause
        for name in ('preimages_equal','old_flat','venue_flat','window','wait_gate_pause'):
            self.enterContext(patch.object(o,name))
        self.fence=self.enterContext(patch.object(o,'arm_start_fence'))
        self.event=self.enterContext(patch.object(o,'event',side_effect=lambda work,name,value:
            (work/(name+'.json')).write_text(json.dumps(value))))
        self.stop=self.enterContext(patch.object(o,'command',return_value=b''))

    def test_development_changed_observer_refuses_before_hold(self):
        child={'invocation':'fixture','main_pid':23,'process_start_ticks':46}
        self.p.update(previous_selection=None,selection={'live_entry_admission_sha256':'proof'})
        self.p['m'].update(work=str(self.work),package_sha256='b'*64)
        self.p['consumer'].check_live_selection=Mock(return_value='proof')
        failed=Mock(side_effect=RuntimeError('ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT'))
        with self.assertRaisesRegex(RuntimeError,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT'):
            self.o.apply_prepared(self.p,active=child,observe=failed)
        self.o.venue_flat.assert_called_once_with(self.p)
        failed.assert_called_once_with()
        self.fence.assert_not_called()
        self.stop.assert_not_called()
        self.event.assert_not_called()
        self.assertFalse((self.work/'ADOPTION_INTENT.json').exists())

    def test_development_expiry_after_parent_stop_restores_precommit_parent(self):
        original={'invocation':'fixture','main_pid':23,'process_start_ticks':46}
        self.p.update(previous_selection=None,selection={'live_entry_admission_sha256':'proof'})
        self.p['m'].update(work=str(self.work),package_sha256='b'*64)
        selector=Mock(side_effect=['proof',RuntimeError('FIRST_ENTRY_EXPIRED')])
        self.p['consumer'].check_live_selection=selector
        with patch.object(self.o,'active_child',return_value=original), \
                patch.object(self.o,'restore_old_before_commit') as restore, \
                patch.object(self.o,'commit_selection') as commit:
            with self.assertRaisesRegex(RuntimeError,'FIRST_ENTRY_EXPIRED'):
                self.o.apply_prepared(self.p,active=original)
        restore.assert_called_once_with(self.p)
        commit.assert_not_called()
        self.assertEqual(self.stop.call_args_list[0].args[0],['/usr/bin/systemctl','stop',self.o.PARENT])
        self.assertEqual(self.stop.call_args_list[1].args[0],['/usr/bin/systemctl','start',self.o.PARENT])
        self.assertEqual(len(self.stop.call_args_list),2)
        self.assertEqual(json.loads((self.work/'FAILED_INSPECT_ONLY.json').read_text())['commit_intent_sent'],False)

    def test_development_expiry_before_commit_after_child_stop_restores_original(self):
        original={'invocation':'fixture','main_pid':23,'process_start_ticks':46}
        self.p.update(previous_selection=None,selection={'live_entry_admission_sha256':'proof'})
        self.p['m'].update(work=str(self.work),package_sha256='b'*64)
        selector=Mock(side_effect=['proof','proof',RuntimeError('FIRST_ENTRY_TOO_LATE_TO_START')])
        self.p['consumer'].check_live_selection=selector
        checked=datetime.now(timezone.utc)
        with patch.object(self.o,'active_child',return_value=original), \
                patch.object(self.o,'restore_old_before_commit') as restore, \
                patch.object(self.o,'commit_selection') as commit:
            with self.assertRaisesRegex(RuntimeError,'FIRST_ENTRY_TOO_LATE_TO_START'):
                self.o.apply_prepared(self.p,active=original)
        self.assertGreaterEqual(selector.call_args.kwargs['now'],
                                checked+timedelta(seconds=120+150+2*45))
        restore.assert_called_once_with(self.p)
        commit.assert_not_called()
        self.assertEqual([entry.args[0] for entry in self.stop.call_args_list],[
            ['/usr/bin/systemctl','stop',self.o.PARENT],
            ['/usr/bin/systemctl','stop','qf-native-live-test.service'],
            ['/usr/bin/systemctl','start',self.o.PARENT]])
        self.assertEqual(json.loads((self.work/'FAILED_INSPECT_ONLY.json').read_text())['commit_intent_sent'],False)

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

    def test_pause_requires_completed_closed_cycle_of_the_same_worker(self):
        self.p['original_active_child']={'invocation':'1'*32,'main_pid':23,'process_start_ticks':65}
        self.p['old'].limits.uid=os.geteuid()
        path=self.p['oldbase']/'state/guardian_heartbeat.json'
        path.parent.mkdir(parents=True)
        now=datetime.now(timezone.utc)
        closed=now-timedelta(seconds=2)
        hb=dict(at=(now-timedelta(seconds=1)).isoformat(),run_id='live-test',process_start_ticks=65,
                new_entries_allowed=False,reason='entry_control_closed',
                analysis_cursor={'state':'CACHED_AFTER_PROCESS'})
        variants=(
            dict(hb,run_id='another-run'),
            dict(hb,process_start_ticks=66),
            dict(hb,reason='live_order_recovery_pending'),
            dict(hb,analysis_cursor={'state':'PROCESS_FAILED'}),
            dict(hb,at=closed.isoformat()),
            dict(hb,at=(now+timedelta(seconds=1)).isoformat()),
        )
        for variant in variants:
            with self.subTest(heartbeat=variant):
                path.write_bytes(self.o.wire(variant))
                with patch.object(self.o.time,'monotonic',side_effect=(0,1,31)),patch.object(self.o.time,'sleep'):
                    with self.assertRaisesRegex(RuntimeError,'GUARD_PAUSE_UNCONFIRMED_INSPECT'):
                        self.original_wait_gate_pause(self.p,closed)
        path.write_bytes(self.o.wire(hb))
        self.assertEqual(self.original_wait_gate_pause(self.p,closed),hb)

    def test_active_shutdown_refuses_replaced_unit_even_after_closed_cycle(self):
        original={'invocation':'1'*32,'main_pid':23,'process_start_ticks':65}
        self.p['original_active_child']=original
        self.p['newrec']={'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()}
        self.p['held']=self.p.copy()
        self.p['held']['transition_fd']=123
        self.p['held']['entry_closed_at']=(datetime.now(timezone.utc)-timedelta(seconds=3)).isoformat()
        gate=self.p['oldbase']/'control/entry_gate.json'
        gate.parent.mkdir(parents=True)
        gate.write_bytes(self.o.wire({'run_id':'live-test','package_sha256':'a'*64,'new_entries_allowed':False}))
        receipt=self.o.wire({'active_child':original})
        (self.work/'BEFORE_POST_PARENT_HELD.json').write_bytes(receipt)
        self.p['held']['before_post_hold_receipt']=receipt
        replacement=dict(original,invocation='2'*32)
        with patch.object(self.o,'active_child',side_effect=[original,replacement]):
            with self.assertRaisesRegex(RuntimeError,'HELD_ACTIVE_CHILD_CHANGED'):
                self.o.finish_after_post(self.p,123)
        self.o.wait_gate_pause.assert_called()
        self.assertEqual(self.o.wait_gate_pause.call_count,2)
        self.stop.assert_not_called()
        failure=json.loads((self.work/'FAILED_POST_INSPECT_ONLY.json').read_text())
        self.assertIs(failure['old_child_stop_requested'],False)
        self.assertIs(failure['commit_requested'],False)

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
