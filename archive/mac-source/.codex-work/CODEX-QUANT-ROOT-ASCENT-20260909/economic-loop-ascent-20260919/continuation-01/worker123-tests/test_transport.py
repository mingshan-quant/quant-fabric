"""Model-free frozen122 characterization and successor acceptance assertions.

No Windows access. Every wrapper below is an explicitly synthetic fixture, not
the unknown live wrapper. Known gaps use expectedFailure, never a success claim.
"""
import ast
from contextlib import ExitStack
import hashlib
import importlib.util
import io
import json
import ntpath
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode=True
B=Path(__file__).resolve().parent
C=B.parent
M=C.parents[1]
OLD=M/'research-operating-20260913/routing115'
SOURCE=Path(os.environ.get('QF_HELPER_UNDER_TEST',str(C/'worker-proposal-parity/revision122/candidate/deepseek_harness_canary.py')))
BASELINE_SHA='45fbc0bf7acf3c4acd79f60c790f0bbbd04429f2c4da059daf56b1898e6f4039'
spec=importlib.util.spec_from_file_location('helper_under_test',SOURCE)
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
# Reuse only the fixture declarations; old test module top level writes links.
tree=ast.parse((OLD/'test_identity.py').read_text())
selected=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in {'shim','WinFS','WrapperTests'}]
exec(compile(ast.Module(body=selected,type_ignores=[]),'readonly-routing115-fixtures','exec'),globals())
LegacyWrapper=WrapperTests
del WrapperTests  # Do not collect unrelated legacy implementation-specific tests.

def literal(fs):
    return ('@echo off\r\nsetlocal\r\n"'+fs.node+'" "'+fs.entry+'" %*\r\nexit /b\r\n').encode()

def fixture(unknown=False):
    fs=WinFS(adjacent=False)
    fs.put(fs.launcher,literal(fs)+(b'echo SECRET_SENTINEL\r\n' if unknown else b''))
    return fs

