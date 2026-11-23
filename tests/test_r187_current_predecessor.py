"""Current-predecessor preview/commit boundary; no services, venue or business keys."""
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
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

    def freeze_predecessor(self):
        g=vars(self.o)
        self.h.bind_current_predecessor(g)
        pin=g['_PINNED_BEFORE_POST_META_SHA256']
        self.h._EXPECTED_BEFORE_POST_META_SHA256=pin
        self.h.freeze_current_predecessor(g,{'before_post_meta_sha256':pin})
        return g,pin

    def test_current_resume_read_only_dispatch_reuses_exact_frozen_metadata(self):
        g,pin=self.freeze_predecessor()
        meta_path=self.h.WORK/self.o.BEFORE_POST_META_NAME
        original=meta_path.read_bytes()
        with patch.object(self.h,'load_operator',return_value=g), \
             patch.object(self.h.sys,'argv',['entry','--resume-precheck']), \
             patch.object(self.h,'bind_current_predecessor')as preview, \
             patch.object(self.h,'resume_precheck',return_value={'financial_write':False})as recovery, \
             patch('builtins.print'):
            self.h.main()
        recovery.assert_called_once_with(g);preview.assert_not_called()
        self.assertEqual(meta_path.read_bytes(),original)
        self.h._EXPECTED_BEFORE_POST_META_SHA256='f'*64
        with self.assertRaises(RuntimeError):
            self.h.bind_current_recovery(g)
        self.assertEqual(meta_path.read_bytes(),original)
        self.assertNotEqual(pin,self.h._EXPECTED_BEFORE_POST_META_SHA256)

    def test_current_hold_accepts_only_original_transport_boundary(self):
        g,pin=self.freeze_predecessor()
        meta,_=self.o.before_post_meta()
        now=datetime.now(timezone.utc)
        def write(name,payload,seconds):
            path=self.h.WORK/(name+'.json')
            path.write_bytes(self.o.wire(dict(payload,atUTC=(now+timedelta(seconds=seconds)).isoformat())))
            return path
        intent=write('ADOPTION_INTENT',dict(state='READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN',
            old_run=meta['old_run_id'],old_package_sha256=meta['old_package_sha256'],
            source_commit=meta['source_commit']),0)
        hold=write('BEFORE_POST_PARENT_HELD',dict(old_parent_stopped=True,old_child_retained=True,
            start_fence_armed=True,old_child_quiet=False,old_new_entries_allowed=False,
            new_run_required=False),1)
        api=write('R187_API_LOADED_BEFORE_MINI',dict(state='API_RECEIVER_ALREADY_LOADED',
            source_commit=meta['receiver_source_commit'],api_adoption_performed=False,
            intake_ready_passed=True),2)
        ready=write('R187_CURRENT_PUBLICATION_READY',dict(before_post_meta_sha256=pin,
            originals={p.name:self.h.sha(p.read_bytes()) for p in (intent,hold,api)},
            commission=dict(state='CURRENT_EXECUTION_FEE_PUBLISHED',cache_published=True,
                sha256='a'*64,reader_source_commit=meta['source_commit'])),3)
        write('BEFORE_POST_HOLD_FAILED_INSPECT_ONLY',dict(error_type='RuntimeError',
            possible_post=True,api_adoption_requested=False,old_parent_auto_restart=False),4)
        write('R187_HUB_COORDINATION_FAILED_INSPECT_ONLY',dict(
            error_code='PUBLICATION_EOF_INSPECT_NO_REPLAY',old_parent_auto_restart=False),5)
        originals,fee=self.h.current_held_publication(g,meta,pin)
        self.assertEqual(fee['sha256'],'a'*64)
        self.assertEqual(originals[ready.name],ready.read_bytes())
        with self.subTest('later financial stage'):
            marker=self.h.WORK/'R187_EXACT_PUBLICATION_RECEIVED.json'
            marker.write_text('{}')
            with self.assertRaisesRegex(RuntimeError,'LATER_STAGE_EXISTS_INSPECT_NO_REPLAY'):
                self.h.current_held_publication(g,meta,pin)
            marker.unlink()
        with self.subTest('different receiver evidence'):
            api.write_bytes(api.read_bytes()+b' ')
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PUBLICATION_ORIGINAL_CHANGED'):
                self.h.current_held_publication(g,meta,pin)

    def test_current_resume_uses_verified_packet_before_any_resume_write(self):
        g,pin=self.freeze_predecessor()
        meta,_=self.o.before_post_meta()
        carrier=b'original fee carrier'
        packet={'digest':'b'*64}
        now=datetime.now(timezone.utc)
        p0={'m':meta,'before_post_meta_sha256':pin,'public':{},'api':{},
            'original_fee_publication':{'sha256':self.h.sha(carrier),
                'valid_until':(now+timedelta(minutes=5)).isoformat()}}
        event=Mock();publish=Mock();prepare=Mock(return_value='prepared')
        g.update(CFGDIR=self.h.WORK,existing_lock=lambda _:nullcontext('transition'),
            read=lambda path,**kw: carrier if Path(path).name=='COMMISSION_CURRENT.json' else Path(path).read_bytes(),
            window=Mock(),event=event,
            current_execution_commission=publish,prepare=prepare,finish_after_post=Mock(return_value='loaded'))
        with patch.object(self.h,'recover_held',return_value=p0), \
             patch.object(self.h,'read_publication',return_value=packet), \
             patch.object(self.h,'exact_receipt',side_effect=RuntimeError('WRONG_RECEIPT'))as receipt, \
             patch.object(self.h,'prepare_exact',return_value='verified')as exact, \
             patch.object(self.h,'bind_dynamic_meta'),patch.object(self.h,'ready_frame',return_value={}), \
             patch('builtins.print'):
            with self.assertRaisesRegex(RuntimeError,'WRONG_RECEIPT'):
                self.h.resume(g)
            event.assert_not_called();publish.assert_not_called();prepare.assert_not_called();exact.assert_not_called()
            receipt.side_effect=None
            receipt.reset_mock()
            valid_until=p0['original_fee_publication']['valid_until']
            p0['original_fee_publication']['valid_until']=(now-timedelta(seconds=1)).isoformat()
            with self.assertRaisesRegex(RuntimeError,'CURRENT_HELD_FEE_EXPIRED_INSPECT_NO_REPLAY'):
                self.h.resume(g)
            event.assert_not_called();publish.assert_not_called();prepare.assert_not_called();exact.assert_not_called()
            self.assertNotIn('_CURRENT_RESUME_INTENT_WRITTEN',g)
            p0['original_fee_publication']['valid_until']=valid_until
            receipt.reset_mock()
            self.assertEqual(self.h.resume(g)['loaded'],'loaded')
            self.assertEqual([call.kwargs for call in receipt.call_args_list],[{'record':False},{}])
        event.assert_called_once_with(self.h.WORK,'R187_CURRENT_RESUME_INTENT',{})
        g['finish_after_post'].assert_called_once_with('prepared','transition')
        publish.assert_not_called()

    def test_losing_resumer_cannot_write_another_process_failure(self):
        g,pin=self.freeze_predecessor()
        original=self.h.WORK/'R187_CURRENT_RESUME_INTENT.json'
        original.write_text('original receipt from first invocation')
        event=Mock()
        g['event']=event
        with patch.object(self.h,'load_operator',return_value=g), \
             patch.object(self.h.sys,'argv',['entry','--resume']), \
             patch.object(self.h,'resume',side_effect=BlockingIOError),patch('builtins.print'):
            self.assertEqual(self.h.main(),1)
        event.assert_not_called()
        self.assertEqual(original.read_text(),'original receipt from first invocation')
        self.assertEqual(self.h._EXPECTED_BEFORE_POST_META_SHA256,pin)

    def test_current_mini_resume_requires_one_original_forward_receipt(self):
        local=load('OWNER_R187_COORDINATED_ADOPT')
        local.OUT=self.h.WORK;local.HEALTHY_REFRESH_PLAN_SHA256='d'*64
        pin='a'*64;plan='b'*64;container='c'*64
        current={'state':'ORIGINAL_OWNER_HOLD_RECOVERED_READONLY','before_post_meta_sha256':pin,
            'current_predecessor_plan_sha256':plan,'old_run':'prior','source_commit':'1'*40,
            'financial_write':False}
        intent={'hub':{'meta_sha256':pin,'current_predecessor_plan_sha256':plan,'public':current},
            'healthy_refresh':{'plan_sha256':local.HEALTHY_REFRESH_PLAN_SHA256,'new_container_id':container},
            'forward_outbox_before':{'rows':[{'digest':'old'}]}}
        receipt=dict(digest='new',receipt_id='same',archive_sha256='2'*64,
            expires_at='later',status='VERIFIED',expired=False)
        answer=subprocess.CompletedProcess([],0,json.dumps(current).encode(),b'')
        reader=Mock(return_value={'rows':[dict(receipt,digest='old'),receipt]})
        with patch.object(local,'healthy_refresh_profile',return_value={'new_container_id':container}), \
             patch.object(local.subprocess,'run',return_value=answer)as ssh, \
             patch.object(local,'original',return_value={'read_original_forward_rows':reader})as helpers:
            result=local.current_resume_precheck(intent)
            self.assertEqual(result['original_receipt'],receipt)
            self.assertFalse(result['financial_write'])
            code=shlex.split(ssh.call_args.args[0][-1])[-1]
            self.assertIn(repr(local.REMOTE),code)
            self.assertIn(repr(pin),code)
            reader.assert_called_once_with(container,{'old'})
            helpers.assert_called_once_with('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
            reader.return_value={'rows':[receipt,dict(receipt,digest='another')]}
            with self.assertRaisesRegex(RuntimeError,'CURRENT_ORIGINAL_FORWARD_RECEIPT_AMBIGUOUS_OR_MISSING_INSPECT'):
                local.current_resume_precheck(intent)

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
