"""Synthetic TEST transitions, calendar inputs and locks; no ARM/business claim."""
from datetime import datetime, timezone
import copy
import json
import os
from pathlib import Path
import sys
import threading
import subprocess
import time
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'tests'),str(HERE),str(HERE/'core/producer'),str(HERE/'producer')]
import test_r53_local_n1 as N1
from producer import runtime_context_v1 as R
import input_versions as I
import supply_core as S
import loop as L
import result_delivery as D
import refresh_hub_status as Refresh


class NativeFixture(unittest.TestCase):
    def setUp(self):
        self.mode=patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'0'},clear=False)
        self.mode.start();self.addCleanup(self.mode.stop)
        # The fixture models a host with no readable cgroup v2 CPU limit, as
        # test_throughput does. Otherwise the download child reads the runner's
        # own /sys/fs/cgroup and a hybrid (v1) host fails before any input.
        import throughput
        cgroup=patch.object(throughput,'_cgroup',return_value=None);cgroup.start();self.addCleanup(cgroup.stop)
        self.fixture=N1.LocalN1('test_stable_predeclaration_never_becomes_an_executable_job')
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root
        self.fixture.register()
        (self.root/'items/10032').mkdir(parents=True)
        old=L._local_reserve(self.root,R)
        self.assertEqual(old['item'],'10033')
        result={'item':'10033','attempt_id':old['attempt_id'],'research_status':'LOCAL_UNSIGNED_COMPLETE'}
        S.atomic(self.root/'items/10033/result.json',result)
        S.append_once(self.root/'records/qfthin_research.jsonl',
            {'classification':'RESEARCH_ITEM','item':'10033','attempt_id':old['attempt_id']},'attempt_id',old['attempt_id'])
        self.trial=(self.root/'records/qfthin_research.jsonl').read_bytes()
        S.update_job(self.root,old['candidate_hash'],status='LOCAL_RESULT_READY',
                     result_sha256=S.file_hash(self.root/'items/10033/result.json'))
        state=S.state_locked(self.root);state['input_version_current']=self.fixture.version
        S.save_state(self.root,state)
        self.original96=copy.deepcopy(S.jobs(self.root))
        self.old_pointer=copy.deepcopy(S.state_locked(self.root)['local_development'])
        # Site-specific original-byte pins are replaced only for this inert
        # fixture. The production fixed-release constants are never changed.
        self.baseline=patch.dict(R.NATIVE_BASELINE,{
            'result_sha256':S.file_hash(self.root/'items/10033/result.json'),
            'trial_prefix_sha256':S.digest(self.trial),'trial_prefix_bytes':len(self.trial)},clear=True)
        self.baseline.start();self.addCleanup(self.baseline.stop)
        manifest_sha=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json')
        policy={'schema_version':1,'mode':'TEST','live':False,'producer_id':'research-01',
            'owner_sha256':R.NATIVE_OWNER_SHA256,'hub':'https://47.239.19.85:18080',
            'ca_sha256':R.NATIVE_CA_SHA256,'engine_manifest_digest':R.ENGINE_IMAGE.split('@')[1],
            'source_manifest_sha256':manifest_sha}
        S.atomic(self.root/'freeze/native_test_adoption.json',policy)
        os.environ.update(QF_NATIVE_TEST_RESIDENT='1',QF_NATIVE_TEST_POLICY_SHA256=S.file_hash(
            self.root/'freeze/native_test_adoption.json'),QF_NODE_SOURCE_MANIFEST_SHA256=manifest_sha)
        self.at=datetime(2026,10,31,21,7,9,tzinfo=timezone.utc)

    def stage(self, *, extra=True):
        plan=I.make_native_plan(self.root,self.at)
        left,right=map(I.day,plan['download_timerange'].split('-'))
        left,right=int(left.timestamp()*1000),int(right.timestamp()*1000)
        folder=I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        for name in S.DATA_NAMES:
            step=8*3600000 if 'funding_rate'in name else 3600000
            rows=[[t,.0001]if'funding_rate'in name else[t,100.,101.,99.,100.,1.]
                  for t in range(left,right+(21*3600000 if extra else 0),step)]
            (folder/name).write_bytes(S.canonical(rows)+b'\n')
        receipt={'status':'EXITED','exit_code':0,'resource_stop':None,'engine_version':'2026.10',
                 'plan_id':plan['plan_id'],'execution_id':plan['execution_id'],'attempt':1}
        return plan,receipt,folder

    def publish(self):
        plan,receipt,folder=self.stage()
        receipt['closed_snapshot']=I.freeze_closed_snapshot(self.root,plan)
        version=I.publish(self.root,plan,receipt)
        return plan,version

    def assert_originals(self):
        self.assertEqual(S.jobs(self.root)[:96],self.original96)
        self.assertEqual(S.state_locked(self.root)['local_development'],self.old_pointer)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),self.trial)


