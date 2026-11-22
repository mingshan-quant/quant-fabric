"""Real temp files/SQLite; venue, kernel and release-loading remain fixtures."""
from contextlib import contextmanager
from datetime import datetime, timezone
import copy
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from executor.account_gate_v1 import digest, encoded
from executor.position_policy import policy_for, validate_policy
from executor.native_recovery_v1 import _logical_database

BASE=Path(__file__).resolve().parents[1]/'deploy/owner_r187'
def load(name):
    s=importlib.util.spec_from_file_location(name,BASE/(name+'.py'))
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


class PartialHeldResume(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        self.o=load('OWNER_R187_R166_SPLIT_DRAFT');self.h=load('R187_OWNER_HUB_COORDINATE')
        o=self.o;o.CANDIDATES=self.root/'candidates';o.CANDIDATES.mkdir()
        self.work=o.CANDIDATES/'current';self.work.mkdir();self.h.WORK=self.work
        original=o.CANDIDATES/'original';original.mkdir()
        o.ROOT=self.root/'packages';oldbase=o.ROOT/('a'*64)
        for p in ('input','control','state'):(oldbase/p).mkdir(parents=True,exist_ok=True)
        for key in ('CONFIG','DEPLOY','SWITCH','DROP','WRAPPER','SELECTION'):
            setattr(o,key,self.root/key.lower())
        o.read=lambda p,**kw:Path(p).read_bytes()  # Fixture owner, not Root ownership proof.
        policy=copy.deepcopy(self.h.FIXED['policy']);account=encoded(['LIVE','binance','fixture-account'])
        scope={'environment':'LIVE','exchange':'binance','account_id':'fixture-account',
            'source_commit':'b'*40,'account_policy':{k:v for k,v in policy.items()if k!='signal_ttl_seconds'},
            'signal_ttl_seconds':60,'credentials_file':'never-opened','credentials_identity':'fixture'}
        record={'mode':'LIVE','account_gate_scope':scope,'run_id':'live-fixture'}
        binding=json.dumps(record).encode();selected=b'{"new_run":"live-fixture"}'
        failure=b'{"error_code":"UNKNOWN_NEW_LOAD_INSPECT_NO_REPEAT","old_parent_auto_restart":false}'
        (original/'SELECTION_COMMITTED.json').write_bytes(selected)
        (original/'R187_HUB_RESUME_R258_FAILED_INSPECT_ONLY.json').write_bytes(failure)
        bootstrap=b'fixture known import failure, never executed';o.FAILED_BOOTSTRAP_SHA256=o.sha(bootstrap)
        self.m={'work':str(self.work),'old_package_sha256':'a'*64,'old_run_id':'live-fixture',
            'old_record_sha256':o.sha(binding),'old_policy_hash':digest(policy),'account_scope':account,
            'source_commit':'c'*40,'receiver_source_commit':'d'*40,'tag':'new-tag',
            'release':str(self.root/'new-tag'),'standby':str(self.root/'new-tag-standby'),
            'manifest_sha256':'e'*64,'profile_sha256':'f'*64,'standby_profile_sha256':'1'*64,
            'old_release':str(self.root/'old-tag'),'old_manifest_sha256':'2'*64,
            'uninitialized_predecessor':{'kind':'R185_EXECUTOR_IMPORT_FAILED','work':str(original),
                'selection_sha256':o.sha(selected),'failure_sha256':o.sha(failure)},'preimages':{}}
        files={o.CONFIG:json.dumps({'selected_package_sha256':'a'*64,
                    'limits':{'release_root':self.m['old_release'],'uid':os.getuid()}}).encode(),
            o.DEPLOY:b'{"source_commit":"'+b'b'*40+b'"}',
            o.SWITCH:json.dumps({'enabled':True,'manage_existing':True,'phase':'ON','run_id':'live-fixture',
                'package_sha256':'a'*64,'source_commit':'b'*40}).encode(),
            o.DROP:b'[Service]\nUser=fixture\n',o.WRAPPER:b'fixture wrapper',
            oldbase/'input/binding.json':binding,oldbase/'input/config.json':b'{}',
            oldbase/'input/manifest.json':b'{}',oldbase/'input/qf_runtime_bootstrap.py':bootstrap,
            oldbase/'control/native_current_start_attempt.json':b'{}'}
        for path,raw in files.items():path.write_bytes(raw);self.m['preimages'][str(path)]=o.sha(raw)
        for path in (o.SELECTION,oldbase/'control/native_rotation_clock.json'):
            self.m['preimages'][str(path)]=None
        (oldbase/'control/entry_gate.json').write_text(json.dumps({'run_id':'live-fixture',
            'package_sha256':'a'*64,'new_entries_allowed':False}))
        stamp=lambda n:f'2026-11-16T09:00:0{n}+00:00'
        self.put('ADOPTION_INTENT',{'state':'READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN',
            'source_commit':'c'*40,'old_run':'live-fixture','old_package_sha256':'a'*64,'atUTC':stamp(0)})
        self.put('BEFORE_POST_PARENT_HELD',{'old_parent_stopped':True,'old_child_quiet':True,
            'old_child_retained':False,'old_new_entries_allowed':False,'start_fence_armed':True,
            'new_run_required':False,'atUTC':stamp(1)})
        self.put('BEFORE_POST_HOLD_FAILED_INSPECT_ONLY',{'error_type':'RuntimeError','possible_post':True,
            'api_adoption_requested':False,'old_parent_auto_restart':False,'atUTC':stamp(2)})
        self.put('R187_HUB_RESUME_FAILED_INSPECT_ONLY',{'error_code':'PUBLICATION_EOF_INSPECT_NO_REPLAY',
            'old_parent_auto_restart':False,'atUTC':stamp(3)})
        self.meta_pin='3'*64
        marker=o.marker_bytes({'before_post':True,'m':dict(self.m,operator_sha256='4'*64),
            'before_post_meta_sha256':self.meta_pin})
        self.m['operator_sha256']='4'*64
        (self.work/'CUTOVER_IN_PROGRESS').write_bytes(marker)
        o.DROP.write_bytes(o.fenced_drop(files[o.DROP],self.work/'CUTOVER_IN_PROGRESS'))
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB);'
            'CREATE TABLE account_gate_scope(scope TEXT,policy_hash TEXT);'
            'CREATE TABLE account_gate_intents(scope TEXT,state TEXT);')
        self.db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('a'*64,'live-fixture','UNVERIFIED','fixture',binding))
        self.db.execute('INSERT INTO account_gate_scope VALUES(?,?)',(account,digest(policy)));self.db.commit()
        parent=self
        class Consumer:
            directory=parent.root
            @contextmanager
            def connect(self):yield parent.db
            def _authoritative(self,r):return r
        self.receiver=Mock()
        class Reads:
            def __init__(self,*a,**k):pass
            def snapshot(self):return {'observed_at':datetime.now(timezone.utc).isoformat(),
                'modes_ok':True,'positions':[],'open_orders':[],'sources':{'fixture_only':True}}
            def permissions(self):return {'fixture_allowed':True}
        old=NS(limits=NS(uid=os.getuid()),_inspect=lambda _unit:None)
        D={'ReadOnlyConsumer':Consumer,'encoded':encoded,'digest':digest,'policy_for':policy_for,
            'validate_policy':validate_policy,'Controller':lambda **_:self.receiver,'BinanceReads':Reads,
            'N':NS(NativeSupervisor=lambda *_:old,NativeLimits=lambda **k:NS(**k)),
            'R':NS(_quiet=Mock(),_logical_database=_logical_database)}
        def verify(path,*args):
            if path==self.m['old_release']:return {'source_commit':'b'*40},{}
            return {'tag':'new-tag'},{'source_commit':'c'*40,'account_policy':scope['account_policy'],
                'signal_ttl_seconds':60,'support_directory':path}
        self.g=dict(o.__dict__,before_post_meta=lambda:(self.m,self.meta_pin),modules=lambda _:D,
            verify_release=verify,event=Mock(side_effect=AssertionError('original event changed')),
            HOME=self.root,CFGDIR=self.root,existing_lock=lambda _:__import__('contextlib').nullcontext(19))
        self.g['D_fixture']=D

    def put(self,name,value):
        (self.work/(name+'.json')).write_text(json.dumps(value,sort_keys=True)+'\n')

    def snapshot(self):
        return ({str(p.relative_to(self.root)):p.read_bytes()for p in self.root.rglob('*')if p.is_file()},
            list(self.db.iterdump()))

    def recover(self):
        with patch.object(self.h,'helper_source')as helper:
            result=self.h.recover_failed_selected_hold(self.g)
        helper.assert_called_once_with(self.g,'R187_PREPARE_EXACT_CANDIDATE.py');return result

    def test_full_held_readonly_path_reuses_original_sql_and_fence(self):
        before=self.snapshot();p=self.recover()
        self.assertTrue(p['recovered_failed_hold']);self.assertEqual(p['oldrec']['run_id'],'live-fixture')
        self.assertEqual(p['flat']['original_databases']['trades.live.sqlite'],{'absent':True})
        self.assertNotIn('trades',p['flat']);self.assertNotEqual(p['previous'][self.o.DROP],self.o.DROP.read_bytes())
        self.assertEqual(self.snapshot(),before);self.g['event'].assert_not_called()

    def test_future_worker_predecessor_recovery_uses_prepared_profile_pin(self):
        old_verify=self.g['verify_release']
        expected='9'*64
        manifest=dict(source_commit='p'*40,scope='INACTIVE_PARENT_AND_FUTURE_WORKER_ONLY',
                      runtime_financial_profile_separate=True,live_prepare_profile_sha256=expected)
        self.g['verify_release']=lambda path,*args: ((manifest,{'source_commit':'b'*40})
            if path==self.m['old_release'] else old_verify(path,*args))
        binding=self.o.ROOT/('a'*64)/'input/binding.json'
        row=json.loads(binding.read_bytes())
        for prior in (expected,'8'*64):
            row['native_profile_sha256']=prior
            raw=json.dumps(row).encode()
            binding.write_bytes(raw)
            self.db.execute('UPDATE runs SET record=?',(raw,))
            self.m['old_record_sha256']=self.o.sha(raw)
            self.m['preimages'][str(binding)]=self.o.sha(raw)
            before=self.snapshot()
            if prior==expected:
                self.assertEqual(self.recover()['oldrec']['native_profile_sha256'],expected)
            else:
                with self.assertRaisesRegex(RuntimeError,'OLD_RELEASE_SOURCE_CHANGED'):
                    self.recover()
            self.assertEqual(self.snapshot(),before)
        self.g['event'].assert_not_called()

    def test_unknown_later_stages_cannot_reuse_held_prefix(self):
        for name in ('R187_EXACT_PUBLICATION_RECEIVED.json','SQL_COMMITTED.json','APPLIED.json',
                     'R187_HELD_RESUME_INTENT.json','R187_HELD_RESUME_FAILED_INSPECT_ONLY.json'):
            p=self.work/name;p.write_bytes(b'unknown');before=self.snapshot()
            with self.subTest(name=name),self.assertRaisesRegex(RuntimeError,'LATER_HELD_STAGE'):
                self.recover()
            self.assertEqual(self.snapshot(),before);p.unlink()

    def test_wrong_receipt_or_physical_marker_stays_inspect(self):
        for name,key,value in [('ADOPTION_INTENT','old_run','wrong'),
                ('BEFORE_POST_PARENT_HELD','old_child_quiet',1),
                ('R187_HUB_RESUME_FAILED_INSPECT_ONLY','error_code','UNKNOWN_POST')]:
            f=self.work/(name+'.json');raw=f.read_bytes();v=json.loads(raw);v[key]=value;self.put(name,v)
            before=self.snapshot()
            with self.subTest(name=name),self.assertRaises(RuntimeError):self.recover()
            self.assertEqual(self.snapshot(),before);f.write_bytes(raw)
        f=self.work/'CUTOVER_IN_PROGRESS';f.write_bytes(b'changed');before=self.snapshot()
        with self.assertRaisesRegex(RuntimeError,'ORIGINAL_START_MARKER_CHANGED'):self.recover()
        self.assertEqual(self.snapshot(),before)

    def test_sql_changes_and_real_transaction_state_are_not_relabelled_empty(self):
        self.db.execute("UPDATE runs SET status='RUNNING'");before=self.snapshot()
        with self.assertRaisesRegex(RuntimeError,'RUN_ROW_CHANGED'):self.recover()
        self.assertEqual(self.snapshot(),before);self.db.execute("UPDATE runs SET status='UNVERIFIED'")
        path=self.o.ROOT/('a'*64)/'state/trades.live.sqlite';path.write_bytes(b'not discardable')
        before=self.snapshot()
        with self.assertRaises((RuntimeError,ValueError,sqlite3.DatabaseError)):self.recover()
        self.assertEqual(self.snapshot(),before)

    def test_orphan_new_attempt_markers_do_not_enter_fresh_hold(self):
        for path in list(self.work.iterdir()):path.unlink()
        for name in ('R187_HELD_RESUME_INTENT.json','R187_HELD_RESUME_FAILED_INSPECT_ONLY.json'):
            path=self.work/name;path.write_bytes(b'unknown')
            with self.subTest(name=name),patch.object(self.h,'prepare_checked')as fresh,\
                 self.assertRaisesRegex(RuntimeError,'LATER_HELD_STAGE'):
                self.h.resume_precheck(self.g)
            fresh.assert_not_called();path.unlink()

    def test_report_window_defers_before_new_effect_or_wait(self):
        p=self.recover();effects={k:Mock()for k in ('event','current_execution_commission','hold_before_post','finish_after_post')}
        g=dict(self.g,**effects,window=Mock(side_effect=RuntimeError('WAIT_0630_0730_JST')))
        with patch.object(self.h,'recover_failed_selected_hold',return_value=p),\
             patch.object(self.h,'read_publication')as read,patch.object(self.h,'ready_frame')as ready,\
             self.assertRaisesRegex(RuntimeError,'WAIT_0630_0730_JST'):
            self.h.resume(g)
        for effect in effects.values():effect.assert_not_called()
        read.assert_not_called();ready.assert_not_called()
