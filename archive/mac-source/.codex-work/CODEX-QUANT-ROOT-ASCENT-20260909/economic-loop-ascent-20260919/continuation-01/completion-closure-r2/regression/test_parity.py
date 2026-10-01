"""Offline protocol regression; provider and outer process are explicit stubs."""
import ast
import copy
import hashlib
import importlib.util
import json
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from completion_fixture import complete

B = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(B.parent / 'candidate'))
import deepseek_harness_canary as helper
import local_worker_client as worker


def request():
    return {'task_id':'fixture-1','challenge_nonce':'nonce-123','research_request':'Evaluate only the supplied research facts.',
            'freqtrade_reference':{},'input_artifact':{'asset':'BTC/USDT:USDT','market_type':'future',
            'observed_at_utc':'2026-09-19T00:00:00Z','source_artifact_sha256':'a'*64,
            'observations':[{'event_time':'2026-01-01T00:00:00Z','volume':1.5}]}}


def response():
    return {'mechanism_class':'fixture-research','hypothesis':'fixture, not economic evidence',
            'directional_bias':'unknown','abstain':True,'evidence_used':['volume'],
            'uncertainty':'unmeasured','falsifiers':['no effect'],'data_limitations':['fixture'],
            'freqtrade_followup':{'execution_contract':{'version':1,'expression':{'op':'mean','window':12}}},
            'challenge_nonce':'nonce-123','non_fixture_guard':True}


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous_tempdir=tempfile.tempdir
        (B/'scratch').mkdir(exist_ok=True)
        tempfile.tempdir=str(B/'scratch')

    @classmethod
    def tearDownClass(cls):
        tempfile.tempdir=cls.previous_tempdir
        (B/'scratch').rmdir()

    def setUp(self):
        # The healthy fixture must not inherit the Mac app's NODE_PATH.
        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.temp = tempfile.TemporaryDirectory(prefix='parity-')
        self.root = Path(self.temp.name)
        self.req = request()
        self.reply = response()
        self.output = None
        self.stderr = ''
        self.rc = 0
        self.usage = True
        self.timeout = False
        self.envelope_mutator = None
        self.outer_rc = 0
        self.outer_stderr = ''
        self.launcher = Path('/fixture/dsh')
        self.commands = []
        self.model_hash_override = None
        self.proof_mutator = None

    def prepare(self, dsh, root, prompt_sha, request_sha, nonce, context=None):
        self.profile_request = (prompt_sha, request_sha, nonce)
        overlay = helper.write_session_overlay(root, root/'sessions')
        return {'status_ok':True,'overlay':str(overlay),'fixture':True}

    def tearDown(self):
        self.temp.cleanup()

    def process(self, command, **kwargs):
        self.commands.append(command)
        self.assertIn('--profile',command)
        self.assertIn('headless',command)
        self.assertIn('Do not use tools',command[-1])
        self.assertEqual(kwargs['timeout'],240)
        self.assertIs(kwargs.get('shell', False),False)
        overlay=Path(command[command.index('--patch')+1])
        sessions=overlay.parent/'sessions'
        if self.usage:
            sessions.mkdir(exist_ok=True)
            (sessions/'fixture.jsonl').write_text(json.dumps({'usage':{'prompt_tokens':17,'completion_tokens':23}})+'\n')
        if hasattr(self,'profile_request'):
            prompt_sha,request_sha,nonce=self.profile_request
            self.reply['input_request_sha256']=self.model_hash_override or request_sha
        text=self.output if self.output is not None else json.dumps(self.reply)
        if hasattr(self,'profile_request'):
            proof={'contract':'qf_research_only_profile_v122','completed':True,'model_requests':1,
                   'request_attempts':1,'tool_schemas':0,'input_sha256':request_sha,
                   'nonce_sha256':hashlib.sha256(nonce.encode()).hexdigest(),'prompt_sha256':prompt_sha,
                   'response_sha256':hashlib.sha256(text.encode()).hexdigest(),'request_max_tokens':8192,
                   'output_tokens':23,'policy':{'tools':[],'max_requests':1,'max_tokens':8192,'timeout_seconds':240,'retries':0}}
            proof=complete(proof,17,23)
            if self.proof_mutator:proof=self.proof_mutator(proof)
            (overlay.parent/'profile-proof.json').write_text(json.dumps(proof))
        if self.timeout:
            raise subprocess.TimeoutExpired(command,240,output=text.encode(),stderr=b'progress')
        return subprocess.CompletedProcess(command,self.rc,text,self.stderr)

    def call_helper(self, module=helper):
        p=self.root/'input.json';p.write_text(json.dumps(self.req))
        with ExitStack() as stack:
            stack.enter_context(patch.object(module,'resolve_dsh',return_value=self.launcher))
            stack.enter_context(patch.object(module.subprocess,'run',side_effect=self.process))
            if hasattr(module,'prepare_research_profile'):
                stack.enter_context(patch.object(module,'prepare_research_profile',side_effect=self.prepare))
            return module.real_research(str(p))

    def call_worker(self):
        obj=object.__new__(worker.LocalWorker);obj.work_dir=self.root
        obj._safe_write_json=lambda p,v:p.write_text(json.dumps(v))
        obj._finalize_light_evidence=lambda task,kind,value,prefix:value
        def probe(mode, timeout, extra_args):
            self.assertEqual(mode,'real_research')
            with patch.object(helper,'resolve_dsh',return_value=self.launcher),patch.object(helper.subprocess,'run',side_effect=self.process),patch.object(helper,'prepare_research_profile',side_effect=self.prepare):
                value=helper.real_research(extra_args[1])
            if self.envelope_mutator:value=self.envelope_mutator(value)
            encoded=json.dumps(value)
            return {'returncode':self.outer_rc,'timeout':False,'_stdout_full':encoded,'stdout':encoded[-5000:], 'stderr':self.outer_stderr}
        obj._deepseek_harness_probe=probe
        params={k:v for k,v in self.req.items() if k!='task_id'}
        params.update(research_only=True,trading_forbidden=True)
        return obj._execute_deepseek_harness_real_research('fixture-1',params)

    def test_valid_full_pipeline(self):
        value=self.call_worker()
        self.assertTrue(value['status_ok'])
        self.assertTrue(value['input_binding_valid'])
        self.assertEqual(value['usage']['total_tokens'],40)
        self.assertEqual(value['model_response'],self.reply)

    def test_progress_stderr_is_diagnostic(self):
        self.stderr='Rendering response, completed.'
        self.outer_stderr='helper diagnostic'
        value=self.call_worker()
        self.assertTrue(value['status_ok']);self.assertTrue(value['stderr_present'])

    def test_large_nested_dsl_is_not_tail_parsed(self):
        self.reply['freqtrade_followup']['execution_contract']['documentation']='x'*12000
        value=self.call_worker()
        self.assertTrue(value['status_ok'])
        self.assertEqual(value['model_response'],self.reply)
        run=value['research_artifact']['run']
        self.assertTrue(run['stdout_tail_truncated']);self.assertTrue(run['structured_output_complete'])
        self.assertEqual(run['stdout_sha256'],hashlib.sha256(json.dumps(self.reply).encode()).hexdigest())

    def test_truncated_model_json_is_observable_failure(self):
        self.output=json.dumps(self.reply)[:-9]
        value=self.call_worker()
        self.assertFalse(value['status_ok'])
        self.assertFalse(value['research_artifact']['run']['structured_output_complete'])
        self.assertTrue(value['research_artifact']['run']['structured_decode_error'])

    def test_nonzero_process_with_valid_json_still_fails(self):
        self.rc=1;self.assertFalse(self.call_worker()['status_ok'])

    def test_outer_nonzero_still_fails(self):
        self.outer_rc=1;self.assertFalse(self.call_worker()['status_ok'])

    def test_timeout_with_complete_payload_still_fails(self):
        self.timeout=True
        value=self.call_worker();self.assertFalse(value['status_ok'])
        self.assertTrue(value['research_artifact']['run']['stdout_sha256'])

    def test_wrong_nonce_fails(self):
        self.reply['challenge_nonce']='different';self.assertFalse(self.call_worker()['status_ok'])

    def test_no_session_usage_fails(self):
        self.usage=False;self.reply['usage']={'usage_records':123}
        self.assertFalse(self.call_worker()['status_ok'])

    def test_helper_denial_cannot_be_promoted(self):
        self.envelope_mutator=lambda x:{**x,'capability_proven':False}
        self.assertFalse(self.call_worker()['status_ok'])

    def test_input_hash_mismatch_fails(self):
        self.envelope_mutator=lambda x:{**x,'input_request_sha256':'f'*64}
        value=self.call_worker();self.assertFalse(value['status_ok']);self.assertFalse(value['input_binding_valid'])

    def test_received_artifact_hash_mismatch_fails(self):
        self.envelope_mutator=lambda x:{**x,'received_artifact_sha256':'f'*64}
        self.assertFalse(self.call_worker()['status_ok'])

    def test_source_claim_mismatch_fails(self):
        self.envelope_mutator=lambda x:{**x,'source_artifact_sha256':'b'*64}
        self.assertFalse(self.call_worker()['status_ok'])

    def test_nonobject_helper_envelope_fails(self):
        self.envelope_mutator=lambda x:[]
        self.assertFalse(self.call_worker()['status_ok'])

    def test_model_usage_not_accepted_as_helper_usage(self):
        self.reply['usage']={'usage_records':123}
        self.envelope_mutator=lambda x:{k:v for k,v in x.items() if k!='usage'}
        self.assertFalse(self.call_worker()['status_ok'])

    def test_usage_type_confusion_fails_without_exception(self):
        for value in [True,'1',{},-1,None]:
            with self.subTest(value=value):
                self.envelope_mutator=lambda x,v=value:{**x,'usage':{'usage_records':v}}
                self.assertFalse(self.call_worker()['status_ok'])

    def test_response_type_matrix(self):
        mutations={'abstain':'false','non_fixture_guard':1,'hypothesis':{},'directional_bias':1,
                   'uncertainty':[],'evidence_used':'volume','falsifiers':[{}],
                   'data_limitations':{},'freqtrade_followup':'print(1)'}
        for key,value in mutations.items():
            with self.subTest(key=key):
                self.reply=response();self.reply[key]=value
                self.assertFalse(self.call_worker()['status_ok'])

    def test_execution_contract_must_be_json_object(self):
        for value in ['print(1)',[],None,1]:
            with self.subTest(value=value):
                self.reply['freqtrade_followup']={'execution_contract':value}
                self.assertFalse(self.call_worker()['status_ok'])

    def test_input_type_matrix_does_not_call_model(self):
        for key,value in [('observations',{}),('observations',[1]),('source_artifact_sha256','bad'),('asset',1)]:
            with self.subTest(key=key):
                self.req=request();self.req['input_artifact'][key]=value
                self.assertFalse(self.call_worker()['status_ok'])
        self.assertEqual(self.commands,[])

    def test_duplicate_json_keys_rejected(self):
        self.output=json.dumps(self.reply)[:-1]+',"abstain":false}'
        self.assertFalse(self.call_worker()['status_ok'])

    def test_nonfinite_json_rejected(self):
        self.reply['freqtrade_followup']['execution_contract']['threshold']=float('nan')
        self.assertFalse(self.call_worker()['status_ok'])

    def test_replay_content_identity_stable(self):
        a=self.call_worker();b=self.call_worker()
        for key in ('input_request_sha256','model_output_sha256','received_artifact_sha256','status_ok'):
            self.assertEqual(a[key],b[key])

    def launcher_files(self):
        self.launcher=Path(r'C:\Program Files\nodejs\dsh.cmd')
        node=r'C:\Program Files\nodejs\node.exe'
        entry=r'C:\Program Files\nodejs\node_modules\@deepseek-ai\dsh\lib\bin.js'
        package=r'C:\Program Files\nodejs\node_modules\@deepseek-ai\dsh\package.json'
        files={str(self.launcher):('@echo off\n"'+node+'" "'+entry+'" %*\n').encode(),
               node:b'MZ-fixture-node',entry:b'#!/usr/bin/env node\n// fixture, never executed\n',
               package:json.dumps({'name':'@deepseek-ai/dsh','version':'0.1.5-rc.1','bin':{'dsh':'lib/bin.js'}}).encode()}
        def read(path,limit,keep=False):
            raw=files[path]
            self.assertLessEqual(len(raw),limit)
            value={'path':path,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
            if keep:value['raw']=raw
            return value
        return files,read

    def test_cmd_metachar_quotes_pass_as_data_not_shell(self):
        files,read=self.launcher_files()
        text='x < 4 & y > 1 | echo "quoted" %PATH% !HOME! ^ (z) \\" trailing\\\nnext line'
        self.req['research_request']=text
        with patch.object(helper,'_routing_file',side_effect=read),patch.object(helper,'_routing_exists',side_effect=lambda p: p in files):
            value=self.call_worker()
        self.assertTrue(value['status_ok'])
        record=value['research_artifact']
        self.assertEqual(record['prompt_transport_contract'],'reviewed_node_entry_direct_argv_no_shell_v1')
        self.assertEqual(record['prompt_sha256'],record['transport_prompt_sha256'])
        self.assertIn(text,self.commands[0][-1])
        self.assertTrue(self.commands[0][0].endswith('node.exe'))
        self.assertTrue(self.commands[0][1].endswith('bin.js'))
        self.assertFalse(any(arg.lower() in ('cmd.exe','call','/c','powershell.exe') for arg in self.commands[0]))

    def test_json_quote_growth_under_limit_is_preserved(self):
        self.req['input_artifact']['observations'][0]['label']='"\\'*2600
        value=self.call_worker()
        self.assertTrue(value['status_ok'])
        self.assertGreater(value['research_artifact']['prompt_transport']['argv_utf16_units'],10000)

    def test_json_escape_growth_over_limit_fails_before_model(self):
        self.req['input_artifact']['observations'][0]['label']='\x01'*6100
        value=self.call_worker()
        self.assertFalse(value['status_ok']);self.assertEqual(self.commands,[])
        self.assertEqual('RESEARCH_ARGV_UTF16_LIMIT',value['research_artifact']['failure_code'])
        self.assertTrue(value['research_artifact']['input_request_sha256'])

    def test_argv_length_boundary_counts_utf16_and_quotes(self):
        _,base=helper.real_research_command(Path('/fixture/dsh'),Path('/fixture/overlay'),'')
        overhead=base['argv_utf16_units']
        _,at=helper.real_research_command(Path('/fixture/dsh'),Path('/fixture/overlay'),'a'*(30000-overhead+2))
        self.assertEqual(at['argv_utf16_units'],30000)
        with self.assertRaises(helper.RoutingIdentityError):
            helper.real_research_command(Path('/fixture/dsh'),Path('/fixture/overlay'),'a'*(30000-overhead+3))
        _,utf16=helper.real_research_command(Path('/fixture/dsh'),Path('/fixture/overlay'),'\U0001f600'*50)
        self.assertEqual(utf16['argv_utf16_units'],overhead-2+100)

    def test_unreviewed_launcher_fails_closed(self):
        files,read=self.launcher_files()
        files[str(self.launcher)]=b'@echo off\npowershell echo unsafe\n'
        with patch.object(helper,'_routing_file',side_effect=read),patch.object(helper,'_routing_exists',side_effect=lambda p: p in files):
            value=self.call_worker()
        self.assertFalse(value['status_ok']);self.assertEqual(self.commands,[])
        self.assertIn('transport_rejected',value['research_artifact']['failure_reason'])

    def test_nul_prompt_rejected_without_invocation(self):
        self.req['research_request']='a\x00b'
        value=self.call_worker();self.assertFalse(value['status_ok']);self.assertEqual(self.commands,[])

    def test_real_outer_process_capture(self):
        obj=object.__new__(worker.LocalWorker)
        text='" \\ %PATH% !x! & | < > ^\n'+'z'*18000
        value=obj._run_process([sys.executable,'-c','import sys;sys.stdout.write(sys.argv[1])',text],
                               cwd=self.root,timeout=10,capture_full=True)
        self.assertEqual(value['returncode'],0)
        self.assertEqual(value['_stdout_full'],text)
        self.assertEqual(value['stdout'],text[-12000:])

    def test_existing_paired_capability_not_lost_to_version_bump(self):
        obj=object.__new__(worker.LocalWorker)
        obj._verified_release_manifest_runtime_capabilities=lambda:[]
        self.assertIn('paired_live_preflight_v1',obj.capabilities())

    def test_research_hash_binding_is_not_raw_source_verification(self):
        value=self.call_worker()
        self.assertEqual(value['source_hash_semantics'],'producer_claim_not_raw_source_verification')

    def test_preimage_rollback_behavior_and_reproduction(self):
        spec=importlib.util.spec_from_file_location('old_helper', B.parents[1]/'worker-proposal-parity/release120/tree/deepseek_harness_canary.py')
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        # Old overlay assumes ASCII paths; isolate its output protocol here.
        with patch.object(old,'write_session_overlay',side_effect=helper.write_session_overlay):
            self.assertTrue(self.call_helper(old)['status_ok'])
            self.reply['freqtrade_followup']['execution_contract']['documentation']='x'*12000
            self.assertFalse(self.call_helper(old)['status_ok'])
        self.assertTrue(self.call_helper()['status_ok'])

    def test_blind_and_other_methods_unchanged(self):
        for name, allowed in [('deepseek_harness_canary.py',{'real_research','profile_proof_valid','usage_from_sessions','_usage_values','_session_usage_records','_usage_provenance_links','research_profile_attestation'})]:
            def functions(path):
                tree=ast.parse(path.read_text())
                nodes=list(tree.body)
                for node in tree.body:
                    if isinstance(node,ast.ClassDef):nodes.extend(node.body)
                return {node.name:ast.dump(node) for node in nodes if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))}
            old=functions(B.parents[1]/'worker-publication/targets/v128/stage-v128'/name);new=functions(B.parent/'candidate'/name)
            for key in old.keys()|new.keys():
                if key not in allowed:self.assertEqual(old.get(key),new.get(key),(name,key))

    def test_model_input_hash_echo_required(self):
        self.model_hash_override='f'*64
        self.assertFalse(self.call_worker()['status_ok'])

    def test_profile_proof_tamper_matrix(self):
        for key,value in [('completed',False),('model_requests',2),('request_attempts',True),
                          ('tool_schemas',1),('output_tokens',8193),('input_sha256','f'*64),
                          ('nonce_sha256','f'*64),('response_sha256','f'*64)]:
            with self.subTest(key=key):
                self.proof_mutator=lambda x,k=key,v=value:{**x,k:v}
                self.assertFalse(self.call_worker()['status_ok'])


if __name__=='__main__':
    unittest.main(verbosity=2)
