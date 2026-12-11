"""Current-predecessor preview/commit boundary; no services, venue or business keys."""
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from real_stdin import real_stdin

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
            'commission_source':{'account_scope':['LIVE','binance','synthetic-account'],'max_age_seconds':600}}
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

    def test_frozen_plan_rejects_unknown_or_repeated_required_commission_pairs(self):
        key = 'required_execution_commission_pairs'
        pairs = ['ETH/USDT:USDT', 'SOL/USDT:USDT']
        self.plan['commission_source']['coverage'] = {'pairs': pairs}
        g = vars(self.o)
        for value in (pairs, [pairs[0]], [pairs[0], pairs[0]], ['BTC/USDT:USDT', pairs[0]]):
            self.plan[key] = value
            raw = self.o.wire(self.plan)
            (self.h.WORK/'CURRENT_PREDECESSOR_PLAN.json').write_bytes(raw)
            self.h.CURRENT_PREDECESSOR_PLAN_SHA256 = self.h.sha(raw)
            if value == pairs:
                self.assertEqual(self.h.current_predecessor_plan(g)[key], value)
            else:
                with self.assertRaisesRegex(RuntimeError, 'CURRENT_PLAN_REQUIRED_COMMISSION_PAIRS'):
                    self.h.current_predecessor_plan(g)

    def test_optional_role_pin_is_bound_to_the_frozen_plan_and_recovery(self):
        key='standby_manifest_sha256'
        path=self.h.WORK/'CURRENT_PREDECESSOR_PLAN.json'

        def plan(value):
            self.plan[key]=value
            raw=self.o.wire(self.plan)
            path.write_bytes(raw)
            self.h.CURRENT_PREDECESSOR_PLAN_SHA256=self.h.sha(raw)

        plan(None)
        with self.assertRaisesRegex(RuntimeError,'STANDBY_MANIFEST_PIN_REQUIRED'):
            self.h.current_predecessor_plan(vars(self.o))
        plan('b'*64)
        with patch.object(self.o,'verify_standby_release',None,create=True):
            with self.assertRaisesRegex(RuntimeError,'STANDBY_ROLE_OPERATOR_REQUIRED'):
                self.h.bind_current_predecessor(vars(self.o))
        self.o.verify_standby_release=Mock(return_value=({'tag':'target'},{}))
        g,pin=self.freeze_predecessor()
        self.o.verify_standby_release.assert_called_once_with(self.plan,{'tag':'target'},None)
        meta,_=self.o.before_post_meta()
        self.assertEqual(meta[key],'b'*64)
        self.assertEqual(self.h.target({'m':meta})[key],'b'*64)
        self.h._EXPECTED_BEFORE_POST_META_SHA256=pin
        self.assertEqual(self.h.bind_current_recovery(g)[key],'b'*64)
        plan('c'*64)
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RESUME_PLAN_CHANGED'):
            self.h.bind_current_recovery(g)
        del self.plan[key]
        raw=self.o.wire(self.plan)
        path.write_bytes(raw)
        self.h.CURRENT_PREDECESSOR_PLAN_SHA256=self.h.sha(raw)
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RESUME_PLAN_CHANGED'):
            self.h.bind_current_recovery(g)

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
        self.assertTrue(g['_CURRENT_ADOPT_META_WRITTEN'])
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

    def test_legacy_target_without_live_selection_rejects_before_observing_predecessor(self):
        from executor import freqtrade_consumer

        class LegacyConsumer(freqtrade_consumer.Consumer):
            check_live_selection = None

        operator=load('OWNER_R187_R166_SPLIT_DRAFT')
        target=dict(source_commit=operator.SOURCE_BASE,release=str(self.h.WORK),
                    manifest_sha256='a'*64,profile_sha256='b'*64,tag='target',
                    old_release='unused',old_manifest_sha256='c'*64,old_package_sha256='e'*64)
        with (patch.object(operator,'before_post_meta',return_value=(target,'d'*64)),
              patch.object(operator,'verify_release',return_value=({'tag':'target'},{})),
              patch.object(operator.os,'geteuid',return_value=0),
              patch.dict(operator.os.environ),patch.object(operator.sys,'path',list(operator.sys.path)),
              patch.object(freqtrade_consumer,'Consumer',LegacyConsumer),
              patch.object(operator,'read_preimages',side_effect=AssertionError('predecessor observed'))as observe,
              patch.object(operator,'current_execution_commission')as commission):
            with self.assertRaisesRegex(RuntimeError,'TARGET_LIVE_SELECTION_UNSUPPORTED'):
                operator.prepare_before_post()
        observe.assert_not_called()
        commission.assert_not_called()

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
            original=api.read_bytes()
            api.write_bytes(original+b' ')
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PUBLICATION_ORIGINAL_CHANGED'):
                self.h.current_held_publication(g,meta,pin)
            api.write_bytes(original)
        with self.subTest('terminated caller with durable READY'):
            root_stop=self.h.WORK/'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json'
            root_stop.unlink()
            with self.assertRaisesRegex(RuntimeError,'CURRENT_HELD_TRANSPORT_FAILURE_INCOMPLETE'):
                self.h.current_held_publication(g,meta,pin)
            (self.h.WORK/'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json').unlink()
            payload=json.loads(ready.read_bytes())
            payload['publication_until']=(now+timedelta(minutes=9)).isoformat()
            ready.write_bytes(self.o.wire(payload))
            originals,_=self.h.current_held_publication(g,meta,pin)
            self.assertEqual(originals[ready.name],ready.read_bytes())

    def test_readonly_resume_rechecks_hold_only_with_transition_lock(self):
        g,_=self.freeze_predecessor()
        g.update(CFGDIR=self.h.WORK,existing_lock=Mock(side_effect=BlockingIOError))
        with patch.object(self.h,'recover_held')as recover:
            with self.assertRaises(BlockingIOError):
                self.h.resume_precheck(g)
            recover.assert_not_called()

    @real_stdin
    def test_initial_publication_gets_fresh_fee_after_slow_hold(self):
        g,pin=self.freeze_predecessor()
        meta,_=self.o.before_post_meta()
        original=datetime(2026,11,24,tzinfo=timezone.utc)
        order=[]
        class Clock(datetime):
            at=original

            @classmethod
            def now(cls,tz=None):
                return cls.at

        @contextmanager
        def hold(p):
            Clock.at+=timedelta(seconds=104)
            order.append('held')
            yield

        def capture(p,**kwargs):
            self.assertEqual(kwargs,{'publish':True,'refresh':True})
            self.assertEqual(order,['held','receiver'])
            order.append('fresh')
            return dict(sha256='f'*64,valid_until=(Clock.at+timedelta(minutes=10)).isoformat())

        def event(work,name,body):
            (work/(name+'.json')).write_text(json.dumps(dict(body,atUTC=Clock.at.isoformat())))

        for name in ('ADOPTION_INTENT','BEFORE_POST_PARENT_HELD','R187_API_LOADED_BEFORE_MINI'):
            event(self.h.WORK,name,{})
        p0=dict(m=meta,before_post_meta_sha256=pin,transition_fd='root')
        g.update(hold_before_post=hold,current_execution_commission=capture,event=event,
                 prepare=Mock(return_value='prepared'),finish_after_post=Mock(return_value='loaded'))
        with patch.object(self.h,'datetime',Clock),patch.object(self.h,'prepare_checked',return_value=p0), \
             patch.object(self.h,'freeze_current_predecessor'), \
             patch.object(self.h,'api_adopt',side_effect=lambda *args:order.append('receiver')), \
             patch.object(self.h,'read_publication',return_value={})as wait, \
             patch.object(self.h,'require_original_fee_carrier'),patch.object(self.h,'exact_receipt'), \
             patch.object(self.h,'prepare_exact'),patch.object(self.h,'bind_dynamic_meta'), \
             patch.object(self.h,'ready_frame',return_value={}),patch('builtins.print'):
            self.assertEqual(self.h.adopt(g)['loaded'],'loaded')
        root_until=datetime.fromisoformat(p0['publication_until'])
        self.assertEqual(root_until,original+timedelta(seconds=104+570))
        self.assertEqual(wait.call_args.kwargs,{'timeout':570})
        ready=json.loads((self.h.WORK/'R187_CURRENT_PUBLICATION_READY.json').read_bytes())
        self.assertEqual(ready['publication_until'],p0['publication_until'])

    def test_known_short_fee_lifetime_refuses_before_any_metadata_or_hold(self):
        g=vars(self.o)
        hold=Mock()
        g['hold_before_post']=hold
        context={'m':{'commission_source':{'max_age_seconds':60}}}
        with patch.object(self.h,'prepare_checked',return_value=context), \
             patch.object(self.h,'freeze_current_predecessor')as freeze:
            with self.assertRaisesRegex(RuntimeError,'CURRENT_FEE_MAX_AGE_TOO_SHORT_BEFORE_HOLD'):
                self.h.adopt(g)
        freeze.assert_not_called()
        hold.assert_not_called()

    def test_losing_adopt_cannot_write_owner_transport_failure(self):
        g=vars(self.o)
        original=self.h.WORK/self.o.BEFORE_POST_META_NAME
        original.write_text('immutable intent from the other invocation')
        event=Mock()
        g['event']=event
        with patch.object(self.h,'load_operator',return_value=g), \
             patch.object(self.h.sys,'argv',['entry','--adopt']),patch('builtins.print'):
            self.assertEqual(self.h.main(),1)
        event.assert_not_called()
        self.assertNotIn('_CURRENT_ADOPT_META_WRITTEN',g)
        self.assertEqual(original.read_text(),'immutable intent from the other invocation')

    def test_mini_publication_budget_uses_durable_absolute_deadline(self):
        local=load('OWNER_R187_COORDINATED_ADOPT')
        start=datetime(2026,11,24,tzinfo=timezone.utc)
        class Clock(datetime):
            at=start+timedelta(seconds=31)

            @classmethod
            def now(cls,tz=None):
                return cls.at
        hold={'publication_until':(start+timedelta(seconds=570)).isoformat(),
              'current_execution_commission':{'valid_until':(start+timedelta(seconds=600)).isoformat()}}
        with patch.object(local,'datetime',Clock),patch.object(local.time,'monotonic',return_value=100):
            self.assertEqual(local.publication_deadline(hold,current=True),100+509)
            self.assertEqual(local.publication_deadline({},current=False),100+570)
            Clock.at=start+timedelta(seconds=541)
            with self.assertRaisesRegex(RuntimeError,'CURRENT_HUB_PUBLICATION_WINDOW_EXHAUSTED'):
                local.publication_deadline(hold,current=True)

    @real_stdin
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

    def timed_intake(self, *, timely=True, dynamic=True, protected_fee=False, recent=False):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from executor import intake_v1
        from producer import contract_v1 as signature
        from producer.package_v1 import build

        g,pin=self.freeze_predecessor()
        meta,_=self.o.before_post_meta()
        now=datetime.now(timezone.utc)
        finish=now+timedelta(hours=2)
        captured=now-timedelta(minutes=3 if recent else 15)
        expiry=captured+timedelta(minutes=10)
        stamp=lambda value:value.isoformat().replace('+00:00','Z')
        pairs=['ETH/USDT:USDT','SOL/USDT:USDT']
        carrier=b'synthetic captured commission original'
        if protected_fee:
            from test_current_commission_provider import CurrentCommission
            fixture=CurrentCommission()
            self.addCleanup(fixture.doCleanups)
            fixture.setUp()
            fixture.now=captured
            fixture.provider.policy.update(account_scope=self.plan['commission_source']['account_scope'],
                reader_source_commit=meta['source_commit'],max_age_seconds=600)
            fixture.record['account_gate_scope']['account_id']=fixture.provider.policy['account_scope'][2]
            carrier=fixture.provider.capture(fixture.record)['raw']
        fee=dict(sha256=self.h.sha(carrier),observed_at=stamp(captured),valid_until=stamp(expiry),
            reader_source_commit=meta['source_commit'],account_scope=self.plan['commission_source']['account_scope'],
            obtained_pairs=pairs)
        policy=dict(schema_version=1,mode='ROOT_CURRENT_V1',producer_id='research-01',
            reader_source_commit=fee['reader_source_commit'],account_scope=fee['account_scope'],
            model_valid_until={pair:stamp(finish)for pair in pairs})
        evidence=dict(data_interval='SYNTHETIC_ONLY',data_sha256='0'*64,freqtrade_version='2026.10',
            fee_basis='TEST_ESTIMATE',funding_basis='TEST_UNKNOWN',trade_count='UNKNOWN',
            profit=0,max_drawdown=0,walk_forward='UNKNOWN',double_cost='UNKNOWN',lookahead='UNKNOWN',
            recursive='UNKNOWN',decision='TEST',generated_at=stamp(captured),execution_fee_basis=fee['sha256'])
        if dynamic:evidence['execution_commission_read']=policy
        payload=self.h.WORK/'test-incoming';payload.mkdir()
        (payload/'strategy.py').write_text('class Synthetic: pass\n')
        (payload/'params.json').write_text('{}')
        (payload/'evidence.json').write_text(json.dumps(evidence))
        (payload/'config_fragment.json').write_text(json.dumps(dict(pairs=pairs,timeframe='1m',
            trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')))
        key=Ed25519PrivateKey.generate()
        archive=build(payload,dict(schema_version=1,producer_id='research-01',package_version='synthetic',
            strategy_class='Synthetic',generated_at=stamp(captured+timedelta(minutes=2)),
            expires_at=stamp(finish),test=True),key)
        manifest,_=intake_v1.unpack(archive)
        directory=self.o.HOME/'14_ledgers/research_intake_v1'
        directory.parent.mkdir(parents=True)
        api=intake_v1.Intake(directory)
        api.register('research-01',key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),
            manifest,trusted_receipt_sha256='f'*64,receiver='Main')
        original_time=(now-timedelta(seconds=1) if recent else
                       expiry-timedelta(seconds=1) if timely else expiry)
        with patch.object(intake_v1,'datetime',Mock(now=Mock(return_value=original_time))):
            accepted=api.package(archive)
        self.assertEqual(accepted['status'],'VERIFIED')
        packet=dict(digest=accepted['manifest_sha256'],receipt_id=accepted['receipt_id'],
            archive_sha256=self.h.sha(archive),expires_at=manifest['expires_at'])
        p0=dict(m=meta,before_post_meta_sha256=pin,public={},api={},original_fee_publication=fee,
            publication_ready_at=captured+timedelta(minutes=1),
            publication_until=(expiry-timedelta(seconds=30)).isoformat(),
            D={'identity_hash':signature.identity_hash,'validate_manifest':signature.validate_manifest,
               'verify':signature.verify,'unpack':intake_v1.unpack,'validate_contents':intake_v1.validate_contents})
        g.update(CFGDIR=self.h.WORK,existing_lock=lambda _:nullcontext('transition'),window=Mock(),
            read=lambda path,**kw:carrier if path.name=='COMMISSION_CURRENT.json' else path.read_bytes(),
            event=Mock(),current_execution_commission=Mock(),prepare=Mock(return_value='prepared'),
            finish_after_post=Mock(return_value='loaded'))
        @contextmanager
        def readonly(path):
            # Mirror the field transaction without requiring root ownership
            # of the test's temporary SQLite database.
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,isolation_level=None))as db:
                db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN')
                yield db
        g['sql']=readonly
        if protected_fee:
            p0['m']['commission_source']=fixture.provider.policy
            fixture.now=now-timedelta(seconds=1)
            g['test_current_carrier']=fixture.provider.capture(fixture.record)['raw']
        return g,p0,packet,original_time

    def test_failed_selected_historical_receipt_requires_its_original_fee(self):
        g,p0,packet,received=self.timed_intake(protected_fee=True)
        prior=g['read'](Path('COMMISSION_CURRENT.json'))
        basis=self.h.sha(prior)
        for key in ('original_fee_publication','publication_until','publication_ready_at'):
            del p0[key]
        cutoff=received+timedelta(seconds=1)
        published=g['test_current_carrier']
        p0['recovery_commission']=(cutoff,published,{})
        with self.assertRaisesRegex(RuntimeError,'FAILED_SELECTED_FEE_ORIGINAL_MISSING_INSPECT'):
            self.h.exact_receipt(g,p0,packet)
        g['event'].assert_not_called()
        p0['recovery_commission']=(cutoff,published,{basis:prior})
        self.h.exact_receipt(g,p0,packet)
        self.assertEqual(g['event'].call_args.args[2]['recovery_commission'],'HISTORICAL')
        self.assertEqual(g['event'].call_args.args[2]['execution_fee_basis'],basis)
        self.assertEqual(p0['receipt_commission_policy']['mode'],'ROOT_CURRENT_V1')

    def test_failed_selected_new_receipt_cannot_fall_back_to_retained_fee(self):
        g,p0,packet,received=self.timed_intake(protected_fee=True,recent=True)
        prior=g['read'](Path('COMMISSION_CURRENT.json'))
        basis=self.h.sha(prior)
        for key in ('original_fee_publication','publication_until','publication_ready_at'):
            del p0[key]
        p0['recovery_commission']=(received,g['test_current_carrier'],{basis:prior})
        with self.assertRaisesRegex(RuntimeError,'FAILED_SELECTED_FEE_ORIGINAL_MISSING_INSPECT'):
            self.h.exact_receipt(g,p0,packet)
        g['event'].assert_not_called()
        p0['recovery_commission']=(received,prior,{})
        self.h.exact_receipt(g,p0,packet)
        self.assertEqual(g['event'].call_args.args[2]['recovery_commission'],'PUBLISHED')
        # A fast upload can arrive after the cache write but before publish returns.
        p0['recovery_commission']=(received+timedelta(microseconds=1),prior,{})
        self.h.exact_receipt(g,p0,packet)
        self.assertEqual(g['event'].call_args.args[2]['recovery_commission'],'PUBLISHED')

    def test_failed_selected_quote_expired_at_verified_event_cannot_recover(self):
        g,p0,packet,received=self.timed_intake(timely=False,protected_fee=True)
        prior=g['read'](Path('COMMISSION_CURRENT.json'))
        for key in ('original_fee_publication','publication_until','publication_ready_at'):
            del p0[key]
        p0['recovery_commission']=(received+timedelta(seconds=1),g['test_current_carrier'],{self.h.sha(prior):prior})
        with self.assertRaisesRegex(ValueError,'prepare_current_commission_expired'):
            self.h.exact_receipt(g,p0,packet)
        g['event'].assert_not_called()

    @real_stdin
    def test_failed_selected_resume_rejects_previous_quote_without_its_cutoff(self):
        g,p0,packet,_=self.timed_intake(protected_fee=True)
        retained=g['read'](Path('COMMISSION_CURRENT.json'))
        fresh=g['test_current_carrier']
        outgoing=b'other current quote'
        g['ROOT']=self.o.ROOT
        meta=p0['m']
        meta['uninitialized_predecessor']={'kind':'SYNTHETIC_FAILED_SELECTED'}
        g['before_post_meta']=Mock(return_value=(meta,p0['before_post_meta_sha256']))
        p0['D']['Controller']=Mock(return_value=Mock())
        p0['transition_fd']='transferred'
        for key in ('original_fee_publication','publication_until','publication_ready_at'):
            del p0[key]
        g['hold_before_post']=Mock(return_value=nullcontext(p0))
        read=g['read']
        actions=[]

        def original(path,**options):
            if path.name=='COMMISSION_PREVIOUS.json':
                actions.append('read_prior')
                return retained
            if path.name=='COMMISSION_CURRENT.json':
                actions.append('read_current')
                return outgoing
            return read(path,**options)

        def publish(context,*,publish):
            self.assertTrue(publish)
            actions.append('publish_current')
            context['_current_fee_capture']={'raw':fresh,'before_sha256':self.h.sha(outgoing)}
            return {'sha256':self.h.sha(fresh),'cache_published':True}

        g['read']=original
        g['current_execution_commission']=Mock(side_effect=publish)
        with patch.object(self.h,'failed_selected_hold_exists',return_value=False), \
             patch.object(self.h,'prepare_checked',return_value=p0), \
             patch.object(self.h,'ready_frame',return_value={}),patch('builtins.print'), \
             patch.object(self.h,'read_publication',return_value=packet), \
             patch.object(self.h,'prepare_exact',return_value={}) as prepare, \
             patch.object(self.h,'bind_dynamic_meta'):
            with self.assertRaisesRegex(RuntimeError,'FAILED_SELECTED_FEE_ORIGINAL_MISSING_INSPECT'):
                self.h.resume(g)
        self.assertEqual(actions,['read_current','publish_current'])
        prepare.assert_not_called()
        g['finish_after_post'].assert_not_called()

    def test_failed_selected_accepts_old_receipt_during_fee_publication(self):
        g,p0,packet,received=self.timed_intake(protected_fee=True)
        retained=g['read'](Path('COMMISSION_CURRENT.json'))
        fresh=g['test_current_carrier']
        g['ROOT']=self.o.ROOT
        clock=Mock()
        clock.now.return_value=received-timedelta(microseconds=1)
        g['read']=Mock(return_value=retained)

        def publish(context,*,publish):
            clock.now.return_value=received+timedelta(microseconds=1)
            context['_current_fee_capture']={'raw':fresh,'before_sha256':self.h.sha(retained)}
            return {'sha256':self.h.sha(fresh),'cache_published':True}

        g['current_execution_commission']=Mock(side_effect=publish)
        for key in ('original_fee_publication','publication_until','publication_ready_at'):
            del p0[key]
        with patch.object(self.h,'datetime',clock):
            self.h.publish_failed_selected_commission(g,p0)
        self.h.exact_receipt(g,p0,packet)
        self.assertEqual(g['event'].call_args.args[2]['recovery_commission'],'HISTORICAL')

    def test_failed_selected_rejects_a_different_provider_preimage(self):
        g,p0,_,_=self.timed_intake(protected_fee=True)
        g['ROOT']=self.o.ROOT
        g['read']=Mock(return_value=b'current before another writer')
        fresh=g['test_current_carrier']

        def publish(context,*,publish):
            context['_current_fee_capture']={
                'raw':fresh,'before_sha256':self.h.sha(b'actual provider preimage')}
            return {'sha256':self.h.sha(fresh),'cache_published':True}

        g['current_execution_commission']=Mock(side_effect=publish)
        with self.assertRaisesRegex(RuntimeError,'FAILED_SELECTED_FEE_PUBLICATION_CHANGED_INSPECT'):
            self.h.publish_failed_selected_commission(g,p0)
        self.assertNotIn('recovery_commission',p0)

    def test_failed_selected_first_quote_has_no_historical_preimage(self):
        g,p0,_,_=self.timed_intake(protected_fee=True)
        g['ROOT']=self.o.ROOT
        g['read']=Mock(side_effect=FileNotFoundError)
        fresh=g['test_current_carrier']

        def publish(context,*,publish):
            context['_current_fee_capture']={'raw':fresh,'before_sha256':None}
            return {'sha256':self.h.sha(fresh),'cache_published':True}

        g['current_execution_commission']=Mock(side_effect=publish)
        self.h.publish_failed_selected_commission(g,p0)
        self.assertEqual(p0['recovery_commission'][1:],(fresh,{}))
        g['read'].assert_called_once()

    def test_frozen_required_commission_pairs_bind_the_actual_signed_receipt(self):
        g, p0, packet, _ = self.timed_intake()
        key = 'required_execution_commission_pairs'
        p0['m'][key] = ['ETH/USDT:USDT']
        with self.assertRaisesRegex(RuntimeError, 'CURRENT_RECEIPT_REQUIRED_COMMISSION_PAIRS_CHANGED'):
            self.h.exact_receipt(g, p0, packet, record=False)
        self.assertNotIn('receipt_commission_policy', p0)
        g['event'].assert_not_called()
        p0['m'][key] = ['SOL/USDT:USDT', 'ETH/USDT:USDT']
        self.h.exact_receipt(g, p0, packet, record=False)
        self.assertEqual(p0['receipt_commission_policy']['mode'], 'ROOT_CURRENT_V1')
        g['event'].assert_not_called()

    @real_stdin
    def test_expired_historical_fee_resumes_only_after_verified_timely_dynamic_receipt(self):
        g,p0,packet,received=self.timed_intake()
        with patch.object(self.h,'recover_held',return_value=p0), \
             patch.object(self.h,'read_publication',return_value=packet), \
             patch.object(self.h,'prepare_exact',return_value={})as exact, \
             patch.object(self.h,'bind_dynamic_meta'),patch.object(self.h,'ready_frame',return_value={}),\
             patch('builtins.print'):
            self.assertEqual(self.h.resume(g)['loaded'],'loaded')
        exact.assert_called_once_with(g,packet,p0=p0)
        g['current_execution_commission'].assert_not_called()
        g['finish_after_post'].assert_called_once_with('prepared','transition')
        self.assertEqual([call.args[1]for call in g['event'].call_args_list],
            ['R187_CURRENT_RESUME_INTENT','R187_EXACT_PUBLICATION_RECEIVED'])
        proof=g['event'].call_args.args[2]
        self.assertEqual(proof['verified_at'],received.isoformat())
        self.assertEqual(proof['runtime_commission'],'ROOT_CURRENT_V1')

    def test_receipt_at_fee_expiry_does_not_recover_hold(self):
        g,p0,packet,_=self.timed_intake(timely=False)
        with self.assertRaisesRegex(RuntimeError,'CURRENT_RECEIPT_OUTSIDE_ORIGINAL_FEE_WINDOW'):
            self.h.exact_receipt(g,p0,packet)
        g['event'].assert_not_called()

    def test_static_candidate_cannot_adopt_under_historical_fee(self):
        g,p0,packet,_=self.timed_intake(dynamic=False)
        with self.assertRaisesRegex(ValueError,'commission_read_policy'):
            self.h.exact_receipt(g,p0,packet)
        g['event'].assert_not_called()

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
            reader.reset_mock()
            intent['healthy_refresh']['paper_forward_config_sha256']='d'*64
            result=local.current_resume_precheck(intent)
            self.assertEqual(result['original_receipt'],receipt)
            reader.assert_called_once_with(container,{'old'},paper_config_sha256='d'*64)
            reader.return_value={'rows':[receipt,dict(receipt,digest='another')]}
            with self.assertRaisesRegex(RuntimeError,'CURRENT_ORIGINAL_FORWARD_RECEIPT_AMBIGUOUS_OR_MISSING_INSPECT'):
                local.current_resume_precheck(intent)


    def pre_ready_quote_case(self):
        self.plan['commission_source']['coverage']={'pairs':['ETH/USDT:USDT','SOL/USDT:USDT']}
        self.plan['required_execution_commission_pairs']=['ETH/USDT:USDT','SOL/USDT:USDT']
        original_plan=self.o.wire(self.plan)
        (self.h.WORK/'CURRENT_PREDECESSOR_PLAN.json').write_bytes(original_plan)
        self.h.CURRENT_PREDECESSOR_PLAN_SHA256=self.h.sha(original_plan)
        g,pin=self.freeze_predecessor()
        meta,_=self.o.before_post_meta()
        now=datetime.now(timezone.utc)-timedelta(seconds=8)
        names=(
            ('ADOPTION_INTENT',dict(state='READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN',
                old_run=meta['old_run_id'],old_package_sha256=meta['old_package_sha256'],
                source_commit=meta['source_commit'])),
            ('BEFORE_POST_PARENT_HELD',dict(old_parent_stopped=True,old_child_retained=True,
                start_fence_armed=True,old_child_quiet=False,old_new_entries_allowed=False,
                new_run_required=False)),
            ('R187_API_LOADED_BEFORE_MINI',dict(state='API_RECEIVER_ALREADY_LOADED',
                source_commit=meta['receiver_source_commit'],api_adoption_performed=False,intake_ready_passed=True)),
            ('BEFORE_POST_HOLD_FAILED_INSPECT_ONLY',dict(error_type='RuntimeError',possible_post=False,
                api_adoption_requested=False,old_parent_auto_restart=False)),
            ('R187_HUB_COORDINATION_FAILED_INSPECT_ONLY',dict(
                error_code='CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING',old_parent_auto_restart=False)),
        )
        for offset,(name,value) in enumerate(names):
            (self.h.WORK/(name+'.json')).write_bytes(self.o.wire(
                dict(value,atUTC=(now+timedelta(seconds=offset)).isoformat())))
        return g,pin,meta

    def test_pre_ready_resume_requires_an_original_proof_that_no_post_was_possible(self):
        g,pin,meta=self.pre_ready_quote_case()
        originals,fee=self.h.current_held_publication(g,meta,pin)
        self.assertIsNone(fee)
        self.assertEqual(len(originals),5)
        path=self.h.WORK/'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY.json'
        initial=path.read_bytes()
        for key in ('possible_post','api_adoption_requested'):
            with self.subTest(key=key):
                path.write_bytes(self.o.wire(dict(json.loads(initial),**{key:True})))
                with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_QUOTE_FAILURE_REQUIRED'):
                    self.h.current_held_publication(g,meta,pin)
        path.write_bytes(initial)
        stop=self.h.WORK/'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json'
        stop.write_bytes(self.o.wire(dict(json.loads(stop.read_bytes()),
            error_code='CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT')))
        with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_QUOTE_FAILURE_REQUIRED'):
            self.h.current_held_publication(g,meta,pin)

    def pre_ready_resume_context(self):
        g,pin,meta=self.pre_ready_quote_case()
        sources,_=self.h.current_held_publication(g,meta,pin)
        self.h._EXPECTED_FIRST_PUBLICATION=True
        public={'old_run':meta['old_run_id'],'source_commit':meta['source_commit']}
        values={name:self.h.sha(sources[name]) for name in self.h.CURRENT_PUBLICATION_FAILURES}
        p0=dict(m=meta,public=public,pre_ready_failure_hashes=values,before_post_meta_sha256=pin,api={})
        g.update(CFGDIR=self.h.WORK,existing_lock=lambda _:nullcontext('one-transition'),
                 window=Mock(),hold_before_post=Mock(),prepare=Mock(),finish_after_post=Mock())
        return g,pin,meta,p0

    @real_stdin
    def test_first_publication_resumes_without_repeating_hold_and_later_recovers_the_same_ready(self):
        g,pin,meta,p0=self.pre_ready_resume_context()
        events=[]
        raw=b'exact original fixture capture'
        expected=self.h.sha(raw)
        now=datetime.now(timezone.utc)
        fee=dict(sha256=expected,valid_until=(now+timedelta(minutes=8)).isoformat(),
                 observed_at=now.isoformat(),reader_source_commit=meta['source_commit'])
        captured={'raw':raw,'packet':{'valid_until':fee['valid_until']}}
        def publish(value):
            self.assertIs(value,captured)
            self.assertTrue((self.h.WORK/self.h.CURRENT_FIRST_PUBLICATION_INTENT).is_file())
            self.assertFalse((self.h.WORK/self.h.CURRENT_PUBLICATION_READY).exists())
            events.append('published')
            return 'RECEIVED'
        def observe(p,*,publish=False,refresh=False):
            self.assertFalse(publish)
            self.assertTrue(refresh)
            events.append('captured')
            p['_current_fee_capture']=captured
            return fee
        p0['_current_fee_provider']=Mock(publish=Mock(side_effect=publish))
        g['current_execution_commission']=observe
        with patch.object(self.h,'recover_held',return_value=p0), \
             patch.object(self.h,'api_adopt')as api, \
             patch.object(self.h,'ready_frame',return_value={'state':'HUB_HELD_READY_FOR_MINI'}), \
             patch.object(self.h,'read_publication',side_effect=RuntimeError('PUBLICATION_EOF_INSPECT_NO_REPLAY'))as wait, \
             patch('builtins.print') as stdout:
            with self.assertRaisesRegex(RuntimeError,'PUBLICATION_EOF_INSPECT_NO_REPLAY'):
                self.h.resume(g)
            self.assertEqual(json.loads(stdout.call_args.args[0])['state'],'HUB_HELD_READY_FOR_MINI')
            self.assertGreater(wait.call_args.kwargs['timeout'],30)
        self.assertEqual(events,['captured','published'])
        g['hold_before_post'].assert_not_called()
        api.assert_not_called()
        g['prepare'].assert_not_called()
        sources,recovered_fee=self.h.current_held_publication(g,meta,pin)
        self.assertEqual(recovered_fee['sha256'],expected)
        ready=json.loads(sources[self.h.CURRENT_PUBLICATION_READY])
        self.assertTrue(ready['first_publication_intent_sha256'])
        advanced={k:v for k,v in p0.items() if k!='pre_ready_failure_hashes'}
        with patch.object(self.h,'recover_held',return_value=advanced), \
             patch.object(self.h,'read_publication')as wait:
            with self.assertRaisesRegex(RuntimeError,'CURRENT_RESUME_PHASE_CHANGED_RECHECK'):
                self.h.resume(g)
            wait.assert_not_called()

    def test_failed_quote_capture_creates_no_attempt_but_unknown_publication_blocks_replay(self):
        g,pin,meta,p0=self.pre_ready_resume_context()
        intent=self.h.WORK/self.h.CURRENT_FIRST_PUBLICATION_INTENT
        ready=self.h.WORK/self.h.CURRENT_PUBLICATION_READY
        raw=b'original fee capture before a possible failure'
        full=dict(sha256=self.h.sha(raw),valid_until=(datetime.now(timezone.utc)+timedelta(minutes=8)).isoformat())
        quote=Mock(side_effect=RuntimeError('CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING'))
        g['current_execution_commission']=quote
        p0['_current_fee_provider']=Mock(publish=Mock(return_value='WAIT_CURRENT_SOURCE_CHANGED'))
        p0['_current_fee_capture']={'raw':raw,'packet':{'valid_until':full['valid_until']}}
        with patch.object(self.h,'recover_held',return_value=p0):
            with self.assertRaisesRegex(RuntimeError,'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING'):
                self.h.resume(g)
            self.assertFalse(intent.exists())
            self.assertFalse(ready.exists())
            short=dict(full,valid_until=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat())
            quote.side_effect=None
            quote.return_value=short
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PUBLICATION_WINDOW_EXHAUSTED_BEFORE_READY'):
                self.h.resume(g)
            self.assertFalse(intent.exists())
            self.assertFalse(ready.exists())
            quote.return_value=full
            with self.assertRaisesRegex(RuntimeError,'CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT'):
                self.h.resume(g)
        self.assertTrue(intent.exists())
        self.assertFalse(ready.exists())
        with self.assertRaisesRegex(RuntimeError,'CURRENT_FIRST_PUBLICATION_RESULT_UNKNOWN_INSPECT'):
            self.h.current_held_publication(g,meta,pin)

    def test_first_publication_checks_the_same_capture_and_time_after_fsync_before_cache_write(self):
        g,_,_,p0=self.pre_ready_resume_context()
        raw=b'original frozen capture'
        baseline=datetime.now(timezone.utc)
        class Clock(datetime):
            now_at=baseline
            @classmethod
            def now(cls,tz=None):
                return cls.now_at
        fee=dict(sha256=self.h.sha(raw),valid_until=(baseline+timedelta(seconds=90)).isoformat())
        p0['_current_fee_capture']={'raw':raw,'packet':{'valid_until':fee['valid_until']}}
        provider=Mock()
        p0['_current_fee_provider']=provider
        g['current_execution_commission']=Mock(return_value=fee)
        original_event=g['event']
        def slow_event(*args):
            original_event(*args)
            Clock.now_at=baseline+timedelta(seconds=35)
        g['event']=slow_event
        with patch.object(self.h,'datetime',Clock):
            with self.assertRaisesRegex(RuntimeError,'CURRENT_FIRST_PUBLICATION_WINDOW_OR_CAPTURE_CHANGED'):
                self.h.publish_current_ready(g,p0)
        provider.publish.assert_not_called()
        self.assertTrue((self.h.WORK/self.h.CURRENT_FIRST_PUBLICATION_INTENT).exists())
        self.assertFalse((self.h.WORK/self.h.CURRENT_PUBLICATION_READY).exists())

    def test_mini_first_publication_rechecks_original_cold_source_local_phases_and_every_outbox_row(self):
        local=load('OWNER_R187_COORDINATED_ADOPT')
        local.OUT=self.h.WORK
        phases=local.OUT/'OWNER_R187_COORDINATED_PHASES.jsonl'
        phases.write_text('{"state":"UNKNOWN_INSPECT_NO_REPLAY","last_phase":"HUB_HOLD_REQUESTED"}\n')
        pin,plan='a'*64,'b'*64
        old_id,new_id='1'*64,'2'*64
        local.HEALTHY_REFRESH_PLAN_SHA256='c'*64
        fee=dict(producer_id='research-01',account_scope=['LIVE','binance','synthetic'],
                 reader_source_commit='3'*40,obtained_pairs=['ETH/USDT:USDT'])
        hub=dict(state='ORIGINAL_OWNER_HOLD_AWAITS_FIRST_PUBLICATION_READONLY',
                 before_post_meta_sha256=pin,current_predecessor_plan_sha256=plan,old_run='old',
                 source_commit='3'*40,financial_write=False,current_execution_commission=fee)
        refresh=dict(plan_sha256='c'*64,new_container_id=new_id,config_sha256='d'*64,
            source_commit='3'*40,host_started=False,pairs=['ETH/USDT:USDT'],producer_id='research-01',
            commission_read={key:fee[key] for key in ('account_scope','reader_source_commit')},
            profile={'old_container_id':old_id})
        original=dict(hub={'meta_sha256':pin,'current_predecessor_plan_sha256':plan,'public':hub},
            mini={'old_container_id':old_id},forward_outbox_before={'rows':[{'digest':'original'}]},
            healthy_refresh=refresh)
        preview=subprocess.CompletedProcess([],0,json.dumps(hub).encode(),b'')
        reader=Mock(return_value={'rows':[]})
        with patch.object(local,'healthy_refresh_profile',return_value={'new_container_id':new_id}), \
             patch.object(local,'healthy_refresh_plan',return_value=refresh), \
             patch.object(local.subprocess,'run',return_value=preview), \
             patch.object(local,'original',return_value={'read_original_forward_rows':reader}):
            result=local.current_resume_precheck(original)
            self.assertEqual(result['state'],'CURRENT_HELD_FIRST_PUBLICATION_READONLY_READY')
            reader.assert_called_once_with(old_id,{'original'})
            reader.return_value={'rows':[{'digest':'new','status':'REJECTED'}]}
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_ORIGINAL_OUTBOX_CHANGED_INSPECT'):
                local.current_resume_precheck(original)
            phases.write_text('{"state":"HUB_HELD_READY_FOR_MINI"}\n')
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_LOCAL_POST_POSSIBLE_INSPECT'):
                local.current_resume_precheck(original)
        argv=local.remote_argv('--resume',expected_before_post_meta_sha256=pin,first_publication=True)
        command=shlex.split(argv[-1])[-1]
        self.assertIn("'_EXPECTED_FIRST_PUBLICATION': True",command)
        self.assertIn(repr(pin),command)

    def stopped_outbox_case(self):
        switch=load('R187_MINI_OWNER_SWITCH_DRAFT')
        coordinator=load('OWNER_R187_COORDINATED_ADOPT')
        local=self.h.WORK
        old,new=local/'old-cfg',local/'new-cfg'
        old.mkdir();new.mkdir()
        dest='/qf/runtime/outbox'
        config={'mount_contract':{dest:[switch.DATA_VOLUME,True]},'mount_subpaths':{dest:'runtime/outbox'}}
        raw=switch.wire(config)
        for folder in (old,new):(folder/'RESIDENT_FIXED.json').write_bytes(raw)
        pin=switch.sha(raw)
        stopped={'State':{'Status':'exited','ExitCode':0,'Running':False,
                'StartedAt':'2026-11-30T21:00:00Z','FinishedAt':'2026-11-30T21:06:00Z'},
            'RestartCount':0,
            'HostConfig':{'RestartPolicy':{'Name':'no','MaximumRetryCount':0},
                'Mounts':[{'Target':dest,'Source':switch.DATA_VOLUME,'Type':'volume',
                'VolumeOptions':{'Subpath':'runtime/outbox'}}]},
            'Mounts':[{'Destination':dest,'Name':switch.DATA_VOLUME,'Type':'volume','RW':True}]}
        bindings=(old,new,'old','new',pin,'policy',pin)
        return switch,coordinator,bindings,stopped,dest

    def test_stopped_outbox_reads_the_actual_pinned_volume_and_rejects_ambiguous_mounts(self):
        switch,local,bindings,stopped,dest=self.stopped_outbox_case()
        read=Mock(side_effect=[switch.wire([{'Name':switch.DATA_VOLUME}]),
                              b'ORIGINAL_FORWARD_OUTBOX_UNCHANGED\n'])
        with patch.object(switch,'_switch_bindings',return_value=bindings), \
             patch.object(switch,'inspect',side_effect=lambda cid:stopped if cid=='old'else{'State':{'Status':'created'}}), \
             patch.object(switch,'call',read):
            local.check_stopped_forward_outbox(vars(switch),{}, {'f'*64})
            first,second=read.call_args_list
            self.assertEqual(first.args[0],switch.DOCKER+['volume','inspect',switch.DATA_VOLUME])
            args,data,seconds=second.args
            self.assertEqual(args[args.index('--network')+1],'none')
            self.assertEqual(args[args.index('--pull')+1],'never')
            self.assertEqual(args[args.index('--cap-drop')+1],'ALL')
            self.assertIn('--read-only',args)
            self.assertEqual(args[args.index('--mount')+1],
                'type=volume,src='+switch.DATA_VOLUME+',dst=/outbox,volume-subpath=runtime/outbox,readonly')
            self.assertEqual(json.loads(data),['f'*64])
            self.assertEqual(seconds,20)
            read.reset_mock()
            declared=stopped['HostConfig']['Mounts'][0]
            for changed in ('/absolute','runtime/../elsewhere','runtime/other',''):
                with self.subTest(subpath=changed):
                    declared['VolumeOptions']['Subpath']=changed
                    with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_OUTBOX_MOUNT_CHANGED_INSPECT'):
                        local.check_stopped_forward_outbox(vars(switch),{}, set())
            declared['VolumeOptions']['Subpath']='runtime/outbox'
            (bindings[1]/'RESIDENT_FIXED.json').write_text('{}')
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_OUTBOX_CONFIG_CHANGED_INSPECT'):
                local.check_stopped_forward_outbox(vars(switch),{}, set())
            read.assert_not_called()

    def test_stopped_outbox_rejects_an_automatic_or_interleaved_old_restart(self):
        switch,local,bindings,stopped,_=self.stopped_outbox_case()
        created={'State':{'Status':'created'}}
        stable=[switch.wire([{'Name':switch.DATA_VOLUME}]), b'ORIGINAL_FORWARD_OUTBOX_UNCHANGED\n']
        started_again=dict(stopped,State=dict(stopped['State'],StartedAt='2026-11-30T21:07:00Z',
            FinishedAt='2026-11-30T21:07:01Z'),RestartCount=1)
        automatic=dict(stopped,HostConfig=dict(stopped['HostConfig'],
            RestartPolicy={'Name':'always','MaximumRetryCount':0}))
        started_target={'State':{'Status':'running'}}
        for name,inspections,reads in (
                ('automatic',[automatic],0),
                ('old_restarted',[stopped,created,started_again],2),
                ('target_started',[stopped,created,stopped,started_target],2)):
            with self.subTest(name=name), \
                 patch.object(switch,'_switch_bindings',return_value=bindings), \
                 patch.object(switch,'inspect',side_effect=inspections), \
                 patch.object(switch,'call',side_effect=stable) as read:
                with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_OUTBOX_WRITER_CHANGED_INSPECT'):
                    local.check_stopped_forward_outbox(vars(switch),{},set())
                self.assertEqual(read.call_count,reads)

    def test_mini_rejects_a_forward_row_written_during_old_core_exit_before_any_new_write(self):
        import base64
        import plistlib
        import sys
        switch,coordinator,bind,stopped,_=self.stopped_outbox_case()
        local=self.h.WORK
        switch.PLIST=local/'test.plist'
        switch.PLIST.write_bytes(plistlib.dumps({'ProgramArguments':['synthetic']}))
        original=switch.wire(dict(schema_version=1,pause_new=False,pause_upload=False))
        paused=switch.wire(dict(schema_version=1,pause_new=True,pause_upload=False))
        before={'state':'READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED',
            'plist_sha256':switch.sha(switch.PLIST.read_bytes()),'old_started_at':'synthetic',
            'public':{},'current':{'control':base64.b64encode(original).decode()}}
        outbox=local/'outbox'
        outbox.mkdir()
        operations=[]
        def call(argv,data=None,timeout=30):
            if 'bootout' in argv:
                operations.append('old-detached')
            elif '--signal=TERM' in argv:
                operations.append('late-old-write')
                (outbox/'research-01-forward-late.queued').write_text(json.dumps({'manifest_sha256':'2'*64}))
            elif argv[-3:-1]==['volume','inspect']:
                return switch.wire([{'Name':switch.DATA_VOLUME}])
            elif '--read-only' in argv:
                operations.append('cold-outbox-checked')
                code=argv[-1].replace("Path('/outbox')",f"Path({str(outbox)!r})")
                result=subprocess.run([sys.executable,'-I','-B','-c',code],input=data,capture_output=True)
                if result.returncode:
                    raise RuntimeError(result.stderr.decode())
                return result.stdout
            else:
                self.fail(f'unexpected live action: {argv}')
        state={'control':base64.b64encode(paused).decode(),'action':'WAIT_PAUSE','active':[],
               'input_active':False,'reservation_intent':None,'research_children':[],'locks':{}}
        held=b'synthetic original root frame'
        def guarded_emission(line):
            if json.loads(line).get('phase')=='OLD_CORE_STOPPED':
                coordinator.check_stopped_forward_outbox(vars(switch),{}, {'1'*64})
        with patch.object(switch,'_switch_bindings',return_value=bind), \
             patch.object(switch,'mini_preflight',return_value=before), \
             patch.object(switch,'probe',return_value=state),patch.object(switch,'control'), \
             patch.object(switch,'call',side_effect=call), \
             patch.object(switch,'inspect',side_effect=lambda cid:stopped if cid=='old'else{'State':{'Status':'created'}}), \
             patch.object(switch,'target_freeze')as freeze:
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PRE_READY_ORIGINAL_OUTBOX_CHANGED_INSPECT'):
                switch.mini_switch(before,hub_paused_original=held,confirmed_hub_pause_sha256=switch.sha(held),
                    emit=guarded_emission)
            freeze.assert_not_called()
        self.assertEqual(operations,['old-detached','late-old-write','cold-outbox-checked'])

    def test_cache_write_success_after_time_reserve_expires_remains_unknown_without_ready(self):
        g,pin,meta,p0=self.pre_ready_resume_context()
        raw=b'original frozen capture'
        baseline=datetime.now(timezone.utc)
        class Clock(datetime):
            now_at=baseline
            @classmethod
            def now(cls,tz=None):
                return cls.now_at
        fee=dict(sha256=self.h.sha(raw),valid_until=(baseline+timedelta(seconds=90)).isoformat())
        p0['_current_fee_capture']={'raw':raw,'packet':{'valid_until':fee['valid_until']}}
        def slow(captured):
            self.assertIs(captured,p0['_current_fee_capture'])
            Clock.now_at=baseline+timedelta(seconds=35)
            return 'RECEIVED'
        p0['_current_fee_provider']=Mock(publish=Mock(side_effect=slow))
        g['current_execution_commission']=Mock(return_value=fee)
        with patch.object(self.h,'datetime',Clock):
            with self.assertRaisesRegex(RuntimeError,'CURRENT_PUBLICATION_WINDOW_EXHAUSTED_BEFORE_READY'):
                self.h.publish_current_ready(g,p0)
        p0['_current_fee_provider'].publish.assert_called_once()
        self.assertTrue((self.h.WORK/self.h.CURRENT_FIRST_PUBLICATION_INTENT).exists())
        self.assertFalse((self.h.WORK/self.h.CURRENT_PUBLICATION_READY).exists())
        with self.assertRaisesRegex(RuntimeError,'CURRENT_FIRST_PUBLICATION_RESULT_UNKNOWN_INSPECT'):
            self.h.current_held_publication(g,meta,pin)

    def driver_open_counter(self, path):
        return (
            "import sys\n"
            "sys.qf_driver_opens = 0\n"
            "def qf_driver_open(event, args):\n"
            f"    if event == 'open' and args[:2] == ({str(path)!r}, 'r'):\n"
            "        sys.qf_driver_opens += 1\n"
            "sys.addaudithook(qf_driver_open)\n"
        )

    def test_mini_import_executes_the_once_read_pinned_helper(self):
        path = self.h.WORK/'local_helper.py'
        path.write_text("VALUE = (__name__, __file__)\n")
        coordinator = SOURCE/'OWNER_R187_COORDINATED_ADOPT.py'
        command = self.driver_open_counter(path) + (
            "from pathlib import Path\n"
            "from importlib.util import spec_from_file_location, module_from_spec\n"
            "import json\n"
            f"spec = spec_from_file_location('coordinator_fixture', {str(coordinator)!r})\n"
            "module = module_from_spec(spec)\n"
            "spec.loader.exec_module(module)\n"
            f"module.SOURCES = Path({str(path.parent)!r})\n"
            f"module.PINS[{path.name!r}] = {self.h.sha(path.read_bytes())!r}\n"
            f"result = module.original({path.name!r})\n"
            "print(json.dumps([result['VALUE'], sys.qf_driver_opens]))\n"
        )
        output = subprocess.check_output([sys.executable, '-I', '-B', '-c', command])
        self.assertEqual(json.loads(output), [['r187_owner_import', str(path)], 1])

    def test_rendered_hub_entry_executes_the_once_read_pinned_driver(self):
        local = load('OWNER_R187_COORDINATED_ADOPT')
        path = self.h.WORK/'hub_driver.py'
        path.write_text(
            "import json, sys\n"
            "print(json.dumps([__name__, __file__, sys.argv, "
            "globals().get('_OWNER_WAIT_FLAT_READONLY'), "
            "globals().get('_EXPECTED_BEFORE_POST_META_SHA256'), "
            "globals().get('_EXPECTED_FIRST_PUBLICATION'), sys.qf_driver_opens]))\n"
        )
        local.REMOTE = str(path)
        local.HUB_DRIVER_SHA256 = self.h.sha(path.read_bytes())
        local.HEALTHY_REFRESH_PLAN_SHA256 = 'b'*64
        pin = 'a'*64
        variants = [
            ('--precheck', {'flat_wait': True}, [True, None, None]),
            ('--resume', {'expected_before_post_meta_sha256': pin, 'first_publication': True},
                [None, pin, True]),
        ]
        for mode, options, bound in variants:
            with self.subTest(mode=mode):
                argv = local.remote_argv(mode, **options)
                command = self.driver_open_counter(path) + shlex.split(argv[-1])[-1]
                result = subprocess.check_output([sys.executable, '-I', '-B', '-c', command])
                self.assertEqual(json.loads(result), ['__main__', str(path), [str(path), mode], *bound, 1])
        path.write_text("print('unexpected')\n")
        command = shlex.split(local.remote_argv('--precheck')[-1])[-1]
        result = subprocess.run([sys.executable, '-I', '-B', '-c', command], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')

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