def request():
    return {'task_id':'offline-fixture','challenge_nonce':'fixture-nonce',
            'research_request':'Only supplied facts: < > & | %PATH% ! ^ " \\ 数据',
            'freqtrade_reference':{},'input_artifact':{'asset':'TEST','market_type':'fixture',
            'observed_at_utc':'2026-09-19T00:00:00Z','source_artifact_sha256':'a'*64,
            'observations':[{'count':1}]}}

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=B,prefix='scratch-')
        self.root=Path(self.tmp.name)
        self.input=self.root/'input.json';self.input.write_text(json.dumps(request()))
        self.original_tempdir=tempfile.tempdir;tempfile.tempdir=str(self.root)

    def tearDown(self):
        tempfile.tempdir=self.original_tempdir;self.tmp.cleanup()

    def bound(self,fs,env=None,runner=None):
        stack=ExitStack()
        stack.enter_context(patch.dict(h.os.environ,env or {},clear=True))
        stack.enter_context(patch.object(h,'resolve_dsh',return_value=Path(fs.launcher)))
        stack.enter_context(patch.object(h.shutil,'which',side_effect=fs.which))
        stack.enter_context(patch.object(h,'_routing_file',side_effect=fs.read))
        stack.enter_context(patch.object(h,'_routing_exists',side_effect=fs.exists))
        stack.enter_context(patch.object(h,'_routing_node_lookup',side_effect=lambda _:fs.node))
        if runner is not None:stack.enter_context(patch.object(h.subprocess,'run',runner))
        return stack

    def test_00_baseline_pin(self):
        if 'QF_HELPER_UNDER_TEST' not in os.environ:
            self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),BASELINE_SHA)

    def test_unknown_whole_file_never_executes_or_reads_package(self):
        fs=fixture(True);runner=Mock(side_effect=AssertionError('subprocess forbidden'))
        with self.bound(fs,runner=runner):out=h.real_research(str(self.input))
        self.assertFalse(out['status_ok']);self.assertFalse(out['model_process_started'])
        self.assertEqual(out['failure_code'],'CMD_LAUNCHER_GRAMMAR_UNREVIEWED')
        self.assertEqual([r[0] for r in fs.reads],[fs.launcher]);runner.assert_not_called()
        self.assertNotIn('SECRET_SENTINEL',json.dumps(out))
        self.assertNotIn(fs.launcher,json.dumps(out))

    def test_repeated_rejected_preflight_never_reaches_model(self):
        fs=fixture(True);runner=Mock(side_effect=AssertionError('no process'))
        with self.bound(fs,runner=runner):
            results=[h.real_research(str(self.input)) for _ in range(3)]
        runner.assert_not_called()
        self.assertTrue(all(r['model_process_started'] is False for r in results))
        self.assertEqual(len({r['input_request_sha256'] for r in results}),1)

    def test_whole_file_mutation_families(self):
        fs=fixture();raw=literal(fs);call=f'"{fs.node}" "{fs.entry}" %*'.encode()
        mutations=[raw+b'echo SECRET_SENTINEL\n',raw.replace(call,b'call '+call),
                   raw.replace(call,b'cmd /c '+call),raw.replace(call,call+b' 2>NUL'),
                   raw.replace(call,call+b' & echo x'),raw.replace(call,call+b' | echo x'),
                   raw.replace(call,call+b' --model x'),raw.replace(b'setlocal',b'set X=SECRET_SENTINEL'),
                   raw.replace(b'exit /b',b'exit /b 0'),raw.replace(call,call+b'\n'+call),
                   raw.replace(b'%*',b'"%*"'),raw.replace(b'%*',b'%1 %2'),
                   b'\xef\xbb\xbf'+raw,raw.decode().encode('utf-16')]
        for raw in mutations:
            with self.subTest(sha256=hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(h.RoutingIdentityError):h._routing_launcher_spec(raw)

    def test_seeded_appended_commands_fail(self):
        rng=random.Random(123)
        for _ in range(100):
            raw=literal(fixture())+('echo '+''.join(rng.choice('ABC012&|^%!<>') for _ in range(20))+'\r\n').encode()
            with self.assertRaises(h.RoutingIdentityError):h._routing_launcher_spec(raw)

    def test_known_whole_file_template_is_not_live_wrapper_claim(self):
        fs=fixture();spec=h._routing_launcher_spec(literal(fs))
        self.assertEqual(spec['grammar'],'LITERAL_NODE_DSH_CMD_V1')
        self.assertEqual(spec['node_absolute'],fs.node)

    def test_prompt_metacharacters_are_exact_single_argv_not_shell(self):
        fs=fixture();prompt=request()['research_request']+'\ntrailing\\'
        with self.bound(fs):cmd,proof=h.real_research_command(Path(fs.launcher),self.root/'o.json',prompt)
        self.assertEqual(cmd[:2],[fs.node,fs.entry]);self.assertEqual(cmd[-1],prompt)
        self.assertFalse(proof['shell'])
        self.assertFalse(any(s.lower() in {'cmd.exe','call','powershell.exe','/c'} for s in cmd))

    def test_selected_literal_node_never_uses_path_decoy(self):
        fs=fixture();fs.commands['node']=r'C:\decoy\node.exe'
        with self.bound(fs):cmd,_=h.real_research_command(Path(fs.launcher),self.root/'o.json','data')
        self.assertEqual(cmd[0],fs.node);self.assertNotIn('node',fs.lookups)

    def test_missing_selected_node_does_not_fallback(self):
        fs=fixture();fs.remove(fs.node);fs.commands['node']=r'C:\decoy\node.exe'
        with self.bound(fs):
            with self.assertRaisesRegex(h.RoutingIdentityError,'SELECTED_NODE_MISSING'):
                h.real_research_command(Path(fs.launcher),self.root/'o.json','data')

    def test_windows_utf16_quote_growth_and_nul_reject_before_process(self):
        fs=fixture();runner=Mock(side_effect=AssertionError('no process'))
        with self.bound(fs,runner=runner):
            for text in ['\x00','"\\'*16000,'\U0001f600'*16000]:
                with self.assertRaises(h.RoutingIdentityError):h.real_research_command(Path(fs.launcher),self.root/'o.json',text)
        runner.assert_not_called()

    def test_profile_failure_never_becomes_paid_retry(self):
        fs=fixture()
        def process(cmd,**kw):
            self.assertEqual(cmd[-1],'prepare');self.assertEqual(kw['timeout'],20);self.assertFalse(kw['shell'])
            return subprocess.CompletedProcess(cmd,2,json.dumps({'status_ok':False,'failure_reason':'QF_REVIEWED_RUNTIME_HASH_MISMATCH'}),'')
        runner=Mock(side_effect=process)
        with self.bound(fs,runner=runner):out=h.real_research(str(self.input))
        self.assertEqual(runner.call_count,1);self.assertFalse(out['model_process_started'])
        self.assertEqual(out['failure_code'],'QF_REVIEWED_RUNTIME_HASH_MISMATCH')

    def test_permission_error_not_converted_to_absence(self):
        fs=fixture();fs.put(fs.anchor,PermissionError('SECRET_SENTINEL'))
        with self.bound(fs,runner=Mock(side_effect=AssertionError('no process'))):out=h.real_research(str(self.input))
        self.assertEqual(out['failure_type'],'PermissionError')
        self.assertNotIn('SECRET_SENTINEL',json.dumps(out));self.assertFalse(out['model_process_started'])

    def test_effective_attestation_preserves_safe_unknown_wrapper_identity(self):
        fs=fixture(True)
        out,runner=LegacyWrapper.invoke(self,fs)
        self.assertEqual(out['failure_stage'],'INSTALLATION_IDENTITY')
        self.assertEqual(out['installation_observations']['launcher_structure']['sha256'],hashlib.sha256(fs.paths[ntpath.normcase(fs.launcher)]).hexdigest())
        runner.assert_not_called()

    @unittest.expectedFailure
    def test_gap_real_research_failure_must_preserve_selected_launcher_identity(self):
        fs=fixture(True)
        with self.bound(fs,runner=Mock(side_effect=AssertionError('no process'))):out=h.real_research(str(self.input))
        self.assertEqual(out['failure_stage'],'INSTALLATION_IDENTITY')
        self.assertEqual(out['installation_observations']['launcher_structure']['sha256'],hashlib.sha256(fs.paths[ntpath.normcase(fs.launcher)]).hexdigest())

    @unittest.expectedFailure
    def test_gap_changed_launcher_between_prepare_and_launch_must_prevent_model(self):
        fs=fixture();calls=[]
        def process(cmd,**kw):
            calls.append(cmd)
            if cmd[-1]=='prepare':
                payload=json.loads(kw['input']);overlay=Path(payload['root'])/'o.json';overlay.write_text('[]')
                # Synthetic reviewed grammar, DIFFERENT selected installation after preflight.
                fs.node=r'C:\Changed\node.exe';fs.put(fs.node,b'MZ changed synthetic node')
                fs.put(fs.launcher,literal(fs))
                return subprocess.CompletedProcess(cmd,0,json.dumps({'status_ok':True,'overlay':str(overlay)}),'')
            return subprocess.CompletedProcess(cmd,1,'','fixture model process denied')
        with self.bound(fs,runner=Mock(side_effect=process)):out=h.real_research(str(self.input))
        self.assertEqual(len(calls),1,'must reject selection change BEFORE any model process')
        self.assertFalse(out['model_process_started'])

    @unittest.expectedFailure
    def test_gap_injection_env_rejected_before_profile_process(self):
        fs=fixture();runner=Mock(return_value=subprocess.CompletedProcess([],2,'{"status_ok":false,"failure_reason":"QF_TEST_REJECT"}',''))
        with self.bound(fs,env={'NODE_OPTIONS':'--require SECRET_SENTINEL'},runner=runner):out=h.real_research(str(self.input))
        runner.assert_not_called()
        self.assertFalse(out['model_process_started'])


def main():
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(TransportTests)
    # Successor integration can turn expected-failure characterizations into hard gates.
    if os.environ.get('QF_ENFORCE_CLOSURE')=='1':
        for name in dir(TransportTests):
            fn=getattr(TransportTests,name)
            if getattr(fn,'__unittest_expecting_failure__',False):fn.__unittest_expecting_failure__=False
    output=io.StringIO();result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    record={'builder_test_only':True,'helper':str(SOURCE),'helper_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
            'expected_failures':[test.id() for test,_ in result.expectedFailures],
            'unexpected_successes':[test.id() for test in result.unexpectedSuccesses],
            'paid_model_calls':0,'target_windows_run':False,'stdout':output.getvalue()}
    print(json.dumps(record,indent=2))
    return 0 if result.wasSuccessful() else 1

if __name__=='__main__':sys.exit(main())
