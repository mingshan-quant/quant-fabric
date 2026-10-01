"""Model-free relay/Worker branch integration; no production execution."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import ntpath
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
C = B.parent
sys.path.insert(0, str(C/'worker127-tests'))
import test_transport as t
import test_binding as binding
import test_attestation as attestation
import test_parity as parity

# Redirect all fixture writes, including imported fixture temp roots, here only.
for module in (t, parity):
    module.B = B
h = t.h
HOME = r'C:\FixtureHome'
DELEGATE = r'C:\Installed\dsh.cmd'

def relay(home=HOME, target=DELEGATE):
    return ('@echo off\r\nREM synthetic fixture not actual target bytes\r\n'
            'if not defined DSH_HOME set "DSH_HOME='+home+'"\r\n'
            'CALL "'+target+'" %*\r\n').encode()

def fs_fixture():
    fs = t.fixture()
    fs.put(DELEGATE, t.literal(fs))
    fs.put(fs.launcher, relay())
    return fs

class Relay(unittest.TestCase):
    setUp = t.TransportTests.setUp
    tearDown = t.TransportTests.tearDown
    bound = t.TransportTests.bound

    def route(self, fs, env=None):
        return h._routing_installation(env or {}, fs.which, fs.read, fs.exists, node_lookup=lambda _: fs.node)

    def npm6(self):
        return t.shim(pathext=False).replace(b'  SET "_prog=node"\r\n',
            b'  SET "_prog=node"\r\n  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n')

    def test_official_npm6_template_matches_actual_delegate_hash(self):
        raw=self.npm6()
        self.assertEqual(len(raw),342)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
            'cee5d416f179f482763e1d5b218de246f9652defb7b0bf67e3bd70d91566287f')
        spec=h._routing_launcher_spec(raw)
        self.assertEqual(spec['entry_relative'],r'node_modules\@deepseek-ai\dsh\lib\bin.js')
        self.assertFalse(spec['node_search_strip_js'])

    def test_npm_node_search_endlocal_semantics(self):
        for raw, expected in ((self.npm6(),False),(t.shim(pathext=True),True),(t.shim(pathext=False),False)):
            fs=t.WinFS(adjacent=False);fs.put(fs.launcher,raw);lookup=Mock(return_value=fs.node)
            out=h._routing_installation({},fs.which,fs.read,fs.exists,node_lookup=lookup)
            lookup.assert_called_once_with(expected)
            self.assertEqual(out['node_basis'],'SHIM_FALLBACK_PROCESS_COMMAND_SEARCH')

    def test_npm6_wrong_placement_injection_and_mixed_forms_fail(self):
        raw=self.npm6()
        for attack in (raw+b'echo injected\r\n',
                       raw.replace(b'SET PATHEXT=',b'SET NODE_OPTIONS='),
                       raw.replace(b':;.JS;=;%',b':;.EXE;=;%'),
                       raw.replace(b'& "%_prog%"',b'& set PATHEXT=%PATHEXT:;.JS;=;% & "%_prog%"')):
            with self.assertRaises(h.RoutingIdentityError):h._routing_launcher_spec(attack)

    def test_annotation_text_never_enters_child_command(self):
        for comment in (b'REM annotation -> C:\\FixtureHome',
                        b'REM %USERNAME% !NAME! <literal> annotation'):
            fs=fs_fixture()
            fs.put(fs.launcher,relay().replace(b'REM synthetic fixture not actual target bytes',comment))
            with self.bound(fs):
                context={}; h._research_bound_installation(Path(fs.launcher),context)
                cmd,proof=h.real_research_command(Path(fs.launcher),self.root/'overlay','data',context)
            self.assertEqual(cmd[:2],[fs.node,fs.entry])
            self.assertNotIn(comment.decode(),cmd)
            self.assertFalse(proof['shell'])

    def test_comment_chain_and_continuation_rejected(self):
        for comment in (b'REM note & echo injected',b'REM note | other',b'REM note ^'):
            with self.assertRaises(h.RoutingIdentityError):
                h._routing_launcher_spec(relay().replace(b'REM synthetic fixture not actual target bytes',comment))

    def test_default_and_inherited_home_direct_argv(self):
        for env, home in [({}, HOME), ({'dsh_home':r'D:\Inherited'},r'D:\Inherited')]:
            fs=fs_fixture()
            with self.bound(fs, env=env):
                context={}
                route=h._research_bound_installation(Path(fs.launcher), context)
                cmd, proof=h.real_research_command(Path(fs.launcher),self.root/'overlay','" & | %PATH%',context)
                child=h._research_process_environment(context)
            self.assertEqual(child['DSH_HOME'],home)
            self.assertNotIn('dsh_home',child)
            self.assertEqual(route['launcher_grammar'],'CONDITIONAL_HOME_DSH_RELAY_V1')
            self.assertEqual(cmd[:2],[fs.node,fs.entry])
            self.assertFalse(proof['shell'])
            self.assertNotIn('call',[x.lower() for x in cmd])
            self.assertIn('delegate_launcher',[x['role'] for x in route['files']])

    def test_prepare_and_model_child_home_match(self):
        for inherited in ('',r'D:\Inherited'):
            fs=fs_fixture(); seen=[]
            def process(cmd,**kw):
                seen.append((cmd,kw))
                if cmd[-1]=='prepare':
                    root=Path(json.loads(kw['input'])['root']); overlay=root/'overlay.json';overlay.write_text('[]')
                    return subprocess.CompletedProcess(cmd,0,json.dumps({'status_ok':True,'overlay':str(overlay)}),'')
                return subprocess.CompletedProcess(cmd,1,'{}','fixture nonzero; never paid')
            with self.bound(fs,env={'DSH_HOME':inherited} if inherited else {},runner=Mock(side_effect=process)):
                out=h.real_research(str(self.input))
            self.assertEqual(len(seen),2)
            self.assertEqual(seen[0][1]['env'],seen[1][1]['env'])
            self.assertEqual(seen[0][1]['env']['DSH_HOME'],inherited or HOME)
            self.assertFalse(out['status_ok'])

    def test_wrong_grammar_families_fail(self):
        raw=relay()
        attacks=[raw.replace(b'if not defined DSH_HOME',b'if not defined OTHER'),
                 raw.replace(b'if not defined DSH_HOME ',b''),raw+b'echo injected\r\n',
                 raw.replace(b'%*',b'%* >out'),raw.replace(b'%*',b'%* & echo x'),
                 raw.replace(b'CALL ',b'cmd /c '),raw.replace(b'CALL ',b'start '),
                 raw.replace(b'REM synthetic',b'REM & synthetic')]
        for raw in attacks:
            with self.subTest(raw_sha256=hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(h.RoutingIdentityError):h._routing_launcher_spec(raw)

    def test_nested_cycle_ambiguous_environment_fail(self):
        fs=fs_fixture();fs.put(DELEGATE,relay(target=r'D:\Nested\dsh.cmd'))
        with self.assertRaisesRegex(h.RoutingIdentityError,'NESTED'):self.route(fs)
        fs=fs_fixture();fs.put(fs.launcher,relay(target=fs.launcher))
        with self.assertRaisesRegex(h.RoutingIdentityError,'CYCLE'):self.route(fs)
        with self.assertRaisesRegex(h.RoutingIdentityError,'AMBIGUOUS'):
            self.route(fs_fixture(),{'DSH_HOME':HOME,'dsh_home':HOME})

    def test_delegate_mutation_blocks_model_command(self):
        fs=fs_fixture()
        with self.bound(fs):
            context={};h._research_bound_installation(Path(fs.launcher),context)
            fs.put(DELEGATE,t.literal(fs)+b'echo changed\n')
            with self.assertRaisesRegex(h.RoutingIdentityError,'CHANGED'):
                h.real_research_command(Path(fs.launcher),self.root/'overlay','data',context)

    def test_reparse_guard_rejects_before_open(self):
        class Reparse:
            parents=()
            def lstat(self):
                return type('Stat',(),{'st_mode':0o100600,'st_file_attributes':0x400})()
        with patch.object(h,'Path',return_value=Reparse()):
            with self.assertRaisesRegex(h.RoutingIdentityError,'REPARSE'):
                h._routing_file(DELEGATE,8192,True)

class WorkerBranch(unittest.TestCase):
    def handler(self, payload, rc=0, timeout=False):
        source=C/'worker127-diagnostic/local_worker_client.py'
        tree=ast.parse(source.read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_attestation')
        version=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='VERSION' for x in n.targets))
        namespace={'json':json,'VERSION':version}
        exec(compile(ast.Module(body=[method],type_ignores=[]),'actual-worker-method','exec'),namespace)
        obj=type('Fixture',(),{})()
        obj._deepseek_harness_probe=Mock(return_value={'returncode':rc,'timeout':timeout,'_stdout_full':json.dumps(payload),'stderr':'PRIVATE_SENTINEL'})
        obj._finalize_light_evidence=lambda task,kind,result,prefix:result
        params={'attestation_scope':'research_profile_v1','expected_worker_version':version,
                'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True}
        result=namespace[method.name](obj,'synthetic-no-publication',params)
        obj._deepseek_harness_probe.assert_called_once_with('research_profile_attestation',timeout=40)
        return result

    def test_success_and_false_preflight_preserved(self):
        payload={'schema_version':'qf_research_profile_preflight_v1','status_ok':True,'no_model_call':True,'read_only':True,
                 'model_calls':0,'temporary_files_cleaned':True,'profile_identity':{'pins_sha256':'a'*64}}
        out=self.handler(payload);self.assertTrue(out['status_ok']);self.assertEqual(out['attestation'],payload)
        for key,value in [('status_ok',False),('schema_version','wrong'),('no_model_call',False),('read_only',False)]:
            self.assertFalse(self.handler({**payload,key:value})['status_ok'])
        self.assertFalse(self.handler(payload,rc=1)['status_ok'])
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(out))

def run():
    # Imported original tests, read-only fixtures; exclude only explicit source pins
    # whose baseline is intentionally superseded by Main's reviewed grammar work.
    suite=unittest.TestSuite()
    excluded=[]
    for cls in (t.TransportTests,binding.Binding,attestation.ProfileAttestation,parity.Parity,Relay,WorkerBranch):
        for name in unittest.defaultTestLoader.getTestCaseNames(cls):
            if name in ('test_00_baseline_pin','test_blind_and_other_methods_unchanged'):
                excluded.append(cls.__name__+'.'+name);continue
            suite.addTest(cls(name))
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    files=[C/'worker127-diagnostic/deepseek_harness_canary.py',C/'worker127-diagnostic/local_worker_client.py',C/'chain-evidence/20260919T213003483238Z.json']
    evidence={'builder_tests_only':True,'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
              'excluded_source_pin_assertions':excluded,'exclusion_reason':'Old123/initial124 AST pins intentionally changed by Main relay implementation; no behavior assertion suppressed.',
              'stdout':log.getvalue(),'inputs':{str(p.relative_to(C)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
              'target_raw_literals':'UNKNOWN_REDACTED; fixtures are synthetic, not inferred bytes',
              'paid_calls':0,'network_calls':0,'deployment':False,'target_windows_execution':False}
    (B/'results.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps({k:v for k,v in evidence.items() if k!='stdout'},indent=2))
    if not result.wasSuccessful():print(log.getvalue())
    return 0 if result.wasSuccessful() else 1

if __name__=='__main__':sys.exit(run())
