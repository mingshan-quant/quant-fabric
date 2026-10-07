"""Bounded core contract tests; native outputs are actual synthetic core runs."""
import base64
import gzip
import hashlib
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

DELIVERY=Path(__file__).resolve().parents[2]
MODULE=DELIVERY/'runtime/worker/qf_freqtrade_backtesting_compare.py'
spec=importlib.util.spec_from_file_location('fixed_core_test',MODULE)
core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)

class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native_tmp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.native_tmp.cleanup)
        cls.native_root=Path(cls.native_tmp.name)
        archive=json.loads((DELIVERY/'native/native-exports.json').read_text())
        assert len(archive['members'])==12
        for item in archive['members']:
            relative=Path(item['path']);assert not relative.is_absolute() and '..' not in relative.parts
            raw=gzip.decompress(base64.b64decode(item['gzip_base64'],validate=True))
            assert len(raw)==item['size_bytes']<=core.MAX_REPORT and hashlib.sha256(raw).hexdigest()==item['sha256']
            p=cls.native_root/relative;p.parent.mkdir(parents=True,exist_ok=True);assert not p.exists();p.write_bytes(raw)
        for v in ('2026.8','2026.9'):
            shutil.copyfile(DELIVERY/'native'/v/'result.json',cls.native_root/v/'result.json')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.request=dict(schema='qf_freqtrade_offline_core_request_v1',input_id='synthetic-core-futures-hourly-v1',run_name='qf-ft-core-test',timeout_seconds=30)
    def test_actual_native_outputs_validate(self):
        for v in ('2026.8','2026.9'):
            d=self.native_root/v;r=json.loads((d/'result.json').read_text())
            runs=core.validate_report(r,r['runtime'],d)
            self.assertEqual([len(x['native_trade_list']) for x in runs],[14,14,61,61,247,247])
            self.assertEqual(r['audit_events'],[])
    def test_input_recipe_identity(self):
        for n in core.TIERS:
            fixture=json.loads((Path(__file__).parent/'fixtures'/f'input-{n}.json').read_text())
            self.assertEqual(core.recipe(n),fixture)
    def test_boolean_deadline_rejected(self):
        self.request['timeout_seconds']=True
        with self.assertRaisesRegex(ValueError,'deadline'):core.run_comparison_request(self.request,[],self.root)
    def test_task_cannot_choose_command(self):
        self.request['python']='arbitrary'
        with self.assertRaisesRegex(ValueError,'request_fields'):core.run_comparison_request(self.request,[],self.root)
    def test_no_overwrite_existing_run(self):
        (self.root/self.request['run_name']).mkdir()
        with self.assertRaisesRegex(ValueError,'existing_run'):core.run_comparison_request(self.request,[],self.root)
    def fixture_copy(self):
        src=self.native_root/'2026.9';dest=self.root/'native';shutil.copytree(src,dest)
        return dest,json.loads((dest/'result.json').read_text())
    def test_export_drift_rejected(self):
        d,r=self.fixture_copy();p=d/r['runs'][0]['path'];p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'export_pin'):core.validate_report(r,r['runtime'],d)
    def test_incomplete_rejected(self):
        d,r=self.fixture_copy();r['complete']=False
        with self.assertRaisesRegex(ValueError,'child_terminal'):core.validate_report(r,r['runtime'],d)
    def test_missing_rows_rejected(self):
        d,r=self.fixture_copy();r['runs'].pop()
        with self.assertRaisesRegex(ValueError,'run_count'):core.validate_report(r,r['runtime'],d)
    def test_unknown_adapter_pair_and_method_rejected(self):
        a=core.load_fixed('qf_freqtrade_offline_exchange',core.ADAPTER_SHA).SyntheticOfflineExchange({},object,'futures','isolated')
        with self.assertRaisesRegex(ValueError,'unknown_pair'):a.get_pair_base_currency('ETH/USDT:USDT')
        with self.assertRaises(AttributeError):a.create_order('anything')
    def test_unknown_cleanup_stops_second_child(self):
        class Proc:
            pid=123
            def poll(self):return None
            def terminate(self):raise PermissionError('denied')
            def kill(self):raise PermissionError('denied')
            def wait(self,timeout):raise TimeoutError('not confirmed')
        records=[{'version':'2026.8','python':sys.executable},{'version':'2026.9','python':sys.executable}]
        with patch.object(core,'validate_runtime',side_effect=lambda x:x),patch.object(core.subprocess,'Popen',return_value=Proc()) as spawn,patch.object(core.time,'sleep',side_effect=RuntimeError('postspawn failure')):
            result=core.run_comparison_request(self.request,records,self.root)
        self.assertEqual(result['status'],'UNKNOWN');self.assertEqual(spawn.call_count,1)
        self.assertFalse(result['slots'][0]['exit_confirmed'])
    def test_system_probe_is_read_only_and_exact(self):
        code="""import importlib.util,json,sys
from pathlib import Path
s=importlib.util.spec_from_file_location('core',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
q=m.load_fixed('qf_freqtrade_engineering_compare',m.HELPER_SHA)
d,p=m.install_core_boundary({'source_root':sys.prefix},Path(sys.argv[2]),q)
out=[]
for path,mode in [('/proc/stat','rb'),('/proc/1/stat','rb'),('/proc/stat','wb')]:
 try:
  with open(path,mode) as f:pass
  out.append('read')
 except PermissionError:out.append('denied')
print(json.dumps(out))
"""
        if sys.platform!='linux':self.skipTest('Linux exact import probes')
        p=subprocess.run([sys.executable,'-B','-I','-c',code,str(MODULE),str(self.root)],capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout),['read','denied','denied'])
    def test_socket_and_nested_process_remain_denied(self):
        code="""import importlib.util,sys,socket,subprocess,json
from pathlib import Path
s=importlib.util.spec_from_file_location('core',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
q=m.load_fixed('qf_freqtrade_engineering_compare',m.HELPER_SHA)
d,p=m.install_core_boundary({'source_root':sys.prefix},Path(sys.argv[2]),q)
out=[]
for call in [lambda:socket.socket(socket.AF_INET),lambda:subprocess.Popen([sys.executable,'-V'])]:
 try:call();out.append('allowed')
 except PermissionError:out.append('denied')
print(json.dumps(out))
"""
        p=subprocess.run([sys.executable,'-B','-I','-c',code,str(MODULE),str(self.root)],capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout),['denied','denied'])

if __name__=='__main__':unittest.main(verbosity=2)
