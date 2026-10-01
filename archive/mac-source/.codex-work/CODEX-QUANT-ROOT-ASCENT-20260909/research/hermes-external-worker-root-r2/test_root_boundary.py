#!/usr/bin/env python3
"""Pinned native function tests with inert subprocesses; no scheduler imports."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest

HERE=Path(__file__).resolve().parent
PROCESS_SHA='ba97a9d2834c20142a9d7ea800defe9a383df09ac70e7c93f3ee6b83f9e0dba3'
SCHEDULER_SHA='58f3ee95e068214fbc5f6f37c01eb10717009a7c00f552a75475ff42d5031692'


def source(relative,expected):
    b=(HERE/'source'/relative).read_bytes()
    assert hashlib.sha256(b).hexdigest()==expected,'SOURCE_REBASE_REQUIRED'
    return b.decode()


def definitions(text,names,ns):
    selected=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in selected}==set(names)
    exec(compile(ast.Module(body=selected,type_ignores=[]),'<pinned-functions>','exec'),ns)
    return ns


def safety(event,args):
    if event in ('subprocess.Popen','os.system','socket.connect','socket.__new__'):
        raise RuntimeError('REAL_PROCESS_NETWORK_FORBIDDEN')
    if event=='open' and not isinstance(args[0],int):
        p=Path(args[0]).resolve()
        if str(p).endswith(('.env','.key')):raise RuntimeError('SECRET_READ_FORBIDDEN')
        if args[1] and any(c in args[1] for c in 'wax+'):
            assert p.is_relative_to(HERE),'WRITE_SCOPE_VIOLATION'


class RootBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.src=source('tools/process_registry.py',PROCESS_SHA)
        self.sched=source('cron/scheduler.py',SCHEDULER_SHA)

    def test_native_scope_argv_has_compatible_properties(self):
        ns=definitions(self.src,{'_systemd_scope_argv'},
                       {'List':list,'_worker_memory_max_bytes':lambda:1868290048})
        argv=ns['_systemd_scope_argv']('/usr/bin/systemd-run','fixture','/bin/true')
        self.assertEqual(argv,['/usr/bin/systemd-run','--user','--scope','--quiet',
            '--unit','fixture','--collect','--property','MemoryAccounting=yes',
            '--property','MemoryMax=1868290048','--','/bin/true'])
        self.assertNotIn('OOMPolicy=', ' '.join(argv))

    def test_positive_scope_cache_never_rechecks_after_time_or_env_change(self):
        ns=definitions(self.src,{'_systemd_scope_cached'},
            {'Optional':__import__('typing').Optional,'_SYSTEMD_SCOPE_AVAILABLE':True,'_SYSTEMD_SCOPE_PROBED_AT':1.0,
             '_SYSTEMD_SCOPE_FAILURE_TTL_SECONDS':60.0,'time':SimpleNamespace(monotonic=lambda:1e12)})
        self.assertIs(ns['_systemd_scope_cached'](),True)

    def test_negative_scope_cache_does_expire(self):
        ns=definitions(self.src,{'_systemd_scope_cached'},
            {'Optional':__import__('typing').Optional,'_SYSTEMD_SCOPE_AVAILABLE':False,
             '_SYSTEMD_SCOPE_PROBED_AT':100.0,'_SYSTEMD_SCOPE_FAILURE_TTL_SECONDS':60.0,
             'time':SimpleNamespace(monotonic=lambda:200.0)})
        self.assertIsNone(ns['_systemd_scope_cached']())
        ns['time']=SimpleNamespace(monotonic=lambda:120.0)
        self.assertIs(ns['_systemd_scope_cached'](),False)

    def test_scope_probe_inherits_env_but_real_spawn_has_explicit_worker_env(self):
        tree=ast.parse(self.src)
        f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_systemd_run_user_scope_available')
        calls=[n for n in ast.walk(f) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
               and n.func.attr=='run']
        self.assertEqual(len(calls),1)
        self.assertNotIn('env',{k.arg for k in calls[0].keywords})
        tree=ast.parse(self.sched)
        f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_launch_external_cron_worker')
        popen=next(n for n in ast.walk(f) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
                   and n.func.attr=='Popen')
        kws={k.arg:ast.unparse(k.value) for k in popen.keywords}
        self.assertEqual(kws['env'],'worker_env')
        self.assertEqual(kws['stdout'],'subprocess.DEVNULL')
        self.assertEqual(kws['stderr'],'subprocess.DEVNULL')
        self.assertEqual(kws['start_new_session'],'True')

    def test_managed_scope_failure_has_no_direct_execution_fallback(self):
        ns=definitions(self.src,{'restart_safe_gateway_child_argv'},dict(
            List=list,_IS_LINUX=True,_is_supervised_gateway_process=lambda:True,
            os=SimpleNamespace(environ={'INVOCATION_ID':'synthetic'},getuid=lambda:0),
            _systemd_run_user_scope_available=lambda:False))
        with self.assertRaisesRegex(RuntimeError,'cannot create restart-safe systemd scope'):
            ns['restart_safe_gateway_child_argv'](['/bin/true'],unit_suffix='offline')

    def test_noop_probe_is_not_ssh_env_as_gateway_claim(self):
        data=json.loads((HERE/'noop_probe.json').read_text())
        base,xdg,bus=data['scope_noops']
        self.assertEqual([r['returncode'] for r in data['scope_noops']],[1,0,0])
        self.assertEqual(base['stderr'].strip(),'Failed to create bus connection: No such file or directory')
        self.assertEqual(xdg['env_whitelist'],{**base['env_whitelist'],'XDG_RUNTIME_DIR':'/run/user/0'})
        self.assertEqual(bus['env_whitelist'],{**base['env_whitelist'],
                                             'DBUS_SESSION_BUS_ADDRESS':'unix:path=/run/user/0/bus'})
        for row in data['scope_noops']:
            self.assertEqual(row['argv'][-1],'/bin/true')
            self.assertEqual(row['cwd'],data['gateway']['cwd'])
            self.assertNotIn('cron.scheduler',row['argv'])
        self.assertFalse(data['scheduler_module_executed'])

    def test_python_uses_absolute_venv_executable_not_path_python36(self):
        data=json.loads((HERE/'noop_probe.json').read_text())
        command=data['python_noop']['argv']
        self.assertEqual(command[0],data['gateway_argv0'])
        self.assertEqual(command[1:4],['-I','-B','-S'])
        self.assertEqual(data['python_noop']['returncode'],0)
        self.assertIn('3.11.15',data['python_noop']['stdout'])
        launcher=next(n for n in ast.parse(self.sched).body
                      if isinstance(n,ast.FunctionDef) and n.name=='_launch_external_cron_worker')
        self.assertIn('sys.executable',ast.get_source_segment(self.sched,launcher))

    def test_no_help_branch_and_logging_happens_after_imports(self):
        tree=ast.parse(self.sched)
        entry=next(n for n in tree.body if isinstance(n,ast.If)
                   and '__name__' in ast.unparse(n.test))
        entrytext=ast.get_source_segment(self.sched,entry)
        self.assertNotIn('--help',entrytext)
        self.assertIn('tick(verbose=True)',entrytext)
        self.assertIn('setup_logging(hermes_home=_get_hermes_home(), mode="cron")',entrytext)
        split=next(n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module=='cron.scheduler_delivery')
        self.assertLess(split.lineno,entry.lineno)

    def test_adoption_must_precede_ready_and_job(self):
        tree=ast.parse(self.sched)
        worker=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_run_external_worker_payload')
        s=ast.get_source_segment(self.sched,worker)
        self.assertLess(s.index('adopt_claimed_execution(execution_id)'),s.index('os.fsync(ack_file.fileno())'))
        self.assertLess(s.index('os.fsync(ack_file.fileno())'),s.index('return run_one_job('))

    def test_setup_logging_cron_uses_agent_and_errors_not_cron_file(self):
        data=json.loads(next(HERE.glob('capture_*.json')).read_text())
        pin=next(r['sha256'] for r in data['sources'] if r['relative']=='hermes_logging.py')
        text=source('hermes_logging.py',pin)
        f=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='setup_logging')
        s=ast.get_source_segment(text,f)
        self.assertIn('"agent.log"',s);self.assertIn('"errors.log"',s)
        self.assertNotIn('"cron.log"',s)


if __name__=='__main__':
    sys.addaudithook(safety)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(RootBoundaryTests)
    names=[t.id() for t in suite]
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    data=dict(status='PASS' if result.wasSuccessful() else 'FAIL',tests_run=result.testsRun,
              failures=len(result.failures),errors=len(result.errors),test_names=names,
              process_source_sha256=PROCESS_SHA,scheduler_source_sha256=SCHEDULER_SHA,
              production_writes=0,real_test_subprocesses=0,cron_module_imported=False)
    (HERE/'test_results.json').write_text(json.dumps(data,indent=2)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
