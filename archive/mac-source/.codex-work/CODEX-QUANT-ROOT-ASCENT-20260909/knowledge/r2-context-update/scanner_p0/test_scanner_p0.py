"""Offline collector tests: no subprocess, network or denied-command replay."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SCRIPT = HERE/'read_scanner_p0.py'
spec = importlib.util.spec_from_file_location('scanner_reader_unexecuted',SCRIPT)
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.command = 'SYNTHETIC_NOT_EXECUTED'
        self.digest = reader.sha(self.command.encode())
        self.event = {'timestamp':'2026-09-09T12:56:00Z','command':self.command,
                      'action':'block','status':'analysis_incomplete',
                      'findings':[{'rule_id':'analysis_incomplete','description':'SECRET_SENTINEL'}],
                      'token':'SECRET_SENTINEL','other_command':'DO_NOT_EXPORT'}

    def test_three_metadata_only_argv_shapes(self):
        self.assertEqual(reader.metadata_argv('/fixture/tirith','version_provenance'),
                         ['/fixture/tirith','version','--provenance'])
        self.assertEqual(reader.metadata_argv('/fixture/tirith','help'),['/fixture/tirith','--help'])
        self.assertEqual(reader.metadata_argv('/fixture/tirith','check_help'),['/fixture/tirith','check','--help'])
        with self.assertRaises(ValueError):reader.metadata_argv('/fixture/tirith','check')

    def test_command_operand_refused_before_process_creation(self):
        with patch.object(reader.subprocess,'Popen') as popen:
            with self.assertRaises(ValueError):
                reader.metadata_process(['/fixture/tirith','check','--',self.command])
            popen.assert_not_called()

    def test_actual_call_fingerprint_never_returns_command(self):
        call = {'function':{'name':'terminal','arguments':json.dumps({'command':self.command})}}
        self.assertEqual(reader.fingerprint_call(call),self.digest)

    def test_nonterminal_and_malformed_call_refused(self):
        for call in ({'function':{'name':'execute_code','arguments':{'code':self.command}}},
                     {'function':{'name':'terminal','arguments':'{bad'}}):
            with self.assertRaises(ValueError):reader.fingerprint_call(call)

    def test_audit_exact_whitelist_no_secrets_or_commands(self):
        projected = reader.event_projection(self.event,{self.digest})
        self.assertEqual(set(projected),{'timestamp','command_sha256','rule_ids','action','status'})
        self.assertEqual(projected['rule_ids'],['analysis_incomplete'])
        self.assertNotIn('SECRET_SENTINEL',json.dumps(projected))
        self.assertNotIn(self.command,json.dumps(projected))
        self.assertNotIn('DO_NOT_EXPORT',json.dumps(projected))

    def test_unrelated_command_and_time_excluded(self):
        self.assertIsNone(reader.event_projection(self.event,{'0'*64}))
        for stamp in ('2026-09-09T12:54:59Z','2026-09-09T12:58:00Z','PRIVATE_SENTINEL'):
            event = dict(self.event,timestamp=stamp)
            self.assertIsNone(reader.event_projection(event,{self.digest}))

    def test_window_includes_all_of_1257_minute(self):
        self.assertIsNotNone(reader.event_projection(dict(self.event,timestamp='2026-09-09T12:57:59Z'),{self.digest}))

    def test_existing_hash_without_raw_command(self):
        event = dict(self.event,command_hash='sha256:'+self.digest)
        del event['command']
        self.assertEqual(reader.event_projection(event,{self.digest})['command_sha256'],self.digest)

    def test_unsafe_rule_and_unknown_status_not_exported(self):
        event = dict(self.event,rule_ids=['api_key_secret','https://private','valid_rule'],
                     findings=[],status='SECRET_SENTINEL',action='DO_NOT_EXPORT')
        projected = reader.event_projection(event,{self.digest})
        self.assertEqual(projected['rule_ids'],['valid_rule'])
        self.assertNotIn('status',projected);self.assertNotIn('action',projected)

    def test_metadata_outputs_only_safe_tokens_and_hashes(self):
        result = {'stdout':b'tirith 0.9.1\n--json --shell posix --non-interactive\nSECRET_SENTINEL',
                  'stderr':b'error: unexpected argument PRIVATE_SENTINEL', 'returncode':1,'limit':None}
        output = reader.summarize_metadata('check_help',result)
        self.assertEqual(output['version_tokens'],['0.9.1'])
        self.assertEqual(output['stderr_category'],'CLI_ARGUMENT_ERROR_TEXT')
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(output))
        self.assertNotIn('SECRET_SENTINEL',json.dumps(output))
        self.assertEqual(output['returncode'],1)

    def test_empty_block_output_does_not_claim_rule(self):
        output = reader.summarize_metadata('help',{'stdout':b'','stderr':b'','returncode':1,'limit':None})
        self.assertEqual(output['version_tokens'],[])
        self.assertEqual(output['stderr_category'],'EMPTY')
        self.assertNotIn('policy_decision',output)

    def test_cutoff_and_not_before_guards_do_not_wait(self):
        with self.assertRaises(ValueError):
            reader.gate('2026-09-09T17:09:44Z',datetime(2026,9,9,17,24,44,tzinfo=timezone.utc))
        reader.gate('2026-09-09T17:09:44Z',datetime(2026,9,9,17,25,tzinfo=timezone.utc))
        with self.assertRaises(ValueError):
            reader.gate('2026-09-09T17:15:00Z',datetime(2026,9,9,17,25,tzinfo=timezone.utc))

    def test_duplicate_keys_and_nonfinite_rejected(self):
        for raw in ('{"command_hash":"a","command_hash":"b"}','{"time":NaN}'):
            with self.assertRaises(ValueError):reader.strict_json(raw)

    def test_bounded_tail_skips_bad_history_and_truncated_final_row(self):
        with tempfile.TemporaryDirectory(dir=HERE,prefix='scanner-fixture-') as temporary:
            path = Path(temporary)/'audit.jsonl'
            path.write_bytes(b'{malformed historical}\n'+json.dumps(self.event).encode()+b'\n{"timestamp":')
            def plain(p, _roots):
                fd = os.open(p,os.O_RDONLY)
                return fd,Path(p),os.fstat(fd)
            with patch.object(reader,'plain_file',plain):
                result = reader.audit_tail(path,{self.digest})
            self.assertEqual(len(result['events']),1)
            self.assertEqual(result['malformed_or_oversize_rows'],2)
            self.assertTrue(result['absence_is_not_proof'])

    def test_row_bound_and_tail_scope_are_explicit(self):
        with tempfile.TemporaryDirectory(dir=HERE,prefix='scanner-fixture-') as temporary:
            path = Path(temporary)/'audit.jsonl'
            path.write_bytes(b'{}\n'*20+json.dumps(self.event).encode()+b'\n')
            def plain(p, _roots):
                fd = os.open(p,os.O_RDONLY)
                return fd,Path(p),os.fstat(fd)
            with patch.object(reader,'plain_file',plain),patch.object(reader,'MAX_ROWS',3):
                result = reader.audit_tail(path,{self.digest})
            self.assertTrue(result['row_limit_hit'])
            self.assertLessEqual(result['rows_examined_max'],3)

    def test_no_hash_means_no_audit_file_read(self):
        with patch.object(reader,'plain_file') as plain:
            with self.assertRaises(ValueError):reader.audit_tail('/not/read',set())
            plain.assert_not_called()

    def test_script_compiles_and_native_modules_never_imported(self):
        text = SCRIPT.read_text();compile(text,str(SCRIPT),'exec')
        imports = [ast.unparse(n) for n in ast.walk(ast.parse(text)) if isinstance(n,(ast.Import,ast.ImportFrom))]
        self.assertFalse(any('hermes' in n or 'tools.tirith' in n for n in imports))
        self.assertNotIn('check_command_security(',text)
        self.assertNotIn('shell=True',text)
        self.assertNotIn('ssh ',text)


def safety(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn'):
        raise RuntimeError('REAL_NETWORK_AND_PROCESSES_FORBIDDEN')
    if event=='open' and not isinstance(args[0],int):
        path,mode,flags=args
        p=Path(path).absolute()
        assert not str(p).startswith(('/opt/quant-fabric','/root/')),'NO_HUB_OR_SECRET_READ'
        if (mode and any(c in mode for c in 'wax+')) or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC):
            assert p.is_relative_to(HERE),'LOCAL_OUTPUT_SCOPE'


if __name__=='__main__':
    sys.addaudithook(safety)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CollectorTests))
    report={'success':result.wasSuccessful(),'tests_run':result.testsRun,
            'failures':len(result.failures),'errors':len(result.errors),
            'collector_sha256':hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
            'test_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'collector_main_executed':False,'real_subprocesses':0,'ssh_calls':0,
            'real_audit_logs_read':0,'denied_command_replays':0,'independent_acceptance':False}
    (HERE/'test_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
