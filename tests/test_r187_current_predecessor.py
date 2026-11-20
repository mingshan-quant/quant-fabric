"""Current-predecessor preview/commit boundary; no services, venue or business keys."""
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import shlex
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE=Path(__file__).resolve().parents[1]/'deploy/owner_r187'


def load(name):
    spec=importlib.util.spec_from_file_location(name,SOURCE/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


class CurrentPredecessor(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);base=Path(tmp.name).resolve()
        self.h=load('R187_OWNER_HUB_COORDINATE');self.o=load('OWNER_R187_R166_SPLIT_DRAFT')
        self.h.WORK=base/'candidates/once';self.h.WORK.mkdir(parents=True)
        self.o.HOME=base/'home';self.o.ROOT=base/'consumer';self.o.ROOT.mkdir()
        self.o.CANDIDATES=self.h.WORK.parent
        for name in ('CONFIG','DEPLOY','SWITCH','DROP','WRAPPER','SELECTION'):
            path=base/name;path.write_bytes(b'unchanged');setattr(self.o,name,path)
        operator=self.h.WORK/'OWNER_R187_R166_SPLIT_DRAFT.py'
        operator.write_bytes((SOURCE/operator.name).read_bytes());self.o.__file__=str(operator)
        self.h.OPERATOR_SHA256=self.h.sha(operator.read_bytes())
        self.o.read=lambda p,**kw:Path(p).read_bytes()
        self.o.sql=lambda p:closing(sqlite3.connect(p))
        self.controller=Mock();self.D={'encoded':lambda v:json.dumps(v),'digest':lambda _: '7'*64,
            'policy_for':lambda _: {},'Controller':Mock(return_value=self.controller)}
        self.o.modules=Mock(return_value=self.D)
        self.o.verify_release=Mock(return_value=({'tag':'target'},None))
        self.plan={'schema':'R187_CURRENT_PREDECESSOR_PLAN_V1','source_commit':'2'*40,
            'receiver_source_commit':'3'*40,'tag':'target',
            'release':str(self.o.HOME/'06_services/research-executor-v1/releases/target'),
            'standby':str(self.o.HOME/'06_services/research-executor-v1/releases/target-standby'),
            'manifest_sha256':'6'*64,'profile_sha256':'8'*64,'standby_profile_sha256':'9'*64,
            'old_release':str(base/'parent'),'old_manifest_sha256':'a'*64,
            'old_financial_source_commit':'4'*40,'old_policy_hash':'7'*64,
            'commission_source':{'account_scope':['LIVE','binance','synthetic-account']}}
        raw=self.o.wire(self.plan);(self.h.WORK/'CURRENT_PREDECESSOR_PLAN.json').write_bytes(raw)
        self.h.CURRENT_PREDECESSOR_PLAN_SHA256=self.h.sha(raw)
        with sqlite3.connect(self.o.ROOT/'consumer.sqlite3')as c:
            c.execute('CREATE TABLE runs (digest TEXT,run_id TEXT,status TEXT,record TEXT)')
        self.set_predecessor('5'*64,'live-'+'1'*32)

    def set_predecessor(self,digest,run):
        record={'account_gate_scope':{'environment':'LIVE','exchange':'binance',
            'account_id':'synthetic-account','source_commit':'4'*40}}
        raw=json.dumps(record).encode();base=self.o.ROOT/digest
        for name in ('input/binding.json','control/native_current_start_attempt.json',
                'control/native_rotation_clock.json','input/config.json','input/manifest.json'):
            p=base/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        self.o.CONFIG.write_text(json.dumps({'selected_package_sha256':digest,
            'limits':{'release_root':self.plan['old_release']}}))
        with sqlite3.connect(self.o.ROOT/'consumer.sqlite3')as c:
            c.execute('DELETE FROM runs');c.execute('INSERT INTO runs VALUES (?,?,?,?)',
                (digest,run,'RUNNING',raw.decode()))

    def test_preview_does_not_freeze_previous_run_and_same_invocation_can_freeze_fresh_one(self):
        g=vars(self.o);self.h.bind_current_predecessor(g)
        oldpin=g['_PINNED_BEFORE_POST_META_SHA256']
        self.assertFalse((self.h.WORK/self.o.BEFORE_POST_META_NAME).exists())
        self.set_predecessor('b'*64,'live-'+'2'*32)
        self.h.bind_current_predecessor(g);pin=g['_PINNED_BEFORE_POST_META_SHA256']
        self.assertNotEqual(pin,oldpin)
        self.h._EXPECTED_BEFORE_POST_META_SHA256=pin
        self.h.freeze_current_predecessor(g,{'before_post_meta_sha256':pin})
        meta,actual=self.o.before_post_meta()
        self.assertEqual((actual,meta['old_run_id']),(pin,'live-'+'2'*32))
        self.assertNotIn('_READONLY_BEFORE_POST_META',g)
        self.assertEqual(meta['source_commit'],self.plan['source_commit'])

    def test_race_after_fresh_precheck_refuses_before_any_metadata_or_hold(self):
        g=vars(self.o);self.h.bind_current_predecessor(g)
        oldpin=g['_PINNED_BEFORE_POST_META_SHA256']
        self.set_predecessor('b'*64,'live-'+'2'*32);self.h.bind_current_predecessor(g)
        self.h._EXPECTED_BEFORE_POST_META_SHA256=oldpin
        with self.assertRaisesRegex(RuntimeError,'CURRENT_PRECHECK_PREIMAGE_CHANGED'):
            self.h.freeze_current_predecessor(g,{'before_post_meta_sha256':g['_PINNED_BEFORE_POST_META_SHA256']})
        self.assertFalse((self.h.WORK/self.o.BEFORE_POST_META_NAME).exists())

    def test_readonly_preview_cannot_enter_original_financial_hold(self):
        self.h.bind_current_predecessor(vars(self.o))
        with patch.object(self.o,'existing_lock')as lock:
            with self.assertRaisesRegex(RuntimeError,'READONLY_PREVIEW_CANNOT_HOLD'):
                with self.o.hold_before_post({'before_post':True}):self.fail('hold entered')
        lock.assert_not_called()

    def test_prior_metadata_or_unknown_attempt_is_never_rebound(self):
        for name in (self.o.BEFORE_POST_META_NAME,'ADOPTION_INTENT.json','CUTOVER_IN_PROGRESS'):
            with self.subTest(name=name):
                p=self.h.WORK/name;p.write_bytes(b'original unknown progress')
                with self.assertRaisesRegex(RuntimeError,'CURRENT_ATTEMPT_EXISTS_INSPECT'):
                    self.h.bind_current_predecessor(vars(self.o))
                self.assertEqual(p.read_bytes(),b'original unknown progress');p.unlink()
        self.o.modules.assert_not_called()

    def test_frozen_target_change_and_wrong_financial_identity_do_not_follow_current_automatically(self):
        p=self.h.WORK/'CURRENT_PREDECESSOR_PLAN.json';original=p.read_bytes()
        p.write_bytes(original+b' ')
        with self.assertRaisesRegex(RuntimeError,'CURRENT_PREDECESSOR_PLAN_CHANGED'):
            self.h.bind_current_predecessor(vars(self.o))
        p.write_bytes(original)
        with sqlite3.connect(self.o.ROOT/'consumer.sqlite3')as c:
            raw=c.execute('SELECT record FROM runs').fetchone()[0];d=json.loads(raw)
            d['account_gate_scope']['source_commit']='e'*40
            c.execute('UPDATE runs SET record=?',(json.dumps(d),))
        with self.assertRaisesRegex(RuntimeError,'CURRENT_PLAN_OLD_FINANCIAL_SOURCE_CHANGED'):
            self.h.bind_current_predecessor(vars(self.o))
        self.o.modules.assert_not_called();self.controller.intake_ready.assert_not_called()

    def test_remote_adopt_has_only_a_pinned_expected_hash_not_an_arbitrary_command(self):
        local=load('OWNER_R187_COORDINATED_ADOPT')
        argv=local.remote_argv('--adopt',expected_before_post_meta_sha256='a'*64)
        code=shlex.split(argv[-1])[-1]
        self.assertIn("'_EXPECTED_BEFORE_POST_META_SHA256': '"+'a'*64+"'",code)
        for mode,value in (('--precheck','a'*64),('--adopt','x'*64),('--resume','a'*64)):
            with self.subTest(mode=mode,value=value),self.assertRaisesRegex(RuntimeError,'CURRENT_PRECHECK_HASH_REQUIRED'):
                local.remote_argv(mode,expected_before_post_meta_sha256=value)

    def test_initial_local_call_passes_its_fresh_preview_hash_to_the_original_adopt(self):
        local=load('OWNER_R187_COORDINATED_ADOPT');local.OUT=self.h.WORK
        check={'hub':{'meta_sha256':'a'*64,'current_predecessor_plan_sha256':'b'*64}}
        with patch.object(local,'precheck',return_value=check),patch.object(local,'record'),\
             patch.object(local,'original',return_value={}),\
             patch.object(local.subprocess,'Popen',side_effect=RuntimeError('CAPTURE_ONLY'))as launch:
            with self.assertRaisesRegex(RuntimeError,'CAPTURE_ONLY'):local.adopt()
        code=shlex.split(launch.call_args.args[0][-1])[-1]
        self.assertIn("'_EXPECTED_BEFORE_POST_META_SHA256': '"+'a'*64+"'",code)


if __name__=='__main__':unittest.main()
