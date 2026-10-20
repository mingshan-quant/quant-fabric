"""Actual r4 full closure/real ABI preflight and Windows relative path format."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path,PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest

WORKER=Path(__file__).resolve().parents[2]/'runtime/worker'
NAMES=('qf_freqtrade_backtesting_compare.py','qf_freqtrade_backtesting_profiles.json','qf_freqtrade_engineering_compare.py','qf_freqtrade_engineering_profiles.json','qf_freqtrade_engineering_strategy.py','qf_freqtrade_offline_exchange.py')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def load(path):
    s=importlib.util.spec_from_file_location('r4_outer_test',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class ClosureTests(unittest.TestCase):
    def test_real_cli_uses_actual_six_hashes_calls_actual_abi_then_held_before_engine(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();binding={'contract':'freqtrade-core-maintenance-20261008-r1','task_id':'SYNTHETIC_R4_TASK','claim_id':'SYNTHETIC_R4_CLAIM','worker_generation':147,'package_hash':'1'*64,'source_hash':'2'*64,'manifest_identity':'3'*64,'ready_sha256':'4'*64}
            suffix=sha(canonical([binding[k] for k in ('task_id','claim_id','worker_generation','package_hash','source_hash','manifest_identity')]))[:32]
            request={'schema':'qf_freqtrade_offline_core_request_v1','input_id':'synthetic-core-futures-hourly-v1','run_name':'qf-ft-core-'+suffix,'timeout_seconds':120}
            records=[{'version':v,'python':sys.executable,'python_sha256':sha(Path(sys.executable).resolve().read_bytes()),'source_root':str(root/'SYNTHETIC_NOT_INSTALLED'),'sys_prefix':str(Path(sys.prefix).resolve())} for v in ('2026.8','2026.9')]
            pins={name:sha((WORKER/name).read_bytes()) for name in NAMES};outer=load(WORKER/'qf_freqtrade_core_outer.py');self.assertEqual(pins,outer.RUNTIME_PINS)
            cap={'schema':'qf_core_outer_capsule_v1','binding':binding,'request':request,'runtime_records':records,'workspace_root':str(root),'delivery':{'runtime_pins':pins}}
            attempt=root/(request['run_name']+'-outer');attempt.mkdir();path=attempt/'capsule.json';path.write_bytes(canonical(cap));pin=sha(path.read_bytes())
            p=subprocess.run([sys.executable,'-I','-B',str(WORKER/'qf_freqtrade_core_outer.py'),'--fixed-core-child',str(path),pin],capture_output=True,text=True,timeout=15,env={'PATH':os.defpath,'PYTHONDONTWRITEBYTECODE':'1'})
            self.assertEqual(p.returncode,0,p.stderr);outcome=json.loads((attempt/'call-outcome.json').read_text());self.assertEqual(outcome['kind'],'RETURN');self.assertEqual(outcome['final_return']['status'],'HELD');self.assertEqual(outcome['final_return']['slots'],[]);self.assertEqual(outcome['final_return']['failure'],'engineering_compare:missing_file')
            receipt=json.loads((root/request['run_name']/'receipt.json').read_text());self.assertEqual(receipt,outcome['final_return'])
            evidence={'schema':'qf_core_r4_actual_cli_abi_evidence_v1','capsule':cap,'capsule_sha256':pin,'runtime_files':[{'path':str(WORKER/n),'sha256':pins[n]} for n in NAMES],'outer_sha256':sha((WORKER/'qf_freqtrade_core_outer.py').read_bytes()),'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'actual_outcome':outcome,'actual_return_equals_receipt':True,'native_engine_started':False,'scope':'Linux Python actual CLI/ABI preflight only; Windows native metadata branch not executed here'}
            Path(__file__).with_name('CLI_ABI_EVIDENCE.json').write_text(json.dumps(evidence,indent=2)+'\n')
    def test_windows_relative_export_path_matches_consumer_posix_contract(self):
        base=PureWindowsPath('D:/synthetic-attempt/2026.8');target=base/'exports/rows-96-repeat-0.json'
        self.assertEqual(target.relative_to(base).as_posix(),'exports/rows-96-repeat-0.json')
        source=(WORKER/NAMES[0]).read_text();self.assertIn("'path':target.relative_to(directory).as_posix()",source)
    def test_mixed_runtime_bytes_rejected_before_core_import(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in (*NAMES,'qf_freqtrade_core_outer.py'):shutil.copyfile(WORKER/name,root/name)
            path=root/NAMES[0];path.write_bytes(path.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'runtime_pin:qf_freqtrade_backtesting_compare.py'):load(root/'qf_freqtrade_core_outer.py').load_core()
if __name__=='__main__':unittest.main(verbosity=2)
