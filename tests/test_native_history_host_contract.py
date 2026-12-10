"""Original journal/REQUEST/runner contract; OS namespace and ZIP are boundaries.

Only a tiny fixed stdlib child executes, never Freqtrade or an alpha experiment.
Host/Docker, Linux network-none mounts, public proxy and exact ZIP are not faked
into an integration PASS: their boundaries are explicit below.
"""
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import gzip
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO/'core/producer'), str(REPO/'core/runner'), str(REPO/'producer'), str(REPO)]
from producer import freqai_historical_run as N, freqai_research as F
from producer import node_runtime_v1 as Node, runtime_context_v1 as R, public_market_proxy_v1 as Public
import research_item as Core


LoopbackServer = Public.Server


class NoNetworkServer:
    def __init__(self, *args):pass
    def serve_forever(self):pass
    def shutdown(self):pass
    def server_close(self):pass


class HostContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()/'runtime'; (self.root/'state').mkdir(parents=True)
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        files = {}
        for name in Node.SOURCE_FILES+Node.LOCAL_EXTRAS:
            target = Node.installed_source_name(name); path = self.root/target
            path.parent.mkdir(parents=True, exist_ok=True); raw = (REPO/name).read_bytes(); path.write_bytes(raw)
            files[target] = dict(git_path=name, bytes=len(raw), sha256=F.digest(raw), mode='100644')
        manifest = dict(source_commit='a'*40, source_tag='r55-mini-contract-test', files=files,
                        engine_image=Node.LOCAL_IMAGE, engine_profile=Node.LOCAL_ENGINE)
        self.write(self.root/'NODE_SOURCE_MANIFEST.json', manifest)
        env = dict(QF_NATIVE_HISTORY_HOST='1', QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='0',
            QF_LOCAL_RESEARCH_ONLY='1', QF_RESEARCH_CONCURRENCY='1', PYTHONDONTWRITEBYTECODE='1', QF_NATIVE_SOURCE_COMMIT='a'*40,
            QF_NATIVE_SOURCE_TAG=manifest['source_tag'],
            QF_NODE_SOURCE_MANIFEST_SHA256=F.digest((self.root/'NODE_SOURCE_MANIFEST.json').read_bytes()))
        self.stack.enter_context(patch.dict(os.environ, env))
        self.stack.enter_context(patch.object(N, '__file__', str(self.root/'producer/freqai_historical_run.py')))
        self.stack.enter_context(patch.object(R, 'engine_metadata', return_value=dict(
            freqtrade='2026.10', machine='aarch64', executable=str(Path(sys.executable).resolve()))))
        self.stack.enter_context(patch.object(R, 'execution_guard', return_value={'ok':True}))
        self.stack.enter_context(patch.object(Public, 'FrozenPublicCache', return_value=type('Cache',(),{'sha256':'c'*64})()))
        self.stack.enter_context(patch.object(Public, 'Server', NoNetworkServer))
        self.stack.enter_context(patch.object(F, '_joint_once_loopback'))
        import throughput as T
        self.stack.enter_context(patch.object(T, 'child_environment', return_value={'OMP_NUM_THREADS':'1'}))
        self.metrics = self.stack.enter_context(patch.object(Node, 'exact_backtest_metrics', return_value=({'TEST':1},{'TEST':True})))
        self.data = self.root/'public-data'; (self.data/'futures').mkdir(parents=True)
        data_files = {}
        for suffix in ('4h-futures','1h-mark','1h-funding_rate'):
            name = 'BTC_USDT_USDT-'+suffix+'.json.gz'; path = self.data/'futures'/name
            path.write_bytes(gzip.compress(b'[]',mtime=0)); data_files[name] = self.pin(path, path=False)
        pricing = dict(order_book_top=1, price_side='same', use_order_book=True)
        cfg = dict(dry_run=True, trading_mode='futures', margin_mode='isolated', timeframe='4h',
            stake_currency='USDT', max_open_trades=1, dry_run_wallet=2500, available_capital=2500,
            stake_amount=75, fee=.0007, tradable_balance_ratio=.99, datadir=str(self.data),
            exchange=dict(name='binance',pair_whitelist=['BTC/USDT:USDT'],skip_pair_validation=True),
            entry_pricing=pricing,exit_pricing=pricing,pairlists=[dict(method='StaticPairList')],
            unfilledtimeout=dict(entry=10,exit=10))
        names = tuple(n for n in N.SOURCES if n not in ('producer/freqai_historical_strategy.py',
            'producer/freqai_multi_target_strategy.py','producer/freqai/QFMultiTargetRegressor.py'))+('producer/historical_trend_strategy.py',)
        self.plan = dict(schema='QF_NATIVE_RULE_HISTORY_V1', recipe_identity=dict(strategy='QFHistoricalTrend',
            pair='BTC/USDT:USDT',timeframe='4h',timerange='20250101-20260101',capital=2500,
            stake_amount=75,fee_per_side=.0007,fast=20,slow=80,
            data_sha256={n:p['sha256'] for n,p in data_files.items()},public_metadata_sha256='c'*64),
            datadir=str(self.data),data_files=data_files,source_files={n:{k:files[n.removeprefix('core/')][k]
                for k in ('bytes','sha256')}for n in names},base_config=cfg,
            public_cache_dir=str(self.root/'cache'),public_freeze=str(self.root/'freeze.json'),
            public_ledger_sha256='b'*64,public_freeze_sha256='d'*64,backtest_valuation_grid=[])
        self.plan_path = self.root/'records/input/plan.json'; self.write(self.plan_path,self.plan)
        self.spec = dict(backend='NATIVE_RULE_BACKTEST',hypothesis='TEST fixed ordinary rule contract',
            data_use='SEEN_DEVELOPMENT',source_sha256=F.digest(Path(F.__file__).read_bytes()),
            as_of='2026-11-18T00:00:00Z',ready_at='2026-11-18T00:00:00Z',inputs={'plan':self.pin(self.plan_path)})
        self.name = 'TEST_HISTORY_CONTRACT'

    def write(self, path, value):
        path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(value,sort_keys=True))

    def pin(self, filename, *, path=True):
        result = dict(bytes=filename.stat().st_size,sha256=F.digest(filename.read_bytes()))
        if path:result['path']=str(filename)
        return result

    def register(self, *, running=True):
        origin = F.append_trial(self.root,self.name,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=self.spec))
        if running:
            return F.append_trial(self.root,self.name,dict(kind=F.OFFLINE_BATCH_KIND,state='RUNNING',
                registration_record_id=origin['record_id'],recipe_key=N.recipe_key(self.spec)),correction_of=origin['record_id'])
        return origin

    def host_exit(self, pointer, code=0):
        return dict(container_id='e'*64,container_name='qf-native-history-'+pointer['running_record_id'][:24],
            request_sha256=pointer['request']['sha256'],running_record_id=pointer['running_record_id'],
            source_manifest_sha256=pointer['source_manifest_sha256'],exit_code=code,finished_at='2026-11-19T01:00:00Z')

    def child(self, pointer, code=0):
        if not Core.HAVE_PSUTIL:self.skipTest('original runner needs psutil; no replacement sampler')
        stage = Path(pointer['request']['path']).parent
        script = ('from pathlib import Path;import sys;'
            'Path('+repr(str(stage/'user_data/backtest_results/TEST.bin'))+').write_bytes(b"TEST");'
            'sys.stderr.write("TEST ONLY\\n");sys.exit('+str(code)+')')
        def command(*args):
            with (self.root/'state/.core-snapshot.lock').open('rb')as lock:
                with self.assertRaises(BlockingIOError):fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return ['-B','-c',script]
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}), patch.object(Core,'observation_command',side_effect=command):
            return N.run_request(self.root,pointer['request']['path'],pointer['request']['sha256'])

    def test_interrupted_single_writer_republishes_only_same_finished_preparation(self):
        self.stack.enter_context(patch.dict(os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'2'}))
        self.register(running=False)
        core=F._core_supply(self.root)
        with core.lock(self.root/'state/.core-write.lock'):
            core.save_state(self.root,core.state_locked(self.root))
        real=core.save_state
        def fail_before_replace(root,state):
            if state.get(N.HOST_POINTER):raise OSError('isolated simulated pre-publication power loss')
            return real(root,state)
        with patch.object(core,'save_state',side_effect=fail_before_replace):
            out=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(out['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        origin_id=out['experiments'][0]['record_id']
        stage=self.root/'records'/self.name/'native_history'
        pin=self.pin(stage/'REQUEST.json')
        journal=(self.root/'records/qfthin_research.jsonl').read_bytes()
        (stage/'main.execution.json').touch()
        self.assertIsNone(F.next_registered_evaluation(self.root))
        self.assertIsNone(N.read_host_request(self.root))
        self.assertFalse(N.history_compute_active(self.root,N._controls(self.root)))
        (stage/'main.execution.json').unlink()
        self.assertEqual(F.next_registered_evaluation(self.root)['state'],'RUNNING')
        with patch.object(N,'execute',side_effect=AssertionError('never claim again')):
            restarted=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(restarted['experiments'][0],dict(experiment_id=self.name,state='HOST_REQUESTED',record_id=origin_id))
        self.assertEqual(N.read_host_request(self.root)['request'],pin)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),journal)

    def overlap_children(self,pointers,*,interrupt=None):
        import signal
        import warnings
        paths=[Path(ptr['request']['path']).parent for ptr in pointers]
        children={}
        try:
            for ptr, stage in zip(pointers,paths):
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore',DeprecationWarning)
                    pid=os.fork()
                if pid == 0:
                    try:
                        os.setsid()
                        script=("from pathlib import Path;import time;root=Path.cwd();"
                            "(root/'entered').touch();"
                            "exec(\"for i in range(200):\\n if (root/'release').exists():break\\n time.sleep(.05)\");"
                            "(root/'user_data/backtest_results/TEST.bin').write_bytes(b'TEST')")
                        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}),patch.object(
                                Core,'observation_command',return_value=['-B','-c',script]):
                            code=N.run_request(self.root,ptr['request']['path'],ptr['request']['sha256'])
                    except BaseException:
                        import traceback
                        traceback.print_exc();os._exit(97)
                    os._exit(code)
                children[pid]=ptr
            end=time.monotonic()+8
            while not all((p/'entered').exists() for p in paths) and time.monotonic()<end:time.sleep(.025)
            self.assertTrue(all((p/'entered').exists() for p in paths),'all finite jobs must overlap')
            for stage in paths:self.assertEqual(json.loads((stage/'main.execution.json').read_bytes())['status'],'RUNNING')
            observed_at=time.time()
            receipts=[json.loads((path/'main.execution.json').read_bytes()) for path in paths]
            overlap=[dict(experiment_id=ptr['experiment_id'],running_record_id=ptr['running_record_id'],
                          request_sha256=ptr['request']['sha256'],stage=str(path),phase=r['status'],
                          runner_pid=pid,engine_pid=r['pid'],observed_epoch=observed_at)
                     for ptr,path,r,pid in zip(pointers,paths,receipts,children)]
            for i,pid in enumerate(list(children)):
                if i==interrupt:
                    os.killpg(pid,signal.SIGKILL)
                    self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]),-signal.SIGKILL)
                else:
                    (paths[i]/'release').touch()
                    self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]),0)
                del children[pid]
            return overlap
        finally:
            for pid in children:
                try:os.killpg(pid,signal.SIGKILL)
                except ProcessLookupError:pass
                os.waitpid(pid,0)

    def test_three_independent_claims_collect_all_after_capacity_shrinks(self):
        from producer import native_history_host as H
        self.register(running=False)
        names=[self.name]
        for i,(fast,slow) in enumerate(((50,200),(20,80)),start=2):
            name='TEST_HISTORY_'+str(i);plan=deepcopy(self.plan)
            plan['recipe_identity'].update(fast=fast,slow=slow)
            if i==3:
                # Separate input identity at the same cost, not a renamed recipe.
                path=self.data/'futures/BTC_USDT_USDT-4h-futures.json.gz'
                d=self.root/'third-data';(d/'futures').mkdir(parents=True)
                for source in path.parent.iterdir():(d/'futures'/source.name).write_bytes(source.read_bytes())
                third=d/'futures'/path.name;third.write_bytes(gzip.compress(b'[ ]',mtime=0))
                plan.update(datadir=str(d));plan['base_config']['datadir']=str(d)
                plan['data_files'][path.name]=self.pin(third,path=False)
                plan['recipe_identity']['data_sha256'][path.name]=F.digest(third.read_bytes())
            pin=self.root/'records/input'/(name+'.json');self.write(pin,plan)
            F.append_trial(self.root,name,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',
                           spec=dict(self.spec,inputs={'plan':self.pin(pin)})))
            names.append(name)
        fixture=H.slot_policy({'HostConfig':{'Memory':768*1024**2,'NanoCpus':500_000_000}},3)
        with patch.dict(os.environ,{'QF_RESEARCH_HISTORY_SLOTS':fixture}):
            with patch.object(R,'execution_guard',return_value=dict(ok=True,safe_concurrency=2)):
                initial=F.run_registered_batch(self.root,names)
            self.assertEqual([r['state'] for r in initial['experiments']],
                             ['HOST_REQUESTED','HOST_REQUESTED','WAIT_PRIOR_NATIVE_RUNNING'])
            with patch.object(R,'execution_guard',return_value=dict(ok=True,safe_concurrency=3)):
                admitted=F.run_registered_batch(self.root,[names[-1]])
            self.assertEqual(admitted['experiments'][0]['state'],'HOST_REQUESTED')
        # Return to a v1 setting. The earlier third child keeps its original identity.
        self.assertEqual(N.host_read_view(self.root),{'history_slots':[1,2,3]})
        pointers=[N.host_read_view(self.root,i) for i in (1,2,3)]
        self.assertEqual([p['experiment_id'] for p in pointers],names)
        self.assertEqual(len({p['running_record_id'] for p in pointers}),3)
        self.overlap_children(pointers)
        for i,ptr in reversed(list(enumerate(pointers,start=1))):
            receipt=dict(self.host_exit(ptr),container_id=str(i)*64)
            N.host_complete(self.root,ptr['request']['sha256'],receipt)
        with patch.object(N,'execute',side_effect=AssertionError('must collect only')):
            for name in reversed(names):
                F.run_registered_batch(self.root,[name])
        rows=list(F._core_supply(self.root).journal_rows(self.root/'records/qfthin_research.jsonl'))
        for name in names:
            own=[r for r in rows if r['experiment_id']==name]
            self.assertEqual([r['result']['state'] for r in own],['READY','RUNNING','RESULT','DECIDED'])
            self.assertEqual(own[2]['result']['output']['host_execution']['running_record_id'],own[1]['record_id'])

    def test_two_original_claims_worker_interrupted_and_peer_completes_once(self):
        if not Core.HAVE_PSUTIL:self.skipTest('original runner requires psutil')
        first, second = self.name, 'TEST_INDEPENDENT_TREND'
        self.stack.enter_context(patch.dict(os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'2'}))
        self.register(running=False)
        plan=deepcopy(self.plan);plan['recipe_identity'].update(fast=50,slow=200)
        pin=self.root/'records/input/second.json';self.write(pin,plan)
        F.append_trial(self.root,second,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',
                       spec=dict(self.spec,inputs={'plan':self.pin(pin)})))
        with patch.object(R,'execution_guard',return_value={'ok':True,'safe_concurrency':1}):
            result=F.run_registered_batch(self.root,[first,second])
        self.assertEqual([r['state'] for r in result['experiments']],['HOST_REQUESTED','WAIT_PRIOR_NATIVE_RUNNING'])
        self.assertEqual(F._offline_records(self.root,[second])[0][second]['latest']['result']['state'],'READY')
        with patch.object(R,'execution_guard',return_value={'ok':True,'safe_concurrency':2}):
            result=F.run_registered_batch(self.root,[second])
        self.assertEqual(result['experiments'][0]['state'],'HOST_REQUESTED')
        pointers=[N.host_read_view(self.root,i) for i in N.host_read_view(self.root)['history_slots']]
        self.assertEqual([p['experiment_id'] for p in pointers],[first,second])
        paths=[Path(p['request']['path']).parent for p in pointers]
        self.assertNotEqual(*paths)
        self.assertNotEqual(*[p['running_record_id'] for p in pointers])
        self.overlap_children(pointers,interrupt=0)
        with self.assertRaises(ValueError):
            N.host_complete(self.root,pointers[0]['request']['sha256'],self.host_exit(pointers[1]))
        for i,ptr in enumerate(pointers):
            completion=dict(self.host_exit(ptr,137 if i==0 else 0),container_id=str(i+1)*64)
            for _ in range(2):N.host_complete(self.root,ptr['request']['sha256'],completion)
        with patch.object(N,'execute',side_effect=AssertionError('an existing claim cannot restart')):
            for _ in range(2):F.run_registered_batch(self.root,[second,first])
        rows=list(F._core_supply(self.root).journal_rows(self.root/'records/qfthin_research.jsonl'))
        for name,want in ((first,['READY','RUNNING','FAILED']),(second,['READY','RUNNING','RESULT','DECIDED'])):
            own=[r for r in rows if r['experiment_id']==name]
            self.assertEqual([r['result']['state'] for r in own],want)
            terminal=own[2]['result']
            host=(terminal.get('output') or terminal)['host_execution']
            self.assertEqual((host['experiment_id'],host['running_record_id']),(name,own[1]['record_id']))
        failed=next(r['result'] for r in rows if r['result']['state']=='FAILED')
        self.assertIn('interrupted_without_result',failed['error'])
        self.assertEqual((failed['failure_scope'],failed['economic_outcome']),('EXECUTION_INTERRUPTED','NOT_OBSERVED'))

    def test_catalogue_only_waits_for_held_lock_of_original_computing_child(self):
        import loop
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        stage=Path(pointer['request']['path']).parent
        job={'status':'RESERVED'}
        calls=[]
        run=lambda root,j,py:calls.append(j)
        with patch.object(loop.S,'control',return_value={'pause_new':False}):
            # REQUESTED or INSPECT without a held execution lock is no proof of computation.
            self.assertEqual(loop._run_catalogue_job(self.root,job,sys.executable,run),'PROGRESS')
            child = ('import sys;from producer import freqai_historical_run as n\n'
                     'with n._child_once(sys.argv[1]):print("ACTIVE",flush=True);input()')
            def start():
                return subprocess.Popen([sys.executable,'-B','-c',child,str(stage)],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            with start() as proc:
                try:
                    self.assertEqual(proc.stdout.readline().strip(),'ACTIVE')
                    self.assertEqual(loop._run_catalogue_job(self.root,job,sys.executable,run),'WAIT_NATIVE_HISTORY_RUNNING')
                finally:proc.communicate('\n',timeout=10)
            observations=[]
            def launch_during_probe():
                with start() as proc:
                    output,_=proc.communicate('\n',timeout=10)
                    self.assertEqual((proc.returncode,output.strip()),(0,'ACTIVE'))
                observations.append('child started')
            lockf,flock=os.lockf,fcntl.flock
            def probe(fd,op,length):
                result=lockf(fd,op,length)
                if op==os.F_TEST:launch_during_probe()
                return result
            def shared_probe(fd,op):
                result=flock(fd,op)
                if op & fcntl.LOCK_SH:launch_during_probe()
                return result
            with patch.object(os,'lockf',side_effect=probe),patch.object(fcntl,'flock',side_effect=shared_probe):
                self.assertFalse(N.history_compute_active(self.root,N._controls(self.root)))
            self.assertEqual(observations,['child started'])
            self.assertEqual(loop._run_catalogue_job(self.root,job,sys.executable,run),'PROGRESS')
        self.assertEqual(calls,[job,job])

    def test_single_writer_consumes_paired_result_with_older_host_work_running_and_ready(self):
        import loop
        from producer import paired_backtest
        from tests.test_paired_backtest import register_document
        self.stack.enter_context(patch.object(paired_backtest,'__file__',str(self.root/'producer/paired_backtest.py')))
        self.register()
        pointer=N.prepare(self.root,self.name,self.spec)
        other='TEST_ANOTHER_READY_HISTORY'
        next_plan=deepcopy(self.plan);next_plan['recipe_identity'].update(fast=50,slow=200)
        path=self.root/'records/input/another.json';self.write(path,next_plan)
        F.append_trial(self.root,other,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',
                       spec=dict(self.spec,inputs={'plan':self.pin(path)})))
        paired_input=self.root/'records/paired-input';paired_input.mkdir()
        register_document(self.root,paired_input)
        with patch.dict(os.environ,{'QF_NATIVE_HISTORY_HOST':'0'}):
            result=F.run_registered_batch(self.root,['paired'])
            self.assertEqual(result['experiments'][0]['state'],'WAIT_PRIOR_NATIVE_RUNNING')
        with patch.object(loop,'guardrails',return_value={'ok':True}),patch.object(
                R,'execution_guard',return_value={'ok':True,'safe_concurrency':1}):
            self.assertEqual(loop._native_registered_evaluation(self.root),'PROGRESS')
        self.assertEqual(N.read_host_request(self.root,name=self.name),pointer)
        rows,_=F._offline_records(self.root,[self.name,other,'paired'])
        states=[rows[name]['latest']['result']['state'] for name in (self.name,other,'paired')]
        self.assertEqual(states,['RUNNING','READY','DECIDED'],rows['paired']['latest']['result'])
        result=rows['paired']['result']['result']['output']
        self.assertEqual(F.digest(Path(result['artifact']['path']).read_bytes()),result['artifact']['sha256'])

    def test_paired_waits_without_exact_custody_then_accepts_original_single_slot(self):
        from producer import paired_backtest
        from tests.test_paired_backtest import register_document
        self.stack.enter_context(patch.object(paired_backtest,'__file__',str(self.root/'producer/paired_backtest.py')))
        self.register()
        pointer=N.prepare(self.root,self.name,self.spec)
        paired_input=self.root/'records/paired-input';paired_input.mkdir()
        register_document(self.root,paired_input)
        original=N._controls(self.root)
        journal=self.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes()
        for tag,key,value in [('absent',None,None),('other slot',N._slot_key(2),pointer),
                ('other request',N.HOST_POINTER,dict(pointer,running_record_id='d'*64)),
                ('other source',N.HOST_POINTER,dict(pointer,source_manifest_sha256='f'*64))]:
            with self.subTest(tag=tag):
                state=dict(original);state.pop(N.HOST_POINTER)
                if key is not None:state[key]=value
                self.write(self.root/'state/continuation.json',state)
                self.assertEqual(N.paired_conflicts(self.root,'paired'),[self.name])
                chosen=F.next_registered_evaluation(self.root)
                self.assertTrue(chosen is None or chosen['experiment_id']!='paired')
                result=F.run_registered_batch(self.root,['paired'])
                self.assertEqual(result['experiments'][0]['state'],'WAIT_PRIOR_NATIVE_RUNNING')
                self.assertEqual(journal.read_bytes(),before)
        self.write(self.root/'state/continuation.json',original)
        self.assertEqual(N.read_host_request(self.root,name=self.name),pointer)
        self.assertEqual(F.run_registered_batch(self.root,['paired'])['experiments'][0]['state'],'DECIDED')

    def test_native_resource_wait_precedes_claim_and_same_registration_can_run(self):
        self.register(running=False);journal=self.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes()
        with patch.object(R,'execution_guard',return_value={'ok':True,'safe_concurrency':0}):
            self.assertEqual(F.run_registered_batch(self.root,[self.name])['experiments'][0]['state'],'WAIT_HOST_CHILD_CAPACITY')
        self.assertEqual(journal.read_bytes(),before)
        with patch.object(R,'execution_guard',return_value={'ok':False}):
            waiting=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(waiting['experiments'][0]['state'],'WAIT_RESOURCE')
        self.assertEqual(journal.read_bytes(),before)
        def host_tick(_):
            pointer=N.read_host_request(self.root)
            self.assertEqual(self.child(pointer),0)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'DECIDED')
        rows=[r for r in F._core_supply(self.root).journal_rows(journal)]
        self.assertEqual([r['result']['state']for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        self.assertEqual(rows[1]['result']['resource_admission'],{'ok':True})

    def test_missing_runner_on_collect_is_unknown_not_an_escaping_import_error(self):
        import builtins
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        self.assertEqual(self.child(pointer),0)
        N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        original=builtins.__import__
        def missing(name,*args,**kwargs):
            if name=='research_item':raise ImportError('TEST missing recovery dependency')
            return original(name,*args,**kwargs)
        with patch.object(builtins,'__import__',side_effect=missing):
            with self.assertRaises(N.InspectRunning):N.collect(self.root,pointer)
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_already_admitted_child_does_not_repeat_transient_admission(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        with patch.object(R,'execution_guard',return_value={'ok':False})as gate:
            self.assertEqual(self.child(pointer),0)
        self.assertEqual(gate.call_count,0)
        self.assertTrue(Path(pointer['request']['path']).with_name('main.execution.json').is_file())

    def test_missing_runner_import_creates_no_stage_or_pointer(self):
        import builtins
        self.register();original=builtins.__import__
        def missing(name,*args,**kwargs):
            if name=='research_item':raise ImportError('TEST missing original runner')
            return original(name,*args,**kwargs)
        with patch.object(builtins,'__import__',side_effect=missing):
            with self.assertRaises(ImportError):N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())
        self.assertNotIn(N.HOST_POINTER,F._core_supply(self.root).state_locked(self.root))

    def trend_year(self, year, *, asset='BTC', timeframe='4h', missing_preheat=False):
        timerange = f'{year}0101-{year + 1}0101'
        pair = f'{asset}/USDT:USDT'
        self.plan['recipe_identity'].update(timerange=timerange, pair=pair, timeframe=timeframe, data_sha256={})
        self.plan['base_config']['exchange']['pair_whitelist'] = [pair]
        self.plan['base_config']['timeframe'] = timeframe
        self.plan['data_files'].clear()
        grid = dict(start=f'{year}-01-01T00:00:00+00:00', end=f'{year + 1}-01-01T00:00:00Z', step_seconds=86400)
        self.plan.update(warmup_bars=1500, counts_as_new_hypothesis=False, backtest_valuation_grid=grid)
        start, end = (int(datetime(y,1,1,tzinfo=timezone.utc).timestamp()) * 1000 for y in (year, year+1))
        hour = 3_600_000
        bar_hours = {'4h':4, '1d':24}[timeframe]
        for suffix, hours, warmup in ((f'{timeframe}-futures',bar_hours,1500),('1h-mark',1,24),('1h-funding_rate',8,3)):
            step = hours * hour
            times = range(start - warmup * step, end + 1, step)
            rows = [[t,0.0001] for t in times] if suffix.endswith('funding_rate') else [[t,1,1,1,1,0] for t in times]
            if missing_preheat and suffix == f'{timeframe}-futures':
                del rows[750]
            name = f'{asset}_USDT_USDT-{suffix}.json.gz'
            path = self.data/'futures'/name
            path.write_bytes(gzip.compress(json.dumps(rows).encode(), mtime=0))
            pin = self.pin(path, path=False)
            self.plan['data_files'][name] = pin
            self.plan['recipe_identity']['data_sha256'][name] = pin['sha256']
        self.write(self.plan_path,self.plan)
        self.spec['inputs']['plan'] = self.pin(self.plan_path)
        return timerange

    def check_trend_year(self, year, **kwargs):
        timerange = self.trend_year(year, **kwargs)
        self.register()
        pointer = N.prepare(self.root,self.name,self.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        self.assertEqual(request['argv'][request['argv'].index('--timerange')+1],timerange)
        self.assertEqual(request['binding']['backtest_valuation_grid'], self.plan['backtest_valuation_grid'])
        self.assertEqual(self.child(pointer), 0)

    def test_2022_btc_trend_window_survives_prepare_and_child_request_rebuild(self):
        self.check_trend_year(2022)

    def test_2023_btc_trend_window_survives_prepare_and_child_request_rebuild(self):
        self.check_trend_year(2023)

    def test_2024_leap_year_btc_trend_window_survives_prepare_and_child_request_rebuild(self):
        self.check_trend_year(2024)

    def test_2025_original_btc_trend_window_survives_prepare_and_child_request_rebuild(self):
        self.check_trend_year(2025)

    def test_2025_eth_trend_reuses_native_request(self):
        self.check_trend_year(2025, asset='ETH')

    def test_2025_bnb_daily_trend_reuses_native_request(self):
        self.check_trend_year(2025, asset='BNB', timeframe='1d')

    def test_2025_non_btc_trend_rejects_missing_preheat(self):
        self.trend_year(2025, asset='ETH', missing_preheat=True)
        self.register()
        with self.assertRaisesRegex(ValueError, 'historical_trend_candle_coverage'):
            N.prepare(self.root, self.name, self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_non_btc_trend_window_uses_exact_costs_and_reserves_full_warmup(self):
        from producer import research_funding_clock as funding

        pair = 'LINK/USDT:USDT'
        symbol = 'LINKUSDT'
        self.trend_year(2024, asset='LINK')
        start, end = (int(datetime(year, 1, 1, tzinfo=timezone.utc).timestamp()) * 1000 for year in (2024, 2025))
        first = start - 24 * 3_600_000
        rows = [dict(symbol=symbol, rateType='Regular', fundingTime=t, fundingRate='.0001', markPrice='1')
                for t in range(first, end + 1, 8 * 3_600_000)]
        source = 'producer/research_funding_clock.py'
        self.plan['source_files'][source] = self.pin(self.root/source, path=False)
        identity = self.plan['recipe_identity']
        identity['funding_interval_hours'] = {pair: 8}

        def set_funding(events):
            pages = []
            # The official cursor includes the last event from the full page.
            for offset in range(0, len(events) - 1, 999):
                records = events[offset:offset+1000]
                page = self.data/f'public-funding/{symbol}/{records[0]["fundingTime"]}.json'
                self.write(page, records)
                pages.append(dict(self.pin(page, path=False), path=page.relative_to(self.data).as_posix(), rows=len(records)))
            stream = dict(event_identity=funding.EVENT_IDENTITY, verified_original_events=True,
                          event_count=len(events), rows=len(events), rate_types=['Regular'], start_ms=first,
                          end_ms=end + 1, raw_replay_required=False, pages=pages)
            manifest = self.data/'MANIFEST.json'
            self.write(manifest, {'download_receipt': {'funding_completion': {'LINK_USDT_USDT-1h-funding_rate.json': stream}}})
            self.plan['raw_funding_manifest'] = self.pin(manifest)
            identity['raw_funding_manifest_sha256'] = self.plan['raw_funding_manifest']['sha256']
            self.write(self.plan_path, self.plan)
            self.spec['inputs']['plan'] = self.pin(self.plan_path)

        set_funding(rows)
        (self.root/'records/qfthin_research.jsonl').touch()
        # This seal lies in the 4h warmup, but outside a mistaken 1500-hour span.
        reserved = {'warmup': (datetime(2023, 8, 1, tzinfo=timezone.utc), datetime(2023, 8, 2, tzinfo=timezone.utc))}
        with patch('continuing_plan.research_reserved_windows', return_value=reserved):
            with self.assertRaisesRegex(ValueError, 'historical_trend_reserved_window'):
                N._build(self.root, self.name, self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())
        with patch.object(funding, '__file__', str(self.root/source)):
            set_funding(rows[:120] + rows[121:])
            with self.assertRaisesRegex(ValueError, 'historical_trend_funding_coverage'):
                N._build(self.root, self.name, self.spec)
            self.assertFalse((self.root/'records'/self.name/'native_history').exists())
            set_funding(rows)
            context = N._build(self.root, self.name, self.spec)
            binding = context['request']['binding']['research_funding_clock']['contract']
            self.assertEqual(binding['pairs'][pair]['event_count'], len(rows))

    def test_declared_warmup_with_a_missing_frozen_bar_is_rejected(self):
        self.trend_year(2023, missing_preheat=True)
        self.register()
        with self.assertRaisesRegex(ValueError, 'historical_trend_candle_coverage'):
            N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_declared_end_after_as_of_is_rejected(self):
        self.trend_year(2024)
        self.spec['as_of'] = '2024-12-31T23:59:59Z'
        self.register()
        with self.assertRaisesRegex(ValueError, 'historical_window_not_mature'):
            N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_prebaseline_window_has_no_2022_floor_but_requires_actual_warmup(self):
        self.trend_year(2021, missing_preheat=True)
        self.assertTrue(N._frozen_history_window(self.plan, self.spec['backend']))
        with self.assertRaisesRegex(ValueError,'historical_trend_candle_coverage'):
            N._trend_history_coverage(self.data, self.plan, self.spec['as_of'])

    def test_mark_grid_and_funding_deadline_use_the_original_data(self):
        self.trend_year(2024)
        def path(suffix):
            return self.data/'futures'/f'BTC_USDT_USDT-{suffix}.json.gz'
        def write(suffix, rows):
            path(suffix).write_bytes(gzip.compress(json.dumps(rows).encode(),mtime=0))
        def check():
            N._trend_history_coverage(self.data, self.plan, self.spec['as_of'])
        fees = json.loads(gzip.decompress(path('1h-funding_rate').read_bytes()))
        fees.pop()  # Some years have no actual settlement at exactly the cutoff.
        fees[5][0] += 3_600_000  # Do not impose an invented fixed interval.
        write('1h-funding_rate',fees); check()
        write('1h-funding_rate',fees+[[fees[-1][0]+8*3_600_000+1000,0.001]])
        with self.assertRaisesRegex(ValueError,'historical_trend_funding_events'):check()
        write('1h-funding_rate',fees)
        marks = json.loads(gzip.decompress(path('1h-mark').read_bytes()))
        write('1h-mark',marks[:25]+marks[26:])
        with self.assertRaisesRegex(ValueError,'historical_trend_candle_coverage'):check()
        marks[23][1] = None
        write('1h-mark',marks)
        with self.assertRaisesRegex(ValueError,'historical_trend_candle_coverage'):check()
        marks[23][1] = 1
        marks[-1][2] = 2  # The cutoff exposes the real open only.
        write('1h-mark',marks)
        with self.assertRaisesRegex(ValueError,'historical_trend_cutoff_not_open_only'):check()

    def test_2022_noninteger_valuation_step_is_rejected_before_stage(self):
        self.plan['recipe_identity']['timerange'] = '20220101-20230101'
        self.plan.update(warmup_bars=1500, counts_as_new_hypothesis=False,
            backtest_valuation_grid=dict(start='2022-01-01T00:00:00Z',
                                         end='2023-01-01T00:00:00Z', step_seconds=86400.0))
        self.write(self.plan_path, self.plan)
        self.spec['inputs']['plan'] = self.pin(self.plan_path)
        self.register()
        with self.assertRaisesRegex(ValueError, 'historical_frozen_recipe'):
            N.prepare(self.root, self.name, self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_2022_exception_excludes_other_families_windows_and_unfrozen_valuations(self):
        self.plan['recipe_identity']['timerange'] = '20220101-20230101'
        grid = dict(start='2022-01-01T00:00:00Z', end='2023-01-01T00:00:00Z', step_seconds=86400)
        self.plan.update(warmup_bars=1500, counts_as_new_hypothesis=False, backtest_valuation_grid=grid)
        backend = self.spec['backend']
        for section, overrides in (
                ('recipe_identity', {'timeframe':'1d'}), ('recipe_identity', {'pair':'ETH/USDT:USDT'}),
                ('recipe_identity', {'strategy':'QFHistoricalPanel'}), ('recipe_identity', {'timerange':'20220101-20240101'}),
                ('recipe_identity', {'timerange':'20260101-20270101'}), ('backtest_valuation_grid', {'end':'2023-01-02T00:00:00Z'}),
                ('backtest_valuation_grid', {'step_seconds':3600})):
            plan = deepcopy(self.plan)
            plan[section].update(overrides)
            with self.subTest(section=section, overrides=overrides):
                self.assertFalse(N._frozen_history_window(plan, backend))
        self.assertFalse(N._frozen_history_window(self.plan, 'NATIVE_FREQAI_BACKTEST'))
        self.assertFalse(N._frozen_history_window(dict(self.plan,warmup_bars=100), backend))
        self.assertFalse(N._frozen_history_window(dict(self.plan,counts_as_new_hypothesis=True), backend))

    def test_direct_history_cache_coexists_with_resident_frozen_cache(self):
        from http.client import HTTPConnection
        from threading import Thread
        from urllib.parse import urlsplit

        self.register(running=False)
        resident_cache = SimpleNamespace(fetch=lambda _: b'{"source":"resident"}')
        direct_cache = SimpleNamespace(sha256='c'*64, fetch=lambda _: b'{"source":"trial"}')

        def read(port, path):
            connection = HTTPConnection('127.0.0.1', port, timeout=3)
            try:
                connection.request('GET', path + '/exchangeInfo')
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("X-QF-Public-Cache"), "HIT")
                return response.read()
            finally:
                connection.close()

        def run(args, label, stage):
            config = json.loads(Path(args[args.index('--config')+1]).read_bytes())
            endpoint = urlsplit(config['exchange']['ccxt_config']['urls']['api']['fapiPublic'])
            self.assertEqual(endpoint.hostname, 'qf-public-egress')
            self.assertNotEqual(endpoint.port, 8080)
            self.assertEqual(read(endpoint.port, endpoint.path), b'{"source":"trial"}')
            self.assertEqual(read(8080, endpoint.path), b'{"source":"resident"}')
            return 'finite trial runner'

        with LoopbackServer(('127.0.0.1', 8080), resident_cache) as resident:
            server = Thread(target=resident.serve_forever)
            server.start()
            try:
                with patch.object(Public, 'Server', LoopbackServer), patch.object(
                        Public, 'FrozenPublicCache', return_value=direct_cache), patch.object(
                        Core, 'run_freqtrade', side_effect=run):
                    context = N._build(self.root, self.name, self.spec)
                    self.assertEqual(N._run(context), 'finite trial runner')
                self.assertEqual(read(8080, urlsplit(Public.ENDPOINT).path), b'{"source":"resident"}')
            finally:
                resident.shutdown()
                server.join()

    def test_prepare_and_reader_bind_real_origin_running_and_full_sources(self):
        running = self.register(); journal = (self.root/'records/qfthin_research.jsonl').read_bytes()
        pointer = N.prepare(self.root,self.name,self.spec)
        self.assertEqual(pointer['running_record_id'],running['record_id'])
        self.assertEqual(N.prepare(self.root,self.name,self.spec),pointer)
        self.assertEqual(N.read_host_request(self.root),pointer)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        self.assertEqual(request['binding']['running_record_id'],running['record_id'])
        self.assertEqual(request['spec'],self.spec)
        self.assertEqual(journal,(self.root/'records/qfthin_research.jsonl').read_bytes())

    def test_real_runner_child_cannot_settle_without_host_and_never_reexecutes(self):
        self.register(); pointer = N.prepare(self.root,self.name,self.spec)
        state = (self.root/'state/continuation.json').read_bytes()
        journal = (self.root/'records/qfthin_research.jsonl').read_bytes()
        self.assertEqual(self.child(pointer),0)
        self.assertEqual(state,(self.root/'state/continuation.json').read_bytes())
        self.assertEqual(journal,(self.root/'records/qfthin_research.jsonl').read_bytes())
        with self.assertRaises(N.InspectRunning):N.collect(self.root,pointer)
        with self.assertRaisesRegex(N.InspectRunning,'prior_child'):self.child(pointer)
        completed = N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        self.assertEqual(N.read_host_request(self.root),completed)
        self.assertEqual(N.collect(self.root,pointer)['metrics'],{'TEST':1})
        output=N.collect(self.root,pointer)
        self.assertEqual(output['fits'],0)
        self.assertEqual(output['host_execution']['request'],pointer['request'])
        self.assertEqual(output['host_execution']['host_exit']['container_id'],'e'*64)
        self.assertEqual(journal,(self.root/'records/qfthin_research.jsonl').read_bytes())

    def test_original_f_runs_prepare_child_collect_result_decision_once(self):
        self.register(running=False); calls=[]
        append=F.append_trial
        def observe_result(root,name,body,**kwargs):
            if body['state']=='DECIDED':
                self.assertIsNone(N.host_read_view_with_terminal(root,1)['_terminal_record_id'])
            return append(root,name,body,**kwargs)
        def host_tick(_):
            pointer = N.read_host_request(self.root); calls.append(pointer['running_record_id'])
            self.assertNotIn('_terminal_record_id',N.host_read_view_with_terminal(self.root,1))
            self.assertEqual(self.child(pointer),0)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
            self.assertIsNone(N.host_read_view_with_terminal(self.root,1)['_terminal_record_id'])
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)), \
                patch.object(F,'append_trial',side_effect=observe_result):
            result = F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'DECIDED'); self.assertEqual(len(calls),1)
        self.assertEqual(F.run_registered_batch(self.root,[self.name])['fits'],0)
        self.assertEqual(N.read_host_request(self.root)['phase'],'EXITED')
        rows = list(F._core_supply(self.root).journal_rows(self.root/'records/qfthin_research.jsonl'))
        self.assertEqual([r['result']['state']for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        self.assertEqual(N.host_read_view_with_terminal(self.root,1)['_terminal_record_id'],rows[-1]['record_id'])
        self.assertNotIn('_terminal_record_id',N.host_read_view(self.root,1))
        custody=rows[2]['result']['output']['host_execution']
        self.assertEqual(custody['running_record_id'],rows[1]['record_id'])
        self.assertEqual(custody['host_exit']['container_id'],'e'*64)

    def test_idle_wait_reads_metadata_without_rehashing_source_each_poll(self):
        self.register(running=False); polls=[]
        original=N._source_manifest
        with patch.object(N,'_source_manifest',wraps=original)as source_check:
            def host_tick(_):
                polls.append(source_check.call_count)
                if len(polls)<3:
                    if len(polls)==2:self.assertEqual(polls[0],polls[1])
                    return
                self.assertEqual(polls[0],polls[2])
                pointer=N.read_host_request(self.root)
                self.assertEqual(self.child(pointer),0)
                N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
            with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
                result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'DECIDED')
        self.assertEqual(len(polls),3)

    def test_nonzero_runner_is_failed_only_after_original_host_exit(self):
        self.register(running=False)
        def host_tick(_):
            pointer=N.read_host_request(self.root); self.assertEqual(self.child(pointer,7),1)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer,1))
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'FAILED')
        latest=F._offline_records(self.root,[self.name])[0][self.name]['latest']
        self.assertEqual(latest['result']['error_type'],'KnownExitedFailure')
        self.assertEqual(N.host_read_view_with_terminal(self.root,1)['_terminal_record_id'],latest['record_id'])
        receipt=json.loads((self.root/'records'/self.name/'native_history/main.execution.json').read_text())
        self.assertEqual(receipt['status'],'EXITED');self.assertEqual(receipt['result']['exit_code'],7)
        self.assertEqual(N.read_host_request(self.root)['host_exit']['exit_code'],1)
        original=self.root/'records'/self.name/'native_history/HOST_EXIT.json'
        self.assertEqual(json.loads(original.read_text())['host_exit']['container_id'],'e'*64)

    def test_parent_timeout_keeps_original_running_and_requested_custody(self):
        self.register(running=False)
        with patch.object(N.time,'monotonic',side_effect=[0,361]):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        self.assertEqual(N.read_host_request(self.root)['phase'],'REQUESTED')
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_host_completion_cas_identity_utc_idempotence_and_conflict(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec); completion=self.host_exit(pointer)
        for key,value in (('container_id','bad'),('container_name','qf-other'),('running_record_id','f'*64),
                ('source_manifest_sha256','f'*64),('request_sha256','f'*64),('exit_code',True),
                ('finished_at','2026-11-19T01:00:00'),('finished_at','2026-11-19T01:00:00+01:00')):
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                N.host_complete(self.root,pointer['request']['sha256'],dict(completion,**{key:value}))
        with self.assertRaises(N.InspectRunning):N.host_complete(self.root,'f'*64,completion)
        a=N.host_complete(self.root,pointer['request']['sha256'],completion)
        self.assertEqual(N.host_complete(self.root,pointer['request']['sha256'],completion),a)
        with self.assertRaisesRegex(ValueError,'conflict'):
            N.host_complete(self.root,pointer['request']['sha256'],dict(completion,container_id='f'*64))
        with self.assertRaises(N.InspectRunning):N.collect(self.root,pointer)

    def test_original_readonly_fence_same_inode_no_create_and_gate_released(self):
        self.register(); path=self.root/'state/.core-snapshot.lock'; before=path.stat()
        with N._readonly_snapshot(self.root):
            self.assertEqual(before.st_ino,path.stat().st_ino)
            with path.open('rb')as lock:
                with self.assertRaises(BlockingIOError):fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with (path.parent/'.core-snapshot-gate.lock').open('rb')as gate:
                fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            with N._readonly_snapshot(self.root):pass
        self.assertFalse(path.exists())

    def test_optin_requires_claim_and_rule_and_rejects_changed_data_before_stage(self):
        self.register(running=False)
        with self.assertRaises(N.InspectRunning):N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())
        self.register(); bad=next((self.data/'futures').iterdir()); bad.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'input_changed'):N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_child_rejects_request_and_config_mutation_before_spawn(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}):
            with self.assertRaises(N.InspectRunning):N.run_request(self.root,pointer['request']['path'],'f'*64)
            config=Path(pointer['request']['path']).parent/'config.json'; config.write_text('{}')
            with self.assertRaisesRegex(ValueError,'config_changed'):
                N.run_request(self.root,pointer['request']['path'],pointer['request']['sha256'])
        self.assertFalse(config.with_name('main.execution.json').exists())

    def test_parent_refuses_wait_under_original_outer_snapshot_and_offline_bypasses_bridge(self):
        self.register();S=F._core_supply(self.root)
        with S.snapshot_writes(self.root),self.assertRaisesRegex(N.InspectRunning,'inside_snapshot'):
            N.execute(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}),patch.object(N,'prepare',side_effect=AssertionError('host route')):
            self.assertFalse(N._host_mode())
        for env in ({'QF_NATIVE_HISTORY_HOST':'0'},{'QF_NATIVE_TEST_RESIDENT':'0'}):
            with patch.dict(os.environ,env):self.assertFalse(N._host_mode())

    def test_offline_once_executes_original_direct_path_without_host_schema(self):
        if not Core.HAVE_PSUTIL:self.skipTest('original runner needs psutil')
        self.register()
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}), \
                patch.object(N,'prepare',side_effect=AssertionError('host route')), \
                patch.object(Core,'observation_command',return_value=['-B','-c','print("TEST DIRECT ONLY")']):
            output=N.execute(self.root,self.name,self.spec)
        request=json.loads((self.root/'records'/self.name/'native_history/REQUEST.json').read_bytes())
        self.assertEqual(set(request),{'argv','binding','engine'})
        self.assertNotIn('host_execution',output)
        self.assertNotIn(N.HOST_POINTER,F._core_supply(self.root).state_locked(self.root))

    def test_direct_history_wait_preserves_ready_then_reuses_original_admission(self):
        if not Core.HAVE_PSUTIL:self.skipTest('original runner needs psutil')
        self.register(running=False)
        journal = self.root/'records/qfthin_research.jsonl'
        before = journal.read_bytes()
        stage = self.root/'records'/self.name/'native_history'
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}), \
                patch.object(N,'prepare',side_effect=AssertionError('host route')), \
                patch.object(Core,'observation_command',return_value=['-B','-c','print("TEST DIRECT ONLY")']):
            with patch.object(R,'execution_guard',return_value={'ok':False}):
                first = F.run_registered_batch(self.root,[self.name])
            self.assertEqual(first['experiments'][0]['state'],'WAIT_RESOURCE')
            self.assertEqual(journal.read_bytes(),before)
            self.assertFalse(stage.exists())
            ready = {'ok':True,'safe_concurrency':1}
            with patch.object(R,'execution_guard',side_effect=[ready, {'ok':False}]) as guard:
                second = F.run_registered_batch(self.root,[self.name])
            self.assertEqual(second['experiments'][0]['state'],'DECIDED')
            self.assertEqual(guard.call_count,1)
        rows = list(F._core_supply(self.root).journal_rows(journal))
        self.assertEqual([r['result']['state'] for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        self.assertEqual(rows[1]['result']['resource_admission'],ready)
        self.assertNotIn('host_slot', rows[1]['result'])

    def test_prediction_cache_creates_no_stage(self):
        self.plan['prediction_cache']={}
        self.write(self.plan_path,self.plan);self.spec['inputs']['plan']=self.pin(self.plan_path)
        self.register()
        with self.assertRaisesRegex(ValueError,'rule_prediction_cache_not_applicable'):
            N.prepare(self.root,self.name,self.spec)
        self.assertFalse((self.root/'records'/self.name/'native_history').exists())

    def test_unknown_or_changed_runner_and_host_cannot_be_a_false_result(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        with self.assertRaises(N.InspectRunning):N.collect(self.root,None)
        self.assertEqual(self.child(pointer),0)
        completed=N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer,137))
        with self.assertRaisesRegex(N.InspectRunning,'host_runner_exit'):N.collect(self.root,pointer)
        receipt_path=Path(pointer['request']['path']).parent/'main.execution.json'
        receipt=json.loads(receipt_path.read_text());receipt['status']='STARTING';self.write(receipt_path,receipt)
        with self.assertRaisesRegex(N.InspectRunning,'runner_not_confirmed'):N.collect(self.root,pointer)
        self.assertEqual(N.read_host_request(self.root),completed)
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_source_and_stage_symlink_are_rejected_before_publish(self):
        self.register(); source=self.root/'producer/historical_trend_strategy.py'; raw=source.read_bytes()
        source.write_bytes(raw+b'\n# TEST mutation\n')
        with self.assertRaisesRegex(ValueError,'source_bytes'):N.prepare(self.root,self.name,self.spec)
        source.write_bytes(raw)
        outside=self.root.parent/'outside';outside.mkdir()
        (self.root/'records'/self.name).symlink_to(outside,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'stage_path'):N.prepare(self.root,self.name,self.spec)
        self.assertEqual(list(outside.iterdir()),[])
        self.assertNotIn(N.HOST_POINTER,F._core_supply(self.root).state_locked(self.root))

    def test_confirmed_zero_with_invalid_metric_evidence_keeps_running(self):
        self.register(running=False)
        def host_tick(_):
            pointer=N.read_host_request(self.root);self.assertEqual(self.child(pointer),0)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        self.metrics.side_effect=ValueError('TEST exact ZIP evidence invalid')
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_changed_published_pointer_never_turns_unknown_into_new_attempt(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        bad=deepcopy(pointer);bad['request']['sha256']='f'*64;S=F._core_supply(self.root)
        with S.snapshot_writes(self.root):S.observe(self.root,**{N.HOST_POINTER:bad})
        with self.assertRaises(N.InspectRunning):N.execute(self.root,self.name,self.spec)
        self.assertFalse(Path(pointer['request']['path']).with_name('main.execution.json').exists())
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_original_selector_recovers_confirmed_running_without_execute_or_new_child(self):
        self.register(running=False)
        clocks=iter((0,361))
        with patch.object(N,'time',SimpleNamespace(monotonic=lambda:next(clocks),sleep=lambda _:None)):
            first=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(first['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        pointer=N.read_host_request(self.root);self.assertEqual(self.child(pointer),0)
        N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        selected=F.next_registered_evaluation(self.root)
        self.assertEqual((selected['experiment_id'],selected['state']),(self.name,'RUNNING'))
        with patch.object(N,'execute',side_effect=AssertionError('recovery must not execute')):
            result=F.run_registered_batch(self.root,[selected['experiment_id']])
        self.assertEqual(result['experiments'][0]['state'],'DECIDED')
        rows=list(F._core_supply(self.root).journal_rows(self.root/'records/qfthin_research.jsonl'))
        self.assertEqual([r['result']['state']for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        self.assertEqual(rows[2]['result']['output']['host_execution']['running_record_id'],rows[1]['record_id'])
        self.assertIsNone(F.next_registered_evaluation(self.root))
        self.assertEqual(F.run_registered_batch(self.root,[self.name])['fits'],0)

    def test_prior_exited_pointer_and_new_unpublished_running_do_not_exit_selector(self):
        self.register(running=False)
        def host_tick(_):
            pointer=N.read_host_request(self.root)
            self.assertEqual(self.child(pointer),0)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
            F.run_registered_batch(self.root,[self.name])
        self.name='TEST_UNPUBLISHED_NEXT'
        plan=deepcopy(self.plan);plan['recipe_identity'].update(fast=50,slow=200)
        next_plan=self.root/'records/input/next-plan.json';self.write(next_plan,plan)
        self.spec=dict(self.spec,inputs={'plan':self.pin(next_plan)});self.register()
        journal=self.root/'records/qfthin_research.jsonl';before=journal.read_bytes();notes=[]
        self.assertIsNone(F.next_registered_evaluation(self.root,observations=notes))
        self.assertTrue(any(n['state']=='INSPECT_RUNNING_UNKNOWN'for n in notes))
        self.assertEqual(journal.read_bytes(),before)

    def test_successor_after_finalized_request_runs_without_reclaim_or_old_child(self):
        first=self.name;self.register(running=False)
        second='TEST_HISTORY_SUCCESSOR';plan=deepcopy(self.plan)
        plan['recipe_identity'].update(fast=50,slow=200)
        pin=self.root/'records/input/successor-plan.json';self.write(pin,plan)
        spec=dict(self.spec,inputs={'plan':self.pin(pin)})
        F.append_trial(self.root,second,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
        calls=[]
        def host_tick(_):
            pointer=N.read_host_request(self.root);calls.append(pointer['experiment_id'])
            self.assertEqual(self.child(pointer),0)
            N.host_complete(self.root,pointer['request']['sha256'],self.host_exit(pointer))
        with patch.object(N,'time',SimpleNamespace(monotonic=time.monotonic,sleep=host_tick)):
            result=F.run_registered_batch(self.root,[first,second])
        self.assertEqual([r['state']for r in result['experiments']],['DECIDED','DECIDED'])
        self.assertEqual(calls,[first,second])
        rows,_=F._offline_records(self.root,[first,second])
        self.assertEqual([r['latest']['result']['state']for r in rows.values()],['DECIDED','DECIDED'])

    def test_closed_prior_source_is_read_without_rebinding_or_erasing_its_pointer(self):
        self.test_original_f_runs_prepare_child_collect_result_decision_once()
        old=F._core_supply(self.root).state_locked(self.root)[N.HOST_POINTER]
        manifest=self.root/'NODE_SOURCE_MANIFEST.json';v=json.loads(manifest.read_bytes())
        v['source_tag']='r55-mini-next-source-test';self.write(manifest,v)
        with patch.dict(os.environ,{'QF_NATIVE_SOURCE_TAG':v['source_tag'],
                'QF_NODE_SOURCE_MANIFEST_SHA256':F.digest(manifest.read_bytes())}):
            self.assertIsNone(N.read_host_request(self.root))
            self.assertEqual(F._core_supply(self.root).state_locked(self.root)[N.HOST_POINTER],old)
            exit_path=Path(old['request']['path']).with_name('HOST_EXIT.json')
            exit_path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'prior_exit_changed'):
                N.read_host_request(self.root)

    def test_new_source_never_hides_inflight_or_unsettled_prior_request(self):
        self.register();pointer=N.prepare(self.root,self.name,self.spec)
        manifest=self.root/'NODE_SOURCE_MANIFEST.json';v=json.loads(manifest.read_bytes())
        v['source_tag']='r55-mini-next-source-test';self.write(manifest,v)
        env={'QF_NATIVE_SOURCE_TAG':v['source_tag'],
             'QF_NODE_SOURCE_MANIFEST_SHA256':F.digest(manifest.read_bytes())}
        with patch.dict(os.environ,env):
            with self.assertRaisesRegex(N.InspectRunning,'prior_request_unsettled'):
                N.read_host_request(self.root)
        # An EXITED projection alone is insufficient: the original ledger is still RUNNING.
        completed=dict(pointer,phase='EXITED',host_exit=self.host_exit(pointer))
        S=F._core_supply(self.root)
        with S.snapshot_writes(self.root):S.observe(self.root,**{N.HOST_POINTER:completed})
        with patch.dict(os.environ,env):
            with self.assertRaisesRegex(N.InspectRunning,'prior_request_unsettled'):
                N.read_host_request(self.root)
        self.assertEqual(F._offline_records(self.root,[self.name])[0][self.name]['latest']['result']['state'],'RUNNING')

    def test_published_pointer_with_unknown_save_result_stays_original_running(self):
        self.register(running=False);S=F._core_supply(self.root);save=S.save_state;fired=[]
        def publish_then_fail(root,state):
            result=save(root,state)
            if N.HOST_POINTER in state and not fired:
                fired.append(True);raise OSError('TEST directory fsync after replace')
            return result
        with patch.object(S,'save_state',side_effect=publish_then_fail):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        rows=F._offline_records(self.root,[self.name])[0][self.name]
        self.assertEqual(rows['latest']['result']['state'],'RUNNING')
        self.assertEqual(N.read_host_request(self.root)['phase'],'REQUESTED')
        self.assertEqual(len(fired),1)

    def test_original_selector_never_selects_or_reruns_unknown_running(self):
        self.register(running=False);clocks=iter((0,361))
        with patch.object(N,'time',SimpleNamespace(monotonic=lambda:next(clocks),sleep=lambda _:None)):
            F.run_registered_batch(self.root,[self.name])
        observations=[]
        self.assertIsNone(F.next_registered_evaluation(self.root,observations=observations))
        self.assertTrue(any(o['state']=='INSPECT_RUNNING_UNKNOWN'for o in observations))
        with patch.object(N,'execute',side_effect=AssertionError('unknown must not execute')):
            result=F.run_registered_batch(self.root,[self.name])
        self.assertEqual(result['experiments'][0]['state'],'INSPECT_RUNNING_UNKNOWN')
        pointer=N.read_host_request(self.root)
        self.assertEqual(pointer['phase'],'REQUESTED')
        self.assertFalse(Path(pointer['request']['path']).with_name('main.execution.json').exists())
        self.assertEqual(len(list(F._core_supply(self.root).journal_rows(self.root/'records/qfthin_research.jsonl'))),2)


class FreshFreqAIHost(unittest.TestCase):
    """Real journal/stdlib runner, with the scientific import boundary explicit."""
    def setUp(self):
        c=self.case=HostContract('test_original_f_runs_prepare_child_collect_result_decision_once')
        c.setUp();self.addCleanup(c.doCleanups)
        identity=c.plan['recipe_identity']
        identity.pop('fast');identity.pop('slow')
        identity.update(strategy='QFMinuteHistorical',timeframe='1m',threshold_multiple=1,
                        holding_mode='fixed',model_recipe=F.render()['freqai'])
        c.plan['data_files'].pop('BTC_USDT_USDT-4h-futures.json.gz')
        data=c.data/'futures/BTC_USDT_USDT-1m-futures.json.gz'
        data.write_bytes(gzip.compress(b'[]',mtime=0));c.plan['data_files'][data.name]=c.pin(data,path=False)
        identity['data_sha256']={n:p['sha256']for n,p in c.plan['data_files'].items()}
        pins=json.loads((c.root/'NODE_SOURCE_MANIFEST.json').read_bytes())['files']
        c.plan.update(schema='QF_NATIVE_FREQAI_HISTORY_V1',source_files={n:
            {k:pins[n.removeprefix('core/')][k]for k in('bytes','sha256')}for n in N.SOURCES})
        c.plan['base_config']['timeframe']='1m'
        c.write(c.plan_path,c.plan);c.spec.update(backend='NATIVE_FREQAI_BACKTEST',inputs={'plan':c.pin(c.plan_path)})
        # These contract tests run stdlib, not imports/fit of optional scientific libraries.
        ready=patch.object(N,'_freqai_deps_ready',return_value=True)
        ready.start();self.addCleanup(ready.stop)

    def scoped_minute_plan(self):
        from datetime import timedelta

        c = self.case
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = start + timedelta(days=1)
        epoch = lambda date: int(date.timestamp()) * 1000
        start_ms, end_ms = epoch(start), epoch(end)
        hour, minute = 3_600_000, 60_000
        warmup = 14 * 1440 + 300
        pair = 'BTC/USDT:USDT'
        symbol = 'BTC_USDT_USDT-'
        first_mark = start_ms - 24 * hour
        projections = {
            '1m-futures': [[t, 100, 100, 100, 100, 0]
                           for t in range(start_ms - warmup * minute, end_ms + 1, minute)],
            '1h-mark': [[t, 100, 100, 100, 100, 0] for t in range(first_mark, end_ms + 1, hour)],
            '1h-funding_rate': [[t, .0001] for t in range(first_mark, end_ms + 1, 8 * hour)],
        }
        for suffix, rows in projections.items():
            data = c.data/'futures'/(symbol + suffix + '.json.gz')
            data.write_bytes(gzip.compress(json.dumps(rows).encode(), mtime=0))
            c.plan['data_files'][data.name] = c.pin(data, path=False)
        clock = c.data/f'public-funding/BTCUSDT/{first_mark}.json'
        c.write(clock, [dict(symbol='BTCUSDT', rateType='Regular', fundingTime=t, fundingRate='.0001',
                             markPrice='100') for t, _ in projections['1h-funding_rate']])
        source = dict(event_identity='SYMBOL_TIME_RATE_TYPE_V1', verified_original_events=True,
                      event_count=7, rows=7, rate_types=['Regular'], start_ms=first_mark, end_ms=end_ms+1,
                      raw_replay_required=False,
                      pages=[dict(c.pin(clock, path=False), path=clock.relative_to(c.data).as_posix(), rows=7)])
        manifest = c.data/'MANIFEST.json'
        c.write(manifest, dict(download_receipt=dict(funding_completion={symbol+'1h-funding_rate.json':source})))
        c.plan.update(warmup_bars=warmup, raw_funding_manifest=c.pin(manifest),
                      backtest_valuation_grid=dict(start=start.isoformat(),end=end.isoformat(),step_seconds=86400))
        c.plan['recipe_identity'].update(timerange='20260201-20260202', funding_interval_hours={pair:8},
                      raw_funding_manifest_sha256=c.plan['raw_funding_manifest']['sha256'],
                      data_sha256={n:pin['sha256'] for n,pin in c.plan['data_files'].items()})
        files = json.loads((c.root/'NODE_SOURCE_MANIFEST.json').read_bytes())['files']
        name = 'producer/research_funding_clock.py'
        c.plan['source_files'][name] = {k:files[name][k] for k in ('bytes','sha256')}
        c.write(c.plan_path,c.plan)
        c.spec['inputs']['plan'] = c.pin(c.plan_path)
        c.register(running=False)

    def test_scoped_minute_window_with_exact_startup_and_funding_prepares(self):
        c = self.case
        self.scoped_minute_plan()
        from producer import research_funding_clock
        with patch.object(research_funding_clock,'__file__',str(c.root/'producer/research_funding_clock.py')):
            context = N._build(c.root,c.name,c.spec)
        binding = context['request']['binding']['research_funding_clock']['contract']
        self.assertEqual(binding['pairs']['BTC/USDT:USDT']['event_count'],7)
        self.assertIn('20260201-20260202',context['request']['argv'])

    def test_scoped_minute_window_checks_warmup_reservation_before_opening_data(self):
        c = self.case
        self.scoped_minute_plan()
        reserved = {'pretraining': (datetime(2026,1,20,tzinfo=timezone.utc),datetime(2026,1,21,tzinfo=timezone.utc))}
        with patch('continuing_plan.research_reserved_windows',return_value=reserved), patch.object(
                N,'_exact_history_coverage',side_effect=AssertionError('reserved data opened')):
            with self.assertRaisesRegex(ValueError,'historical_freqai_reserved_window'):
                N._build(c.root,c.name,c.spec)
        self.assertFalse((c.root/'records'/c.name/'native_history').exists())

    def cached_case(self, coin="BTC", cache_pin=None, linked_artifact=False, timerange="20250101-20260101"):
        """Synthetic original journal/pins; no actual Feather decoding or fit."""
        c=self.case;c.name='TEST_CACHE_PARENT'
        if coin != 'BTC':
            identity = c.plan['recipe_identity']
            identity['pair'] = coin + '/USDT:USDT'
            pins = {}
            for old in c.plan['data_files']:
                target = c.data/'futures'/old.replace('BTC_', coin + '_', 1)
                (c.data/'futures'/old).rename(target)
                pins[target.name] = c.pin(target, path=False)
            c.plan['data_files'] = pins
            identity['data_sha256'] = {k:v['sha256'] for k,v in pins.items()}
            c.plan['base_config']['exchange']['pair_whitelist'] = [identity['pair']]
        c.plan['recipe_identity'].update(timerange=timerange)
        c.plan['recipe_identity']['model_recipe']['identifier']='qf_1m_0123456789abcdef'
        c.write(c.plan_path,c.plan);c.spec['inputs']['plan']=c.pin(c.plan_path)
        origin=c.register(running=False)
        binding=dict(kind=F.OFFLINE_BATCH_KIND,registration_record_id=origin['record_id'],
                     recipe_key=N.recipe_key(c.spec))
        latest=F.append_trial(c.root,c.name,dict(binding,state='RUNNING'),correction_of=origin['record_id'])
        modeldir=c.root/'records'/c.name/'native_history/user_data/models/qf_1m_0123456789abcdef'
        predictions=modeldir/'backtesting_predictions';predictions.mkdir(parents=True)
        files={}
        start,end = (datetime.strptime(value,'%Y%m%d').replace(tzinfo=timezone.utc)
                     for value in timerange.split('-'))
        for day in range((end-start).days):
            stamp = str(int(start.timestamp()) + day * 86400)
            name = 'cb_'+coin.lower()+'_'+stamp
            p=predictions/(name+'_prediction.feather');p.write_bytes(b'TEST PIN ONLY '+stamp.encode())
            files[p.name]=c.pin(p,path=False)
            p=modeldir/('sub-train-'+coin+'_'+stamp)/(name+'_metadata.json');c.write(p,{'TEST':stamp})
        if linked_artifact:
            leaf = next(predictions.glob('*.feather'))
            parked = leaf.with_suffix('.original')
            leaf.rename(parked)
            leaf.symlink_to(parked)
        stage = c.root/'records'/c.name/'native_history'
        stderr = stage/'test_child.stderr'
        stderr.write_text('')
        context = dict(root=c.root, stage=stage, userdir=stage/'user_data', spec=c.spec,
                       plan=c.plan, freqai=True, cache_pins=[], request=dict(
                           argv=[], engine={'fixture':True}, binding={'execution_config_sha256':'a'*64}))
        output = N._output(context, dict(exit_code=0, timed_out=False, resource_stop=None,
                                         artifacts=[], stderr_path=str(stderr)))
        if cache_pin is not None:
            output['prediction_files_sha256'] = cache_pin
        result=F.append_trial(c.root,c.name,dict(binding,state='RESULT',
            output=output),correction_of=latest['record_id'])
        F.append_trial(c.root,c.name,dict(binding,state='DECIDED',result_record_id=result['record_id'],
            decision={}),correction_of=result['record_id'])
        parent=c.name;c.name='TEST_CACHE_CHILD';c.plan=deepcopy(c.plan)
        c.plan['recipe_identity']['threshold_multiple'] = 2
        if coin == 'BTC' and timerange == '20250101-20260101':
            c.plan['recipe_identity']['residual_calibration'] = dict(
                method='MATURED_ERROR_MEAN',lookback_minutes=10080,min_completed=1440)
        c.plan['prediction_cache']=dict(experiment_id=parent,result_record_id=result['record_id'],files=files)
        name='producer/freqai/QFCachedPredictionReader.py';c.plan['source_files'][name]=c.pin(c.root/name,path=False)
        c.plan_path=c.root/'records/input/cached-plan.json';c.write(c.plan_path,c.plan)
        c.spec=dict(c.spec,inputs={'plan':c.pin(c.plan_path)})
        return predictions

    def test_cache_requires_each_day_of_the_exact_short_window(self):
        c = self.case
        directory = self.cached_case('ETH', timerange='20260201-20260215')
        pins, metadata = N._prediction_cache(c.root, c.plan)
        self.assertEqual((len(pins), len(metadata)), (14, 14))
        first = sorted(directory.glob('*.feather'))[0]
        first.rename(directory/'cb_eth_1771113600_prediction.feather')
        with self.assertRaisesRegex(ValueError, 'historical_cache_window_required'):
            N._prediction_cache(c.root, c.plan)

    def test_new_btc_window_does_not_inherit_the_legacy_unbound_cache(self):
        c = self.case
        self.cached_case('BTC', cache_pin='f'*64, timerange='20260201-20260215')
        with self.assertRaisesRegex(ValueError, 'historical_cache_parent_predictions'):
            N._prediction_cache(c.root,c.plan)

    def test_cache_parent_identity_private_metadata_and_original_child_completion(self):
        c=self.case;predictions=self.cached_case();before={p.name:p.read_bytes()for p in predictions.iterdir()}
        c.register();pointer=N.prepare(c.root,c.name,c.spec)
        request=json.loads(Path(pointer['request']['path']).read_bytes())
        cfg=json.loads(Path(pointer['request']['path']).with_name('config.json').read_bytes())
        self.assertEqual(cfg['user_data_dir'],str(Path(pointer['request']['path']).parent/'user_data'))
        self.assertEqual(cfg['freqai']['identifier'],'qf_1m_0123456789abcdef')
        self.assertNotEqual(cfg['freqai']['identifier'],F.render()['freqai']['identifier'])
        self.assertEqual(request['argv'][request['argv'].index('--freqaimodel')+1],'QFCachedPredictionReader')
        self.assertIn('residual_calibration',cfg['qf_freqai_historical'])
        transient=N.host_read_view(c.root)
        self.assertEqual(transient['_prediction_cache_mount']['parent_experiment_id'],'TEST_CACHE_PARENT')
        self.assertEqual(N.read_host_request(c.root),pointer)
        self.assertNotIn('_prediction_cache_mount',pointer)
        # The parent sees only the empty target. Docker's child-only RO submount
        # is a separate tested boundary, not faked as present in this unit test.
        target=Path(cfg['user_data_dir'])/'models'/cfg['freqai']['identifier']/'backtesting_predictions'
        self.assertEqual(list(target.iterdir()),[])
        self.assertEqual(c.child(pointer),0)
        N.host_complete(c.root,pointer['request']['sha256'],c.host_exit(pointer))
        output=N.collect(c.root,pointer)
        self.assertEqual((output['fits'],output['persisted_model_checkpoints'],output['reused_prediction_files']),(0,0,365))
        self.assertEqual(output['prediction_cache_source']['parent_experiment_id'],'TEST_CACHE_PARENT')
        self.assertEqual({p.name:p.read_bytes()for p in predictions.iterdir()},before)
        self.assertEqual(F.run_registered_batch(c.root,[c.name])['experiments'][0]['state'],'DECIDED')

    def check_pair_cache(self, coin):
        c = self.case
        directory = self.cached_case(coin)
        c.register()
        pointer = N.prepare(c.root, c.name, c.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        config = json.loads(Path(pointer['request']['path']).with_name('config.json').read_bytes())
        self.assertEqual(config['exchange']['pair_whitelist'], [coin + '/USDT:USDT'])
        self.assertEqual(config['freqaimodel'], 'QFCachedPredictionReader')
        self.assertEqual(request['binding']['prediction_cache']['parent_result_record_id'],
                         c.plan['prediction_cache']['result_record_id'])
        self.assertEqual(N._prediction_files_sha256(directory.parent, coin, c.plan['recipe_identity']['timerange']),
                         F.digest(c.plan['prediction_cache']['files']))
        self.assertEqual(c.child(pointer), 0)
        N.host_complete(c.root, pointer['request']['sha256'], c.host_exit(pointer))
        result = N.collect(c.root, pointer)
        self.assertEqual((result['fits'], result['reused_prediction_files']), (0, 365))
        self.assertEqual(F.run_registered_batch(c.root, [c.name])['experiments'][0]['state'], 'DECIDED')

    def test_unusable_optional_cache_keeps_parent_decision_and_refuses_reuse(self):
        c = self.case
        self.cached_case('ETH', linked_artifact=True)
        parent = F._offline_records(c.root, ['TEST_CACHE_PARENT'])[0]['TEST_CACHE_PARENT']
        self.assertEqual(parent['latest']['result']['state'], 'DECIDED')
        output = parent['result']['result']['output']
        self.assertIsNone(output['prediction_files_sha256'])
        self.assertEqual(output['prediction_cache_unavailable'], 'historical_host_regular_path')
        with self.assertRaisesRegex(ValueError, 'historical_cache_parent_predictions'):
            N._prediction_cache(c.root, c.plan)

    def test_eth_uses_eth_frozen_cache_and_parent_result(self):
        self.check_pair_cache('ETH')

    def test_sol_uses_sol_frozen_cache_and_parent_result(self):
        self.check_pair_cache('SOL')

    def test_non_btc_cache_requires_original_result_digest_and_unchanged_cost(self):
        c = self.case
        self.cached_case('ETH', cache_pin='f'*64)
        with self.assertRaisesRegex(ValueError, 'historical_cache_parent_predictions'):
            N._prediction_cache(c.root, c.plan)
        for key, changed in [('fee_per_side', .002), ('timerange', '20240101-20250101'),
                             ('pair', 'SOL/USDT:USDT'), ('model_recipe', {'identifier':'wrong-model'}),
                             ('holding_mode', 'opposite_or_time')]:
            plan = deepcopy(c.plan)
            plan['recipe_identity'][key] = changed
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'historical_cache_recipe_changed'):
                N._prediction_cache(c.root, plan)

        changed = deepcopy(c.plan)
        changed['base_config']['tradable_balance_ratio'] = .95
        with self.assertRaisesRegex(ValueError, 'historical_cache_inputs_changed'):
            N._prediction_cache(c.root, changed)
        changed = deepcopy(c.plan)
        changed['source_files']['producer/freqai_historical_strategy.py']['sha256'] = 'f'*64
        with self.assertRaisesRegex(ValueError, 'historical_cache_sources_changed'):
            N._prediction_cache(c.root, changed)

    def test_prediction_archive_with_one_wrong_day_or_coin_cannot_bind_future_result(self):
        c = self.case
        directory = self.cached_case('ETH')
        original = next(directory.iterdir())
        for bad in ['cb_btc_1735689600_prediction.feather', 'cb_eth_0_prediction.feather']:
            changed = directory/bad
            original.rename(changed)
            self.assertIsNone(N._prediction_files_sha256(directory.parent, 'ETH',
                                                       c.plan['recipe_identity']['timerange']))
            changed.rename(original)

    def test_cache_mutation_is_rejected_before_new_stage(self):
        c=self.case;predictions=self.cached_case();c.register()
        next(predictions.iterdir()).write_bytes(b'CHANGED')
        with self.assertRaisesRegex(ValueError,'historical_input_changed'):
            N.prepare(c.root,c.name,c.spec)
        self.assertFalse((c.root/'records'/c.name/'native_history').exists())

    def verification_case(self):
        self.cached_case();c=self.case
        parent=F._offline_records(c.root,['TEST_CACHE_PARENT'])[0]['TEST_CACHE_PARENT']
        pin=parent['origin']['result']['spec']['inputs']['plan']
        c.plan['recipe_identity']=deepcopy(json.loads(Path(pin['path']).read_bytes())['recipe_identity'])
        c.plan.update(counts_as_new_hypothesis=False,verification=dict(
            kind='FROZEN_CACHE_BASELINE_REPRODUCTION',parent_plan=pin,
            parent_experiment_id='TEST_CACHE_PARENT',parent_result_record_id=parent['result']['record_id']))
        self.repin_verification()
        return parent

    def repin_verification(self):
        c=self.case;c.write(c.plan_path,c.plan);c.spec['inputs']['plan']=c.pin(c.plan_path)

    def test_reproduction_consumes_original_journal_and_reports_no_new_hypothesis(self):
        self.verification_case();c=self.case;c.register()
        pointer=N.prepare(c.root,c.name,c.spec)
        self.assertEqual(c.child(pointer),0)
        N.host_complete(c.root,pointer['request']['sha256'],c.host_exit(pointer))
        output=N.collect(c.root,pointer)
        self.assertIs(output['counts_as_new_hypothesis'],False)
        self.assertEqual(output['verification'],c.plan['verification'])
        self.assertEqual((output['fits'],output['reused_prediction_files']),(0,365))
        result=F.run_registered_batch(c.root,[c.name])
        self.assertEqual(result['experiments'][0]['state'],'DECIDED')
        rows=F._offline_records(c.root,[c.name])[0][c.name]
        self.assertFalse(rows['latest']['result']['decision']['ranking_eligible'])

    def test_reproduction_names_locations_and_ignored_notes_cannot_defeat_dedup(self):
        self.verification_case();c=self.case;key=N.recipe_key(c.spec)
        c.register(running=False);c.name='TEST_RENAMED';c.plan_path=c.root/'records/input/renamed.json'
        c.plan['ignored_note']='a different timestamp';self.repin_verification()
        c.spec['hypothesis']='different prose'
        self.assertEqual(N.recipe_key(c.spec),key)
        journal=c.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes()
        with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):
            c.register(running=False)
        self.assertEqual(journal.read_bytes(),before)

    def test_corrected_execution_wiring_is_verification_not_a_new_scientific_trial(self):
        parent=self.verification_case();c=self.case;key=N.recipe_key(c.spec)
        c.plan['public_cache_dir']=str(c.root/'corrected-public-cache');self.repin_verification()
        self.assertNotEqual(N.recipe_key(c.spec),key)
        c.plan.pop('verification');self.repin_verification()
        # A flag by itself is not permission to repeat a scientific recipe.
        self.assertEqual(N.recipe_key(c.spec),N.recipe_key(parent['origin']['result']['spec']))
        journal=c.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes()
        with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):
            c.register(running=False)
        self.assertEqual(journal.read_bytes(),before)

    def test_reproduction_key_uses_only_effective_base_config(self):
        self.verification_case();c=self.case;key=N.recipe_key(c.spec)
        c.plan['recipe_identity']['mechanism_sha256']='f'*64
        c.plan['base_config'].update(bot_name='ignored-name',user_data_dir='/ignored/userdir',
            datadir='/ignored/base-datadir',available_capital=3000,stake_amount=25,
            dry_run_wallet=3000,max_open_trades=7,fee=.0014)
        c.plan['base_config']['exchange']['pair_whitelist']=['ETH/USDT:USDT']
        self.repin_verification();self.assertEqual(N.recipe_key(c.spec),key)
        c.plan['base_config']['tradable_balance_ratio']=.95
        self.repin_verification();self.assertNotEqual(N.recipe_key(c.spec),key)

    def test_changed_science_or_new_trial_claim_is_not_engineering_reproduction(self):
        self.verification_case();c=self.case;original=deepcopy(c.plan)
        for key,value,error in (('threshold_multiple',2,'recipe_changed'),
                ('residual_calibration',dict(method='MATURED_ERROR_MEAN',lookback_minutes=10080,min_completed=1440),'recipe_changed')):
            c.plan=deepcopy(original);c.plan['recipe_identity'][key]=value;self.repin_verification()
            with self.assertRaisesRegex(ValueError,error):N.recipe_key(c.spec)
        c.plan=deepcopy(original);c.plan['counts_as_new_hypothesis']=True;self.repin_verification()
        with self.assertRaisesRegex(ValueError,'verification_binding'):N.recipe_key(c.spec)

    def test_reproduction_cannot_substitute_a_different_parent_plan(self):
        self.verification_case();c=self.case
        original=Path(c.plan['verification']['parent_plan']['path'])
        duplicate=c.root/'records/input/duplicate-parent.json';duplicate.write_bytes(original.read_bytes())
        c.plan['verification']['parent_plan']=c.pin(duplicate);self.repin_verification();c.register()
        with self.assertRaisesRegex(ValueError,'verification_parent_plan_changed'):
            N.prepare(c.root,c.name,c.spec)
        self.assertFalse((c.root/'records'/c.name/'native_history').exists())

    def test_fresh_model_runs_same_journal_resource_admission_and_no_second_execution(self):
        self.case.test_native_resource_wait_precedes_claim_and_same_registration_can_run()
        self.assertEqual(F.run_registered_batch(self.case.root,[self.case.name])['fits'],0)

    def test_confirmed_model_exit_recovers_without_execute_or_reclaim(self):
        self.case.test_original_selector_recovers_confirmed_running_without_execute_or_new_child()

    def test_unknown_model_running_is_not_reclaimed(self):
        self.case.test_original_selector_never_selects_or_reruns_unknown_running()

    def test_model_nonzero_is_failed_only_after_same_host_exit(self):
        self.case.test_nonzero_runner_is_failed_only_after_original_host_exit()

    def test_model_and_runner_paths_are_bound_to_this_stage_and_vendor_precedes_deps(self):
        c=self.case;c.register();pointer=N.prepare(c.root,c.name,c.spec)
        request=json.loads(Path(pointer['request']['path']).read_bytes());args=request['argv']
        self.assertEqual(args[args.index('--freqaimodel')+1],'QFMultiTargetRegressor')
        self.assertEqual(args[args.index('--freqaimodel-path')+1],str(c.root/'producer/freqai'))
        config=json.loads(Path(pointer['request']['path']).with_name('config.json').read_bytes())
        self.assertEqual(config['freqai'],F.render()['freqai'])
        self.assertEqual(config['user_data_dir'],str(Path(pointer['request']['path']).parent/'user_data'))
        self.assertEqual(config['fee'],.0007)
        def inspect_paths(*args):
            paths=os.environ['PYTHONPATH'].split(os.pathsep)
            self.assertLess(paths.index('/freqtrade'),paths.index(str(N.FREQAI_DEPS)))
            self.assertLess(paths.index('/home/ftuser/.local/lib/python3.14/site-packages'),paths.index(str(N.FREQAI_DEPS)))
            return dict(exit_code=0,timed_out=False,resource_stop=None)
        with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}),patch.object(Core,'run_freqtrade',side_effect=inspect_paths):
            self.assertEqual(N.run_request(c.root,pointer['request']['path'],pointer['request']['sha256']),0)

    def test_malformed_model_cache_fails_without_stage_or_pointer(self):
        c=self.case;c.plan['prediction_cache']={};c.write(c.plan_path,c.plan)
        name='producer/freqai/QFCachedPredictionReader.py'
        c.plan['source_files'][name]=c.pin(c.root/name,path=False)
        c.write(c.plan_path,c.plan)
        c.spec['inputs']['plan']=c.pin(c.plan_path);c.register(running=False)
        selected=F.next_registered_evaluation(c.root,observations=[])
        self.assertEqual(selected['state'],'READY')
        self.assertEqual(F.run_registered_batch(c.root,[c.name])['experiments'][0]['state'],'FAILED')
        self.assertFalse((c.root/'records'/c.name/'native_history').exists())
        self.assertNotIn(N.HOST_POINTER,F._core_supply(c.root).state_locked(c.root))

    def test_changed_model_recipe_cannot_spawn(self):
        c=self.case;c.plan['recipe_identity']['model_recipe']['model_training_parameters']['alpha']=2
        c.write(c.plan_path,c.plan);c.spec['inputs']['plan']=c.pin(c.plan_path);c.register()
        with self.assertRaisesRegex(ValueError,'historical_model_recipe'):
            N.prepare(c.root,c.name,c.spec)
        self.assertFalse((c.root/'records'/c.name/'native_history').exists())


if __name__=='__main__':unittest.main()
