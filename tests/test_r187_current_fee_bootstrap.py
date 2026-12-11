"""Original Owner precheck/cache boundary; no Host, key, venue or LIVE action."""
import ast
from contextlib import nullcontext, redirect_stderr
from datetime import datetime, timedelta
import hashlib
import importlib.util
from io import BytesIO, StringIO
import urllib.error
import urllib.parse
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import test_current_commission_provider as fee_fixture
from executor.live_venue_v1 import ReadError
from real_stdin import real_stdin

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'deploy/owner_r187'


def load(name):
    spec=importlib.util.spec_from_file_location('fee_'+name,SOURCE/(name+'.py'))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


class OriginalFeeBootstrap(unittest.TestCase):
    def setUp(self):
        # Reuse the existing real BinanceReads/fake HTTPS fixture, not its tests.
        self.f=fee_fixture.CurrentCommission('test_invalid_scope_or_missing_explicit_age_never_loads_credentials')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.o=load('OWNER_R187_R166_SPLIT_DRAFT')
        self.o.datetime=NS(now=lambda tz:self.f.now,fromisoformat=datetime.fromisoformat)
        self.p={'m':{'source_commit':'a'*40,'commission_source':self.f.policy},
            'D':{'commission_source':self.f.policy,'CommissionProvider':lambda directory,policy:self.f.provider},
            'consumer':NS(directory=self.f.root),'oldrec':self.f.record,'public':{}}

    def registered_fee_fixture(self, failures):
        # Exercise the real USD-M parser and provider; the HTTPS endpoint alone is synthetic.
        pairs=['BNB/USDT:USDT','BTC/USDT:USDT','ETH/USDT:USDT','SOL/USDT:USDT']
        self.f.policy['coverage']['pairs']=pairs
        self.f.provider.policy['coverage']['pairs']=pairs
        self.p['m'].update(expected_probe_plan_sha256='b'*64,required_execution_commission_pairs=pairs)
        self.o._READONLY_BEFORE_POST_META=b'fixture preview validated by before_post_meta'
        calls=[]
        real_factory=self.f.provider.reader_factory
        def factory(*args,**kwargs):
            reader=real_factory(*args,**kwargs);opener=reader.opener
            def read(request,timeout):
                symbol=urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)['symbol'][0]
                calls.append(symbol)
                # Distinct observation clocks prove the two independent batches were not combined.
                if len(calls)==len(pairs)+1:self.f.now+=timedelta(seconds=2)
                error=failures.get((calls.count(symbol),symbol))
                if isinstance(error,int):
                    raise urllib.error.HTTPError(request.full_url,error,'private venue text',
                        {'Retry-After':'125'},BytesIO(b'{"code":-1003,"msg":"synthetic confidential body"}'))
                if error is not None:raise ReadError(error)
                return opener.open(request,timeout)
            reader.opener=NS(open=read)
            return reader
        self.f.provider.reader_factory=factory
        return calls

    def test_registered_preview_replaces_partial_read_once_and_keeps_second_original_only(self):
        calls=self.registered_fee_fixture({(1,'SOLUSDT'):502})
        with redirect_stderr(StringIO()) as diagnostic:
            result=self.o.current_execution_commission(self.p)
        row=json.loads(diagnostic.getvalue())
        self.assertEqual(row['missing'],{'SOL/USDT:USDT':'live_read_http_502'})
        self.assertEqual((row['attempt'],row['retry']),(1,True))
        self.assertEqual(calls,['BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT']*2)
        original=self.p['_current_fee_capture']
        self.assertEqual(result['sha256'],hashlib.sha256(original['raw']).hexdigest())
        stamps=[s['received_at'] for s in json.loads(original['raw'])['original_sources']]
        self.assertEqual(len(stamps),4);self.assertEqual(set(stamps),{result['observed_at']})
        self.assertEqual(result['valid_until'],(self.f.now+timedelta(seconds=self.f.policy['max_age_seconds'])).isoformat().replace('+00:00','Z'))
        self.assertFalse((self.f.root/'live_sources').exists())

    def test_registered_preview_limits_and_redacts_failure_details(self):
        for first,second,attempts in (
                (429,None,1),(418,None,1),(401,None,1),(403,None,1),
                ('live_read_commission_schema',None,1),('SYNTHETIC_PRIVATE_TOKEN',None,1),
                (502,504,2),(504,429,2)):
            with self.subTest(first=first,second=second):
                self.setUp()
                calls=self.registered_fee_fixture({(1,'BTCUSDT'):first,(2,'SOLUSDT'):second})
                with redirect_stderr(StringIO()) as diagnostics, self.assertRaisesRegex(
                        RuntimeError,'^CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING$'):
                    self.o.current_execution_commission(self.p)
                rows=[json.loads(line) for line in diagnostics.getvalue().splitlines()]
                self.assertEqual(len(rows),attempts);self.assertEqual(calls.count('BTCUSDT'),attempts)
                self.assertFalse(rows[-1]['retry']);self.assertNotIn('SYNTHETIC_PRIVATE',diagnostics.getvalue())
                self.assertNotIn('signature=',diagnostics.getvalue());self.assertNotIn('confidential',diagnostics.getvalue())
                self.assertFalse((self.f.root/'live_sources').exists())

    def test_registered_retry_needs_partial_capture_fresh_preview_and_readonly_initial_call(self):
        for condition in ('total','old-meta','unregistered','publish','explicit-refresh'):
            with self.subTest(condition=condition):
                self.setUp()
                failures={(1,'SOLUSDT'):'live_read_network'}
                if condition=='total':
                    failures.update({(1,s):'live_read_network' for s in ('BTCUSDT','ETHUSDT','BNBUSDT')})
                calls=self.registered_fee_fixture(failures)
                if condition=='old-meta':del self.o._READONLY_BEFORE_POST_META
                if condition=='unregistered':del self.p['m']['expected_probe_plan_sha256']
                exception=ReadError if condition=='total' else RuntimeError
                with redirect_stderr(StringIO()), self.assertRaises(exception):
                    self.o.current_execution_commission(self.p,publish=condition=='publish',refresh=condition=='explicit-refresh')
                self.assertEqual(len(calls),4);self.assertFalse((self.f.root/'live_sources').exists())

    def test_unconfigured_historical_metadata_does_not_import_or_read_provider(self):
        p={'m':{},'D':{},'public':{}}
        self.assertIsNone(self.o.current_execution_commission(p))
        self.assertEqual(p['public'],{});self.assertEqual(self.f.calls,[])

    def test_original_readonly_precheck_captures_without_child_or_any_cache_write(self):
        observed=self.o.current_execution_commission(self.p)
        self.assertEqual(observed['state'],'READONLY_CURRENT_EXECUTION_FEE_CAPTURED')
        self.assertFalse(observed['cache_published']);self.assertFalse(observed['financial_write'])
        self.assertEqual(self.f.calls,['ETHUSDT','SOLUSDT'])
        self.assertFalse((self.f.root/'live_sources').exists())
        self.assertFalse(list(self.f.root.rglob('*.sqlite*')))

    def test_staged_candidate_capture_does_not_reuse_or_replace_active_carrier(self):
        from executor.live_account_v1 import CommissionProvider
        old=self.f.provider.capture(self.f.record)
        self.assertEqual(self.f.provider.publish(old),'RECEIVED')
        candidate_policy=dict(self.f.policy,reader_source_commit='f'*40)
        self.p['m']['commission_source']=candidate_policy
        self.p['D']['commission_source']=candidate_policy
        self.p['D']['CommissionProvider']=lambda directory,policy,**kw:CommissionProvider(
            directory,policy,reader_factory=self.f.provider.reader_factory,clock=self.f.provider.clock,**kw)
        result=self.o.current_execution_commission(self.p,publish=True,candidate=True)
        self.assertTrue(result['cache_published'])
        self.assertEqual(result['reader_source_commit'],'f'*40)
        self.assertEqual((self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),old['raw'])
        candidate=(self.f.root/'live_sources/COMMISSION_CANDIDATE.json').read_bytes()
        self.assertEqual(hashlib.sha256(candidate).hexdigest(),result['sha256'])
        self.assertEqual(json.loads(candidate)['reader_source_commit'],'f'*40)
        self.assertIn('_candidate_fee_capture',self.p)
        self.assertNotIn('_current_fee_capture',self.p)

    def test_existing_owner_publish_reuses_same_raw_time_without_requery(self):
        before=self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=30)
        after=self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual((after['sha256'],after['observed_at'],after['valid_until']),
                         (before['sha256'],before['observed_at'],before['valid_until']))
        self.assertEqual(self.f.calls,['ETHUSDT','SOLUSDT'])
        raw=(self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),after['sha256'])
        self.assertEqual(after['state'],'CURRENT_EXECUTION_FEE_PUBLISHED')
        self.assertFalse(list(self.f.root.rglob('*.sqlite*')))

    def test_expired_preview_requires_new_get_instead_of_extending_old_original(self):
        before=self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=self.f.policy['max_age_seconds']+1)
        after=self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual(len(self.f.calls),4);self.assertNotEqual(after['sha256'],before['sha256'])
        self.assertNotEqual(after['observed_at'],before['observed_at'])

    def test_current_cutover_can_discard_unexpired_preview_after_hold(self):
        before=self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=31)
        after=self.o.current_execution_commission(self.p,publish=True,refresh=True)
        self.assertEqual(self.f.calls,['ETHUSDT','SOLUSDT','ETHUSDT','SOLUSDT'])
        self.assertNotEqual(before['sha256'],after['sha256'])
        self.assertEqual(hashlib.sha256((self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes()).hexdigest(),
                         after['sha256'])

    def test_read_failure_does_not_become_published_readiness(self):
        self.f.fail={'ETHUSDT','SOLUSDT'}
        with self.assertRaisesRegex(ReadError,'no_current_rates'):
            self.o.current_execution_commission(self.p)
        self.assertEqual(self.p['public'],{});self.assertFalse((self.f.root/'live_sources').exists())

    def test_explicit_target_pairs_are_required_before_hold_and_before_cache_publish(self):
        self.p['m']['required_execution_commission_pairs'] = ['ETH/USDT:USDT', 'SOL/USDT:USDT']
        self.f.fail = {'SOLUSDT'}
        with self.assertRaisesRegex(RuntimeError, 'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING'):
            self.o.current_execution_commission(self.p)
        self.assertFalse((self.f.root/'live_sources').exists())
        self.f.fail.clear()
        self.o.current_execution_commission(self.p, refresh=True)
        self.f.fail = {'SOLUSDT'}
        with self.assertRaisesRegex(RuntimeError, 'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING'):
            self.o.current_execution_commission(self.p, publish=True, refresh=True)
        self.assertFalse((self.f.root/'live_sources').exists())

    def test_missing_superset_quote_does_not_block_the_declared_subset(self):
        self.p['m']['required_execution_commission_pairs'] = ['ETH/USDT:USDT']
        self.f.fail = {'SOLUSDT'}
        observed = self.o.current_execution_commission(self.p, publish=True)
        self.assertEqual(observed['obtained_pairs'], ['ETH/USDT:USDT'])
        self.assertEqual(observed['missing_pairs'], ['SOL/USDT:USDT'])

    def test_changed_cache_after_preview_is_inspect_only_not_second_publication(self):
        self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=30)
        peer=self.f.provider.capture(self.f.record);self.f.provider.publish(peer)
        with self.assertRaisesRegex(RuntimeError,'CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT'):
            self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual((self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),peer['raw'])

    def test_source_validation_remains_before_quote_import_and_read(self):
        tree=ast.parse((SOURCE/'OWNER_R187_R166_SPLIT_DRAFT.py').read_bytes())
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='prepare_before_post')
        calls={name:[]for name in ('verify_release','modules','current_execution_commission')}
        for node in ast.walk(function):
            if isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id in calls:
                calls[node.func.id].append(node.lineno)
        self.assertLess(max(calls['verify_release']),min(calls['modules']))
        self.assertLess(max(calls['modules']),min(calls['current_execution_commission']))

    def test_same_optional_observation_config_reaches_original_parent_reader(self):
        from executor import freqtrade_native_supervisor as N
        path=self.f.root/'runtime.json'
        value={'selected_package_sha256':'d'*64,'limits':{},'preflight':{},
               'commission_source':self.f.policy}
        path.write_text(json.dumps(value));path.chmod(0o600)
        with patch.object(N,'CONFIG',path),patch.object(N,'_read',side_effect=lambda p:p.read_bytes()),\
             patch.object(N.os,'geteuid',return_value=0),patch.object(N,'EXECUTION_ENVIRONMENT','LIVE'):
            self.assertEqual(N._configuration()['commission_source'],self.f.policy)

    def coordinator_path(self, resume):
        # Only orchestration is mocked: never enter hold, prepare or LIVE hooks.
        c=load('R187_OWNER_HUB_COORDINATE')
        p0=dict(self.p,transition_fd=17,api={'state':'API_RECEIVER_ADOPTED'})
        packet={'digest':'d'*64};result={'record':{}}
        order=[]
        def publish(p, *, publish):
            self.assertIs(p,p0);self.assertTrue(publish);order.append('fee')
        def exact(g, received, *, p0):
            self.assertIs(p0,self.p0);self.assertIs(received,packet)
            order.append('prepare');return result
        self.p0=p0
        g={'before_post_meta':lambda:(p0['m'],b''),
           'existing_lock':lambda _:nullcontext(17),'CFGDIR':self.f.root,
           'hold_before_post':lambda _:nullcontext(p0),'window':lambda:None,
           'event':Mock(),'current_execution_commission':publish,
           'prepare':lambda **_:p0,'finish_after_post':lambda *_:{'loaded':False}}
        with patch.object(c,'prepare_checked',return_value=p0),\
             patch.object(c,'recover_held',return_value=p0),\
             patch.object(c,'api_adopt',return_value=p0['api']),\
             patch.object(c,'ready_frame',return_value={}),\
             patch.object(c,'read_publication',return_value=packet),\
             patch.object(c,'exact_receipt'),patch.object(c,'bind_dynamic_meta'),\
             patch.object(c,'prepare_exact',side_effect=exact),\
             patch.object(c.os.path,'lexists',side_effect=lambda p:Path(p).name!='APPLIED.json'):
            (c.resume if resume else c.adopt)(g)
        self.assertEqual(order,['fee','prepare'])

    @real_stdin
    def test_original_owner_adopt_carries_the_published_reader_to_exact_prepare(self):
        self.coordinator_path(False)

    @real_stdin
    def test_held_owner_resume_carries_the_published_reader_to_exact_prepare(self):
        self.coordinator_path(True)

    def test_real_exact_prepare_wrapper_carries_two_sources_and_fee_to_metadata(self):
        from executor.position_policy import policy_for, validate_policy
        from executor.account_gate_v1 import digest
        from executor.live_ctl import Controller
        h=load('R187_OWNER_HUB_COORDINATE');work=self.f.root/'work';work.mkdir();h.WORK=work
        fixed={k:v for k,v in h.FIXED.items()if k!='policy'}
        fixed.update(source_commit='e'*40,release=str(self.f.root/'release'),standby=str(self.f.root/'release-standby'))
        profile=b'original public profile';standby=Path(fixed['standby']);standby.mkdir()
        (standby/'live-profile.json').write_bytes(profile)
        fixed['standby_profile_sha256']=hashlib.sha256(profile).hexdigest()
        m=dict(fixed,old_release='/old',old_manifest_sha256='1'*64,old_package_sha256='old',
            old_run_id='old-run',old_record_sha256='2'*64,account_scope='account',old_policy_hash='3'*64,
            receiver_source_commit='d'*40,uninitialized_predecessor={})
        m['commission_source']=dict(self.f.policy,reader_source_commit='e'*40)
        record={'account_gate_scope':{'source_commit':'e'*40,'account_policy':h.FIXED['policy'],
                                    'signal_ttl_seconds':h.FIXED['policy']['signal_ttl_seconds']},
                'expires_at':'2099-01-01T00:00:00Z'}
        p0={'m':m,'D':{'validate_policy':validate_policy,'policy_for':policy_for,'digest':digest},
            'target_policy':h.FIXED['policy'],'previous':{}}
        packet={'digest':'a'*64,'receipt_id':'package-'+'a'*64,
                'archive_sha256':'9'*64,'expires_at':record['expires_at']}
        base=self.f.root/packet['digest'];(base/'input').mkdir(parents=True)
        (base/'input/binding.json').write_bytes(b'original binding')
        result=dict(state='UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED',source_commit='e'*40,
            package_sha256=packet['digest'],run_id='live-'+'b'*32,producer_id='research-01',
            receipt_id=packet['receipt_id'],archive_sha256=packet['archive_sha256'],
            new_prepared_at='2026-11-15T00:00:00Z',new_runtime_sha256='8'*64,
            new_state_image={'bytes':4096,'dev':1,'inode':2},record=record,
            record_sha256=hashlib.sha256(b'original binding').hexdigest(),
            profile_sha256=fixed['profile_sha256'])
        def event(folder,name,value):(folder/(name+'.json')).write_text(json.dumps(value))
        g={'ROOT':self.f.root,'META_NAME':'M.json','event':event,'read':lambda p,**_:Path(p).read_bytes()}
        # Run prepare_exact and its source/receipt guards, with only the external
        # preparation helper inert. Its required kwargs expose the historical
        # lost-p0/fee regression without making a Consumer, mount, venue or run.
        expected=(packet['digest'],str(work),
            {k:fixed[v]for k,v in (('release','release'),('source','source_commit'),
                ('manifest','manifest_sha256'),('profile','profile_sha256'))},
            {k:m[k]for k in ('old_package_sha256','old_run_id','old_record_sha256')},
            m['commission_source'],packet['archive_sha256'])
        helper=work/'R187_PREPARE_EXACT_CANDIDATE.py'
        raw=('EXPECTED='+repr(expected)+'\nRESULT='+repr(result)+'\n'
            'def prepare_exact_unselected(digest,candidate_work,*,target,predecessor,commission_source,expected_archive_sha256):\n'
            '    if (digest,candidate_work,target,predecessor,commission_source)!=EXPECTED[:-1]:\n'
            '        raise ValueError("EXACT_HELPER_ARGUMENT_BINDING")\n'
            '    if expected_archive_sha256!=EXPECTED[-1]:\n'
            '        raise AssertionError("EXACT_PREPARE_ARCHIVE_CHANGED")\n'
            '    return RESULT\n').encode()
        helper.write_bytes(raw)
        with patch.dict(h.HELPER_PINS,{helper.name:hashlib.sha256(raw).hexdigest()}):
            prepared=h.prepare_exact(g,packet,p0=p0)
            self.assertEqual(prepared,result)
            for field in ('receipt_id','expires_at'):
                with self.subTest(field=field),self.assertRaisesRegex(RuntimeError,'EXACT_PREPARATION_RECEIPT_CHANGED'):
                    h.prepare_exact(g,dict(packet,**{field:'different'}),p0=p0)
            with self.assertRaisesRegex(AssertionError,'EXACT_PREPARE_ARCHIVE_CHANGED'):
                h.prepare_exact(g,dict(packet,archive_sha256='0'*64),p0=p0)
            helper.write_bytes(raw+b'# changed after its pin\n')
            with self.assertRaisesRegex(RuntimeError,'FIXED_HELPER_CHANGED'):
                h.prepare_exact(g,packet,p0=p0)
        helper.write_bytes(raw)
        persisted=h.bind_dynamic_meta(g,p0,packet,prepared)
        self.assertEqual(json.loads((work/'M.json').read_bytes())['receiver_source_commit'],'d'*40)
        self.assertEqual(persisted['source_commit'],'e'*40)
        self.assertEqual(persisted['commission_source'],m['commission_source'])
        reader=Controller.__new__(Controller)
        reader.run=Mock(return_value=subprocess.CompletedProcess([],0,b'123\n',b''))
        environ=self.f.root/'api_environ'
        environ.write_bytes(b'QF_RESEARCH_READ_SOURCE_COMMIT='+b'd'*40+
            b'\0QF_RESEARCH_FEEDBACK_V1=1\0QF_RESEARCH_TURNOVER_V1=1\0')
        with patch('executor.live_ctl.Path',return_value=environ):
            reader.intake_ready(self.o.receiver_source_commit(persisted))
            with self.assertRaisesRegex(ValueError,'intake_live_release_not_loaded'):
                reader.intake_ready(persisted['source_commit'])
        prepare=next(n for n in ast.parse((SOURCE/'OWNER_R187_R166_SPLIT_DRAFT.py').read_bytes()).body
                     if isinstance(n,ast.FunctionDef)and n.name=='prepare')
        call=next(n for n in ast.walk(prepare)if isinstance(n,ast.Call)
                  and isinstance(n.func,ast.Attribute)and n.func.attr=='intake_ready')
        self.assertEqual(ast.unparse(call.args[0]),'receiver_source_commit(m)')

    def test_receiver_cannot_change_after_the_original_hold(self):
        keys=('work','source_commit','release','manifest_sha256','old_release','old_manifest_sha256',
              'old_package_sha256','old_run_id','old_record_sha256','account_scope','old_policy_hash')
        m=dict.fromkeys(keys,'same');m.update(source_commit='e'*40,receiver_source_commit='d'*40)
        held={'before_post':True,'post_possible':True,'m':dict(m,receiver_source_commit='f'*40)}
        with patch.object(self.o.os,'geteuid',return_value=0),patch.object(self.o,'meta',return_value=m),\
             patch.object(self.o,'verify_release')as verify:
            with self.assertRaisesRegex(RuntimeError,'HELD_RECEIVER_SOURCE_CHANGED'):
                self.o.prepare(held=held)
        verify.assert_not_called()


if __name__=='__main__':unittest.main()
