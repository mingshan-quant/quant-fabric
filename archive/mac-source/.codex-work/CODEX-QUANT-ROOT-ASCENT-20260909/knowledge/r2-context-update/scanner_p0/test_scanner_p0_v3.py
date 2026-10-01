"""Offline v3 checks: synthetic ownership, no real process/network/Hub reads."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_scanner_p0_v2 as prior

SCRIPT = HERE/'read_scanner_p0_v3.py'
reader = prior.load('scanner_v3_unexecuted', SCRIPT)
prior.reader = reader
prior.V2 = SCRIPT
prior.original.reader = reader
prior.original.SCRIPT = SCRIPT


class CollectorV3Regression(prior.CollectorV2Regression):
    pass


class FiniteV3Diagnostics(prior.FiniteDiagnosticTests):
    def test_guard_conditions_and_read_scopes_unchanged(self):
        for name in ('ROOT','HOME','INSTALL_LINK','SESSION','CALL_IDS','START','END','NOT_BEFORE',
                     'MAX_TAIL','MAX_ROWS','MAX_LINE','MAX_OUTPUT','AUDIT_ROOTS','BINARY_ROOTS',
                     'ACTION_VALUES','STATUS_VALUES'):
            self.assertEqual(getattr(prior.old,name),getattr(reader,name),name)
        self.assertEqual(reader.REQUIRE_CODES - prior.load('v2_pin', HERE/'read_scanner_p0_v2.py').REQUIRE_CODES,
                         {'NOT_REGULAR_BINARY_FILE'})

    def test_only_existing_require_and_main_functions_change(self):
        def functions(path):
            return {n.name:ast.dump(n) for n in ast.parse(path.read_text()).body
                    if isinstance(n,ast.FunctionDef)}
        before, after = functions(prior.V1), functions(SCRIPT)
        for name in before.keys()-{'require','main'}:
            self.assertEqual(before[name], after[name], name)
        self.assertEqual(after.keys()-before.keys(),
                         {'set_stage','diagnostic_code','failure_record','binary_observation','binary_metadata'})


class BinaryObservationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=HERE, prefix='binary-fixture-')
        self.root = Path(self.directory.name)
        self.path = self.root/'tirith'
        self.raw = b'INERT_SYNTHETIC_BINARY_NOT_EXECUTED'
        self.path.write_bytes(self.raw)
        self.real_fstat = os.fstat

    def tearDown(self):
        reader.set_stage('entry')
        self.directory.cleanup()

    def fake_stat(self, uid=65001, gid=65002, mode=0o755, size=None):
        def result(fd):
            value = self.real_fstat(fd)
            fields = ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_gid','st_mode')
            values = {key:getattr(value,key) for key in fields}
            values.update(st_uid=uid, st_gid=gid, st_mode=stat.S_IFREG|mode)
            if size is not None:
                values['st_size'] = size
            return SimpleNamespace(**values)
        return result

    def observe(self, uid=65001, gid=65002, mode=0o755):
        with patch.object(reader,'BINARY_ROOTS',(self.root,)), \
             patch.object(reader.os,'fstat',side_effect=self.fake_stat(uid,gid,mode)):
            return reader.binary_observation(self.path)

    def test_nonroot_numeric_ownership_and_hash_without_name_lookup(self):
        binary = self.observe()
        self.assertEqual((binary['uid'],binary['gid']), (65001,65002))
        self.assertEqual(binary['sha256'],hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(binary['ownership_classification'],'NON_ROOT_OWNED')
        self.assertEqual(binary['metadata_skip_reasons'],['NOT_ROOT_OWNED'])
        self.assertFalse(binary['metadata_execution_allowed'])

    def test_untrusted_binary_skips_all_metadata_processes(self):
        binary = self.observe()
        with patch.object(reader,'metadata_process') as process, \
             patch.object(reader.subprocess,'Popen') as popen, patch.object(reader,'file_hash') as trusted:
            output = reader.binary_metadata(binary)
        process.assert_not_called(); popen.assert_not_called(); trusted.assert_not_called()
        self.assertEqual(output,{'status':'SKIP_METADATA_EXECUTION','reasons':['NOT_ROOT_OWNED'],'probes':[]})

    def test_root_gid_numeric_does_not_imply_root_group_requirement(self):
        binary = self.observe(uid=0, gid=65002)
        self.assertEqual(binary['ownership_classification'],'ROOT_OWNED')
        self.assertEqual(binary['gid'],65002)
        self.assertTrue(binary['metadata_execution_allowed'])

    def test_writable_or_nonexecutable_root_binary_still_skips(self):
        for mode, reason in ((0o775,'GROUP_OR_WORLD_WRITABLE'),(0o644,'NOT_EXECUTABLE')):
            with self.subTest(mode=mode):
                binary = self.observe(uid=0,mode=mode)
                self.assertIn(reason,binary['metadata_skip_reasons'])
                with patch.object(reader,'metadata_process') as process:
                    self.assertEqual(reader.binary_metadata(binary)['status'],'SKIP_METADATA_EXECUTION')
                    process.assert_not_called()

    def test_root_owned_664_wrapper_read_gate_unchanged(self):
        with patch.object(reader.os,'fstat',side_effect=self.fake_stat(uid=0,gid=0,mode=0o664)):
            result = reader.file_hash(self.path,(self.root,))
        self.assertEqual(result['mode'],'0o664')
        self.assertEqual(result['sha256'],hashlib.sha256(self.raw).hexdigest())
        with patch.object(reader.os,'fstat',side_effect=self.fake_stat(uid=65001)):
            with self.assertRaises(reader.ProbeFailure) as caught:
                reader.file_hash(self.path,(self.root,))
        self.assertEqual(caught.exception.code,'NOT_ROOT_OWNED_REGULAR_FILE')

    def test_outside_allowlist_never_opened(self):
        with patch.object(reader,'BINARY_ROOTS',(self.root/'other',)), patch.object(reader.os,'open') as opened:
            with self.assertRaises(reader.ProbeFailure) as caught:
                reader.binary_observation(self.path)
        opened.assert_not_called()
        self.assertEqual(caught.exception.code,'PATH_OUTSIDE_ALLOWLIST')

    def test_oversized_binary_fails_before_content_read(self):
        with patch.object(reader,'BINARY_ROOTS',(self.root,)), \
             patch.object(reader.os,'fstat',side_effect=self.fake_stat(size=64*1024*1024+1)):
            with self.assertRaises(reader.ProbeFailure) as caught:
                reader.binary_observation(self.path)
        self.assertEqual(caught.exception.code,'FILE_HASH_SIZE_BOUND')

    def test_owner_change_during_hash_rejected(self):
        values = [self.fake_stat(uid=0),self.fake_stat(uid=65001)]
        with patch.object(reader,'BINARY_ROOTS',(self.root,)), \
             patch.object(reader.os,'fstat',side_effect=lambda fd:values.pop(0)(fd)):
            with self.assertRaises(reader.ProbeFailure) as caught:
                reader.binary_observation(self.path)
        self.assertEqual(caught.exception.code,'FILE_CHANGED_DURING_HASH')

    def test_trusted_metadata_rechecks_original_execution_guard_each_time(self):
        binary = self.observe(uid=0,gid=0)
        trusted = {k:binary[k] for k in ('path','sha256','bytes','uid','mode')}
        result = {'stdout':b'tirith 0.0.0\n','stderr':b'','returncode':0,'limit':None}
        with patch.object(reader,'file_hash',return_value=trusted) as hashed, \
             patch.object(reader,'binary_observation',return_value=binary), \
             patch.object(reader,'metadata_process',return_value=result) as process:
            metadata = reader.binary_metadata(binary)
        self.assertEqual(hashed.call_count,3)
        for call in hashed.call_args_list:
            self.assertEqual(call.args,(binary['path'],reader.BINARY_ROOTS,True))
        self.assertEqual([call.args[0][1:] for call in process.call_args_list],
                         [['version','--provenance'],['--help'],['check','--help']])
        self.assertEqual(len(metadata['probes']),3)

    def test_trust_loss_before_probe_does_not_execute(self):
        binary = self.observe(uid=0)
        with patch.object(reader,'file_hash',side_effect=reader.ProbeFailure('NOT_ROOT_OWNED_REGULAR_FILE')), \
             patch.object(reader,'metadata_process') as process:
            with self.assertRaises(reader.ProbeFailure):
                reader.binary_metadata(binary)
            process.assert_not_called()

    def test_mocked_main_continues_wrappers_calls_audit_after_skip(self):
        binary = self.observe()
        install = self.root/'06_services/hermes/native-fixture'
        install.mkdir(parents=True)
        digest = 'a'*64
        calls = {'status':'EXACT_EXISTING_CALLS_HASHED_NOT_REPLAYED','calls':[{'command_sha256':digest}]}
        output = io.StringIO()
        argv = ['collector','--main-final-ssh-cutoff','2026-09-09T17:07:35Z',
                '--binary',str(self.path),'--audit-log',str(self.root/'synthetic.jsonl')]
        with patch.object(sys,'argv',argv), patch.object(reader,'gate'), \
             patch.object(reader.signal,'alarm'), patch.object(reader,'host_identity',return_value={'synthetic':True}), \
             patch.object(reader,'binary_observation',return_value=binary), \
             patch.object(reader,'ROOT',self.root), patch.object(reader,'INSTALL_LINK',install), \
             patch.object(reader,'file_hash',return_value={'uid':0,'mode':'0o664'}) as wrappers, \
             patch.object(reader,'existing_call_fingerprints',return_value=calls) as fingerprints, \
             patch.object(reader,'audit_tail',return_value={'events':[]}) as audits, \
             patch.object(reader,'metadata_process') as process, \
             patch.object(reader.subprocess,'Popen') as popen, redirect_stdout(output):
            reader.main()
        value = json.loads(output.getvalue())
        self.assertEqual(wrappers.call_count,2)
        self.assertEqual([call.args[0].name for call in wrappers.call_args_list],['tirith_security.py','approval.py'])
        fingerprints.assert_called_once(); audits.assert_called_once()
        self.assertEqual(audits.call_args.args[1],{digest})
        process.assert_not_called(); popen.assert_not_called()
        self.assertEqual(value['metadata_execution']['status'],'SKIP_METADATA_EXECUTION')
        self.assertEqual(value['metadata_probes'],[])
        self.assertEqual(value['binary']['uid'],65001)
        self.assertFalse(value['subject_failure_established'])
        self.assertEqual(value['collector_revision'],3)

    def test_earlier_collector_and_runtime_pins_preserved(self):
        self.assertEqual(hashlib.sha256((HERE/'read_scanner_p0_v2.py').read_bytes()).hexdigest(),
                         'f338ee7920a24051a9ae37c0b532493fa3ef15e1859314cc8af95fc18743bdff')
        self.assertEqual(hashlib.sha256((HERE/'runtime.json').read_bytes()).hexdigest(),prior.FIRST_RUNTIME_SHA)


if __name__ == '__main__':
    sys.addaudithook(prior.original.safety)
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(cls)
                              for cls in (CollectorV3Regression,FiniteV3Diagnostics,BinaryObservationTests))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'success':result.wasSuccessful(),'tests_run':result.testsRun,
              'failures':len(result.failures),'errors':len(result.errors),
              'collector_sha256':hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
              'test_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'v1_runtime_preserved_sha256':prior.FIRST_RUNTIME_SHA,
              'require_codes':len(reader.REQUIRE_CODES),'collector_main_executed_with_mocks_only':True,
              'real_subprocesses':0,'ssh_calls':0,'real_audit_logs_read':0,'denied_command_replays':0,
              'context_files_changed':False,'subject_failure_established':False}
    (HERE/'v3_test_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
