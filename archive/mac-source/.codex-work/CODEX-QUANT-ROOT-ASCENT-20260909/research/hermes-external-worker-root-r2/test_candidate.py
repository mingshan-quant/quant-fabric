#!/usr/bin/env python3
"""Offline AST-isolated tests. No native scheduler import or process launch."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Dict, List, Optional
import unittest
from unittest.mock import Mock, patch
from test_root_boundary import HERE, PROCESS_SHA, SCHEDULER_SHA, definitions, safety, source


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.process=source('tools/process_registry.py',PROCESS_SHA)
        self.scheduler=source('cron/scheduler.py',SCHEDULER_SHA)
        self.text=(HERE/'candidate/tools/process_registry.py').read_text()
        self.sched=(HERE/'candidate/cron/scheduler.py').read_text()
        self.run=Mock(return_value=SimpleNamespace(returncode=0,stderr=b''))
        self.legacy=Mock(return_value=True)
        self.ns=definitions(self.text,{'restart_safe_gateway_child_argv','_systemd_scope_argv'},dict(
            List=List,Dict=Dict,Optional=Optional,_IS_LINUX=True,
            _is_supervised_gateway_process=lambda:True,
            os=SimpleNamespace(environ={'INVOCATION_ID':'synthetic'},getpid=lambda:123,
                               getuid=lambda:0,defpath=os.defpath),
            uuid=SimpleNamespace(uuid4=lambda:SimpleNamespace(hex='abcd1234'*4)),
            subprocess=SimpleNamespace(run=self.run,DEVNULL=subprocess.DEVNULL,
                                       TimeoutExpired=subprocess.TimeoutExpired),
            _systemd_run_user_scope_available=self.legacy,
            _build_systemd_scope_argv=lambda cmd,**kw:['legacy-scope',*cmd],
            _worker_memory_max_bytes=lambda:134217728))
        self.f=self.ns['restart_safe_gateway_child_argv']
        self.env={'PATH':'/fixture/bin','XDG_RUNTIME_DIR':'/run/user/0'}
        self.which=patch('shutil.which',return_value='/fixture/bin/systemd-run')
        self.whichmock=self.which.start();self.addCleanup(self.which.stop)

    def launch(self,**kwargs):
        return self.f(['/bin/true'],unit_suffix='offline',env=self.env,cwd='/fixture',**kwargs)

    def test_probe_uses_exact_env_cwd_and_bounded_noop(self):
        argv=self.launch();args,kw=self.run.call_args
        self.assertIs(kw['env'],self.env);self.assertEqual(kw['cwd'],'/fixture')
        self.assertEqual(kw['timeout'],3);self.assertEqual(args[0][-1],'/bin/true')
        self.assertTrue(kw['capture_output']);self.assertEqual(kw['stdin'],subprocess.DEVNULL)
        self.assertEqual(argv[1:4],['--user','--scope','--quiet'])
        self.assertIn('MemoryMax=134217728',argv);self.assertIn('--collect',argv)
        self.legacy.assert_not_called()
        self.whichmock.assert_called_once_with('systemd-run',path='/fixture/bin')

    def test_positive_cache_cannot_mask_dead_child_bus(self):
        self.run.return_value=SimpleNamespace(returncode=1,stderr=b'Failed to create bus connection: No such file or directory')
        with self.assertRaisesRegex(RuntimeError,'user-bus-unreachable'):
            self.launch()
        self.legacy.assert_not_called()

    def test_bus_lifetime_rechecked_each_handoff(self):
        self.launch()
        self.run.return_value=SimpleNamespace(returncode=1,stderr=b'Failed to connect to bus')
        with self.assertRaises(RuntimeError):self.launch()
        self.assertEqual(self.run.call_count,2)

    def test_missing_binary_fails_closed_before_any_probe(self):
        self.whichmock.return_value=None
        with self.assertRaisesRegex(RuntimeError,'not found'):self.launch()
        self.run.assert_not_called()

    def test_timeout_fails_closed_without_retry(self):
        self.run.side_effect=subprocess.TimeoutExpired('SYNTHETIC_SECRET',3)
        with self.assertRaisesRegex(RuntimeError,'did not complete') as caught:self.launch()
        self.assertNotIn('SYNTHETIC_SECRET',str(caught.exception))
        self.assertEqual(self.run.call_count,1)

    def test_oserror_fails_closed_without_details(self):
        self.run.side_effect=OSError('SYNTHETIC_SECRET')
        with self.assertRaises(RuntimeError) as caught:self.launch()
        self.assertNotIn('SYNTHETIC_SECRET',str(caught.exception))

    def test_unknown_stderr_is_not_forwarded(self):
        self.run.return_value=SimpleNamespace(returncode=9,stderr=b'SYNTHETIC_SECRET')
        with self.assertRaisesRegex(RuntimeError,'scope-probe-failed') as caught:self.launch()
        self.assertNotIn('SYNTHETIC_SECRET',str(caught.exception))

    def test_no_env_injection_or_security_scrub_change(self):
        before=dict(self.env);self.launch();self.assertEqual(before,self.env)
        self.assertNotIn('DBUS_SESSION_BUS_ADDRESS',self.env)
        self.assertIn('scrub_secrets=multiplex_active',self.sched)

    def test_legacy_callers_keep_existing_contract(self):
        self.assertEqual(self.f(['/bin/true'],unit_suffix='old'),['legacy-scope','/bin/true'])
        self.legacy.assert_called_once_with();self.run.assert_not_called()

    def test_nonmanaged_path_does_not_probe(self):
        self.ns['_is_supervised_gateway_process']=lambda:False
        self.assertEqual(self.launch(),['/bin/true']);self.run.assert_not_called()

    def test_nonlinux_path_does_not_probe(self):
        self.ns['_IS_LINUX']=False
        self.assertEqual(self.launch(),['/bin/true']);self.run.assert_not_called()

    def test_probe_and_popen_share_final_environment_before_claim_mutation(self):
        f=next(n for n in ast.parse(self.sched).body if isinstance(n,ast.FunctionDef)
               and n.name=='_launch_external_cron_worker')
        calls=[n for n in ast.walk(f) if isinstance(n,ast.Call)]
        scope=next(n for n in calls if ast.unparse(n.func)=='restart_safe_gateway_child_argv')
        popen=next(n for n in calls if ast.unparse(n.func)=='subprocess.Popen')
        claim=next(n for n in calls if ast.unparse(n.func)=='mark_execution_handoff_pending')
        for key,value in (('env','worker_env'),('cwd','worker_cwd')):
            for call in (scope,popen):
                self.assertEqual(next(ast.unparse(k.value) for k in call.keywords if k.arg==key),value)
        self.assertLess(scope.lineno,claim.lineno)
        self.assertEqual(sum(ast.unparse(n.func)=='subprocess.Popen' for n in calls),1)

    def test_ownership_and_job_body_unchanged(self):
        def functions(text):
            return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(text).body
                    if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        before=functions(self.scheduler);after=functions(self.sched)
        self.assertEqual(before.keys(),after.keys())
        for name in before.keys()-{'_launch_external_cron_worker'}:
            self.assertEqual(before[name],after[name],name)
        before=functions(self.process);after=functions(self.text)
        for name in before.keys()-{'restart_safe_gateway_child_argv'}:
            self.assertEqual(before[name],after[name],name)

    def test_full_candidate_compiles_without_execution(self):
        compile(self.text,'<candidate-process>','exec')
        compile(self.sched,'<candidate-scheduler>','exec')


def package():
    manifest={'kind':'LOCAL_REVIEW_ONLY_NOT_DEPLOYED','files':[],
              'automatic_bus_env_injection':False,'job_retry_added':False,
              'restart_required_to_load':True,'requires_fresh_preimage_and_lease_guard':True}
    hunks=[]
    for relative,preimage in [('cron/scheduler.py',SCHEDULER_SHA),('tools/process_registry.py',PROCESS_SHA)]:
        old=source(relative,preimage)
        new=(HERE/'candidate'/relative).read_text()
        hunks.extend(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),
                                        fromfile='a/'+relative,tofile='b/'+relative))
        manifest['files'].append({'relative':relative,'preimage_sha256':preimage,
                                  'candidate_sha256':hashlib.sha256(new.encode()).hexdigest()})
    content=''.join(hunks)
    (HERE/'candidate.patch').write_text(content)
    manifest['patch_sha256']=hashlib.sha256(content.encode()).hexdigest()
    (HERE/'candidate_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')


if __name__=='__main__':
    sys.addaudithook(safety)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTests))
    (HERE/'candidate_test_results.json').write_text(json.dumps({
        'status':'PASS' if result.wasSuccessful() else 'FAIL','tests_run':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),
        'real_subprocesses':0,'cron_scheduler_imported':False,'production_writes':0},indent=2)+'\n')
    if result.wasSuccessful():package()
    raise SystemExit(0 if result.wasSuccessful() else 1)
