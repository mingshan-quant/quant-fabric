"""Finite failed-before-SDK takeover: real absent/SQLite facts, no host actuators."""
from contextlib import contextmanager
import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import Mock, patch

from executor import native_recovery_v1 as R
from executor import freqtrade_native_supervisor as N
from executor.live_ctl import Controller
from executor.native_test_rotation import atomic
from producer.contract_v1 import ContractError

SOURCE=Path(__file__).resolve().parents[1]/'deploy/owner_r187'


def load(name):
    spec=importlib.util.spec_from_file_location(name,SOURCE/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


class UninitializedPredecessor(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.o=load('OWNER_R187_R166_SPLIT_DRAFT')
        self.o.CANDIDATES=self.root/'candidates';self.o.CANDIDATES.mkdir()
        self.original=self.o.CANDIDATES/'original';self.original.mkdir()
        self.oldbase=self.root/'old';(self.oldbase/'state').mkdir(parents=True)
        (self.oldbase/'input').mkdir()
        self.bootstrap=b'synthetic pre-SDK import failure; no runtime or orders'
        (self.oldbase/'input/qf_runtime_bootstrap.py').write_bytes(self.bootstrap)
        self.o.FAILED_BOOTSTRAP_SHA256=self.o.sha(self.bootstrap)
        selected=json.dumps({'new_run':'live-original-failed'}).encode()
        failed=json.dumps({'error_code':'UNKNOWN_NEW_LOAD_INSPECT_NO_REPEAT','old_parent_auto_restart':False}).encode()
        (self.original/'SELECTION_COMMITTED.json').write_bytes(selected)
        (self.original/'R187_HUB_RESUME_R258_FAILED_INSPECT_ONLY.json').write_bytes(failed)
        self.proof={'kind':'R185_EXECUTOR_IMPORT_FAILED','work':str(self.original),
            'selection_sha256':self.o.sha(selected),'failure_sha256':self.o.sha(failed)}
        self.m={'old_run_id':'live-original-failed','uninitialized_predecessor':self.proof}
        self.quiet=Mock(return_value={'uid_empty':True})
        self.p={'m':self.m,'oldbase':self.oldbase,'old':NS(limits=NS(uid=os.getuid())),
            'oldrec':{'run_id':'live-original-failed'},
            'R':NS(_quiet=self.quiet,_logical_database=R._logical_database)}
        # Only fixture ownership differs from Root; hashing/reads remain real.
        self.read=patch.object(self.o,'read',side_effect=lambda path,**kw:Path(path).read_bytes())
        self.read.start();self.addCleanup(self.read.stop)

    def test_known_missing_databases_are_absence_not_zero_transactions(self):
        result=self.o.old_flat(self.p)
        self.assertEqual(result['original_databases'],{
            'trades.live.sqlite':{'absent':True},'entry_attempts.sqlite3':{'absent':True}})
        self.assertNotIn('trades',result);self.assertNotIn('orders',result)
        self.assertEqual(list((self.oldbase/'state').iterdir()),[])
        self.quiet.assert_called_once()

    def test_existing_or_sidecar_or_loaded_state_is_not_discarded(self):
        for name in ('trades.live.sqlite','entry_attempts.sqlite3','trades.live.sqlite-wal',
                     'entry_attempts.sqlite3-journal','loaded_runtime.json'):
            with self.subTest(name=name):
                path=self.oldbase/'state'/name
                if name.endswith('.sqlite')or name.endswith('.sqlite3'):
                    with sqlite3.connect(path)as c:c.execute('CREATE TABLE retained(value TEXT)')
                else:path.write_bytes(b'original retained state')
                before=path.read_bytes()
                with self.assertRaises((RuntimeError,ValueError)):self.o.old_flat(self.p)
                self.assertEqual(path.read_bytes(),before);path.unlink()

    def test_changed_failure_bootstrap_or_current_writer_requires_inspection(self):
        for change in ('receipt','bootstrap','writer'):
            with self.subTest(change=change):
                if change=='receipt':self.proof['selection_sha256']='0'*64
                if change=='bootstrap':self.o.FAILED_BOOTSTRAP_SHA256='0'*64
                self.quiet.side_effect=RuntimeError('child_not_quiet')if change=='writer'else None
                with self.assertRaises(RuntimeError):self.o.old_flat(self.p)
                self.proof['selection_sha256']=self.o.sha((self.original/'SELECTION_COMMITTED.json').read_bytes())
                self.o.FAILED_BOOTSTRAP_SHA256=self.o.sha(self.bootstrap)

    def test_sql_comparison_retains_record_history_and_unchanged_policy(self):
        c=sqlite3.connect(':memory:');self.addCleanup(c.close)
        c.execute('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,record BLOB)')
        c.execute('CREATE TABLE account_gate_scope(scope TEXT,policy_hash TEXT,body BLOB)')
        c.execute('CREATE TABLE retained_failure(id TEXT,value BLOB)')
        c.execute("INSERT INTO runs VALUES('old','live-original-failed','UNVERIFIED',?)",(b'original record',))
        c.execute("INSERT INTO runs VALUES('new','new-run','PREPARED',?)",(b'new record',))
        c.execute("INSERT INTO account_gate_scope VALUES('same-account','policy',?)",(b'original peak/equity/history',))
        c.execute("INSERT INTO retained_failure VALUES('old-failure',?)",(b'preserve denominator',))
        m=dict(self.m,old_package_sha256='old',account_scope='same-account',old_policy_hash='policy',new_policy_hash='policy')
        before=self.o.all_facts(c,m)
        c.execute("UPDATE runs SET status='STOPPED' WHERE digest='old'")
        self.assertEqual(self.o.all_facts(c,m,after=True),before)
        c.execute("UPDATE runs SET record=? WHERE digest='old'",(b'changed forbidden',))
        self.assertNotEqual(self.o.all_facts(c,m,after=True),before)

    def test_unknown_initialization_is_not_a_general_unverified_allowlist(self):
        for value in ({},True,dict(self.proof,kind='OTHER_FAILURE')):
            with self.subTest(value=value):
                with self.assertRaises(RuntimeError):self.o.predecessor_status({'uninitialized_predecessor':value})
        self.assertEqual(self.o.predecessor_status({}),'RUNNING')


class ExistingPublisherContinuation(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();self.o=load('OWNER_R187_COORDINATED_ADOPT');self.o.OUT=self.root
        self.h=load('R187_OWNER_HUB_COORDINATE');self.h.WORK=self.root/'hub';self.h.WORK.mkdir()
        self.old='a'*64;self.new='b'*64
        self.original=json.dumps({'digest':self.old,'producer_id':'research-01','status':'VERIFIED',
            'receipt_id':'package-'+self.old}).encode()
        (self.root/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').write_bytes(self.original)
        self.mini={'running_precheck':Mock(return_value={'new_container_id':'current-publisher','config_sha256':'f'*64}),
            'repair':Mock(side_effect=AssertionError('Host restart replayed'))}
        self.receipt={'digest':self.new,'status':'VERIFIED','expired':False,'receipt_id':'package-'+self.new,
            'archive_sha256':'c'*64,'expires_at':'2099-01-01T00:00:00Z','received_at':'2098-12-31T23:00:00Z'}
        self.pub={'read_original_forward_rows':Mock(return_value={'rows':[self.receipt]}),
            'wait_original_unique_receipt':Mock(return_value=self.receipt)}
        self.hub={'state':'FAILED_SELECTED_READONLY_READY_FOR_EXISTING_MINI','old_package_sha256':self.old,
            'old_run':'old-failed','source_commit':'e'*40,'receiver_source_commit':'d'*40,
            'before_post_meta_sha256':'f'*64,'operator_sha256':'a'*64,'target_policy':{'schema_version':2},
            'consumed_digests':[self.old]}

    def imports(self,name):
        return self.mini if name=='R187_MINI_SOURCE_REPAIR.py'else self.pub

    def precheck(self):
        response=subprocess.CompletedProcess([],0,json.dumps(self.hub).encode(),b'')
        with patch.object(self.o,'original',side_effect=self.imports),patch.object(self.o.subprocess,'run',return_value=response):
            return self.o.published_resume_precheck()

    def test_already_seen_valid_receipt_is_not_excluded_with_all_observed_rows(self):
        check=self.precheck()
        self.assertEqual(check['state'],'SAME_ENVIRONMENT_EXISTING_PUBLISHER_READONLY_READY')
        self.pub['read_original_forward_rows'].assert_called_once_with('current-publisher',[self.old])
        self.assertNotIn(self.new,check['consumed_digests']);self.mini['repair'].assert_not_called()
        self.assertEqual((self.root/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_bytes(),self.original)

    def test_wait_or_applied_is_not_a_new_financial_action(self):
        self.pub['read_original_forward_rows'].return_value={'rows':[dict(self.receipt,expired=True)]}
        check=self.precheck();self.assertEqual(check['state'],'WAIT_EXISTING_PUBLISHER_RECEIPT')
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o.subprocess,'Popen')as run:
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_FORWARD_RECEIPT_NOT_READY_INSPECT'):
                self.o.adopt(continuation=True)
        run.assert_not_called();self.assertFalse((self.root/'R187_FAILED_SELECTED_SUCCESSOR').exists())
        applied={'state':'ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY','current_status':{'phase':'OFF'}}
        with patch.object(self.o,'resume_precheck',return_value=applied),patch.object(self.o.subprocess,'Popen')as run,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.o.adopt(continuation=True),applied)
        run.assert_not_called()

    def test_existing_publisher_handoff_sends_one_receipt_without_host_or_unsigned_replay(self):
        check=self.precheck()
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o,'original',side_effect=self.imports),\
                patch.object(self.o.subprocess,'Popen',side_effect=OSError('SSH_LAUNCH_FAILED_NO_ROOT_EFFECT')):
            with self.assertRaises(OSError):self.o.adopt(continuation=True)
        intent=self.root/'R187_FAILED_SELECTED_SUCCESSOR/OWNER_R187_RESUME_INTENT.json'
        first=intent.read_bytes()
        frame={'state':'HUB_HELD_READY_FOR_EXISTING_MINI','source_commit':self.hub['source_commit'],
            'old_run_id':'old-failed','parent_stopped':True,'child_quiet':True,'child_managing':False,
            'entries_closed':True,'start_fence_armed':True,'intake_ready':True,
            'receiver_source_commit':self.hub['receiver_source_commit']}
        read,write=os.pipe();os.write(write,(json.dumps(frame)+'\n').encode());os.close(write)
        stdout=os.fdopen(read,'rb');self.addCleanup(stdout.close)
        sent=[]
        class Input(io.BytesIO):
            def close(self):sent.append(self.getvalue());super().close()
        process=NS(stdout=stdout,stdin=Input(),returncode=0,
            communicate=Mock(return_value=(json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM'}).encode(),None)),
            poll=lambda:0,terminate=Mock())
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o,'original',side_effect=self.imports),\
                patch.object(self.o,'unsigned_ready')as unsigned,patch.object(self.o.subprocess,'Popen',return_value=process),\
                contextlib.redirect_stdout(io.StringIO()):
            self.o.adopt(continuation=True)
        self.mini['repair'].assert_not_called();unsigned.assert_not_called()
        self.pub['wait_original_unique_receipt'].assert_called_once()
        self.assertEqual(self.pub['wait_original_unique_receipt'].call_args.args[:2],('current-publisher',[self.old]))
        self.assertEqual(len(sent),1);self.assertEqual(json.loads(sent[0])['digest'],self.new)
        self.assertEqual((self.root/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_bytes(),self.original)
        self.assertEqual(intent.read_bytes(),first)
        stored=json.loads((self.root/'R187_FAILED_SELECTED_SUCCESSOR/OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_bytes())
        self.assertEqual(stored['digest'],self.new)

    def test_local_unknown_packet_or_changed_intent_cannot_reenter_even_with_fresh_root_precheck(self):
        check=self.precheck();folder=self.root/'R187_FAILED_SELECTED_SUCCESSOR';folder.mkdir()
        self.o.record('OWNER_R187_RESUME_INTENT.json',check,folder=folder)
        packet=folder/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json';packet.write_bytes(b'partial unknown send')
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o.subprocess,'Popen')as run:
            with self.assertRaisesRegex(RuntimeError,'LATER_LOCAL_PUBLICATION_INSPECT_NO_REPLAY'):
                self.o.adopt(continuation=True)
            self.assertEqual(packet.read_bytes(),b'partial unknown send');packet.unlink()
            changed=dict(check,hub=dict(check['hub'],before_post_meta_sha256='0'*64))
            with patch.object(self.o,'resume_precheck',return_value=changed):
                with self.assertRaisesRegex(RuntimeError,'LOCAL_SUCCESSOR_INTENT_CHANGED_INSPECT'):
                    self.o.adopt(continuation=True)
        run.assert_not_called()

    def test_root_applied_readback_preserves_later_manual_OFF(self):
        applied=self.h.WORK/'APPLIED.json';applied.write_text(json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM'}))
        before=applied.read_bytes();command=Mock(return_value=b'{"phase":"OFF","new_entries_allowed":false}')
        g={'read':lambda p,**kw:Path(p).read_bytes(),'command':command,'before_post_meta':Mock(),
            'hold_before_post':Mock(),'finish_after_post':Mock()}
        result=self.h.resume(g)
        self.assertEqual(result['current_status']['phase'],'OFF')
        for key in ('before_post_meta','hold_before_post','finish_after_post'):g[key].assert_not_called()
        self.assertEqual(applied.read_bytes(),before)


class FailedSelectionCommit(unittest.TestCase):
    def setUp(self):
        from test_live_first_entry_v1 import LiveFirstPreparation, install_holdout_receipt

        candidate=LiveFirstPreparation()
        self.addCleanup(candidate.doCleanups)
        candidate.setUp()
        self.candidate=candidate
        digest,files=candidate.package()
        self.admission_receipt,_=install_holdout_receipt(candidate.consumer,digest,candidate.profile,
            files,candidate.now,candidate.expiry)
        prepared=candidate.prepare(digest)
        old_digest='a'*64
        admission=candidate.consumer.check_live_selection(digest,predecessor=old_digest)

        self.root=candidate.root;self.o=load('OWNER_R187_R166_SPLIT_DRAFT')
        self.o.ROOT=candidate.consumer.directory
        self.o.CONFIG=self.root/'configuration.json';self.o.SELECTION=self.root/'selection.json'
        self.o.DROP=self.root/'parent.conf';self.work=self.root/'work';self.work.mkdir()
        self.oldbase=self.o.ROOT/old_digest;self.newbase=self.o.ROOT/digest
        (self.oldbase/'input').mkdir(parents=True);(self.oldbase/'state').mkdir()
        # Exact native preparation creates this directory before selection.
        (self.newbase/'control').mkdir(mode=0o755)
        oldraw=self.o.wire({'run_id':'old-run','mode':'LIVE','package_sha256':old_digest})
        (self.oldbase/'input/binding.json').write_bytes(oldraw)
        db=candidate.consumer.db
        with candidate.consumer.connect() as c:
            newraw=c.execute('SELECT record FROM runs WHERE digest=?',(digest,)).fetchone()[0]
        self.m={'old_package_sha256':old_digest,'package_sha256':digest,
            'old_run_id':'old-run','run_id':prepared['run_id'],
            'old_record_sha256':self.o.sha(oldraw),'record_sha256':self.o.sha(self.o.blob(newraw)),
            'account_scope':'account','old_policy_hash':'same-policy','new_policy_hash':'same-policy',
            'uninitialized_predecessor':{'kind':'R185_EXECUTOR_IMPORT_FAILED','work':str(self.work),
                'selection_sha256':'a'*64,'failure_sha256':'b'*64}}
        with candidate.consumer.connect()as c:
            c.executescript('CREATE TABLE account_gate_scope(scope TEXT,policy_hash TEXT,body BLOB);'
                'CREATE TABLE account_gate_intents(scope TEXT,state TEXT);'
                'CREATE TABLE retained_failure(id TEXT,value BLOB);')
            c.execute('INSERT INTO runs(digest,run_id,status,record,prepared_at) VALUES(?,?,?,?,?)',
                (old_digest,'old-run','UNVERIFIED',oldraw,'original-time'))
            c.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',('account','same-policy',b'peak/equity/risk-history'))
            c.execute('INSERT INTO retained_failure VALUES(?,?)',('denominator',b'original failed trial'))
            self.oldrow=c.execute('SELECT run_id,status,prepared_at,record FROM runs WHERE digest=?',
                (old_digest,)).fetchone()
        self.consumer=candidate.consumer
        old_config=b'old selected configuration';selection=b'{"phase":"ON"}'
        marker=self.work/'CUTOVER_IN_PROGRESS';marker.write_bytes(b'original start fence')
        previous={self.o.CONFIG:old_config,self.o.SELECTION:selection,self.o.DROP:b'[Service]\n',
            self.oldbase/'input/binding.json':(self.oldbase/'input/binding.json').read_bytes(),
            self.newbase/'input/binding.json':(self.newbase/'input/binding.json').read_bytes(),
            self.newbase/'control/owner_live_switch.json':None}
        self.o.CONFIG.write_bytes(old_config)
        self.o.SELECTION.write_bytes(selection)
        self.o.DROP.write_bytes(self.o.fenced_drop(previous[self.o.DROP],marker))
        self.p={'m':self.m,'work':self.work,'oldbase':self.oldbase,'newbase':self.newbase,
            'previous':previous,'selection':{'phase':'ON','package_sha256':digest,
                'live_entry_admission_sha256':admission},'public':{'new_run':prepared['run_id']},
            'D':{'N':N,'atomic':atomic},'old':NS(limits=NS(uid=os.getuid())),
            'R':R,'oldrow':self.oldrow,'consumer':candidate.consumer,
            'updates':{self.o.DROP:b'[Service]\nExecStart=new\n',
                self.newbase/'control/owner_live_switch.json':b'{"enabled":true}',
                self.o.CONFIG:b'new selected configuration',self.o.SELECTION:b'{"phase":"ON","new":"selected"}'}}
        self.trace=[];self.events=[]
        @contextmanager
        def fixture_sql(path,*,write=False):
            self.assertEqual(path,db)
            c=sqlite3.connect(path,isolation_level=None)
            c.set_trace_callback(self.trace.append)
            try:
                c.execute('PRAGMA trusted_schema=OFF')
                c.execute('PRAGMA synchronous=FULL'if write else'PRAGMA query_only=ON')
                c.execute('BEGIN IMMEDIATE'if write else'BEGIN');yield c
                if write:c.commit()
            except BaseException:c.rollback();raise
            finally:c.close()
        for name,value in(('sql',fixture_sql),('read',lambda p,**kw:Path(p).read_bytes()),
            ('event',lambda work,name,body:self.events.append((name,body)))):
            mock=patch.object(self.o,name,side_effect=value);mock.start();self.addCleanup(mock.stop)
        self.absent={'absent':True}

    def state(self):
        with self.consumer.connect()as c:
            return {'runs':c.execute('SELECT * FROM runs ORDER BY digest').fetchall(),
                'scope':c.execute('SELECT * FROM account_gate_scope').fetchall(),
                'failures':c.execute('SELECT * FROM retained_failure').fetchall(),
                'orders':c.execute('SELECT * FROM order_events').fetchall()}

    def commit(self):self.o.commit_selection(self.p,self.absent,self.absent,{'state':'READONLY_VENUE_PROOF'})

    def test_development_late_after_sql_checks_rolls_back_before_selection_intent(self):
        from datetime import datetime, timedelta
        from executor.execution_environment import entry_deadline

        before=self.state()
        previous_selection=self.o.SELECTION.read_bytes()
        with self.consumer.connect() as c:
            raw=c.execute('SELECT record FROM runs WHERE digest=?',
                          (self.m['package_sha256'],)).fetchone()[0]
        self.p['newrec']=json.loads(raw)
        intent=Mock()
        late=entry_deadline(self.p['newrec'])-timedelta(seconds=1)
        with patch.object(self.o,'datetime',wraps=datetime) as clock:
            clock.now.return_value=late
            with self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_STARTUP_WINDOW_EXHAUSTED'):
                self.o.commit_selection(self.p,self.absent,self.absent,{'state':'READONLY_FIXTURE'},
                                        development_intent=intent)
        intent.assert_not_called()
        self.assertEqual(self.state(),before)
        self.assertEqual(self.o.SELECTION.read_bytes(),previous_selection)
        self.assertEqual((self.work/'CUTOVER_IN_PROGRESS').read_bytes(),b'original start fence')
        self.assertNotIn('SQL_COMMITTED',dict(self.events))

    def test_real_sql_commit_changes_only_failed_status_and_preserves_absence(self):
        before=self.state();self.commit();after=self.state()
        expected=[tuple('STOPPED'if i==2 and row[0]==self.m['old_package_sha256']else v
                        for i,v in enumerate(row))for row in before['runs']]
        self.assertEqual(after,dict(before,runs=expected))
        self.assertFalse(any('UPDATE account_gate_scope' in q for q in self.trace))
        self.assertEqual([p.name for p in(self.oldbase/'state').iterdir()],[])
        self.assertEqual((self.work/'CUTOVER_IN_PROGRESS').read_bytes(),b'original start fence')
        self.assertEqual(dict(self.events)['SQL_COMMITTED']['authorized_changed_cells'],1)
        self.assertIn('SELECTION_COMMITTED',dict(self.events))

    def test_running_predecessor_keeps_trade_attempt_and_risk_records(self):
        from datetime import timedelta
        from test_live_first_entry_v1 import install_holdout_receipt

        candidate=self.candidate
        candidate.now-=timedelta(seconds=1)
        old_digest,files=candidate.package()
        install_holdout_receipt(candidate.consumer,old_digest,candidate.profile,
            files,candidate.now,candidate.expiry)
        old=candidate.prepare(old_digest)
        oldbase=self.o.ROOT/old_digest
        old_binding=oldbase/'input/binding.json'
        with self.consumer.connect()as c:
            c.execute('DELETE FROM runs WHERE digest=?',(self.m['old_package_sha256'],))
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(old_digest,))
            self.p['oldrow']=c.execute('SELECT run_id,status,prepared_at,record FROM runs WHERE digest=?',
                (old_digest,)).fetchone()
        self.p['previous'].pop(self.oldbase/'input/binding.json')
        self.p['previous'][old_binding]=old_binding.read_bytes()
        self.p['oldbase']=oldbase
        self.m.pop('uninitialized_predecessor')
        self.m.update(old_package_sha256=old_digest,old_run_id=old['run_id'],
            old_record_sha256=self.o.sha(self.o.blob(self.p['oldrow'][3])))
        self.p['selection']['live_entry_admission_sha256']=self.consumer.check_live_selection(
            self.m['package_sha256'],predecessor=old_digest)
        (oldbase/'state').mkdir(exist_ok=True)
        snapshots=[]
        for name in ('trades.live.sqlite','entry_attempts.sqlite3'):
            path=oldbase/'state'/name
            with contextlib.closing(sqlite3.connect(path)) as c, c:
                c.execute('CREATE TABLE retained (value TEXT)')
                c.execute('INSERT INTO retained VALUES (?)',(name+' closed fixture',))
            snapshots.append((path,R._logical_database(path,os.getuid())))
        before=self.state()
        old_trades,old_attempts=(value for _,value in snapshots)
        self.o.commit_selection(self.p,old_trades,old_attempts,{'state':'READONLY_FIXTURE'})
        expected=[tuple('STOPPED'if i==2 and row[0]==old_digest else v
                        for i,v in enumerate(row))for row in before['runs']]
        self.assertEqual(self.state(),dict(before,runs=expected))
        self.assertEqual([R._logical_database(path,os.getuid())for path,_ in snapshots],
                         [value for _,value in snapshots])
        self.assertEqual(dict(self.events)['SQL_COMMITTED']['authorized_changed_cells'],1)

    def assert_deferred_commit_stays_inspect_only(self,before):
        intent=self.o.SELECTION.read_bytes()
        self.assertEqual(json.loads(intent)['phase'],'SELECTION_COMMIT_INTENT')
        self.assertEqual(self.o.CONFIG.read_bytes(),self.p['previous'][self.o.CONFIG])
        with self.assertRaisesRegex(RuntimeError,'PREIMAGE_CHANGED_INSPECT'):
            self.commit()
        self.assertEqual(self.o.SELECTION.read_bytes(),intent)
        self.assertEqual(self.state(),before)
        self.assertFalse(any(q.startswith('UPDATE ')for q in self.trace))
        self.assertNotIn('SQL_COMMITTED',dict(self.events))

    def finish_with_isolated_actuators(self):
        self.p['held']={'transition_fd':-1}
        self.p['newrec']={'expires_at':self.candidate.expiry}
        self.p['oldrec']={'run_id':self.m['old_run_id']}
        self.p['D']['selection_lock']=lambda _:contextlib.nullcontext()
        with patch.object(self.o,'held_old_management'), \
             patch.object(self.o,'old_flat'), \
             patch.object(self.o,'venue_flat',return_value={'state':'READONLY_FIXTURE'}), \
             patch.object(R,'_quiet'), \
             patch.object(self.o,'existing_lock',return_value=contextlib.nullcontext()), \
             patch.object(self.o,'command') as command:
            try:
                return self.o.finish_after_post(self.p,-1)
            finally:
                command.assert_called_once_with(
                    ['/usr/bin/systemctl','stop','qf-native-'+self.m['old_run_id']+'.service'],120)

    def assert_failed_post_stops_without_restart(self,before,error_type):
        self.assert_deferred_commit_stays_inspect_only(before)
        self.assertEqual(dict(self.events)['FAILED_POST_INSPECT_ONLY'],{
            'error_type':error_type,'old_child_stop_requested':True,
            'commit_requested':True,'start_fence_marker_present':True,'old_parent_auto_restart':False,
        })

    def test_pending_order_intent_leaves_sql_and_original_records_untouched(self):
        from executor.account_gate_v1 import HELD
        with self.consumer.connect()as c:
            c.execute('INSERT INTO account_gate_intents VALUES(?,?)',('account',HELD[0]))
        before=self.state()
        with self.assertRaisesRegex(RuntimeError,'HELD_INTENT_DEFER'):
            self.finish_with_isolated_actuators()
        self.assert_failed_post_stops_without_restart(before,'RuntimeError')

    def test_withdrawn_admission_aborts_before_retiring_the_old_run(self):
        self.admission_receipt.unlink()
        before=self.state()
        with self.assertRaisesRegex(ContractError,'live_first_entry_admission_required'):
            self.finish_with_isolated_actuators()
        self.assert_failed_post_stops_without_restart(before,'LiveEntryReceiptPending')

    def test_crash_after_sql_requires_inspection_without_second_sql_or_order_write(self):
        original=self.o.publish
        def fail_final(p,path,raw,before):
            if path==self.o.CONFIG:raise RuntimeError('SIMULATED_AFTER_SQL_BEFORE_CONFIG')
            return original(p,path,raw,before)
        with patch.object(self.o,'publish',side_effect=fail_final):
            with self.assertRaisesRegex(RuntimeError,'SIMULATED_AFTER_SQL_BEFORE_CONFIG'):self.commit()
        interrupted=self.state()
        with self.assertRaisesRegex(RuntimeError,'PREIMAGE_CHANGED_INSPECT'):self.commit()
        self.assertEqual(self.state(),interrupted)
        self.assertEqual(sum(q.startswith("UPDATE runs SET status='STOPPED'")for q in self.trace),1)
        self.assertEqual(dict(self.events)['SQL_COMMITTED']['authorized_changed_cells'],1)
        self.assertNotIn('SELECTION_COMMITTED',dict(self.events))


class SeparateReceiverRelease(unittest.TestCase):
    def test_healthy_successor_reuses_receiver_and_reports_separate_execution_source(self):
        h=load('R187_OWNER_HUB_COORDINATE')
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);environ=root/'environ'
            environ.write_bytes(b'QF_RESEARCH_READ_SOURCE_COMMIT='+b'd'*40+
                b'\0QF_RESEARCH_FEEDBACK_V1=1\0QF_RESEARCH_TURNOVER_V1=1\0')
            def controller(**kw):
                value=Controller.__new__(Controller)
                value.run=Mock(return_value=subprocess.CompletedProcess([],0,b'123\n',b''));return value
            m=dict(source_commit='e'*40,receiver_source_commit='d'*40,old_run_id='healthy',
                tag='current',release='/current',standby='/current-standby',
                manifest_sha256='f'*64,profile_sha256='a'*64,standby_profile_sha256='b'*64)
            held=json.dumps(dict(old_parent_stopped=True,old_child_retained=True,
                old_new_entries_allowed=False,start_fence_armed=True)).encode()
            p=dict(m=m,D={'Controller':controller},before_post_hold_receipt=held)
            g=dict(read=lambda *a,**kw:held,held_old_management=Mock(),HOME=root,event=Mock())
            with patch('executor.live_ctl.Path',return_value=environ),patch.object(h,'helper_source')as helper:
                api=h.api_adopt(g,p)
                answer=h.ready_frame(g,p,api)
                self.assertEqual(answer['source_commit'],'e'*40)
                self.assertEqual(answer['receiver_source_commit'],'d'*40)
                self.assertTrue(answer['api_candidate_loaded'])
                self.assertFalse(api['api_adoption_performed']);helper.assert_not_called()
                g['event'].reset_mock()
                with self.assertRaisesRegex(ValueError,'intake_live_release_not_loaded'):
                    h.api_adopt(g,dict(p,m=dict(m,receiver_source_commit='f'*40)))
                g['event'].assert_not_called();helper.assert_not_called()
            self.assertEqual(h.target(p)['source_commit'],'e'*40)
            with self.assertRaisesRegex(RuntimeError,'FAILED_SUCCESSOR_TARGET_REQUIRED'):
                h.target(dict(p,m={k:v for k,v in m.items()if k!='standby_profile_sha256'}))

    def test_real_receiver_probe_accepts_frozen_api_without_claiming_executor_loaded(self):
        h=load('R187_OWNER_HUB_COORDINATE')
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);environ=root/'environ'
            environ.write_bytes(b'QF_RESEARCH_READ_SOURCE_COMMIT='+b'd'*40+
                b'\0QF_RESEARCH_FEEDBACK_V1=1\0QF_RESEARCH_TURNOVER_V1=1\0')
            def controller(**kw):
                value=Controller.__new__(Controller)
                value.run=Mock(return_value=subprocess.CompletedProcess([],0,b'123\n',b''));return value
            m={'uninitialized_predecessor':{'kind':'R185_EXECUTOR_IMPORT_FAILED'},
                'receiver_source_commit':'d'*40,'old_run_id':'failed',
                'source_commit':'e'*40,'tag':'new','release':'/new','standby':'/new-standby',
                'manifest_sha256':'f'*64,'profile_sha256':'a'*64,'standby_profile_sha256':'b'*64}
            held=json.dumps({'old_parent_stopped':True,'old_child_quiet':True,
                'old_child_retained':False,'old_new_entries_allowed':False,'start_fence_armed':True}).encode()
            p={'m':m,'D':{'Controller':controller},'before_post_hold_receipt':held}
            g={'read':lambda *a,**kw:held,'held_old_management':Mock(),'HOME':root}
            with patch('executor.live_ctl.Path',return_value=environ):
                with self.assertRaisesRegex(ValueError,'intake_live_release_not_loaded'):
                    controller().intake_ready(m['source_commit'])
                answer=h.ready_frame(g,p,None)
            self.assertEqual(answer['source_commit'],'e'*40)
            self.assertEqual(answer['receiver_source_commit'],'d'*40)
            self.assertTrue(answer['intake_ready']);self.assertNotIn('api_candidate_loaded',answer)


if __name__=='__main__':unittest.main()
