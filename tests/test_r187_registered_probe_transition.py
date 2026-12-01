"""Control-plane positive/negative cases. No credentials, network, or actuator."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from executor import account_native_client as account
from executor.account_gate_v1 import digest
from executor.freqtrade_consumer import Consumer
from executor.live_first_entry_v1 import PROBE, holdout_candidate_sha256
from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE, dynamic_policy, policy_for, validate_policy
from producer.contract_v1 import canonical, sha256
from tests.test_owner_target_policy_precheck import load
from tests.test_r55_ft10_execution import profile as engine_profile


class RegisteredRuleTransition(unittest.TestCase):
    def setUp(self):
        self.hub=load('R187_OWNER_HUB_COORDINATE')
        self.helper=load('R187_PREPARE_EXACT_CANDIDATE')
        self.pairs=sorted(s+'/USDT:USDT' for s in ('BTC','ETH','BNB','SOL'))
        fragment=dict(pairs=self.pairs,timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')
        self.files={'strategy.py':b'class Synthetic: pass','params.json':b'{}\n',
                    'config_fragment.json':canonical(fragment),'evidence.json':canonical(dict(freqtrade_version='2026.11'))}
        self.pin='e'*64
        self.old_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60)
        self.policy=dynamic_policy(algorithm=RULE_PROBE,rule_probe={'strategy_sha256':sha256(self.files['strategy.py']),
                                                                  'plan_sha256':self.pin})
        self.old=dict(environment='LIVE',exchange='binance',account_id='fixture',entry_sizing=MINIMUM_ENTRY_SIZING,
                      signal_ttl_seconds=60,credentials_file='fixture-reference',credentials_identity={'dev':1},
                      live_switch_file='fixture-switch-reference',account_policy=self.old_policy)
        self.target=dict(self.old,account_policy=self.policy,source_commit='b'*40,
                         execution_profile=engine_profile(account.OFFICIAL_FT11_ENGINE))
        self.plan=dict(schema='qf.live.cost-probe-plan.v2',engine='2026.11',entry_sizing=MINIMUM_ENTRY_SIZING,
                       purpose=PROBE,pairs=self.pairs,candidate_sha256=holdout_candidate_sha256(self.files))
        self.consumer=Mock(spec=Consumer)
        self.consumer._probe_originals.return_value=(self.plan,b'prereg',{'plan_sha256':self.pin})
        meta=dict(self.hub.FIXED,source_commit=self.target['source_commit'],receiver_source_commit='c'*40,
                  expected_probe_plan_sha256=self.pin,old_policy_hash=digest(self.old_policy),
                  required_execution_commission_pairs=self.pairs)
        self.p0=dict(m=meta,profile=self.target,oldscope=self.old,consumer=self.consumer,
                     D=dict(validate_policy=validate_policy,policy_for=policy_for,digest=digest),
                     manifest={'tag':meta['tag']})
        self.g=dict(verify_release=Mock(return_value=(self.p0['manifest'],copy.deepcopy(self.target))))

    def test_target_requires_independently_registered_exact_v2_pair_and_strategy(self):
        checked=self.hub.check_target(self.g,self.p0)
        self.assertEqual(checked['target_policy'],self.policy)
        self.consumer._probe_originals.assert_called_once()
        self.assertEqual(self.consumer._probe_originals.call_args.args[0],self.pin)
        self.assertIsNotNone(self.consumer._probe_originals.call_args.args[1].utcoffset())
        self.g['verify_release'].assert_called_once()
        changes=[
            ('no explicit transition',lambda p:p['m'].pop('expected_probe_plan_sha256')),
            ('uninitialized predecessor',lambda p:p['m'].update(uninitialized_predecessor={})),
            ('wrong old policy',lambda p:p['oldscope'].update(account_policy=dynamic_policy())),
            ('new account',lambda p:p['profile'].update(account_id='other')),
            ('not minimum',lambda p:p['profile'].update(entry_sizing='OTHER')),
            ('changed risk budget',lambda p:p['profile']['account_policy'].update(drawdown_fraction='0.3')),
            ('wrong engine',lambda p:p['profile'].update(execution_profile=engine_profile(account.OFFICIAL_FT10_ENGINE))),
            ('wrong strategy',lambda p:p['profile']['account_policy']['rule_probe'].update(strategy_sha256='7'*64)),
            ('wrong plan',lambda p:p['m'].update(expected_probe_plan_sha256='8'*64)),
            ('truncated pair set',lambda p:p['m'].update(required_execution_commission_pairs=self.pairs[:-1])),
        ]
        for label,change in changes:
            with self.subTest(label=label):
                p=copy.deepcopy(self.p0);change(p);g={'verify_release':Mock()}
                with self.assertRaises((ValueError,RuntimeError)):
                    self.hub.check_target(g,p)
                g['verify_release'].assert_not_called()
        for reason in ('live_probe_original_missing','live_probe_registration_window','live_probe_authority_scope'):
            with self.subTest(reason=reason):
                self.consumer._probe_originals.side_effect=ValueError(reason)
                self.g['verify_release'].reset_mock()
                with self.assertRaisesRegex(ValueError,reason):self.hub.check_target(self.g,self.p0)
                self.g['verify_release'].assert_not_called()

    def test_exact_prepare_rechecks_old_selection_then_consumes_original_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            cfg=root/'selected.json';before=b'previous exact configuration';cfg.write_bytes(before)
            profile=root/'profile.json';raw=canonical(self.target);profile.write_bytes(raw);profile.chmod(0o600)
            db=root/'consumer.sqlite3';self.consumer.db=db
            self.consumer.connect=lambda:sqlite3.connect(db)
            old=('prior','run','RUNNING',b'frozen')
            with self.consumer.connect() as con:
                con.execute('CREATE TABLE runs(digest TEXT, run_id TEXT, status TEXT, record BLOB)')
                con.execute('INSERT INTO runs VALUES(?,?,?,?)',old)
            receipt='9'*64
            rec={'native_profile_sha256':sha256(raw),'live_entry_admission':dict(kind=PROBE,receipt_sha256=receipt,original_sha256=self.pin)}
            self.consumer.publish_live_probe.return_value=receipt
            self.consumer.prepare.return_value=rec
            kw=dict(original_pin=self.pin,signed_files=self.files,required_pairs=self.pairs,expected_old=old,
                    config_path=cfg,config_bytes=before,profile_pin=sha256(raw),now=datetime.now(timezone.utc))
            def perform(**overrides):
                return self.helper.prepare_registered_probe(self.consumer,'target',profile,**dict(kw,**overrides))
            self.assertEqual(perform(),(receipt,rec))
            self.consumer.publish_live_probe.assert_called_once_with('target',profile,now=kw['now'],plan_sha256=self.pin)
            self.consumer.prepare.assert_called_once_with('target',now=kw['now'],native_profile=profile,execution_mode='LIVE')
            self.consumer.publish_live_probe.reset_mock();self.consumer.prepare.reset_mock()
            for changes in ({'profile_pin':'c'*64},{'original_pin':'9'*64},{'config_bytes':b'changed'},
                            {'signed_files':dict(self.files,**{'evidence.json':b'{"freqtrade_version":"2026.10"}'})},
                            {'expected_old':(*old[:2],'STOPPED',old[3])},{'required_pairs':self.pairs[:-1]}):
                with self.subTest(changes=list(changes)),self.assertRaises(RuntimeError):perform(**changes)
            self.consumer.publish_live_probe.assert_not_called()
            self.consumer.prepare.assert_not_called()
            self.assertEqual(cfg.read_bytes(),before)
            self.consumer.prepare.return_value=dict(rec,live_entry_admission=dict(rec['live_entry_admission'],kind='HOLDOUT'))
            with self.assertRaisesRegex(RuntimeError,'RECEIPT_CHANGED'):perform()


class ObservingPublication(unittest.TestCase):
    def setUp(self):
        import fcntl
        from contextlib import contextmanager
        from datetime import timedelta
        self.hub=load('R187_OWNER_HUB_COORDINATE')
        self.mini=load('OWNER_R187_COORDINATED_ADOPT')
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        self.root=Path(directory.name).resolve();self.hub.WORK=self.root
        self.cache=self.root/'live_sources';self.cache.mkdir()
        self.lock=self.cache/'COMMISSION_CURRENT.lock';self.lock.touch(mode=0o600)
        self.carrier=self.cache/'COMMISSION_CURRENT.json'
        self.trace=[];self.collide=False;self.fail_receipt=False;self.unknown=False
        self.original={'parent_invocation':'9'*32,'parent_pid':23,'child':{'generation':'3'*64},
                       'run_id':'live-old','package_sha256':'1'*64}
        self.p0={'m':{'source_commit':'a'*40,'receiver_source_commit':'b'*40,'expected_probe_plan_sha256':'c'*64},
                 'before_post_meta_sha256':'d'*64,'D':{'Controller':Mock()}}
        self.packet={'digest':'e'*64}
        stamp=lambda:datetime.now(timezone.utc).isoformat()
        self.fee={'sha256':sha256(b'new actual fixture quote'),'valid_until':(datetime.now(timezone.utc)+timedelta(minutes=6)).isoformat()}
        @contextmanager
        def cache_lock(path):
            if path.name=='live_transition.lock':
                path.touch(exist_ok=True)
            else:self.assertEqual(path,self.lock)
            if self.collide and path==self.lock:self.carrier.write_bytes(b'intervening capture')
            with path.open('rb') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield fd
        def publish(*a,**kw):
            self.trace.append('fee')
            self.carrier.write_bytes(b'new actual fixture quote')
            return self.fee
        def field_event(work,name,obj):
            (work/(name+'.json')).write_text(json.dumps(dict(obj,atUTC=stamp())))
        @contextmanager
        def hold(p0):
            self.trace.append('hold');yield
        def receive(*a,**kw):
            self.trace.append('read')
            with self.lock.open('rb') as other:
                with self.assertRaises(BlockingIOError):fcntl.flock(other,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if self.unknown:raise RuntimeError('PUBLICATION_EOF_INSPECT_NO_REPLAY')
            return self.packet
        def exact(g,p0,packet):
            self.trace.append('receipt')
            if self.fail_receipt:raise RuntimeError('EXACT_RECEIPT_ARCHIVE_CHANGED')
        def finish(g,p0,packet):
            self.trace.append('finish')
            with self.lock.open('rb') as other:fcntl.flock(other,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return packet
        self.g={'HOME':self.root,'ROOT':self.root,'CFGDIR':self.root,'existing_lock':cache_lock,'event':field_event,'hold_before_post':hold,
                'read':lambda p,**kw:p.read_bytes(),'current_execution_commission':publish}
        self.hub.observing_predecessor=Mock(side_effect=lambda *a:self.trace.append('observe') or self.original)
        self.hub.read_publication=receive;self.hub.exact_receipt=exact
        self.hub.api_adopt=Mock();self.hub.finish_exact_publication=finish

    def execute(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        import sys
        self.stream=StringIO()
        with redirect_stdout(self.stream),patch.object(sys,'stdin',Mock()):
            return self.hub.publish_with_observing_parent(self.g,self.p0)

    def test_keep_observer_and_quote_writer_lock_until_verified_then_release_for_new_parent(self):
        self.assertEqual(self.execute(),self.packet)
        self.assertEqual(self.trace,['observe','fee','read','receipt','observe','hold','finish'])
        ready=json.loads(self.stream.getvalue())
        check={'hub':{'meta_sha256':'d'*64,'public':{'source_commit':'a'*40,'api_loaded_source_required_later':'b'*40,
                 'old_run':'live-old','old_package_sha256':'1'*64}}}
        refresh={'registered_rule':{'policy':{'rule_probe':{'plan_sha256':'c'*64}}}}
        self.mini.registered_observing_frame(ready,refresh,check)
        for change in ({'parent_stopped':True},{'old_run_id':'other'},{'meta_sha256':'8'*64},
                       {'rule_plan_sha256':'7'*64},{'receiver_source_commit':'f'*40}):
            with self.assertRaisesRegex(RuntimeError,'FRAME_CHANGED'):
                self.mini.registered_observing_frame(dict(ready,**change),refresh,check)

    def test_verified_receipt_survives_elapsed_fee_deadline_during_hold(self):
        from datetime import timedelta
        started=datetime.now(timezone.utc)
        now=started
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return now
        self.hub.datetime=Clock
        self.fee['valid_until']=(started+timedelta(seconds=600)).isoformat()
        read_publication=self.hub.read_publication
        def near_deadline(*args,**kwargs):
            nonlocal now
            now=started+timedelta(seconds=530)
            return read_publication(*args,**kwargs)
        def slow_hold(*args):
            nonlocal now
            self.assertIn('hold',self.trace)
            now=started+timedelta(seconds=601)
        self.hub.read_publication=near_deadline
        self.hub.api_adopt.side_effect=slow_hold
        self.assertEqual(self.execute(),self.packet)
        self.assertEqual(self.trace,['observe','fee','read','receipt','observe','hold','finish'])
        with self.assertRaisesRegex(RuntimeError,'FEE_EXPIRED'):
            self.hub.require_original_fee_current(self.g,self.p0)

    def test_post_receipt_carrier_substitution_still_stops_completion(self):
        self.hub.api_adopt.side_effect=lambda *_:self.carrier.write_bytes(b'different quote')
        with self.assertRaisesRegex(RuntimeError,'FEE_CARRIER_CHANGED'):
            self.execute()
        self.assertIn('receipt',self.trace)
        self.assertNotIn('finish',self.trace)

    def test_competing_fee_write_between_publish_and_lease_never_emits_ready_or_stops_parent(self):
        self.collide=True
        with self.assertRaisesRegex(RuntimeError,'FEE_CARRIER_CHANGED'):self.execute()
        self.assertFalse(self.stream.getvalue())
        self.assertEqual(self.trace,['observe','fee'])

    def test_lost_input_or_changed_archive_leaves_parent_and_child_running(self):
        for failure,expected in (('unknown','PUBLICATION_EOF'),('fail_receipt','EXACT_RECEIPT')):
            setattr(self,failure,True);self.trace.clear()
            with self.assertRaisesRegex(RuntimeError,expected):self.execute()
            self.assertNotIn('hold',self.trace);self.assertNotIn('finish',self.trace)
            setattr(self,failure,False)

    def test_observer_restart_between_verified_post_and_hold_is_not_original_writer(self):
        self.hub.observing_predecessor.side_effect=[self.original,dict(self.original,parent_pid=99)]
        with self.assertRaisesRegex(RuntimeError,'WRITER_CHANGED'):self.execute()
        self.assertNotIn('hold',self.trace)


class RegisteredPITCustody(unittest.TestCase):
    def setUp(self):
        self.mini=load('OWNER_R187_COORDINATED_ADOPT')
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        base=Path(temp.name).resolve();self.old=base/'old';self.new=base/'new';self.pit=base/'pit'
        self.old.mkdir();self.new.mkdir();self.pit.mkdir();self.state=self.old/'runtime-state';self.state.mkdir()
        (self.state/'HOST.lock').touch(mode=0o600);(self.pit/'manifest.json').write_bytes(b'PIT manifest original')
        after=self.mini.sha((self.pit/'manifest.json').read_bytes())
        self.receipt={'attempt':'original','exit_code':0,'result':{'manifest_after_sha256':after}}
        self.row={'container_id':'old','pit_archive':{'phase':'DRAINED','attempt':'original','unobserved_child':False,
                  'last':{'attempt':'original','after':{'sha256':after}}},
                  'native_paper':{'phase':'FINISHED','observation':'HOLD_ORIGINAL_PAPER_INPUT_MISSING','container_id':'paper',
                  'terminal':{'state':'EXPIRED_FLAT','package_sha256':'pkg','prepared_sha256':'prepared'},
                  'view':{'package_sha256':'pkg','prepared_sha256':'prepared'}}}
        self.nodes={k:{'State':{'Status':s,'Pid':0,'ExitCode':0}} for k,s in
                    [('old','exited'),('new','created'),('paper','exited')]}
        self.switch={'call':Mock(return_value=b''),'DOCKER':['docker'],'inspect':lambda cid:self.nodes[cid]}
        self.save()

    def save(self):
        for name,obj in (('HOST_STATE.json',self.row),('PIT_LAST_COLLECT.json',self.receipt)):
            (self.state/name).write_text(json.dumps(obj))

    def transfer(self):
        row=self.row['native_paper']
        return self.mini.transfer_registered_custody(self.switch,self.old,self.new,'old','new',self.pit,'data',
            {'native_paper':(row['container_id'],row['view'],row['terminal'])})

    def test_drained_verified_terminal_hold_preserves_both_originals_without_lock(self):
        pins=self.transfer()
        self.assertEqual(set(pins),{'HOST_STATE.json','PIT_LAST_COLLECT.json'})
        self.assertEqual({p.name for p in (self.new/'runtime-state').iterdir()},set(pins))
        for name in pins:self.assertEqual((self.state/name).read_bytes(),(self.new/'runtime-state'/name).read_bytes())
        with self.assertRaisesRegex(RuntimeError,'ALREADY_EXISTS_INSPECT'):self.transfer()

    def test_manifest_change_refuses_before_initializing(self):
        (self.pit/'manifest.json').write_text('later')
        with self.assertRaisesRegex(RuntimeError,'UNRESOLVED_OR_MANIFEST_CHANGED'):self.transfer()
        self.assertFalse((self.new/'runtime-state').exists())

    def test_unresolved_child_or_second_volume_writer_refuses(self):
        self.row['native_history_2']={'request_sha256':'pending'};self.save()
        with self.assertRaisesRegex(RuntimeError,'HISTORY_CHILD_UNRESOLVED'):self.transfer()
        self.row.pop('native_history_2');self.save()
        self.nodes['paper']['State']['Pid']=2
        with self.assertRaisesRegex(RuntimeError,'PAPER_CHILD_UNRESOLVED'):self.transfer()
        self.nodes['other']={'Mounts':[{'Name':'data','RW':True}]}
        self.switch['call'].return_value=b'other\n'
        with self.assertRaisesRegex(RuntimeError,'DATA_WRITER_PRESENT'):self.transfer()
        self.assertFalse((self.new/'runtime-state').exists())
