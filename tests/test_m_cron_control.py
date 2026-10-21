"""Local wrapper/control and real pipe tests, no original business entry.

State tests use explicit UID/protection/preflight/child-output fixtures on a
new TemporaryDirectory. Real pipe tests use tiny newly owned local processes.
"""
from pathlib import Path
import builtins
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import symtable
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

D=Path(__file__).resolve().parents[1]
_ci_values=__import__('runpy').run_path(str(Path(__file__).resolve().parents[1]/'tests/source_fixtures/owned_v2/gen13_m/synthetic_support.py'))
class _Support:
 def __getattr__(self,k):return _ci_values[k]
_ci=_Support()

P=D/'tools/root_ops/original_cron/R4/Main_original_cron_budgeted_bridge_R2.Source.py'
spec=importlib.util.spec_from_file_location('original_cron_wrapper_test',P)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
BUDGET=D.parent.parent/'Main-k-published-unmaterialized-recovery-decision-formal-20261021-r1/MAIN_K_PUBLISHED_RECOVERY_FINITE_MEASUREMENT_BUDGET_R3.json'


class ContractsAndPipes(unittest.TestCase):
    def test_synthetic_budget_contract_five_sources_limits_and_fixed19args(self):
        b=_ci.budget();m.validate_budget(b)
        self.assertEqual(len(m.fixed_argv()),19)
        self.assertNotIn('--source-check',m.fixed_argv());self.assertNotIn('--operation',m.fixed_argv())
        for name in m.SOURCE_REFS:
            bad=copy.deepcopy(b);bad['source_refs'][name]['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'EXACT_MAIN_BUSINESS_BUDGET'):m.validate_budget(bad)
        bad=copy.deepcopy(b);bad['limits']['cumulative_reserved_executions']=5
        with self.assertRaises(ValueError):m.validate_budget(bad)
        bad=copy.deepcopy(b);bad['Root_child']['wall_seconds']=91
        with self.assertRaises(ValueError):m.validate_budget(bad)

    def test_complete_real_stdlib_global_namespace(self):
        table=symtable.symtable(P.read_text(),str(P),'exec')
        bound={s.get_name()for s in table.get_symbols()if s.is_assigned()or s.is_imported()}
        refs=set()
        def walk(t):
            refs.update(s.get_name()for s in t.get_symbols()if s.is_global()and s.is_referenced())
            for child in t.get_children():walk(child)
        walk(table)
        self.assertEqual(refs-bound-set(dir(builtins))-{'__file__','__name__'},set())

    def test_result_exact_wait_commit_and_wrong_output(self):
        wait={'status':'WAIT_CURRENT_QUALIFIED_SCOPE_OR_POLICY','reason':'CURRENT_SCOPE_UNAVAILABLE','task_write':False}
        self.assertEqual(m.original_result(json.dumps(wait)),wait)
        commit={'status':'ORIGINAL_CANONICAL_TASK_INGESTED_NOT_CLAIMED_OR_CONSUMED',
            'task_write':True,'task_id':'fixed-1','research_consumed':False,
            'evidence_path':'original/evidence','canonical_transaction':{'commit_seq':1}}
        self.assertEqual(m.original_result(json.dumps(commit)),commit)
        for bad in [dict(commit,research_consumed=True),dict(wait,task_write=True),{'status':'RESEARCH_SUCCESS'},dict(wait,command='x')]:
            with self.assertRaises(ValueError):m.original_result(json.dumps(bad))

    def test_real_two_stream_child_and_owned_overflow_timeout(self):
        with tempfile.TemporaryDirectory()as temp,patch.object(m,'ROOT',Path(temp)):
            r=m._r9_spawn_bounded([sys.executable,'-I','-B','-S','-c',"import sys;print('ok');sys.stderr.write('err')"],lambda:None)
        self.assertEqual((r['stdout'],r['stderr'],r['returncode']),(b'ok\n',b'err',0))
        for stream,cap in [('stdout',32768),('stderr',16384)]:
            p=subprocess.Popen([sys.executable,'-I','-B','-S','-c',
                "import sys,time;sys.%s.write('x'*%s);sys.%s.flush();time.sleep(2)"%(stream,cap+1,stream)],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
            r=m._r9_bounded_child(p,time.monotonic()+2)
            self.assertEqual(r['status'],'CHILD_'+stream.upper()+'_LIMIT');self.assertEqual(len(r[stream]),cap)
        p=subprocess.Popen([sys.executable,'-I','-B','-S','-c','import time;time.sleep(2)'],
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        self.assertEqual(m._r9_bounded_child(p,time.monotonic()+.1)['status'],'CHILD_WALL_LIMIT')


class PrivateState(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name).resolve()
        (self.root/Path(m.PRIVATE_REL).parent).mkdir(parents=True)
        self.calls=0;self.events=[];self.rc=0
        self.value={'status':'WAIT_CURRENT_QUALIFIED_SCOPE_OR_POLICY','reason':'CURRENT_SCOPE_UNAVAILABLE','task_write':False}
        def protected(relative,directory=False):
            p=self.root/relative
            if not p.exists():raise FileNotFoundError(p)
            return p
        original_fstat=os.fstat
        def fstat(fd):
            s=original_fstat(fd);fields={n:getattr(s,n)for n in dir(s)if n.startswith('st_')};fields['st_uid']=0
            return types.SimpleNamespace(**fields)
        def spawn(args,limits):
            self.calls+=1;self.assertEqual(args,m.fixed_argv())
            return {'status':'CHILD_RETURNED','returncode':self.rc,'stdout':json.dumps(self.value).encode()if self.rc==0 else b'',
                    'stderr':b''if self.rc==0 else b'unknown local fixture','owned_pid':99999,'terminated_own_session':False}
        for name,value in [('ROOT',self.root),('protected_path',protected),('preflight',lambda:{'explicit_fixture':True}),('current_registry_readiness',lambda:{'ready':True,'status':'explicit_readiness_fixture_not_authority'}),('_r9_spawn_bounded',spawn)]:
            p=patch.object(m,name,value);p.start();self.addCleanup(p.stop)
        for p in [patch.object(os,'geteuid',return_value=0),patch.object(os,'fstat',side_effect=fstat),patch.object(sys,'argv',[str(P)])]:
            p.start();self.addCleanup(p.stop)
    def call(self):
        with contextlib.redirect_stdout(io.StringIO()):return m.main()
    def test_known_scope_wait_allows_next_original_cron_read(self):
        self.assertEqual(self.call(),0);self.assertEqual(self.call(),0);self.assertEqual(self.calls,2)
        self.assertTrue((self.root/m.PRIVATE_REL/'attempt-00000001/INTENT.json').is_file())
        self.assertTrue((self.root/m.PRIVATE_REL/'attempt-00000002/RESULT.json').is_file())
    def test_unknown_blocks_next_child_and_preserves_partial_stream(self):
        self.rc=1
        self.assertEqual(self.call(),2);self.assertEqual(self.call(),2);self.assertEqual(self.calls,1)
        self.assertEqual((self.root/m.PRIVATE_REL/'attempt-00000001/stderr.private').read_bytes(),b'unknown local fixture')
    def test_post_child_persistence_interruption_latches_status_first(self):
        original=m.persist
        def failing(event,name,raw):
            if name=='stdout.private':raise OSError('local after-child output custody failure')
            return original(event,name,raw)
        with patch.object(m,'persist',failing):
            with self.assertRaises(OSError):self.call()
        self.assertEqual(self.call(),2);self.assertEqual(self.calls,1)
    def test_single_reported_commit_never_marked_consumption(self):
        self.value={'status':'ORIGINAL_CANONICAL_TASK_INGESTED_NOT_CLAIMED_OR_CONSUMED',
            'task_write':True,'task_id':'fixed-1','research_consumed':False,'evidence_path':'original',
            'canonical_transaction':{'commit_seq':1}}
        self.assertEqual(self.call(),0)
        result=json.loads((self.root/m.PRIVATE_REL/'attempt-00000001/RESULT.json').read_bytes())
        self.assertTrue(result['task_write']);self.assertFalse(result['research_consumed'])
    def test_unknown_json_latches_and_extra_cli_rejected(self):
        self.value={'status':'UNKNOWN'};self.assertEqual(self.call(),2);self.assertEqual(self.call(),2)
        self.assertEqual(self.calls,1)
        with patch.object(sys,'argv',[str(P),'--command','anything']):
            with self.assertRaises(ValueError):self.call()


if __name__=='__main__':unittest.main(verbosity=2)
