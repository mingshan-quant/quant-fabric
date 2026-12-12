"""Execution retirement preserves current descriptors and frozen historical custody."""
from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HUB = Path(__file__).resolve().parents[1] / 'runtime/hub'
sys.path.insert(0, str(HUB))
import research_supply_versions as V
import research_development_operational_allocation as A

class Successor07Retirement(unittest.TestCase):
 def test_current_descriptor_and_loader_do_not_need_retired_file(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();scripts=root/'10_scripts';scripts.mkdir()
   for name in V.CURRENT_SOURCES:(scripts/name).write_text('# retained source '+name+'\n')
   self.assertFalse((scripts/'research_development_successor07.py').exists())
   descriptor=V.consumer_descriptor(root);loaded=[]
   def load(name):loaded.append(name);return SimpleNamespace(__file__=str(scripts/(name+'.py')))
   migration=SimpleNamespace(descriptor=lambda *_:descriptor)
   with patch.dict(sys.modules,{'research_supply_migration':migration}),patch.object(V.importlib,'import_module',side_effect=load):
    self.assertEqual(V.verify_current(root,{'policy_id':'retained-finite','material_contract':{},V.KEY:descriptor}),descriptor)
   self.assertNotIn('research_development_successor07',loaded)
   self.assertEqual(len(loaded),len(V.CURRENT_SOURCES))
 def test_original_frozen_custody_still_accepts_original_source_pins(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();snapshot=root/V.CUSTODY;scripts=snapshot/'10_scripts';scripts.mkdir(parents=True)
   rows=[]
   for name in V.OLD_SOURCES:
    raw=('# historical '+name+'\n').encode();(scripts/name).write_bytes(raw)
    rows.append({'path':'10_scripts/'+name,'sha256':V.sha(raw)})
   (snapshot/'snapshot.json').write_text(json.dumps({'schema_version':'research_supply_code_snapshot_v1','sources':rows}))
   def ref(name,value):
    raw=json.dumps(value).encode();(root/name).write_bytes(raw);return {'path':name,'sha256':V.sha(raw)}
   policy={'operational_allocation':{'qualification_reference':ref('qualified.json',{'source_pins':{Path(r['path']).name:r['sha256']for r in rows}})},'proposal_interface':ref('interface.json',{'sources':rows})}
   self.assertIn('research_development_successor07.py',V.OLD_SOURCES)
   result=V.verify_terminal_custody(root,policy)
   self.assertEqual(result['snapshot_sha256'],V.sha((snapshot/'snapshot.json').read_bytes()))
 def test_retired_policy_refuses_without_import_or_source_lookup(self):
  for extra in ({},{'operational_allocation':{}},{'consumer_version':{}}):
   with self.subTest(extra=extra),self.assertRaisesRegex(ValueError,'retired07_no_live_use'):
    A.verify_operational_policy(Path('/nonexistent'),dict(policy_id=V.POLICY_ID,**extra),{},for_admission=False)
 def test_retained06_readback_still_validates_without07(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();policy={'policy_id':A.POLICY_ID,'operational_allocation':{}}
   receipt={'original':'receipt'}
   def write(rel,value):
    target=root/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(value));return A.reference(root,target)
   plan={'policy_reference':write('policy.json',policy),'initial_material_reference':write('material.json',{})}
   write(A.INTENT_PATH,plan);write(A.RECEIPT_PATH,receipt)
   with patch.object(A,'validate_plan',return_value=policy)as validate,patch.object(A,'receipt_for',return_value=receipt):
    self.assertIsNone(A.verify_operational_policy(root,policy,{},for_admission=False))
   validate.assert_called_once_with(root,plan)

if __name__=='__main__':unittest.main()
