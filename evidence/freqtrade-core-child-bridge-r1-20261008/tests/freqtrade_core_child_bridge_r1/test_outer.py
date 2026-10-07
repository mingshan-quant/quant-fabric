"""Fixed ABI/outcome tests; one real zero-engine CLI preflight smoke."""
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_core_outer.py'
s=importlib.util.spec_from_file_location('outer_test',MODULE);outer=importlib.util.module_from_spec(s);s.loader.exec_module(outer)
FIELDS={'schema','capsule_sha256','kind','final_return','exception_type','call_seconds'}
class OuterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        b={'contract':'freqtrade-core-maintenance-20261008-r1','task_id':'SYNTHETIC_TASK','claim_id':'SYNTHETIC_CLAIM','worker_generation':144,'package_hash':'1'*64,'source_hash':'2'*64,'manifest_identity':'3'*64,'ready_sha256':'4'*64}
        suffix=outer.sha(outer.canonical([b[k] for k in ('task_id','claim_id','worker_generation','package_hash','source_hash','manifest_identity')]))[:32]
        self.request={'schema':'qf_freqtrade_offline_core_request_v1','input_id':'synthetic-core-futures-hourly-v1','run_name':'qf-ft-core-'+suffix,'timeout_seconds':120}
        py=Path(sys.executable).resolve();binary_pin=hashlib.sha256(py.read_bytes()).hexdigest()
        records=[{'version':v,'python':sys.executable,'python_sha256':binary_pin,'source_root':str(self.root/'SYNTHETIC_NOT_INSTALLED'),'sys_prefix':sys.prefix} for v in ('2026.8','2026.9')]
        self.cap={'schema':'qf_core_outer_capsule_v1','binding':b,'request':self.request,'runtime_records':records,'workspace_root':str(self.root),'delivery':{'runtime_pins':copy.deepcopy(outer.RUNTIME_PINS)}}
        self.attempt=self.root/(self.request['run_name']+'-outer');self.attempt.mkdir();self.path=self.attempt/'capsule.json';self.write_cap()
    def write_cap(self,raw=None):
        raw=outer.canonical(self.cap) if raw is None else raw;self.path.write_bytes(raw);self.pin=outer.sha(raw)
    def run_stub(self,returned=None,exc=None):
        calls=[]
        def call(request,records,root):
            calls.append((request,records,root))
            (root/request['run_name']).mkdir();(root/request['run_name']/'receipt.json').write_text('{"status":"COMPLETE_SYNTHETIC_CORE_ENGINEERING"}')
            if exc is not None:raise exc
            return returned
        with patch.object(outer,'load_core',return_value=SimpleNamespace(run_comparison_request=call)):
            result=outer.execute(str(self.path),self.pin)
        return result,calls,json.loads((self.attempt/'call-outcome.json').read_text())
    def test_actual_return_is_preserved_once_with_exact_fields(self):
        value={'status':'UNKNOWN','schema':'SYNTHETIC_RETURN','comparisons':[{'exact_native_equal':{'x':False}}]}
        result,calls,disk=self.run_stub(value);self.assertEqual(result,disk);self.assertEqual(set(disk),FIELDS)
        self.assertEqual(disk['kind'],'RETURN');self.assertEqual(disk['final_return'],value);self.assertEqual(len(calls),1)
        self.assertEqual(calls[0],(self.request,self.cap['runtime_records'],self.root));self.assertFalse((self.attempt/'call-outcome.partial.json').exists())
        self.assertIsNone(disk['exception_type'])
    def test_raised_exception_is_type_only_not_stale_complete(self):
        result,calls,disk=self.run_stub(exc=RuntimeError('SECRET_LIKE_DO_NOT_SERIALIZE'))
        self.assertEqual(disk['kind'],'EXCEPTION');self.assertEqual(disk['exception_type'],'RuntimeError');self.assertIsNone(disk['final_return']);self.assertEqual(len(calls),1)
        self.assertNotIn('SECRET_LIKE',(self.attempt/'call-outcome.json').read_text());self.assertEqual(set(disk),FIELDS)
    def test_baseexception_cancel_is_captured(self):
        result,calls,disk=self.run_stub(exc=KeyboardInterrupt('DO_NOT_SERIALIZE_CANCEL'))
        self.assertEqual(disk['kind'],'EXCEPTION');self.assertEqual(disk['exception_type'],'KeyboardInterrupt');self.assertEqual(len(calls),1)
    def test_normal_return_exit0_does_not_mean_compatible(self):
        value={'status':'COMPLETE_SYNTHETIC_CORE_ENGINEERING','comparisons':[{'exact_native_equal':{'native_trade_list':False}}]}
        with patch.object(outer,'load_core',return_value=SimpleNamespace(run_comparison_request=lambda *a:value)),patch.object(sys,'argv',[str(MODULE),'--fixed-core-child',str(self.path),self.pin]):
            self.assertEqual(outer.main(),0)
        self.assertEqual(json.loads((self.attempt/'call-outcome.json').read_text())['final_return'],value)
    def test_serialization_failure_is_unknown_not_return(self):
        with patch.object(sys,'stderr',io.StringIO()) as err:result,calls,disk=self.run_stub({'value':float('nan')})
        self.assertEqual(disk['kind'],'UNKNOWN');self.assertIsNone(disk['final_return']);self.assertIsNone(disk['exception_type']);self.assertIn('SERIALIZATION_UNKNOWN:ValueError',err.getvalue());self.assertEqual(len(calls),1)
    def test_wrong_return_type_is_unknown(self):
        with patch.object(sys,'stderr',io.StringIO()):result,calls,disk=self.run_stub([])
        self.assertEqual(disk['kind'],'UNKNOWN');self.assertIsNone(disk['final_return'])
    def test_capsule_hash_drift_rejects_before_import(self):
        with patch.object(outer,'load_core') as load:
            with self.assertRaisesRegex(ValueError,'capsule_drift'):outer.execute(str(self.path),'f'*64)
        load.assert_not_called()
    def test_duplicate_nested_key_rejected(self):
        self.write_cap(outer.canonical(self.cap).replace(b'"contract":',b'"contract":"wrong","contract":',1))
        with self.assertRaisesRegex(ValueError,'duplicate_json_key'):outer.load_capsule(str(self.path),self.pin)
    def test_nonfinite_json_rejected(self):
        self.write_cap(outer.canonical(self.cap).replace(b'"worker_generation":144',b'"worker_generation":NaN'))
        with self.assertRaisesRegex(ValueError,'nonfinite_json'):outer.load_capsule(str(self.path),self.pin)
    def test_extra_command_field_rejected(self):
        self.cap['argv']=['arbitrary'];self.write_cap()
        with self.assertRaisesRegex(ValueError,'capsule_fields'):outer.load_capsule(str(self.path),self.pin)
    def test_task_cannot_change_recipe_or_deadline(self):
        self.cap['request']['timeout_seconds']=119;self.write_cap()
        with self.assertRaisesRegex(ValueError,'fixed_run_deadline'):outer.load_capsule(str(self.path),self.pin)
    def test_runtime_order_rejected(self):
        self.cap['runtime_records'].reverse();self.write_cap()
        with self.assertRaisesRegex(ValueError,'runtime_order'):outer.load_capsule(str(self.path),self.pin)
    def test_independent_interpreter_hash_checked(self):
        self.cap['runtime_records'][0]['python_sha256']='f'*64;self.write_cap()
        with self.assertRaisesRegex(ValueError,'outer_interpreter_sha256'):outer.load_capsule(str(self.path),self.pin)
    def test_delivery_pin_drift_rejected_before_import(self):
        self.cap['delivery']['runtime_pins']['qf_freqtrade_backtesting_compare.py']='f'*64;self.write_cap()
        with self.assertRaisesRegex(ValueError,'fixed_runtime_pins'):outer.load_capsule(str(self.path),self.pin)
    def test_capsule_escape_rejected(self):
        wrong=self.root/'capsule.json';wrong.write_bytes(self.path.read_bytes())
        with self.assertRaisesRegex(ValueError,'capsule_attempt_identity'):outer.load_capsule(str(wrong),self.pin)
    def test_symlink_capsule_rejected(self):
        other=self.attempt/'capsule-original.json';self.path.rename(other)
        try:self.path.symlink_to(other)
        except (OSError,NotImplementedError):self.skipTest('symlink privilege unavailable')
        with self.assertRaisesRegex(ValueError,'path_identity'):outer.load_capsule(str(self.path),self.pin)
    def test_existing_run_cannot_be_reused(self):
        (self.root/self.request['run_name']).mkdir()
        with self.assertRaisesRegex(ValueError,'existing_core_run'):outer.load_capsule(str(self.path),self.pin)
    def test_fsync_failure_retains_partial_without_retry(self):
        with patch.object(outer.os,'fsync',side_effect=OSError('SYNTHETIC_FSYNC')),patch.object(outer.os,'link') as link:
            with self.assertRaises(OSError):outer.publish_outcome(self.attempt,{'kind':'SYNTHETIC'})
        link.assert_not_called();self.assertTrue((self.attempt/'call-outcome.partial.json').exists());self.assertFalse((self.attempt/'call-outcome.json').exists())
        with self.assertRaisesRegex(ValueError,'existing_outcome_no_retry'):outer.load_capsule(str(self.path),self.pin)
    def test_atomic_publish_cannot_overwrite_racing_outcome(self):
        target=self.attempt/'call-outcome.json';native_link=os.link
        def race(src,dst):target.write_bytes(b'ORIGINAL_RACE');return native_link(src,dst)
        with patch.object(outer.os,'link',side_effect=race):
            with self.assertRaises(FileExistsError):outer.publish_outcome(self.attempt,{'kind':'SYNTHETIC'})
        self.assertEqual(target.read_bytes(),b'ORIGINAL_RACE');self.assertTrue((self.attempt/'call-outcome.partial.json').exists())
    def test_wrong_cli_shape_rejects_before_import(self):
        with patch.object(sys,'argv',[str(MODULE),'--arbitrary','x']),patch.object(outer,'load_core') as load,patch.object(sys,'stderr',io.StringIO()):self.assertEqual(outer.main(),2)
        load.assert_not_called()
    def test_real_cli_real_abi_zero_engine_preflight(self):
        # Missing synthetic source deliberately stops core before any Popen.
        proc=subprocess.run([sys.executable,'-I','-B',str(MODULE),'--fixed-core-child',str(self.path),self.pin],capture_output=True,text=True,timeout=15,env={'PATH':os.defpath,'PYTHONDONTWRITEBYTECODE':'1'})
        self.assertEqual(proc.returncode,0,proc.stderr)
        out=json.loads((self.attempt/'call-outcome.json').read_text());self.assertEqual(out['kind'],'RETURN')
        self.assertEqual(out['final_return']['status'],'HELD');self.assertEqual(out['final_return']['slots'],[])
        self.assertEqual(json.loads((self.root/self.request['run_name']/'receipt.json').read_text()),out['final_return'])
if __name__=='__main__':unittest.main(verbosity=2)
