"""Actual fixed six-file closure/capsule/CLI tests, never a native engine."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

WORKER=Path(__file__).resolve().parents[2]/'runtime/worker'
NAMES=('qf_freqtrade_backtesting_compare.py','qf_freqtrade_backtesting_profiles.json','qf_freqtrade_engineering_compare.py','qf_freqtrade_engineering_profiles.json','qf_freqtrade_engineering_strategy.py','qf_freqtrade_offline_exchange.py')
OLD_COMPARE_PIN='05e028eb5807569f81aec0862ad701c314da7d2b755f43f05bcd28d9fc51300f'
NEW_COMPARE_PIN='1e77a57daa60fb58bf0439bd9ae1d98c608c95688413bfa42208a91dd29e7ade'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def load(path):
    s=importlib.util.spec_from_file_location('closure_outer',path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def capsule(root,worker):
    binding={'contract':'freqtrade-core-maintenance-20261008-r1','task_id':'SYNTHETIC_CLOSURE_TASK','claim_id':'SYNTHETIC_CLOSURE_CLAIM','worker_generation':145,'package_hash':'1'*64,'source_hash':'2'*64,'manifest_identity':'3'*64,'ready_sha256':'4'*64}
    suffix=sha(canonical([binding[k] for k in ('task_id','claim_id','worker_generation','package_hash','source_hash','manifest_identity')]))[:32]
    request={'schema':'qf_freqtrade_offline_core_request_v1','input_id':'synthetic-core-futures-hourly-v1','run_name':'qf-ft-core-'+suffix,'timeout_seconds':120}
    python=Path(sys.executable).resolve()
    records=[{'version':v,'python':sys.executable,'python_sha256':sha(python.read_bytes()),'source_root':str(root/'SYNTHETIC_NOT_INSTALLED'),'sys_prefix':str(Path(sys.prefix).resolve())} for v in ('2026.8','2026.9')]
    # Pins derive independently from all SIX actual adjacent files, never from
    # the outer's RUNTIME_PINS constant; this catches the original stale pin.
    cap={'schema':'qf_core_outer_capsule_v1','binding':binding,'request':request,'runtime_records':records,'workspace_root':str(root),'delivery':{'runtime_pins':{name:sha((worker/name).read_bytes()) for name in NAMES}}}
    attempt=root/(request['run_name']+'-outer');attempt.mkdir()
    path=attempt/'capsule.json';path.write_bytes(canonical(cap))
    return cap,path,sha(path.read_bytes())
def cli(worker,path,pin):
    p=subprocess.run([sys.executable,'-I','-B',str(worker/'qf_freqtrade_core_outer.py'),'--fixed-core-child',str(path),pin],capture_output=True,text=True,timeout=15,env={'PATH':os.defpath,'PYTHONDONTWRITEBYTECODE':'1'})
    return {'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}

def legacy_counterexample(worker):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d).resolve();cap,path,pin=capsule(root,worker)
        outer=load(worker/'qf_freqtrade_core_outer.py')
        try:outer.load_capsule(str(path),pin)
        except ValueError as exc:reason=str(exc)
        else:raise AssertionError('legacy r2 unexpectedly accepted')
        run=cli(worker,path,pin)
        assert reason=='core_outer:fixed_runtime_pins' and run['returncode']==3
        assert not (root/cap['request']['run_name']).exists()
        assert not (path.parent/'call-outcome.json').exists()
        return {'schema':'qf_core_r2_stale_outer_pin_counterexample_v1','outer_sha256':sha((worker/'qf_freqtrade_core_outer.py').read_bytes()),'actual_runtime_pins':cap['delivery']['runtime_pins'],'outer_runtime_pins':outer.RUNTIME_PINS,'capsule_sha256':pin,'reason':reason,'native_cli':run,'core_call_started':False,'native_engine_started':False,'outcome_created':False}

class RuntimeClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.outer=load(WORKER/'qf_freqtrade_core_outer.py')
        self.cap,self.path,self.pin=capsule(self.root,WORKER)
    def assert_preflight_rejects(self,outer,reason):
        with self.assertRaisesRegex(ValueError,reason):outer.execute(str(self.path),self.pin)
        self.assertFalse((self.root/self.cap['request']['run_name']).exists())
        self.assertFalse((self.path.parent/'call-outcome.json').exists())
    def test_actual_six_paths_capsule_and_real_cli_call_real_abi(self):
        self.assertEqual(self.cap['delivery']['runtime_pins'],self.outer.RUNTIME_PINS)
        self.assertEqual(self.cap['delivery']['runtime_pins'][NAMES[0]],NEW_COMPARE_PIN)
        result=cli(WORKER,self.path,self.pin)
        self.assertEqual(result['returncode'],0,result['stderr'])
        outcome=json.loads((self.path.parent/'call-outcome.json').read_text())
        self.assertEqual(outcome['kind'],'RETURN')
        self.assertEqual(outcome['capsule_sha256'],self.pin)
        self.assertEqual(outcome['final_return']['status'],'HELD')
        self.assertEqual(outcome['final_return']['slots'],[])
        self.assertEqual(outcome['final_return']['failure_type'],'ValueError')
        self.assertEqual(outcome['final_return']['failure'],'engineering_compare:missing_file')
        receipt=json.loads((self.root/self.cap['request']['run_name']/'receipt.json').read_text())
        self.assertEqual(receipt,outcome['final_return'])
        self.assertIs(receipt['production_execution'],False)
        evidence={'schema':'qf_core_r3_actual_closure_cli_abi_evidence_v1','outer_path':str(WORKER/'qf_freqtrade_core_outer.py'),'outer_sha256':sha((WORKER/'qf_freqtrade_core_outer.py').read_bytes()),'actual_six_paths':[{'path':str(WORKER/name),'sha256':sha((WORKER/name).read_bytes())} for name in NAMES],'capsule':self.cap,'capsule_sha256':self.pin,'native_cli':result,'actual_outcome':outcome,'core_receipt':receipt,'actual_return_equals_receipt':True,'native_engine_started':False,'production_execution':False}
        Path(__file__).with_name('CLI_ABI_EVIDENCE.json').write_text(json.dumps(evidence,indent=2)+'\n')
    def test_old_capsule_pin_rejected_before_core_import(self):
        self.cap['delivery']['runtime_pins'][NAMES[0]]=OLD_COMPARE_PIN
        self.path.write_bytes(canonical(self.cap));self.pin=sha(self.path.read_bytes())
        self.assert_preflight_rejects(self.outer,'core_outer:fixed_runtime_pins')
    def copy_worker(self):
        copy=self.root/'isolated-worker';copy.mkdir()
        for name in (*NAMES,'qf_freqtrade_core_outer.py'):shutil.copyfile(WORKER/name,copy/name)
        return copy
    def test_mixed_old_compare_with_new_outer_rejected_before_import(self):
        worker=self.copy_worker();source=worker/NAMES[0]
        text=source.read_text()
        added='''                except BaseException as exc:
                    # Remember the first cancellation before fallible cleanup.
                    remember_failure(exc,'child_execution')
                    raise
'''
        cleanup='''                    if proc is not None:
                        try:q.confirm_child_exit(proc,state)
                        except BaseException as exc:
                            remember_failure(exc,'child_cleanup')
                            if pending_cancel is not None:raise pending_cancel
                            raise
'''
        self.assertEqual(text.count(added),1);self.assertEqual(text.count(cleanup),1)
        raw=text.replace(added,'').replace(cleanup,'                    if proc is not None:q.confirm_child_exit(proc,state)\n').encode()
        self.assertEqual(sha(raw),OLD_COMPARE_PIN)
        source.write_bytes(raw)
        self.assert_preflight_rejects(load(worker/'qf_freqtrade_core_outer.py'),'core_outer:runtime_pin:qf_freqtrade_backtesting_compare.py')
    def test_mixed_old_outer_with_new_compare_rejected(self):
        worker=self.copy_worker();path=worker/'qf_freqtrade_core_outer.py'
        raw=path.read_bytes().replace(NEW_COMPARE_PIN.encode(),OLD_COMPARE_PIN.encode())
        self.assertEqual(sha(raw),'673d1cf395d028b3453d95756742c059eba69bcccb0f8eccbc826d259b0a07a9')
        path.write_bytes(raw)
        self.assert_preflight_rejects(load(path),'core_outer:fixed_runtime_pins')
    def test_other_dependency_drift_rejected_before_import(self):
        worker=self.copy_worker();p=worker/NAMES[1];p.write_bytes(p.read_bytes()+b'\n')
        self.assert_preflight_rejects(load(worker/'qf_freqtrade_core_outer.py'),'core_outer:runtime_pin:qf_freqtrade_backtesting_profiles.json')

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--record-legacy':
        print(json.dumps(legacy_counterexample(Path(sys.argv[2]).resolve()),indent=2))
    else:unittest.main(verbosity=2)
