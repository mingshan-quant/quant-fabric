"""Real qualify() flow with explicitly synthetic preflight and SDK replacements."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHILD = r'''
import hashlib,json,os,sqlite3,sys
from pathlib import Path
from types import ModuleType,SimpleNamespace
from unittest.mock import patch
import qualify_isolated_import as q
from editable_observation import MODULE,PLACEHOLDER
# Deliberately emulate the bound venv's inherited registration, including
# duplicates, before installing our synthetic finder. No real SDK is imported.
inherited=ModuleType(MODULE)
exec('class _EditableNamespaceFinder:\n @classmethod\n def _path_hook(cls,path):\n  raise ImportError\n',inherited.__dict__)
sys.modules[MODULE]=inherited
sys.path.extend([PLACEHOLDER,PLACEHOLDER])
sys.path_hooks.extend([inherited._EditableNamespaceFinder._path_hook]*2)
root=Path(sys.argv[1]);candidate=Path(sys.argv[2])
installation=root/'synthetic-installation';installation.mkdir()
venv=installation/'venv';venv.mkdir();parent=root/'parent';parent.mkdir()
preflight=root/'synthetic-preflight';preflight.mkdir()
source=installation/'run_agent.py';source.write_bytes(b'# synthetic source; not installed SDK\n')
pins={'run_agent.py':hashlib.sha256(source.read_bytes()).hexdigest()}
pinfile=preflight/'official-source-pins.json';pinfile.write_text(json.dumps({'sources':pins}))
q.__file__=str(preflight/'qualify_isolated_import.py');q.PIN_FILE_SHA=q.sha(pinfile)
q.FIXED_BINARY_SHA=q.sha(Path(sys.executable).resolve());q.DEPENDENCIES={};q.QUALIFICATION_ROOTS=(parent,)
finder_source=venv/(MODULE+'.py')
mapping={name:str(installation/name) for name in ('agent','hermes_cli','tools')}
finder_source.write_text((candidate/'fixture-editable-template.txt').read_text().format(
 name='__editable__.hermes_agent-0.21.5.finder',mapping=mapping,namespaces={'synthetic_namespace':[]}))
finder=ModuleType(MODULE);finder.__file__=str(finder_source)
exec(compile(finder_source.read_bytes(),str(finder_source),'exec'),finder.__dict__)
sys.modules[MODULE]=finder
sys.path[:]=[p for p in sys.path if p != PLACEHOLDER]+[PLACEHOLDER]
sys.path_hooks[:]=[h for h in sys.path_hooks
 if getattr(getattr(h, '__func__', h), '__module__', None) != MODULE]
sys.path_hooks.append(finder._EditableNamespaceFinder._path_hook)

def synthetic_import(name):
 assert name=='run_agent'
 home=Path(os.environ['HERMES_HOME'])
 runtime=ModuleType(name);runtime.__file__=str(source);runtime.AIAgent=None
 sys.modules['run_agent']=runtime
 sys.modules['hermes_constants']=SimpleNamespace(get_hermes_home=lambda:home,get_process_hermes_home=lambda:home,
  _SCRATCH_PRUNE_STAMP='.last_prune',_SCRATCH_PRUNE_INTERVAL_SECONDS=3600,_scratch_pruned_once=True,
  get_scratch_dir=lambda:home/'cache'/'scratch')
 sys.modules['tools.async_delegation']=SimpleNamespace(_db_path=lambda:home/'state.db')
 sys.modules['tools.process_registry']=SimpleNamespace(process_registry=SimpleNamespace(
  completion_queue=SimpleNamespace(empty=lambda:True)))
 with sqlite3.connect(home/'state.db') as conn:conn.execute('CREATE TABLE async_delegations(id INTEGER)')
 for path in ('/proc/1/cgroup','/proc/stat','/proc/self/mountinfo'):
  with open(path,'rb') as stream:stream.read(32)
 for path in (home/'.env',PLACEHOLDER):
  try:open(path,'rb');raise AssertionError('lookup resumed native open')
  except FileNotFoundError:pass
 if sys.argv[3]=='drift':sys.path[:]=[p for p in sys.path if p != PLACEHOLDER]
 if sys.argv[3]=='scratch-drift':(home/'cache'/'scratch'/'old-history').write_text('synthetic')
 return runtime

with patch.object(sys,'prefix',str(venv)),patch.object(q.importlib,'import_module',synthetic_import):
 result,code=q.qualify(installation,parent)
print(json.dumps({'explicitly_synthetic_only':True,'code':code,'result':result}))
'''

class QualificationProbes(unittest.TestCase):
    def execute(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            r=subprocess.run([sys.executable,'-B','-c',CHILD,directory,str(Path(__file__).parent.resolve()),mode],
                cwd=Path(__file__).parent,capture_output=True,text=True,timeout=5)
            self.assertEqual(r.returncode,0,r.stderr)
            return json.loads(r.stdout)

    def test_actual_interface_retains_probes_and_enoent_observations_without_admission(self):
        out=self.execute('positive');result=out['result']
        self.assertEqual(out['code'],0)
        self.assertEqual(result['denied_events'],[])
        kinds=[event['kind'] for event in result['non_denied_observations']]
        self.assertEqual(kinds,['EXACT_SYSTEM_PROBE_READ']*3+['NEW_HOME_DOTENV_LOOKUP_ABSENT',
                                                               'REGISTERED_VIRTUAL_FILE_LOOKUP_ABSENT'])
        self.assertEqual(result['editable_installation_observation']['allowed_virtual_paths'],
                         ['__editable__.hermes_agent-0.21.5.finder.__path_hook__'])
        self.assertEqual(len(result['original_output_artifacts']),4)
        self.assertTrue(result['editable_installation_final_rechecked'])
        self.assertTrue(result['scratch_fixture_final_verified'])
        self.assertFalse(result['scratch_fixture']['cold_prune_executed'])
        self.assertEqual(result['financial_admission'],'HELD')

    def test_scratch_history_after_import_holds_with_originals_preserved(self):
        out=self.execute('scratch-drift');result=out['result']
        self.assertEqual(out['code'],2)
        self.assertIn('scratch_fixture_not_empty',result['error'])
        self.assertFalse(result['scratch_fixture_final_verified'])
        self.assertEqual(len(result['original_output_artifacts']),4)
        self.assertEqual(result['financial_admission'],'HELD')
        self.assertFalse(result['AIAgent_constructed'])
        self.assertFalse(result['provider_execution_requested'])
        self.assertEqual(result['full_sdk_startup_recovery_qualification'],'NOT_GRANTED')

    def test_registration_drift_after_import_fails_with_originals_preserved(self):
        out=self.execute('drift');result=out['result']
        self.assertEqual(out['code'],2)
        self.assertIn('editable_registration_drift_after_import',result['error'])
        self.assertFalse(result['editable_installation_final_rechecked'])
        self.assertEqual(len(result['original_output_artifacts']),4)
        self.assertEqual(result['financial_admission'],'HELD')

if __name__=='__main__':unittest.main()
