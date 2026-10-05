"""Synthetic cold-import branch through qualify(), never an installed SDK probe.

Only in the child test, substitute static pins, binary/venv prerequisites and the
SDK import/dependencies. Real boundary, SQLite, final gate and raw-file writes run.
The positive proves control flow; it supplies no OS or SDK qualification.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHILD = r'''
import hashlib,json,logging,os,sqlite3,sys,warnings
from pathlib import Path
from types import SimpleNamespace,ModuleType
from unittest.mock import patch
import qualify_isolated_import as q
root=Path(sys.argv[1]);mode=sys.argv[2]
installation=root/'installation';installation.mkdir()
(installation/'venv').mkdir();parent=root/'parent';parent.mkdir()
fixture=root/'synthetic-preflight';fixture.mkdir()
pins={}
for relative in ('run_agent.py','agent/process_bootstrap.py'):
 path=installation/relative;path.parent.mkdir(parents=True,exist_ok=True)
 path.write_bytes(b'# synthetic test source; not official SDK\n')
 pins[relative]=hashlib.sha256(path.read_bytes()).hexdigest()
pinfile=fixture/'official-source-pins.json'
pinfile.write_text(json.dumps({'sources':pins}))
q.__file__=str(fixture/'qualify_isolated_import.py')
q.PIN_FILE_SHA=q.sha(pinfile)
q.FIXED_BINARY_SHA=q.sha(Path(sys.executable).resolve())
q.DEPENDENCIES={}
q.QUALIFICATION_ROOTS=(parent,)

def synthetic_import(name):
 assert name=='run_agent'
 home=Path(os.environ['HERMES_HOME'])
 runtime=ModuleType('run_agent');runtime.__file__=str(installation/'run_agent.py')
 runtime.AIAgent=None  # Never instantiated.
 sys.modules['run_agent']=runtime
 sys.modules['hermes_constants']=SimpleNamespace(get_hermes_home=lambda:home,get_process_hermes_home=lambda:home)
 sys.modules['tools.async_delegation']=SimpleNamespace(_db_path=lambda:home/'state.db')
 sys.modules['tools.process_registry']=SimpleNamespace(process_registry=SimpleNamespace(
     completion_queue=SimpleNamespace(empty=lambda:True)))
 with sqlite3.connect(home/'state.db') as conn:
  conn.execute('CREATE TABLE async_delegations(id INTEGER)')
 print('synthetic SDK stdout')
 if mode=='fault':
  print('synthetic SDK stderr',file=sys.stderr)
  logging.getLogger('tools.approval').warning('synthetic original warning')
  warnings.warn('synthetic original Python warning',UserWarning)
  wrong=ModuleType('agent.process_bootstrap');wrong.__file__=str(installation/'run_agent.py')
  sys.modules['agent.process_bootstrap']=wrong
 return runtime

with patch.object(sys,'prefix',str(installation/'venv')),patch.object(q.importlib,'import_module',synthetic_import):
 result,code=q.qualify(installation,parent)
home=Path(result['isolation_home'])
raw={name:(home/name).read_bytes().decode('utf-8') for name in result['original_output_artifacts']}
print(json.dumps({'synthetic_only':True,'code':code,'result':result,'raw':raw}))
'''

class QualificationCapture(unittest.TestCase):
    def execute(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            result=subprocess.run([sys.executable,'-B','-c',CHILD,directory,mode],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr)
            return json.loads(result.stdout)

    def test_positive_synthetic_import_captures_four_local_originals(self):
        out=self.execute('positive');result=out['result']
        self.assertEqual(out['code'],0)
        self.assertEqual(out['raw']['sdk-import.stdout'],'synthetic SDK stdout\n')
        self.assertEqual(set(out['raw']),{'sdk-import.stdout','sdk-import.stderr',
                                         'logging-warnings.log','python-warnings.log'})
        self.assertEqual(result['loaded_source_observations'][1]['status'],'STATIC_PINNED_NOT_LOADED_AT_IMPORT')
        self.assertFalse(result['AIAgent_constructed'])
        self.assertFalse(result['provider_execution_requested'])
        self.assertEqual(result['financial_admission'],'HELD')
        self.assertEqual(result['full_sdk_startup_recovery_qualification'],'NOT_GRANTED')

    def test_failure_retains_raw_warnings_streams_and_loaded_error(self):
        out=self.execute('fault');result=out['result']
        self.assertEqual(out['code'],2)
        self.assertIn('loaded_source_path:agent/process_bootstrap.py',result['error'])
        self.assertEqual(out['raw']['sdk-import.stdout'],'synthetic SDK stdout\n')
        self.assertEqual(out['raw']['sdk-import.stderr'],'synthetic SDK stderr\n')
        self.assertIn('synthetic original warning',out['raw']['logging-warnings.log'])
        self.assertIn('synthetic original Python warning',out['raw']['python-warnings.log'])
        self.assertEqual(result['logging_warning_count'],1)
        self.assertEqual(result['python_warning_count'],1)
        self.assertEqual(result['status'],'HELD_IMPORT_RECOVERY_CHECK_FAILED')

if __name__=='__main__':unittest.main()
