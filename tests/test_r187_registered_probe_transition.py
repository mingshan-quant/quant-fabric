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

    def test_development_policy_preserves_account_threshold_ttl_and_minimum_size(self):
        self.p0['m'].pop('expected_probe_plan_sha256')
        self.p0['m'].pop('required_execution_commission_pairs')
        self.p0['m']['development_sample'] = {'packet': {}, 'evaluation_sha256': self.pin}
        policy = dynamic_policy(self.old_policy['drawdown_fraction'])
        self.target.update(account_policy=policy, daily_diagnostic=False)
        self.g['verify_release'].return_value = self.p0['manifest'],copy.deepcopy(self.target)
        self.assertEqual(self.hub.check_target(self.g,self.p0)['target_policy'],policy)
        for field, value in (('daily_diagnostic',True), ('signal_ttl_seconds',120),
                             ('entry_sizing','OTHER'), ('credentials_identity',{'dev':2})):
            with self.subTest(field=field):
                candidate=copy.deepcopy(self.p0)
                candidate['profile'][field]=value
                with self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_TARGET_ACCOUNT_POLICY_CHANGED'):
                    self.hub.check_target(self.g,candidate)

    def test_development_failure_before_preparation_never_holds_incumbent(self):
        from datetime import timedelta
        from unittest.mock import patch

        packet=dict(digest='a'*64, receipt_id='package-'+'a'*64, archive_sha256='f'*64,
                    expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat().replace('+00:00','Z'))
        p0={'m':{'development_sample':{'packet':packet,'evaluation_sha256':self.pin}}}
        g={'apply_prepared':Mock()}
        with patch.object(self.hub,'observing_predecessor',return_value={'child':'original'}), \
                patch.object(self.hub,'exact_receipt') as receipt, \
                patch.object(self.hub,'prepare_exact',side_effect=ValueError('original mismatch')), \
                patch.object(self.hub,'freeze_current_predecessor') as freeze:
            with self.assertRaisesRegex(ValueError,'original mismatch'):
                self.hub.adopt_received_development(g,p0)
        receipt.assert_called_once_with(g,p0,packet,record=False)
        freeze.assert_not_called()
        g['apply_prepared'].assert_not_called()

    def test_exact_staged_development_reuses_preparation_without_calling_helper(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as work:
            self.hub.WORK = Path(work)
            fixed = self.hub.FIXED
            packet = dict(digest='a'*64, receipt_id='package-'+'a'*64,
                          archive_sha256='f'*64, expires_at='2099-01-01T00:00:00Z')
            record = dict(run_id='live-'+'b'*32, package_sha256=packet['digest'],
                          receipt_id=packet['receipt_id'], expires_at=packet['expires_at'],
                          native_profile_sha256=fixed['profile_sha256'],
                          live_entry_admission=dict(kind='FROZEN_DEVELOPMENT_MINIMUM_V1',
                              original_sha256=self.pin, receipt_sha256='1'*64))
            result = dict(state='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED', work=work,
                          source_commit=fixed['source_commit'], profile_sha256=fixed['profile_sha256'],
                          package_sha256=packet['digest'], run_id=record['run_id'],
                          receipt_id=packet['receipt_id'], archive_sha256=packet['archive_sha256'],
                          development_receipt_sha256='1'*64, record=record)
            original = self.hub.WORK/'PREPARATION_RESULT.json'
            raw = canonical(result)
            original.write_bytes(raw)
            sample = dict(packet=packet, evaluation_sha256=self.pin, preparation_sha256=sha256(raw))
            p0 = {'m':{'development_sample':sample}}
            g = {'read':lambda path, **kw: path.read_bytes()}
            with patch.object(self.hub,'helper_source') as helper:
                self.assertEqual(self.hub.prepare_exact(g,packet,p0=p0),result)
                original.write_bytes(raw+b'\n')
                with self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_PREPARATION_ORIGINAL_CHANGED'):
                    self.hub.prepare_exact(g,packet,p0=p0)
                for field in ('kind','original_sha256','receipt_sha256'):
                    edited = copy.deepcopy(result)
                    edited['record']['live_entry_admission'][field] = '2'*64
                    altered = canonical(edited)
                    original.write_bytes(altered)
                    sample['preparation_sha256'] = sha256(altered)
                    with self.subTest(field=field),self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_PREPARATION_BINDING_CHANGED'):
                        self.hub.prepare_exact(g,packet,p0=p0)
                helper.assert_not_called()

    def test_development_full_candidate_precedes_original_apply_and_bad_inputs_do_not_apply(self):
        from datetime import timedelta
        from unittest.mock import patch

        start=datetime.now(timezone.utc)
        packet=dict(digest='a'*64, receipt_id='package-'+'a'*64, archive_sha256='f'*64,
                    expires_at=(start+timedelta(hours=1)).isoformat().replace('+00:00','Z'))
        calls=[]
        consumer=Mock()
        p0={'m':{'old_package_sha256':'b'*64,'development_sample':{'packet':packet,'evaluation_sha256':self.pin}}}
        prepared=dict(consumer=consumer,selection={'live_entry_admission_sha256':'proof'})
        def apply(plan,*,active,observe):
            self.assertIs(plan,prepared)
            self.assertEqual(active,'original')
            initial_observer.assert_called_once_with(g,p0)
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT'):
                writer_check.return_value={'child':'different'}
                observe()
            writer_check.return_value={'child':'original'}
            observe()
            calls.append('apply')
            return {'run_id':'new'}
        g=dict(prepare=Mock(),apply_prepared=Mock(side_effect=apply),window=Mock(),DEVELOPMENT_STARTUP_RESERVE_SECONDS=360)
        with patch.object(self.hub,'observing_predecessor',return_value={'child':'original'}) as initial_observer, \
                patch.object(self.hub,'predecessor_identity',return_value={'child':'original'}) as writer_check, \
                patch.object(self.hub,'exact_receipt',side_effect=lambda *args,**kwargs:calls.append('receipt')), \
                patch.object(self.hub,'prepare_exact',side_effect=lambda *args,**kwargs:(calls.append('prepare exact') or {})), \
                patch.object(self.hub,'freeze_current_predecessor',side_effect=lambda *args:calls.append('freeze')), \
                patch.object(self.hub,'bind_dynamic_meta',side_effect=lambda *args:calls.append('bind')):
            g['prepare'].side_effect=ValueError('prepared config changed')
            with self.assertRaisesRegex(ValueError,'prepared config changed'):
                self.hub.adopt_received_development(g,p0)
            self.assertEqual(calls,['receipt','prepare exact','bind'])
            g['apply_prepared'].assert_not_called()
            calls.clear()
            g['prepare'].side_effect=lambda:(calls.append('check actual plan') or prepared)
            writer_check.return_value={'child':'changed'}
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_OBSERVATION_WRITER_CHANGED_INSPECT'):
                self.hub.adopt_received_development(g,p0)
            self.assertNotIn('freeze',calls)
            self.assertEqual(calls.count('receipt'),1)
            g['apply_prepared'].assert_not_called()
            calls.clear()
            writer_check.return_value={'child':'original'}
            g['window'].side_effect=RuntimeError('CUTOVER_WINDOW_CLOSED')
            with self.assertRaisesRegex(RuntimeError,'CUTOVER_WINDOW_CLOSED'):
                self.hub.adopt_received_development(g,p0)
            self.assertNotIn('freeze',calls)
            self.assertEqual(calls.count('receipt'),1)
            g['apply_prepared'].assert_not_called()
            g['window'].side_effect=None
            calls.clear()
            consumer.check_live_selection.side_effect=ValueError('receipt cannot cover stop budget')
            with self.assertRaisesRegex(ValueError,'receipt cannot cover stop budget'):
                self.hub.adopt_received_development(g,p0)
            self.assertEqual(calls,['receipt','prepare exact','bind','check actual plan'])
            self.assertGreaterEqual(consumer.check_live_selection.call_args.kwargs['now'],start+timedelta(seconds=270))
            self.assertEqual(consumer.check_live_selection.call_args.kwargs['predecessor'],'b'*64)
            g['apply_prepared'].assert_not_called()
            calls.clear()
            consumer.check_live_selection.side_effect=lambda *args,**kwargs:(calls.append('still ready') or 'proof')
            initial_observer.reset_mock()
            result=self.hub.adopt_received_development(g,p0)
        self.assertEqual(calls,['receipt','prepare exact','bind','check actual plan','still ready','freeze','receipt','apply'])
        self.assertEqual(result['loaded'],{'run_id':'new'})

    def test_prepared_development_resume_reuses_originals_and_rejects_unknown_stage(self):
        from datetime import timedelta
        from unittest.mock import patch

        packet={'digest':'a'*64,'receipt_id':'package-'+'a'*64,'archive_sha256':'b'*64,
                'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat().replace('+00:00','Z')}
        immutable=('old_run_id','old_package_sha256','old_record_sha256','old_release',
                   'old_manifest_sha256','old_policy_hash','account_scope','source_commit','receiver_source_commit',
                   'release','standby','manifest_sha256','profile_sha256','standby_profile_sha256','commission_source')
        fields={k:'frozen '+k for k in immutable}
        with tempfile.TemporaryDirectory() as directory:
            work=Path(directory)
            original=dict(fields,work=directory,development_sample={'packet':packet,'evaluation_sha256':self.pin})
            meta=dict(fields,package_sha256=packet['digest'],receipt_id=packet['receipt_id'],
                      archive_sha256=packet['archive_sha256'],run_id='new-run',record_sha256='c'*64,
                      new_prepared_at='prepared',new_runtime_sha256='d'*64,new_state_image={'inode':7})
            encoded=json.dumps(meta).encode()
            prep=dict(meta,state='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED')
            (work/'dynamic.json').write_bytes(encoded)
            (work/'R187_EXACT_PUBLICATION_RECEIVED.json').write_text(json.dumps(packet))
            (work/'PREPARATION_RESULT.json').write_text(json.dumps(prep))
            prior_failure=json.dumps(dict(error_code='ReadError',operator_restore_evidence=None)).encode()
            (work/'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json').write_bytes(prior_failure)
            consumer=Mock()
            consumer.check_live_selection.return_value='admission'
            prepared=dict(m=meta,newrec={'live_entry_admission':{'kind':'FROZEN_DEVELOPMENT_MINIMUM_V1',
                         'original_sha256':self.pin}},consumer=consumer,old=object(),oldrec={},
                         selection={'live_entry_admission_sha256':'admission'})
            def apply(plan,*,active,observe):
                self.assertIs(plan,prepared)
                self.assertEqual(active,'old-child')
                observe()
                return {'run_id':'new-run'}
            def event(path,name,value):
                with (path/(name+'.json')).open('x') as f:
                    json.dump(value,f)
            g=dict(META_NAME='dynamic.json',read=lambda path,**kw:path.read_bytes(),prepare=Mock(return_value=prepared),
                   active_child=Mock(return_value='old-child'),window=Mock(),event=event,
                   before_post_meta=lambda:(original,'original-pin'),
                   apply_prepared=Mock(side_effect=apply),DEVELOPMENT_STARTUP_RESERVE_SECONDS=360)
            with patch.object(self.hub,'WORK',work), \
                    patch.object(self.hub,'predecessor_identity',return_value={'child':'old-child'}), \
                    patch.object(self.hub,'prepare_exact') as prepare_new, \
                    patch.object(self.hub,'_EXPECTED_PREPARED_FAILURE_SHA256',self.hub.sha(prior_failure),create=True), \
                    patch.object(self.hub,'exact_receipt') as exact:
                view=self.hub.prepared_development_resume(g,original,readonly=True)
                self.assertEqual(view['prepared_meta_sha256'],self.hub.sha(encoded))
                self.assertFalse(view['financial_write'])
                g['apply_prepared'].assert_not_called()
                observing=work/self.hub.OBSERVING_READY
                observing.touch()
                for entry in (self.hub.resume_precheck,self.hub.resume):
                    with self.assertRaisesRegex(RuntimeError,'PREPARED_DEVELOPMENT_OBSERVING_BRANCH_CONFLICT'):
                        entry(g)
                observing.unlink()
                staged=work/'ADOPTION_INTENT.json'
                staged.touch()
                with self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_LATER_STAGE_INSPECT_NO_REPLAY'):
                    self.hub.prepared_development_resume(g,original,readonly=False)
                staged.unlink()
                with patch.object(self.hub,'_EXPECTED_PREPARED_META_SHA256','0'*64,create=True):
                    with self.assertRaisesRegex(RuntimeError,'PREPARED_DEVELOPMENT_META_CHANGED'):
                        self.hub.prepared_development_resume(g,original,readonly=False)
                g['apply_prepared'].assert_not_called()
                with patch.object(self.hub,'_EXPECTED_PREPARED_META_SHA256',view['prepared_meta_sha256'],create=True):
                    prep['new_runtime_sha256']='e'*64
                    (work/'PREPARATION_RESULT.json').write_text(json.dumps(prep))
                    with self.assertRaisesRegex(RuntimeError,'PREPARED_DEVELOPMENT_ORIGINAL_RECEIPT_CHANGED'):
                        self.hub.prepared_development_resume(g,original,readonly=False)
                    g['apply_prepared'].assert_not_called()
                    prep['new_runtime_sha256']=meta['new_runtime_sha256']
                    (work/'PREPARATION_RESULT.json').write_text(json.dumps(prep))
                    g['apply_prepared'].side_effect=RuntimeError('live_read_http_429')
                    with self.assertRaisesRegex(RuntimeError,'live_read_http_429'):
                        self.hub.prepared_development_resume(g,original,readonly=False)
                    self.assertFalse((work/'R187_CURRENT_RESUME_INTENT.json').exists())
                    self.assertFalse(g.get('_CURRENT_RESUME_INTENT_WRITTEN',False))
                    g['apply_prepared'].reset_mock()
                    g['apply_prepared'].side_effect=apply
                    observed=self.hub.prepared_development_resume(g,original,readonly=False)
                    with self.assertRaisesRegex(RuntimeError,'DEVELOPMENT_LATER_STAGE_INSPECT_NO_REPLAY'):
                        self.hub.prepared_development_resume(g,original,readonly=False)
                self.assertEqual(observed['loaded'],{'run_id':'new-run'})
                self.assertTrue(g['_CURRENT_RESUME_INTENT_WRITTEN'])
                self.assertEqual((work/'R187_HUB_COORDINATION_FAILED_INSPECT_ONLY.json').read_bytes(),prior_failure)
                g['apply_prepared'].assert_called_once()
                prepare_new.assert_not_called()
                self.assertTrue(all(c.kwargs=={'record':False} for c in exact.call_args_list))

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

    def test_same_registered_policy_requires_same_account_plan_and_original(self):
        self.p0['oldscope']['account_policy']=copy.deepcopy(self.policy)
        self.p0['m']['old_policy_hash']=digest(self.policy)
        self.assertEqual(self.hub.check_target(self.g,self.p0)['target_policy'],self.policy)
        for change in (
            lambda p:p['oldscope']['account_policy']['rule_probe'].update(plan_sha256='7'*64),
            lambda p:p['oldscope']['account_policy']['rule_probe'].update(strategy_sha256='8'*64),
            lambda p:p['oldscope']['account_policy'].update(drawdown_fraction='0.1'),
            lambda p:p['profile'].update(account_id='other'),
            lambda p:p['m'].update(required_execution_commission_pairs=self.pairs[:-1]),
            lambda p:p['m'].pop('receiver_source_commit'),
            lambda p:p['m'].update(uninitialized_predecessor={}),
        ):
            with self.subTest(change=change):
                case=copy.deepcopy(self.p0)
                change(case)
                release={'verify_release':Mock()}
                with self.assertRaises((ValueError,RuntimeError)):
                    self.hub.check_target(release,case)
                release['verify_release'].assert_not_called()
        for reason in ('live_probe_original_missing','live_probe_registration_window',
                       'live_probe_authority_scope'):
            with self.subTest(reason=reason):
                self.consumer._probe_originals.side_effect=ValueError(reason)
                self.g['verify_release'].reset_mock()
                with self.assertRaisesRegex(ValueError,reason):
                    self.hub.check_target(self.g,self.p0)
                self.g['verify_release'].assert_not_called()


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

    def test_active_predecessor_requires_fresh_exact_worker_and_open_gate(self):
        from datetime import timedelta
        from types import SimpleNamespace
        hub=load('R187_OWNER_HUB_COORDINATE')
        identity=dict(invocation='a'*32,main_pid=42,process_start_ticks=123)
        record={'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
        status=dict(phase='ON',actual_loaded_live=True,run_id='live-old',
                    reconciliation='PASS',new_entries_allowed=True,live_maintenance_sha256=None)
        p=dict(previous_selection=None,old=SimpleNamespace(maintenance=None),oldrec=record,
               original_active_child=identity,m=dict(old_run_id='live-old',old_package_sha256='1'*64))
        def command(args):
            if args[0]=='/usr/local/sbin/qf-live':
                return json.dumps(status).encode()
            return ('ActiveState=active\nMainPID=51\nInvocationID='+'b'*32+'\n').encode()
        g=dict(preimages_equal=Mock(),active_child=Mock(return_value=identity),command=command,
               PARENT='fixture.service',old_flat=Mock(),venue_flat=Mock(),window=Mock())
        result=hub.observing_predecessor(g,p)
        self.assertEqual(result['child'],identity)
        g['venue_flat'].assert_called_once_with(p)
        g['venue_flat'].reset_mock()
        g['old_flat'].reset_mock()
        self.assertEqual(hub.predecessor_identity(g,p),result)
        g['venue_flat'].assert_not_called()
        g['old_flat'].assert_not_called()
        for field,value in (('new_entries_allowed',False),('reconciliation','UNKNOWN'),
                            ('run_id','live-other'),('actual_loaded_live',False)):
            with self.subTest(field=field):
                previous=status[field]
                status[field]=value
                with self.assertRaisesRegex(RuntimeError,'ORIGINAL_MANAGEMENT_OBSERVATION_REQUIRED'):
                    hub.observing_predecessor(g,p)
                status[field]=previous
        g['active_child'].return_value=dict(identity,main_pid=99)
        with self.assertRaisesRegex(RuntimeError,'ACTIVE_CHILD_CHANGED_BEFORE_PUBLICATION'):
            hub.observing_predecessor(g,p)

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

    def test_active_observer_stages_fee_without_locking_current_and_rechecks_before_hold(self):
        import fcntl
        from contextlib import contextmanager
        self.p0['original_active_child']={'invocation':'7'*32,'main_pid':24,'process_start_ticks':77}
        self.original['child']=dict(self.p0['original_active_child'])
        self.lock.touch(mode=0o600)
        staged_lock=self.cache/'COMMISSION_CANDIDATE.lock'
        staged_lock.touch(mode=0o600)
        staged=self.cache/'COMMISSION_CANDIDATE.json'
        self.carrier.write_bytes(b'original active quote')
        @contextmanager
        def locks(path):
            path.touch(exist_ok=True)
            with path.open('rb') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                yield fd
        def publish(p,*,publish,refresh,candidate=False):
            if candidate:
                self.assertEqual(self.carrier.read_bytes(),b'original active quote')
                staged.write_bytes(b'new actual fixture quote')
                p['_candidate_fee_capture']={'raw':b'new actual fixture quote'}
                self.trace.append('candidate fee')
                return dict(self.fee,cache_published=True)
            self.assertIn('hold',self.trace)
            self.carrier.write_bytes(b'new active quote')
            self.trace.append('runtime fee')
            return dict(sha256=sha256(b'new active quote'),cache_published=True)
        def receive(*a,**kw):
            self.trace.append('read')
            with self.lock.open('rb') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with staged_lock.open('rb') as fd:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.carrier.read_bytes(),b'original active quote')
            return self.packet
        self.g['existing_lock']=locks
        self.g['current_execution_commission']=publish
        self.hub.read_publication=receive
        self.assertEqual(self.execute(),self.packet)
        self.assertEqual(self.trace,['observe','candidate fee','read','receipt','observe','hold','runtime fee','finish'])
        ready=json.loads(self.stream.getvalue())
        self.assertIs(ready['entries_closed'],False)
        check={'hub':{'meta_sha256':'d'*64,'observing_predecessor':self.original,
                 'public':{'source_commit':'a'*40,'api_loaded_source_required_later':'b'*40,
                           'old_run':'live-old','old_package_sha256':'1'*64}}}
        refresh={'registered_rule':{'policy':{'rule_probe':{'plan_sha256':'c'*64}}},'candidate_fee_stage':True}
        self.mini.registered_observing_frame(ready,refresh,check)
        for invalid in (False,None,'true'):
            with self.subTest(candidate_fee_stage=invalid):
                with self.assertRaisesRegex(RuntimeError,'FRAME_CHANGED'):
                    self.mini.registered_observing_frame(ready,dict(refresh,candidate_fee_stage=invalid),check)
        check['hub']['observing_predecessor']=dict(self.original,parent_pid=99)
        with self.assertRaisesRegex(RuntimeError,'FRAME_CHANGED'):
            self.mini.registered_observing_frame(ready,refresh,check)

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

    def test_development_paper_prevents_unverified_host_transfer(self):
        from copy import deepcopy
        row = deepcopy(self.row['native_paper'])
        row['container_id']='development'
        row['view']=dict(package_sha256='dev',prepared_sha256='prepared-dev')
        row['terminal']=dict(state='EXPIRED_FLAT',**row['view'])
        self.row['native_paper_development']=row
        self.save()
        self.nodes['development']={'State':{'Status':'running','Pid':31,'ExitCode':0}}
        with self.assertRaisesRegex(RuntimeError,'PAPER_CHILD_UNRESOLVED'):
            self.transfer()
        self.assertFalse((self.new/'runtime-state').exists())
        self.nodes['development']['State']=dict(Status='exited',Pid=0,ExitCode=0)
        old=dict(self.row['native_paper'])
        terminals={name:(item['container_id'],item['view'],item['terminal']) for name,item in
                   [('native_paper',old),('native_paper_development',row)]}
        self.mini.transfer_registered_custody(self.switch,self.old,self.new,'old','new',self.pit,'data',terminals)
        self.assertEqual(json.loads((self.new/'runtime-state/HOST_STATE.json').read_bytes()),self.row)

    def test_running_paper_keeps_the_child_and_transfers_only_the_host_binding(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        view=dict(package_sha256='1'*64,prepared_sha256='2'*64,checkpoint_id='3'*64,
                  generated_return_replay_sha256='4'*64,paper_engine='2026.11')
        cid='5'*64
        row=dict(phase='RUNNING',observation='EXACT_CUSTODY_RUNNING',
                 container_id=cid,view=view,config_sha='6'*64)
        self.row['native_paper']=row
        self.save()
        identity=(cid,'2026-12-02T00:00:00Z',123)
        old_monitor=SimpleNamespace(spec={'code_sha256':'7'*64},config_sha='6'*64,
            checked=Mock(return_value=json.dumps(view).encode()),reader='fixed-reader',forward='8'*64)
        new_monitor=SimpleNamespace(spec=old_monitor.spec,config_sha='9'*64,
            verify_running_child=Mock(return_value=identity))
        with patch.object(self.mini,'readonly_paper_monitor',side_effect=[old_monitor,new_monitor]):
            handoff=self.mini.running_paper_handoff(self.switch,self.old,self.new,'old','new',{}, {},view['package_sha256'])
        self.assertEqual(old_monitor.checked.call_args.args[0][-1],view['checkpoint_id'])
        def apply():
            return self.mini.transfer_registered_custody(self.switch,self.old,self.new,'old','new',
                self.pit,'data',{},active_paper=handoff)
        new_monitor.verify_running_child.return_value=(cid,identity[1],456)
        with self.assertRaisesRegex(RuntimeError,'RUNNING_PAPER_CHANGED'):
            apply()
        self.assertFalse((self.new/'runtime-state').exists())
        new_monitor.verify_running_child.return_value=identity
        apply()
        target=self.new/'runtime-state'
        copied=json.loads((target/'HOST_STATE.json').read_bytes())
        self.assertEqual(copied,dict(self.row,native_paper=dict(row,config_sha=new_monitor.config_sha)))
        self.assertEqual(json.loads((self.state/'HOST_STATE.json').read_bytes()),self.row)
        self.assertEqual((target/'PIT_LAST_COLLECT.json').read_bytes(),(self.state/'PIT_LAST_COLLECT.json').read_bytes())


class VerifiedObservingRecovery(unittest.TestCase):
    """Actual signed .11 ZIP, SQLite VERIFIED event and four HTTP originals."""

    def setUp(self):
        from contextlib import closing, nullcontext
        from datetime import timedelta
        from unittest.mock import patch
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from executor import intake_v1
        from producer import contract_v1
        from producer.package_v1 import build
        from tests.test_current_commission_provider import CurrentCommission
        try:
            from freqtrade import __version__ as ft_version
        except ImportError:
            ft_version=None
        if ft_version != '2026.11':
            self.skipTest('official 2026.11 paper renderer')
        from tests.test_registered_return_paper_custody import RegisteredPaper

        self.hub=load('R187_OWNER_HUB_COORDINATE')
        self.operator=load('OWNER_R187_R166_SPLIT_DRAFT')
        fixture=RegisteredPaper()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fees=self.fees=CurrentCommission()
        self.addCleanup(fees.doCleanups)
        fees.setUp()
        self.work=self.hub.WORK=fixture.root
        self.hub.CURRENT_PREDECESSOR_PLAN_SHA256='2'*64
        source=fixture.prepared.parent
        plan_raw=(source/'probe-plan.json').read_bytes()
        plan=json.loads(plan_raw)
        pin=sha256(plan_raw)
        prereg=(source/'prereg.json').read_bytes()
        now=datetime.now(timezone.utc)
        self.opened=now-timedelta(minutes=20)
        self.received=self.opened+timedelta(minutes=2)
        fees.provider.policy.update(max_age_seconds=600,account_scope=['LIVE','binance','fixture'])
        fees.provider.policy['coverage']['pairs']=fixture.pairs
        fees.record['account_gate_scope']['account_id']='fixture'
        fees.now=self.opened-timedelta(seconds=1)
        original=fees.provider.capture(fees.record)
        self.raw=original['raw']
        self.escrow=self.work/'R187_REGISTERED_ORIGINAL_FEE_CARRIER.json'
        self.escrow.write_bytes(self.raw)
        self.assertEqual(fees.provider.publish(original),'RECEIVED')
        self.original={'run_id':'live-old','package_sha256':'f'*64,'parent_invocation':'a'*32,
                       'parent_pid':99,'child':{'generation':'8'*64}}
        fee=dict(state='CURRENT_EXECUTION_FEE_PUBLISHED',cache_published=True,producer_id='research-01',
                 sha256=sha256(self.raw),reader_source_commit='a'*40,account_scope=['LIVE','binance','fixture'],
                 obtained_pairs=fixture.pairs,valid_until=original['packet']['valid_until'])
        self.ready=dict(state='HUB_OBSERVING_READY_FOR_REGISTERED_MINI',atUTC=self.opened.isoformat(),
            publication_until=(self.opened+timedelta(minutes=9)).isoformat(),meta_sha256='3'*64,
            old_run_id='live-old',source_commit='a'*40,receiver_source_commit='b'*40,rule_plan_sha256=pin,
            entries_closed=True,parent_stopped=False,start_fence_armed=False,original=self.original,
            current_execution_commission=fee)
        self.ready_path=self.work/self.hub.OBSERVING_READY
        self.ready_path.write_bytes(canonical(self.ready))
        self.failure_path=self.work/self.hub.OBSERVING_FAILURE
        self.failure_path.write_bytes(canonical(dict(atUTC=(self.received+timedelta(seconds=2)).isoformat(),
            error_code='PUBLICATION_EOF_INSPECT_NO_REPLAY',old_parent_auto_restart=False)))
        self.hub._EXPECTED_OBSERVING_READY_SHA256=sha256(self.ready_path.read_bytes())
        meta=dict(source_commit='a'*40,receiver_source_commit='b'*40,old_run_id='live-old',
                  required_execution_commission_pairs=fixture.pairs,expected_probe_plan_sha256=pin,
                  commission_source=fees.provider.policy)
        payload=self.work/'payload';payload.mkdir()
        for name in ('params.json','strategy.py','config_fragment.json'):
            (payload/name).write_bytes((source/name).read_bytes())
        evidence=json.loads((source/'evidence.json').read_bytes())
        evidence.update(dict.fromkeys(('fee_basis','funding_basis','trade_count','profit','max_drawdown',
                                      'walk_forward','double_cost','lookahead','recursive'),'UNKNOWN'))
        evidence.update(data_interval='SYNTHETIC',data_sha256=plan['prereg_sha256'],decision='TEST',
                        generated_at=self.opened.isoformat(),execution_fee_basis=fee['sha256'],
                        execution_probe={k:plan[k] for k in ('purpose','experiment_id','origin_trial_record_id')})
        evidence['execution_probe']['source']=plan['authorization_source']
        evidence['forward_refs']['prereg_ref']=dict(sha256=plan['prereg_sha256'],record_digest_algorithm='FREQAI_DEFAULT_JSON_V1')
        (payload/'evidence.json').write_bytes(canonical(evidence))
        inputs=json.loads(fixture.unsigned);del inputs['files']
        inputs['generated_at']=(self.opened+timedelta(minutes=1)).isoformat(timespec='seconds').replace('+00:00','Z')
        key=Ed25519PrivateKey.generate()
        old_inputs=dict(inputs, generated_at=(self.opened-timedelta(minutes=1)).isoformat(timespec='seconds').replace('+00:00','Z'))
        old_archive=build(payload,old_inputs,key)
        old_manifest,_=intake_v1.unpack(old_archive)
        old_digest=contract_v1.identity_hash(old_manifest)
        self.original['package_sha256']=old_digest
        self.ready['original']=self.original
        self.ready_path.write_bytes(canonical(self.ready))
        self.hub._EXPECTED_OBSERVING_READY_SHA256=sha256(self.ready_path.read_bytes())
        meta['old_package_sha256']=old_digest
        evidence['active_handoff_predecessor']=dict(checkpoint_id='1'*64,prepared_sha256='2'*64,
            manifest_sha256=old_digest,receipt_sha256='3'*64,expires_at=old_manifest['expires_at'],
            handoff='ACTIVE_CONFIRMED_V1',not_before=old_manifest['generated_at'])
        (payload/'evidence.json').write_bytes(canonical(evidence))
        archive=build(payload,inputs,key)
        manifest,_=intake_v1.unpack(archive)
        directory=self.work/'14_ledgers/research_intake_v1'
        directory.parent.mkdir()
        store=intake_v1.Intake(directory)
        store.register('research-01',key.public_key().public_bytes_raw().hex(),manifest,
                       trusted_receipt_sha256='f'*64,receiver='Main')
        with patch.object(intake_v1,'datetime',Mock(now=Mock(return_value=self.opened-timedelta(seconds=10)))):
            self.assertEqual(store.package(old_archive)['status'],'VERIFIED')
        with patch.object(intake_v1,'datetime',Mock(now=Mock(return_value=self.received))):
            accepted=store.package(archive)
        self.assertEqual(accepted['status'],'VERIFIED')
        self.db=store.db
        self.packet=dict(digest=accepted['manifest_sha256'],receipt_id=accepted['receipt_id'],
                         archive_sha256=sha256(archive),expires_at=manifest['expires_at'])
        self.readonly=lambda path:closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True))
        self.original_files={path:path.read_bytes() for path in (self.ready_path,self.failure_path,self.escrow)}
        self.hub.observing_predecessor=Mock(return_value=self.original)
        self.consumer=Mock()
        self.consumer._probe_originals.return_value=(plan,prereg,dict(plan_sha256=pin,registered_at=plan['start']))
        fees.now=now-timedelta(seconds=1)
        # The old parent has replaced the cache; signing proof comes from escrow only.
        fees.fail={'SOLUSDT','BNBUSDT'}
        self.assertEqual(fees.provider.publish(fees.provider.capture(fees.record)),'RECEIVED')
        fees.fail.clear()
        self.current=fees.provider.directory/'COMMISSION_CURRENT.json'
        self.old_current=self.current.read_bytes()
        def prepare(g):
            return dict(m=meta,consumer=self.consumer,before_post_meta_sha256='3'*64,
                        oldrec={'expires_at':old_manifest['expires_at']},
                        D={name:getattr(mod,name) for mod,names in ((intake_v1,['unpack','validate_contents']),
                           (contract_v1,['verify','validate_manifest','identity_hash'])) for name in names},
                        _current_fee_capture=fees.provider.capture(fees.record),_current_fee_provider=fees.provider)
        self.hub.prepare_checked=prepare
        self.hub.read_publication=Mock(return_value=self.packet)
        self.hub.api_adopt=Mock()
        self.hub.finish_exact_publication=Mock(return_value={'state':'tested'})
        self.g=dict(HOME=self.work,CFGDIR=self.work,ROOT=fees.root,META_NAME='META.json',sql=self.readonly,blob=self.operator.blob,
                    read=lambda path,**kw:path.read_bytes(),event=self.operator.event,
                    before_post_meta=lambda:(meta,'3'*64),existing_lock=lambda path:nullcontext(),
                    hold_before_post=Mock(return_value=nullcontext()),command=Mock(return_value=b'{}'))

    def test_expired_signing_fee_timely_receipt_then_single_hold_using_fresh_four_pair_fee(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        check=self.hub.resume_precheck(self.g)
        self.assertEqual(check['state'],'ORIGINAL_OBSERVING_VERIFIED_RECEIPT_READONLY')
        self.assertEqual(check['packet'],self.packet)
        self.assertEqual(self.current.read_bytes(),self.old_current)
        output=StringIO()
        with redirect_stdout(output),patch.object(self.hub.sys,'stdin',Mock()):
            self.assertEqual(self.hub.resume(self.g),{'state':'tested'})
            with self.assertRaisesRegex(RuntimeError,'LATER_STAGE'):
                self.hub.resume(self.g)
        held=json.loads(output.getvalue())
        self.assertEqual(held,dict(state='ORIGINAL_VERIFIED_RECEIPT_HELD',packet=self.packet,
                                  original_ready_sha256=check['original_ready_sha256']))
        self.g['hold_before_post'].assert_called_once()
        self.hub.finish_exact_publication.assert_called_once()
        received=json.loads((self.work/'R187_EXACT_PUBLICATION_RECEIVED.json').read_bytes())
        self.assertTrue(received['historical_quote_expired'])
        self.assertEqual(received['execution_fee_basis'],sha256(self.raw))
        self.assertEqual(received['verified_at'],self.received.isoformat())
        self.assertEqual(len(json.loads(self.current.read_bytes())['original_sources']),4)
        self.assertNotEqual(self.current.read_bytes(),self.raw)
        for path,raw in self.original_files.items():
            self.assertEqual(path.read_bytes(),raw)

    def test_active_original_receipt_resume_preserves_live_quote_until_hold(self):
        import base64
        from contextlib import nullcontext, redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        identity=dict(invocation='7'*32,main_pid=24,process_start_ticks=77)
        self.original['child']=identity
        self.ready.update(entries_closed=False,original=self.original)
        self.ready_path.write_bytes(canonical(self.ready))
        self.hub._EXPECTED_OBSERVING_READY_SHA256=sha256(self.ready_path.read_bytes())
        retained=self.work/'R187_ACTIVE_CANDIDATE_FEE_ORIGINAL.json'
        retained.write_bytes(canonical(dict(sha256=sha256(self.raw),
                                             body_base64=base64.b64encode(self.raw).decode())))
        prepare=self.hub.prepare_checked
        def active_prepare(g):
            return dict(prepare(g),original_active_child=identity)
        self.hub.prepare_checked=active_prepare
        def hold(p0):
            self.assertEqual(self.current.read_bytes(),self.old_current)
            return nullcontext()
        self.g['hold_before_post']=Mock(side_effect=hold)
        def publish(p0,*,publish,refresh):
            self.assertTrue(publish and refresh)
            capture=self.fees.provider.capture(self.fees.record)
            self.assertEqual(self.fees.provider.publish(capture),'RECEIVED')
            return dict(sha256=sha256(capture['raw']),cache_published=True)
        self.g['current_execution_commission']=publish
        retained_original=retained.read_bytes()
        retained.write_bytes(canonical(dict(sha256=sha256(self.raw),
                                             body_base64=base64.b64encode(b'wrong').decode())))
        with self.assertRaisesRegex(RuntimeError,'FEE_CARRIER_CHANGED'):
            self.hub.resume_precheck(self.g)
        self.assertEqual(self.current.read_bytes(),self.old_current)
        self.g['hold_before_post'].assert_not_called()
        retained.write_bytes(retained_original)
        with sqlite3.connect(self.db) as con:
            con.execute('UPDATE packages SET status=? WHERE digest=?',('REJECTED',self.original['package_sha256']))
        with self.assertRaisesRegex(RuntimeError,'ACTIVE_PREDECESSOR_IDENTITY_CHANGED'):
            self.hub.resume_precheck(self.g)
        self.g['hold_before_post'].assert_not_called()
        with sqlite3.connect(self.db) as con:
            con.execute('UPDATE packages SET status=? WHERE digest=?',('VERIFIED',self.original['package_sha256']))
        check=self.hub.resume_precheck(self.g)
        self.assertEqual(check['packet'],self.packet)
        self.assertEqual(self.current.read_bytes(),self.old_current)
        with redirect_stdout(StringIO()),patch.object(self.hub.sys,'stdin',Mock()):
            self.assertEqual(self.hub.resume(self.g),{'state':'tested'})
        self.g['hold_before_post'].assert_called_once()
        self.assertNotEqual(self.current.read_bytes(),self.old_current)
        self.assertEqual(retained.read_bytes(),canonical(dict(sha256=sha256(self.raw),
                         body_base64=base64.b64encode(self.raw).decode())))

    def test_wrong_receipt_window_duplicate_event_and_missing_carrier_do_not_hold(self):
        from datetime import timedelta
        self.escrow.write_bytes(b'different original')
        with self.assertRaisesRegex(RuntimeError,'FEE_CARRIER_CHANGED'):
            self.hub.resume_precheck(self.g)
        self.escrow.write_bytes(self.raw)
        with sqlite3.connect(self.db)as con:
            con.execute("UPDATE events SET at=? WHERE status='VERIFIED'",(self.ready['publication_until'],))
        with self.assertRaisesRegex(RuntimeError,'RECEIPT_MISSING_OR_AMBIGUOUS'):
            self.hub.resume_precheck(self.g)
        with sqlite3.connect(self.db)as con:
            con.execute("UPDATE events SET at=? WHERE status='VERIFIED'",(self.received.isoformat(),))
            con.execute("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)",
                        (self.packet['receipt_id'],'VERIFIED',(self.received+timedelta(microseconds=1)).isoformat(),'{}'))
        with self.assertRaisesRegex(RuntimeError,'RECEIPT_MISSING_OR_AMBIGUOUS'):
            self.hub.resume_precheck(self.g)
        self.g['hold_before_post'].assert_not_called()
        self.assertEqual(self.current.read_bytes(),self.old_current)

    def test_changed_writer_or_ready_pin_packet_or_missing_current_pair_fail_before_intent(self):
        from unittest.mock import patch
        with patch.object(self.hub.sys,'stdin',Mock()):
            self.hub._EXPECTED_OBSERVING_READY_SHA256='f'*64
            with self.assertRaisesRegex(RuntimeError,'READY_CHANGED'):self.hub.resume(self.g)
            self.hub._EXPECTED_OBSERVING_READY_SHA256=sha256(self.ready_path.read_bytes())
            self.hub.read_publication.return_value=dict(self.packet,archive_sha256='d'*64)
            with self.assertRaisesRegex(RuntimeError,'RECEIPT_CHANGED'):self.hub.resume(self.g)
            self.hub.read_publication.return_value=self.packet
            self.hub.observing_predecessor.return_value=dict(self.original,parent_pid=123)
            with self.assertRaisesRegex(RuntimeError,'READY_IDENTITY_CHANGED'):self.hub.resume(self.g)
            self.hub.observing_predecessor.return_value=self.original
            self.fees.fail={'SOLUSDT'}
            with self.assertRaisesRegex(RuntimeError,'FEE_COVERAGE'):self.hub.resume(self.g)
        self.assertFalse((self.work/'R187_CURRENT_RESUME_INTENT.json').exists())
        self.g['hold_before_post'].assert_not_called()
        self.assertEqual(self.current.read_bytes(),self.old_current)

    def test_only_coordinator_time_accepts_equivalent_utc_offsets(self):
        from producer.contract_v1 import utc
        self.assertEqual(self.hub.resume_precheck(self.g)['packet'],self.packet)
        until=self.ready['publication_until']
        for suffix in ('Z','+00:00'):
            self.ready['publication_until']=until[:-6]+suffix
            self.ready_path.write_bytes(canonical(self.ready))
            self.assertEqual(self.hub.resume_precheck(self.g)['packet'],self.packet)
        with self.assertRaisesRegex(ValueError,'utc_z_required'):
            utc(until)
        for value in (until[:-6],until[:-6]+'+01:00'):
            self.ready['publication_until']=value
            self.ready_path.write_bytes(canonical(self.ready))
            with self.assertRaisesRegex(RuntimeError,'COORDINATOR_UTC'):
                self.hub.resume_precheck(self.g)

    def test_after_first_hold_or_unknown_attempt_another_resume_never_stops_parent(self):
        from unittest.mock import patch
        marker=self.work/'ADOPTION_INTENT.json'
        marker.write_bytes(b'{}')
        with self.assertRaisesRegex(RuntimeError,'RESUME_PHASE_CHANGED'):
            self.hub.resume(self.g)
        marker.unlink()
        with patch.object(self.hub.sys,'stdin',Mock()),patch.object(self.fees.provider,'publish',return_value='WAIT_CURRENT_SOURCE_CHANGED'):
            with self.assertRaisesRegex(RuntimeError,'FEE_PUBLICATION_UNKNOWN'):self.hub.resume(self.g)
            self.assertTrue((self.work/'R187_CURRENT_RESUME_INTENT.json').exists())
            with self.assertRaisesRegex(RuntimeError,'LATER_STAGE'):self.hub.resume(self.g)
        self.g['hold_before_post'].assert_not_called()

    def test_applied_readback_binds_the_original_receipt_and_current_selection(self):
        pin=sha256(self.ready_path.read_bytes())
        run='live-new'
        records={'R187_CURRENT_RESUME_INTENT':dict(original_ready_sha256=pin,packet=self.packet),
                 'R187_EXACT_PUBLICATION_RECEIVED':self.packet,'SELECTION_COMMITTED':{'new_run':run},
                 'APPLIED':dict(state='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM',
                   business_after={'loaded':dict(run_id=run,package_sha256=self.packet['digest'])})}
        for name,record in records.items():
            (self.work/(name+'.json')).write_bytes(canonical(record))
        self.g['command'].return_value=canonical(dict(run_id=run,actual_loaded_live=True,phase='ON'))
        self.assertEqual(self.hub.resume(self.g)['packet'],self.packet)
        self.hub._EXPECTED_OBSERVING_READY_SHA256='f'*64
        with self.assertRaisesRegex(RuntimeError,'APPLIED_CHANGED'):self.hub.resume(self.g)
        self.g['hold_before_post'].assert_not_called()