class NativeInput(NativeFixture):
    def test_download_pressure_only_blocks_new_spawn_not_unknown_recovery(self):
        import throughput as T
        denied={'ok':False,'reason':'RAM_HEADROOM_BELOW_25PCT'}
        calls=[]
        with patch.object(T,'guard',return_value=denied)as guard:
            result=I.advance(self.root,sys.executable,at=self.at,run=lambda *a:calls.append(a))
        self.assertEqual(result['state'],'WAIT_INPUT_RESOURCES');self.assertEqual(calls,[])
        guard.assert_called_once();self.assertEqual(S.state_locked(self.root)['guardrails'],denied)
        plan=I.make_native_plan(self.root,self.at)
        S.observe(self.root,input_update={'state':'DOWNLOAD_STARTING','execution_id':plan['execution_id']})
        with patch.object(T,'guard',side_effect=AssertionError('recovery must not wait for resources')):
            result=I.advance(self.root,sys.executable,at=self.at,run=lambda *a:self.fail('duplicate'))
        self.assertEqual(result['state'],'DOWNLOAD_RECONCILE_REQUIRED');self.assert_originals()

    def test_four_hour_funding_needs_originals_and_roundtrips_without_old_identity_drift(self):
        plan,receipt,folder=self.stage(extra=False)
        name='BTC_USDT_USDT-1h-funding_rate.json'
        left,right=[int(I.day(v).timestamp()*1000)for v in plan['download_timerange'].split('-')]
        events=[dict(symbol='BTCUSDT',fundingTime=t+4,fundingRate='0.0001',rateType='Regular')
                for t in range(left,right,4*3600000)]
        (folder/name).write_bytes(S.canonical([[x['fundingTime']//3600000*3600000,.0001]for x in events])+b'\n')
        def read(url):
            from urllib.parse import parse_qs,urlparse
            q=parse_qs(urlparse(url).query);start=int(q['startTime'][0])
            return S.canonical([x for x in events if x['fundingTime']>=start])
        source=I.complete_public_funding(self.root,plan,deadline=time.monotonic()+5,
                                        read=read,verify_existing=True)
        receipt['closed_snapshot']=I.freeze_closed_snapshot(self.root,plan)
        with self.assertRaisesRegex(ValueError,'funding_source_mismatch'):I.publish(self.root,plan,receipt)
        receipt['funding_completion']=source
        version=I.publish(self.root,plan,receipt)
        resolved=I.resolve(self.root,{'input_version':version})
        self.assertEqual(resolved['manifest']['identity']['files'][name]['step_ms'],4*3600000)
        self.assertIn(name,resolved['manifest']['identity']['funding_event_sources'])
        self.assert_originals()

    def test_real_download_child_precreates_private_userdata_before_cli(self):
        plan=I.make_native_plan(self.root,self.at)
        stage=I.stage_path(self.root,plan)
        self.assertFalse(stage.exists())
        process=lambda pid=None:SimpleNamespace(pid=pid or os.getpid(),create_time=lambda:1.0)
        fake=SimpleNamespace(Process=process,NoSuchProcess=ProcessLookupError)
        def spawn(argv,**kwargs):
            config=S.load(Path(argv[argv.index('--config')+1]))
            user_data=Path(config['user_data_dir'])
            self.assertEqual(user_data,stage/'user_data')
            self.assertTrue(user_data.is_dir());self.assertFalse(user_data.is_symlink())
            self.assertEqual(list(user_data.iterdir()),[])
            if hasattr(os,'getuid'):
                self.assertEqual(user_data.stat().st_uid,os.getuid())
                self.assertEqual(user_data.stat().st_mode&0o777,0o700)
            self.assertEqual(argv[:5],[sys.executable,'-u','-m','freqtrade','download-data'])
            self.assertNotIn('--erase',argv)
            return SimpleNamespace(pid=999,poll=lambda:2,wait=lambda:2)
        with patch.dict(sys.modules,{'psutil':fake}),patch.object(I.subprocess,'run',return_value=SimpleNamespace(stdout='2026.10',returncode=0)),patch.object(I.subprocess,'Popen',side_effect=spawn)as downloader:
            self.assertEqual(I.child(self.root,plan,sys.executable),2)
            receipt_path=self.root/'state/input_download'/(plan['execution_id']+'.receipt.json')
            before=receipt_path.read_bytes();receipt=S.load(receipt_path)
            self.assertEqual((receipt['status'],receipt['attempt'],receipt['exit_code']),('EXITED',1,2))
            with self.assertRaisesRegex(ValueError,'download_receipt_already_exists'):
                I.child(self.root,plan,sys.executable)
            self.assertEqual(receipt_path.read_bytes(),before);downloader.assert_called_once()
        self.assert_originals()

    def test_calendar_plan_uses_original_end_and_not_windows_files(self):
        p=I.make_native_plan(self.root,self.at)
        self.assertEqual(p['identity']['timerange'],'20261029-20261031')
        self.assertEqual(p['download_timerange'],'20261027-20261031')
        self.assertEqual(p['identity']['native_profile'],I.NATIVE_PROFILE)
        self.assertFalse((self.root/'runner/download_data.ps1').exists())
        self.assertEqual(I.make_native_plan(self.root,self.at),p)
        self.assert_originals()

    def test_same_day_does_not_create_a_plan_and_bool_attempt_rejected(self):
        p=I.make_native_plan(self.root,datetime(2026,10,30,tzinfo=timezone.utc))
        self.assertFalse(p['ready'])
        with self.assertRaisesRegex(ValueError,'native_input_plan_arguments'):
            I.make_native_plan(self.root,self.at,True)

    def test_closed_projection_retains_raw_and_reports_excluded_only(self):
        plan,receipt,folder=self.stage()
        raw={n:(folder/n).read_bytes()for n in S.DATA_NAMES}
        result=I.freeze_closed_snapshot(self.root,plan)
        self.assertEqual([result['files'][n]['selected_rows']for n in S.DATA_NAMES],[96,96,12])
        self.assertEqual([result['files'][n]['projection']['excluded_after']for n in S.DATA_NAMES],[21,21,3])
        for n in S.DATA_NAMES:
            self.assertEqual((folder.parent/'raw/futures'/n).read_bytes(),raw[n])
            self.assertEqual(result['files'][n]['projection']['filled_rows'],0)
            I.validate_data(folder/n,n,plan)
        self.assertEqual(I.freeze_closed_snapshot(self.root,plan),result)
        self.assert_originals()

    def test_gap_or_duplicate_cannot_be_hidden_by_projection(self):
        plan,receipt,folder=self.stage();p=folder/S.DATA_NAMES[0];raw=p.read_bytes();rows=json.loads(raw)
        for bad in (rows[:40]+rows[41:],rows[:40]+[rows[39]]+rows[40:]):
            p.write_bytes(S.canonical(bad)+b'\n')
            with self.assertRaisesRegex(ValueError,'input_missing_duplicate_or_unordered_candle'):
                I.freeze_closed_snapshot(self.root,plan)
            self.assertFalse((folder.parent/'raw').exists())
        p.write_bytes(raw)

    def test_new_version_preserves_original_rule_and_resolves_native_path(self):
        oldcfg=(self.fixture.base/'config.json').read_bytes();oldrules=(self.fixture.base/'rules.json').read_bytes()
        plan,version=self.publish();context=I.resolve(self.root,{'input_version':version})
        self.assertEqual(context['config']['datadir'],str(self.root/'state/native_input_versions'/version))
        self.assertEqual(context['rules']['engine']['version_expected'],'2026.10')
        self.assertEqual(context['manifest']['identity']['timerange'],'20261029-20261031')
        self.assertEqual((self.fixture.base/'config.json').read_bytes(),oldcfg)
        self.assertEqual((self.fixture.base/'rules.json').read_bytes(),oldrules)
        self.assert_originals()

    def test_wrong_engine_receipt_and_malformed_profile_are_rejected(self):
        plan,receipt,folder=self.stage(extra=False);receipt['engine_version']='2026.9'
        with self.assertRaisesRegex(ValueError,'native_download_engine_identity'):I.publish(self.root,plan,receipt)
        bad=copy.deepcopy(plan);bad['identity']['native_profile']['live']=0
        with self.assertRaisesRegex(ValueError,'native_input_profile'):I.native_plan(bad)


class NativeQueue(NativeFixture):
    def test_current_optional_source_size_uses_existing_loader_bound(self):
        import node_runtime_v1 as Node
        bodies={name:b'# bounded source\n' for name in Node.LOCAL_EXTRAS}
        # The accepted F3 module is 100422 bytes; keep the installer aligned
        # with the source contract and actual loaded_execution reader.
        bodies['producer/runtime_context_v1.py']=b'#'*100422
        def git(argv,**kwargs):
            if 'ls-tree' in argv:return b'100644 blob inert'
            return bodies[argv[-1].split(':',1)[1]]
        with patch.object(Node,'installation_plan',return_value={'schema_version':3,'files':{}}), \
             patch.object(Node.subprocess,'check_output',side_effect=git):
            plan=Node.local_installation_plan('/inert','1'*40,'r55-mini-source-bound-inert')
            self.assertEqual(plan['files']['producer/runtime_context_v1.py']['bytes'],100422)
            bodies['producer/runtime_context_v1.py']=b'#'*262145
            with self.assertRaisesRegex(ValueError,'local_optional_source_bound'):
                Node.local_installation_plan('/inert','1'*40,'r55-mini-source-bound-inert')

    def test_native_tag_is_not_opened_for_legacy_profile(self):
        import node_runtime_v1 as Node
        def git(argv,**kwargs):
            return b"100644 blob inert" if "ls-tree" in argv else b"# inert source\n"
        def policy(*args):return {"schema_version":3,"files":{}}
        with patch.object(Node,"installation_plan",side_effect=policy),patch.object(Node.subprocess,"check_output",side_effect=git):
            result=Node.local_installation_plan("/inert","1"*40,"r55-mini-native-inert")
            self.assertEqual(result["source_tag"],"r55-mini-native-inert")
            with patch.dict(os.environ,QF_NATIVE_TEST_RESIDENT="0"):
                with self.assertRaisesRegex(ValueError,"local_fixed_tag"):
                    Node.local_installation_plan("/inert","1"*40,"r55-mini-native-inert")

    def test_bootstrap_is_explicit_idempotent_and_cannot_reclassify_originals(self):
        one=R.bootstrap_native(self.root);state=S.state_locked(self.root)
        self.assertEqual(R.bootstrap_native(self.root),one)
        self.assertIn('10033_COMPLETE_NOT_RERUN',state['native_test']['observation'])
        self.assert_originals()
        state['supply']['jobs'][0]['param_id']='CHANGED'
        with self.assertRaisesRegex(ValueError,'closed_jobs_original_identity_or_order_changed'):
            S.save_state(self.root,state)
        self.assert_originals()

    def test_bootstrap_unknown_original_and_trial_change_refused(self):
        R.bootstrap_native(self.root)
        (self.root/'records/qfthin_research.jsonl').write_bytes(b'changed\n')
        with self.assertRaisesRegex(ValueError,'native_original96_or_trial_changed'):R.bootstrap_native(self.root)

    def test_new_input_preregister_then_reserve_once_without_old_D24_rewrite(self):
        plan,version=self.publish();reg=R.preregister_native(self.root,version)
        self.assertEqual(reg['state'],'NATIVE_PLAN_PREDECLARED')
        self.assertEqual(len(S.jobs(self.root)),96)
        job=L._local_reserve(self.root,R)
        self.assertEqual(job['item'],'10034')
        self.assertEqual(L._local_reserve(self.root,R),job)
        self.assertEqual(R.preregister_native(self.root,version)['state'],'EXISTING_NATIVE_PLAN')
        self.assertEqual(len(S.jobs(self.root)),97)
        self.assertFalse(job['first_discovery_countable'])
        self.assertEqual(job['timerange'],'20261029-20261031')
        self.assert_originals()

    def test_original_frozen_input_is_wait_not_a_new_attempt(self):
        self.assertEqual(R.preregister_native(self.root,self.fixture.version)['state'],'WAIT_NATIVE_NEW_FROZEN_INPUT')
        self.assertEqual(len(S.jobs(self.root)),96);self.assert_originals()

    def test_native_intent_commit_crash_recovers_same_item_and_attempt(self):
        plan,version=self.publish();R.preregister_native(self.root,version)
        original=S.save_state;calls=[]
        def fail_commit(root,state):
            calls.append(True)
            if len(calls)==2:raise OSError('SYNTHETIC_BEFORE_NATIVE_COMMIT')
            return original(root,state)
        with patch.object(S,'save_state',side_effect=fail_commit):
            with self.assertRaises(OSError):L._local_reserve(self.root,R)
        state=S.state_locked(self.root);intent=state['native_test']['active_plan']['reservation_intent']
        self.assertNotIn('reservation_intent',state['local_development'])
        recovered=L._local_reserve(self.root,R)
        self.assertEqual(recovered,intent['job']);self.assertEqual(recovered['item'],'10034')
        self.assertEqual(L._local_reserve(self.root,R),recovered)
        self.assertEqual(len(S.jobs(self.root)),97);self.assert_originals()

    def test_unknown_new_attempt_is_held_not_launched_again(self):
        plan,version=self.publish();R.preregister_native(self.root,version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED')
        with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(L,'run_research',side_effect=AssertionError('must not rerun')):
            self.assertEqual(L.local_once(self.root,sys.executable),'WAIT_RECOVERY')
        self.assertEqual(len(S.jobs(self.root)),97);self.assert_originals()

    def test_policy_cannot_enable_live_or_unpin_source(self):
        p=self.root/'freeze/native_test_adoption.json';original=p.read_bytes();doc=json.loads(original)
        for key,value in [('live',True),('mode','LIVE'),('producer_id','local-01-qfthin'),('source_manifest_sha256','f'*64)]:
            changed=dict(doc);changed[key]=value;S.atomic(p,changed)
            os.environ['QF_NATIVE_TEST_POLICY_SHA256']=S.file_hash(p)
            with self.assertRaises(ValueError):R.native_policy(self.root)
        p.write_bytes(original)

    def test_parent_loop_holds_one_real_lock_and_releases_it(self):
        stop=threading.Event();seen=[]
        def tick(*a,**k):
            with self.assertRaises(BlockingIOError):
                with S.lock(self.root/'state/.core-loop.lock',wait=False):pass
            from producer.macos_backup_v1 import snapshot_boundary
            # The iteration now owns its short write fences. A whole mocked
            # iteration must not retain the old parent snapshot reader.
            with snapshot_boundary(self.root,timeout=0):pass
            seen.append(True);stop.set();return 'WAIT_NATIVE_NEW_FROZEN_INPUT'
        worker=Mock()
        with patch.object(L,'SideWork',return_value=worker),patch.object(L,'native_iteration',side_effect=tick):
            L.native_resident(self.root,signer=object(),opener=lambda:None,python=sys.executable,stop=stop)
        self.assertEqual(seen,[True]);worker.start.assert_called_once();worker.close.assert_called_once()
        with S.lock(self.root/'state/.core-loop.lock',wait=False):pass
        self.assert_originals()

    def test_malformed_unknown_original_is_rejected_before_signing(self):
        policy={'schema_version':1,'enabled':True,'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'SYNTHETIC_TEST','capacity':{'schema_version':1,'results':8192,'transports':16384,
              'logical_bytes':16000000,'full_retained_bytes':64000000,'physical_bytes':128000000,
              'write_reserve_bytes':1048576,'backup_paths':[]}}
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        row={'item':'10034','result_sha256':'c'*64,'status':'RETRY','attempts':1}
        path=self.root/'outbox/result-c.result-queued';S.atomic(path,row)
        raw=self.root/'outbox/result_transports/original.json';S.atomic(raw,{'result_sha256':'c'*64});before=raw.read_bytes()
        signer=Mock();signer.sign.side_effect=AssertionError('unknown result must not be re-signed')
        # This old inert row is deliberately not a signed transport: the new
        # cursor contract refuses its malformed original before any key/network
        # access. Valid unknown requests are covered by native transport tests.
        with self.assertRaisesRegex(ValueError,'native_saved_transport_identity'):
            L.native_sidework(self.root,signer,lambda:None)
        self.assertEqual(S.load(path)['status'],'RETRY')
        self.assertEqual(S.load(self.root/'state/native_transport_io.json')['state'],'UNKNOWN_RETAIN_ORIGINALS')
        self.assertEqual(raw.read_bytes(),before)
        signer.sign.assert_not_called();self.assert_originals()

    def test_unsigned_resident_continues_without_transport_and_keeps_single_lock(self):
        stop=threading.Event();seen=[]
        def tick(*args,**kwargs):
            with self.assertRaises(BlockingIOError):
                with S.lock(self.root/'state/.core-loop.lock',wait=False):pass
            seen.append(len(seen))
            if len(seen)==2:stop.set()
            return 'PROGRESS'
        with patch.object(L,'SideWork',side_effect=AssertionError('unsigned must not start transport')),\
                patch.object(L,'native_iteration',side_effect=tick):
            L.native_resident(self.root,python=sys.executable,stop=stop,research_only=True)
        self.assertEqual(seen,[0,1]);self.assert_originals()
        with self.assertRaisesRegex(ValueError,'native_explicit_TEST_node_entry_required'):
            L.native_resident(self.root,signer=object(),stop=stop,research_only=True)
        with self.assertRaisesRegex(ValueError,'native_explicit_TEST_node_entry_required'):
            L.native_resident(self.root,stop=stop)

    def test_memory_pressure_does_not_terminate_an_admitted_real_child(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('pressure_runner',HERE/'core/runner/research_item.py')
        core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)
        core.ROOT=str(self.root);core.PY=sys.executable;core.INPUT_BINDING={}
        (self.root/'user_data/backtest_results').mkdir(parents=True,exist_ok=True)
        work=self.root/'pressure';work.mkdir()
        script=work/'finite_child.py';script.write_text("import time\ntime.sleep(.4)\nprint('COMPLETED')\n")
        with patch.object(core.psutil,'virtual_memory',return_value=SimpleNamespace(available=1,total=100)):
            result=core.run_freqtrade([str(script)],'main',str(work))
        self.assertEqual(result['exit_code'],0);self.assertIsNone(result['resource_stop'])
        self.assertFalse(result['timed_out']);self.assertIn('COMPLETED',(work/'main.stdout.txt').read_text())




class CutDownload(BaseException):
    pass


class NativeInputInterruptions(NativeFixture):
    def test_interrupt_settles_only_the_owned_inert_child(self):
        import psutil
        plan = I.make_native_plan(self.root, self.at)
        real_spawn, real_sleep = subprocess.Popen, time.sleep
        children, fired = [], []
        def spawn(*args, **kwargs):
            child = real_spawn(*args, **kwargs); children.append(child); return child
        def interrupt_once(seconds):
            if not fired:
                fired.append(True); raise KeyboardInterrupt('INERT_PRIVATE_INTERRUPT')
            return real_sleep(seconds)
        try:
            with patch.object(I.subprocess, 'run', return_value=SimpleNamespace(stdout='2026.10', returncode=0)), \
                 patch.object(I, 'seed_stage', return_value={'phases':['append'], 'files':{}}), \
                 patch.object(I, 'command', return_value=[sys.executable, '-c', 'import time; time.sleep(20)']), \
                 patch.object(I.subprocess, 'Popen', side_effect=spawn), \
                 patch.object(I.time, 'sleep', side_effect=interrupt_once), \
                 patch.object(psutil, 'virtual_memory', return_value=SimpleNamespace(available=8, total=10)), \
                 patch.object(psutil, 'disk_usage', return_value=SimpleNamespace(free=100*1024**3, total=200*1024**3)):
                error = None
                try: I.child(self.root, plan, sys.executable)
                except BaseException as exc: error = type(exc).__name__
            receipt = S.load(self.root/'state/input_download'/(plan['execution_id']+'.receipt.json'))
            observation = {'status':receipt['status'], 'exit_code':receipt['exit_code'],
                'download_exit_code':receipt.get('download_exit_code'), 'caught':error,
                'owned_child_alive':[p.poll() is None for p in children],
                'closed_snapshot_present':'closed_snapshot' in receipt}
            print('F4_OWNED_CHILD '+json.dumps(observation), flush=True)
            self.assertEqual(len(children), 1)
            self.assertNotEqual((receipt['status'], receipt['exit_code']), ('EXITED', 0))
            self.assertEqual((receipt['status'], receipt['exit_code']), ('EXITED', 1))
            self.assertTrue(all(p.poll() is not None for p in children))
            self.assertNotIn('INERT_PRIVATE', json.dumps(receipt))
            self.assert_originals()
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate(); child.wait(timeout=3)

    def fake_child(self):
        return SimpleNamespace(pid=999999, poll=lambda:None)

    def interruption_patches(self, child, settle):
        fake = SimpleNamespace(Process=lambda pid=None:SimpleNamespace(
            pid=pid or os.getpid(), create_time=lambda:1.0), NoSuchProcess=ProcessLookupError,
            virtual_memory=lambda:(_ for _ in ()).throw(CutDownload('INERT_PRIVATE')))
        return [patch.dict(sys.modules, {'psutil':fake}),
            patch.object(I.subprocess, 'run', return_value=SimpleNamespace(stdout='2026.10', returncode=0)),
            patch.object(I, 'seed_stage', return_value={'phases':['append'], 'files':{}}),
            patch.object(I.subprocess, 'Popen', return_value=child),
            patch.object(I, '_settle_download', **settle)]

    def test_unknown_child_after_baseexception_stays_reconcile(self):
        from contextlib import ExitStack
        plan = I.make_native_plan(self.root, self.at)
        with ExitStack() as stack:
            for item in self.interruption_patches(self.fake_child(), {'return_value':False}): stack.enter_context(item)
            self.assertEqual(I.child(self.root, plan, sys.executable), 1)
        receipt = S.load(self.root/'state/input_download'/(plan['execution_id']+'.receipt.json'))
        self.assertEqual(receipt['status'], 'RECONCILE_REQUIRED')
        self.assertIsNone(receipt['exit_code'])
        self.assertNotIn('INERT_PRIVATE', json.dumps(receipt)); self.assert_originals()

    def test_second_interruption_during_settlement_stays_unknown(self):
        from contextlib import ExitStack
        plan = I.make_native_plan(self.root, self.at)
        with ExitStack() as stack:
            for item in self.interruption_patches(self.fake_child(), {'side_effect':KeyboardInterrupt()}): stack.enter_context(item)
            with self.assertRaises(KeyboardInterrupt): I.child(self.root, plan, sys.executable)
        receipt = S.load(self.root/'state/input_download'/(plan['execution_id']+'.receipt.json'))
        self.assertEqual(receipt['status'], 'RECONCILE_REQUIRED'); self.assertIsNone(receipt['exit_code'])
        self.assert_originals()

    def test_interrupted_snapshot_after_exit_is_not_success(self):
        plan = I.make_native_plan(self.root, self.at)
        child = SimpleNamespace(pid=999999, poll=lambda:0, wait=lambda:0)
        fake = SimpleNamespace(Process=lambda pid=None:SimpleNamespace(
            pid=pid or os.getpid(), create_time=lambda:1.0), NoSuchProcess=ProcessLookupError)
        with patch.dict(sys.modules, {'psutil':fake}), \
             patch.object(I.subprocess, 'run', return_value=SimpleNamespace(stdout='2026.10', returncode=0)), \
             patch.object(I, 'seed_stage', return_value={'phases':['append'], 'files':{}}), \
             patch.object(I.subprocess, 'Popen', return_value=child), \
             patch.object(I, 'freeze_closed_snapshot', side_effect=SystemExit('INERT_PRIVATE')):
            self.assertEqual(I.child(self.root, plan, sys.executable), 1)
        receipt = S.load(self.root/'state/input_download'/(plan['execution_id']+'.receipt.json'))
        self.assertEqual((receipt['status'], receipt['exit_code']), ('EXITED', 1))
        self.assertNotIn('closed_snapshot', receipt); self.assertNotIn('INERT_PRIVATE', json.dumps(receipt))
        self.assert_originals()

    def test_new_native_publication_requires_closed_snapshot(self):
        plan, receipt, _ = self.stage(extra=False)
        before = S.state_locked(self.root)['input_version_current']
        result, error = None, None
        try: result = I.publish(self.root, plan, receipt)
        except ValueError as exc: error = str(exc)
        print('F4_NO_SNAPSHOT '+json.dumps({'published':result is not None, 'error':error,
            'cursor_changed':S.state_locked(self.root)['input_version_current'] != before}), flush=True)
        self.assertEqual(error, 'native_download_snapshot_required')
        self.assertEqual(S.state_locked(self.root)['input_version_current'], before)
        self.assert_originals()

    def test_valid_native_publish_and_committed_retry_preserve_original(self):
        plan, receipt, _ = self.stage()
        receipt['closed_snapshot'] = I.freeze_closed_snapshot(self.root, plan)
        version = I.publish(self.root, plan, receipt)
        context = I.resolve(self.root, {'input_version':version})
        manifest = context['config_path'].parent/'MANIFEST.json'; before = manifest.read_bytes()
        old_retry = dict(receipt); old_retry.pop('closed_snapshot')
        self.assertEqual(I.publish(self.root, plan, old_retry), version)
        self.assertEqual(manifest.read_bytes(), before); self.assert_originals()

    def test_pre_snapshot_committed_input_stays_readable(self):
        base = self.fixture.base
        before = {p.name:p.read_bytes() for p in base.iterdir() if p.is_file()}
        self.assertNotIn('download_receipt', S.load(base/'MANIFEST.json'))
        context = I.resolve(self.root, {'input_version':self.fixture.version})
        self.assertEqual(context['input_version'], self.fixture.version)
        self.assertEqual({p.name:p.read_bytes() for p in base.iterdir() if p.is_file()}, before)
        self.assert_originals()


if __name__=='__main__':unittest.main(verbosity=2)
