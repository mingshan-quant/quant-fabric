"""Original NR evaluator and native dispatch; synthetic inputs, no venue or keys."""
from collections import Counter
import copy
import gc
from contextlib import ExitStack
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tracemalloc
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer')]
from producer import freqai_research as F,runtime_context_v1 as R
from tests import test_freqai_research as fixtures
import supply_core as S
import loop as L
import consume_feedback as Feedback
import result_delivery as Delivery


class NativeNR(unittest.TestCase):
    def setUp(self):
        fixture=fixtures.OfflineBatch();fixture.setUp();self.addCleanup(fixture.doCleanups)
        self.fixture=fixture;self.root=fixture.root
        self.observations=[]

    def register(self,name,pair='ETH/USDT:USDT',**changes):
        spec=self.fixture.spec(pair);spec.update(changes)
        return self.fixture.register(name,spec)

    def native(self,*,pause=False,guard=True,jobs=None):
        # Native policy/legacy state are an inert entry fixture. NR evaluation,
        # journal, locks and RESULT/DECIDED below are the real implementation.
        with ExitStack()as stack:
            for target,key,value in ((R,'native_policy',None),(S,'jobs',jobs or []),
                    (Feedback,'advance_bar_replay',None),(S,'state_locked',{}),
                    (R,'local_pointer',None),(S,'control',{'pause_new':pause}),
                    (L,'guardrails',{'ok':guard}),(Delivery,'_capacity',False)):
                stack.enter_context(patch.object(target,key,return_value=value))
            stack.enter_context(patch.object(S,'observe',side_effect=lambda root,**fields:self.observations.append(fields)))
            stack.enter_context(patch.object(S,'observe_changed',side_effect=lambda root,**fields:self.observations.append(fields)))
            return L.native_iteration(self.root,python=sys.executable)

    def test_portable_installation_without_repository_core_uses_same_original_module(self):
        installed=self.root/'installed';producer=installed/'producer';producer.mkdir(parents=True)
        shutil.copyfile(ROOT/'producer/freqai_research.py',producer/'freqai_research.py')
        shutil.copyfile(ROOT/'core/producer/supply_core.py',producer/'supply_core.py')
        script='''import sys,json
from pathlib import Path
sys.path[:0]=[sys.argv[1],str(Path(sys.argv[1])/'producer')]
from producer import freqai_research as f
import supply_core as s
assert f._core_supply()is s
r=f.append_trial(Path(sys.argv[2]),'portable',{'state':'TEST_ONLY'})
assert 'core'not in sys.modules
print(json.dumps({'state':r['result']['state'],'same_module':True,'core_package_required':False}))
'''
        data=self.root/'portable-data';data.mkdir()
        result=subprocess.run([sys.executable,'-I','-B','-c',script,str(installed),str(data)],
            cwd=installed,capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),dict(state='TEST_ONLY',same_module=True,core_package_required=False))

    def test_native_dispatch_runs_two_registered_evaluations_then_keeps_original_history(self):
        self.register('eth');self.register('sol','SOL/USDT:USDT')
        self.assertEqual(self.native(),'PROGRESS')
        first=self.fixture.rows();self.assertEqual(first[-1]['result']['state'],'DECIDED')
        parent=first[-1]['record_id'];self.assertEqual(self.native(),'PROGRESS')
        rows=self.fixture.rows();started=[r for r in rows if r['experiment_id']=='sol'and r['result']['state']=='RUNNING']
        self.assertEqual(started[0]['result']['parent_decision_record_id'],parent)
        self.assertEqual(rows[-1]['result']['state'],'DECIDED')
        for state in ('RUNNING','RESULT','DECIDED'):
            row=next(r['result']for r in rows if r['experiment_id']=='eth'and r['result']['state']==state)
            self.assertGreater(row['executor_pid'],0)
            stamp=row[{'RUNNING':'started_at','RESULT':'completed_at','DECIDED':'decided_at'}[state]]
            self.assertIsNotNone(datetime.fromisoformat(stamp.replace('Z','+00:00')).tzinfo)
        self.assertIsNone(F.next_registered_evaluation(self.root))
        self.assertEqual(rows[:len(first)],first)
        self.assertTrue(all(r['result']['decision']['economic_qualification']=='NOT_GRANTED'
            for r in rows if r['result']['state']=='DECIDED'))

    def test_future_labels_source_mismatch_and_bad_registration_do_not_hide_ready_work(self):
        self.register('future',ready_at='2099-01-01T00:00:00Z')
        self.register('old-source','BNB/USDT:USDT',source_sha256='0'*64)
        fixtures.legacy_offline_ready(self.root, 'bad', {})
        self.register('ready','SOL/USDT:USDT')
        notes=[];selected=F.next_registered_evaluation(self.root,observations=notes)
        self.assertEqual(selected['experiment_id'],'ready')
        self.assertEqual({r['state']for r in notes},{'WAIT_MATURITY','INSPECT_SOURCE_CHANGED','INSPECT'})
        self.assertEqual(self.native(),'PROGRESS')
        self.assertEqual(self.fixture.rows()[-1]['experiment_id'],'ready')

    def test_more_than_eight_origins_do_not_hide_pending_after_completed_first_page(self):
        for i in range(9):self.register('e'+str(i),'COIN'+str(i)+'/USDT:USDT')
        report=F.run_registered_batch(self.root,['e'+str(i)for i in range(8)])
        self.assertTrue(all(r['state']=='DECIDED'for r in report['experiments']))
        with patch.object(S, 'journal_rows', wraps=S.journal_rows) as rows:
            self.assertEqual(F.next_registered_evaluation(self.root)['experiment_id'],'e8')
        self.assertEqual(rows.call_count, 2)
        self.assertEqual(self.native(),'PROGRESS')
        self.assertIsNone(F.next_registered_evaluation(self.root))

    def test_duplicate_snapshot_filters_unrelated_checks_but_retains_full_alias_counts(self):
        self.register('original')
        F.run_registered_batch(self.root, ['original'])
        parent = self.fixture.rows()[-1]['record_id']
        fixtures.legacy_offline_ready(self.root, 'alias', self.fixture.spec())
        self.register('independent', 'SOL/USDT:USDT')
        journal = self.root / 'records/qfthin_research.jsonl'
        unrelated = dict(classification='OTHER', experiment_id='unrelated', result={'state': 'OTHER'})
        with journal.open('ab') as stream:
            stream.write(S.canonical(unrelated) + b'\n')
        with patch.object(F, '_offline_registration_key', wraps=F._offline_registration_key) as checks:
            first = F.next_registered_evaluation(self.root)
        self.assertEqual(first['experiment_id'], 'independent')
        self.assertEqual(first['parent_decision_record_id'], parent)
        self.assertNotIn('unrelated', [call.args[0]['experiment_id'] for call in checks.call_args_list])

        with journal.open('ab') as stream:
            stream.write(S.canonical(dict(unrelated, experiment_id='alias')) + b'\n')
        notes = []
        latest = F.next_registered_evaluation(self.root, observations=notes)
        self.assertEqual(latest['experiment_id'], 'independent')
        self.assertNotIn('parent_decision_record_id', latest)
        self.assertIn(dict(experiment_id='original', state='INSPECT', reason='offline_recipe_already_registered'), notes)

    def test_append_after_selector_snapshot_still_blocks_duplicate_ready_claim(self):
        original = self.register('ready')
        alias = dict(classification='FREQAI_EXPERIMENT', experiment_id='unexpected-alias',
                     result=original['result'])
        alias['record_id'] = F.digest(alias)
        journal = self.root / 'records/qfthin_research.jsonl'
        original_key = F._offline_spec_key
        changed = False

        def append_after_capture(spec):
            nonlocal changed
            # With only READY present, the first key lookup is after the
            # selected ID's snapshot read and before its duplicate scan.
            if not changed:
                with journal.open('ab') as stream:
                    stream.write(S.canonical(alias) + b'\n')
                changed = True
            return original_key(spec)

        notes = []
        with patch.object(F, '_offline_spec_key', side_effect=append_after_capture):
            self.assertIsNone(F.next_registered_evaluation(self.root, observations=notes))
        self.assertTrue(changed)
        self.assertEqual(notes[0]['reason'], 'offline_recipe_already_registered')

    def test_unidentified_previous_decision_does_not_hide_independent_ready_work(self):
        self.register('ready')
        journal = self.root / 'records/qfthin_research.jsonl'
        with journal.open('ab') as stream:
            stream.write(S.canonical(dict(classification='FREQAI_EXPERIMENT_CORRECTION',
                result=dict(kind=F.OFFLINE_BATCH_KIND, state='DECIDED'))) + b'\n')

        notes = []
        selected = F.next_registered_evaluation(self.root, observations=notes)
        self.assertEqual(selected['experiment_id'], 'ready')
        self.assertNotIn('parent_decision_record_id', selected)
        self.assertIn(dict(experiment_id=None, state='INSPECT', reason='offline_parent_decision_identity'), notes)

    def test_selector_can_see_a_registration_appended_during_nested_validation(self):
        for i in range(8):
            self.register(f'future{i}', f'COIN{i}/USDT:USDT', ready_at='2099-01-01T00:00:00Z')
        arrived = dict(classification='FREQAI_EXPERIMENT', experiment_id='arrived',
                       result=dict(kind=F.OFFLINE_BATCH_KIND, state='READY',
                                   spec=self.fixture.spec('SOL/USDT:USDT')))
        arrived['record_id'] = F.digest(arrived)
        journal = self.root / 'records/qfthin_research.jsonl'
        original_key = F._offline_spec_key
        appended = False

        def append_after_first_page_read(spec):
            nonlocal appended
            if not appended:
                with journal.open('ab') as stream:
                    stream.write(S.canonical(arrived) + b'\n')
                appended = True
            return original_key(spec)

        with patch.object(F, '_offline_spec_key', side_effect=append_after_first_page_read):
            selected = F.next_registered_evaluation(self.root)
        self.assertEqual(selected['registration_record_id'], arrived['record_id'])

    def test_selector_releases_the_bounded_parse_cache_without_waiting_for_gc(self):
        for i in range(17):
            self.register(f'future{i}', f'COIN{i}/USDT:USDT', ready_at='2099-01-01T00:00:00Z')
        journal = self.root / 'records/qfthin_research.jsonl'
        with journal.open('ab') as stream:
            block = 'x' * 131072
            for i in range(320):
                stream.write(S.canonical({'filler': i, 'block': block}) + b'\n')
        counts = Counter()

        def loads(raw):
            row = json.loads(raw)
            if 'filler' in row:
                counts[row['filler']] += 1
            return row

        was_enabled = gc.isenabled()
        gc.collect()
        gc.disable()
        tracemalloc.start()
        try:
            original_memory = tracemalloc.get_traced_memory()[0]
            with patch.object(F, 'json', SimpleNamespace(loads=loads, dumps=json.dumps)):
                notes = []
                self.assertIsNone(F.next_registered_evaluation(self.root, observations=notes))
            retained = tracemalloc.get_traced_memory()[0] - original_memory
        finally:
            tracemalloc.stop()
            if was_enabled:
                gc.enable()
        self.assertEqual(len(notes), 3)
        self.assertTrue(all(row['state'] == 'WAIT_MATURITY' for row in notes))
        self.assertEqual(len(counts), 320)
        self.assertEqual(counts[0], 1)
        self.assertGreater(counts[319], 1)
        self.assertLess(retained, 1024 * 1024)

    def test_shared_research_lock_prevents_any_claim_and_keeps_ready_originals(self):
        self.register('ready');before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        with S.lock(self.root/'state/.core-research.lock',wait=False):
            report=F.run_registered_batch(self.root,['ready'])
        self.assertEqual(report['experiments'][0]['state'],'WAIT_RESEARCH_SLOT')
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)

    def test_pending_hub_result_delivery_does_not_block_mini_only_evaluation(self):
        self.register('ready');item=self.root/'items/10099/result.json';S.atomic(item,{'test':'original completed result'})
        job=dict(status='LOCAL_RESULT_READY',item='10099',param_id='TEST',result_sha256=S.file_hash(item))
        before=item.read_bytes()
        with patch.object(Delivery,'queue',return_value=None):
            self.assertEqual(self.native(jobs=[{}]*96+[job]),'PROGRESS')
        self.assertEqual(item.read_bytes(),before)
        self.assertEqual(self.fixture.rows()[-1]['result']['state'],'DECIDED')

    def test_nested_append_yields_to_waiting_backup_without_reacquiring_its_gate(self):
        # The old fence's timeout/stack is preserved as an isolated counterexample.
        # This positive test also covers the repo's two imports of the same Core.
        script='''import sys,pathlib,subprocess,threading
sys.path[:0]=[sys.argv[1],str(pathlib.Path(sys.argv[1])/'core/producer')]
import supply_core as top
from core.producer import supply_core as namespace
from producer import freqai_research as f
backup="import sys,pathlib,fcntl;p=pathlib.Path(sys.argv[1]);g=(p/'state/.core-snapshot-gate.lock').open('a+b');fcntl.flock(g,fcntl.LOCK_EX);print('GATE',flush=True);s=(p/'state/.core-snapshot.lock').open('a+b');fcntl.flock(s,fcntl.LOCK_EX);print('CAPTURED',flush=True)"
for n,outer in enumerate((top,namespace)):
 r=pathlib.Path(sys.argv[2])/str(n);(r/'state').mkdir(parents=True)
 with outer.snapshot_writes(r):
  p=subprocess.Popen([sys.executable,'-I','-B','-c',backup,str(r)],stdout=subprocess.PIPE,text=True)
  assert p.stdout.readline().strip()=='GATE'
  attempted=threading.Event();entered=threading.Event()
  def another_writer():
   attempted.set()
   with outer.snapshot_writes(r):entered.set()
  thread=threading.Thread(target=another_writer);thread.start()
  assert attempted.wait(1)and not entered.wait(.05)
  assert f._core_supply(r)is outer
  f.append_trial(r,'nested',{'state':'TEST_ONLY'})
  print('APPENDED',flush=True)
 out,_=p.communicate(timeout=2)
 assert p.returncode==0 and out.strip()=='CAPTURED'
 thread.join(2);assert not thread.is_alive()and entered.is_set()
 assert not getattr(outer._snapshot_scopes,'active',set())
print('OK')
'''
        result=subprocess.run([sys.executable,'-I','-B','-c',script,str(ROOT),str(self.root/'nested')],
            capture_output=True,text=True,timeout=8)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.splitlines(),['APPENDED','APPENDED','OK'])

    def test_pause_and_resource_pressure_do_not_claim_new_registered_work(self):
        origin=self.register('ready');before=self.fixture.rows()
        self.assertEqual(self.native(pause=True),'WAIT_PAUSE')
        paused=self.observations[-1]['nr_evaluation']
        self.assertEqual((paused['state'],paused['experiment_id'],paused['registration_record_id']),
                         ('WAIT_PAUSE','ready',origin['record_id']))
        self.assertEqual(self.native(guard=False),'WAIT_RESULT_CAPACITY_POLICY')
        refused=self.observations[-1]['nr_evaluation']
        self.assertEqual((refused['state'],refused['experiment_id'],refused['resource_admission']),
                         ('WAIT_RESOURCE','ready',{'ok':False}))
        self.assertEqual(self.fixture.rows(),before)

    def test_empty_registry_observation_replaces_old_success_without_registering_work(self):
        self.register('ready');self.assertEqual(self.native(),'PROGRESS')
        self.assertEqual(self.observations[-1]['nr_evaluation']['experiments'][0]['state'],'DECIDED')
        before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.assertEqual(self.native(),'WAIT_RESULT_CAPACITY_POLICY')
        self.assertEqual(self.observations[-1]['nr_evaluation'],
                         {'state':'NO_READY_EVALUATION','bounded_observations':[]})
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)

    def test_repeated_empty_observation_clears_success_only_once(self):
        self.register('ready')
        F.run_registered_batch(self.root,['ready'])
        S.observe(self.root,nr_evaluation={'state':'DECIDED'})
        before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        with patch.object(S,'save_state',wraps=S.save_state) as saved:
            L._native_registered_evaluation(self.root)
            L._native_registered_evaluation(self.root)
        self.assertEqual(saved.call_count,1)
        self.assertEqual(S.load(self.root/'state/continuation.json')['nr_evaluation'],
                         {'state':'NO_READY_EVALUATION','bounded_observations':[]})
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)

    def test_durable_result_is_decided_under_pause_without_second_evaluation(self):
        self.register('ready');real=F.append_trial
        def fail_decision(root,name,value,**kw):
            if value.get('state')=='DECIDED':raise OSError('test durable decision interruption')
            return real(root,name,value,**kw)
        with patch.object(F,'append_trial',side_effect=fail_decision),self.assertRaises(OSError):
            F.run_registered_batch(self.root,['ready'])
        self.assertEqual(self.fixture.rows()[-1]['result']['state'],'RESULT')
        with patch.object(F,'_offline_evaluate',side_effect=AssertionError('no duplicate evaluation')):
            self.assertEqual(self.native(pause=True),'PROGRESS')
        self.assertEqual(self.fixture.rows()[-1]['result']['state'],'DECIDED')


if __name__=='__main__':unittest.main()
