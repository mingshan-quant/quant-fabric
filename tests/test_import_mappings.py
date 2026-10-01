import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

TOOLS=Path(__file__).resolve().parents[1]/'tools'
def load(name):
 spec=importlib.util.spec_from_file_location(name,TOOLS/(name+'.py'))
 m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
G=load('baseline_guard'); M=load('materialize_sources')

class ImportMappings(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'clone'
  (self.root/'evidence').mkdir(parents=True);(self.root/'a.py').write_bytes(b'x=1\n')
  self.sha=hashlib.sha256(b'x=1\n').hexdigest()
  self.doc={'entries':[{'path':'a.py','sha256':self.sha,'size_bytes':4,'source':'/original/a.py'}],
            'aliases':[{'source':'/original/other.py','repository_path':'a.py','sha256':self.sha}]}
  self.write()
 def tearDown(self):self.temp.cleanup()
 def write(self):
  (self.root/'evidence/source-manifest.json').write_text(json.dumps(self.doc))
 def test_correct_aliases_are_verified(self):
  r=G.verify_manifest(self.root);self.assertTrue(r['ok']);self.assertEqual(r['checked_aliases'],1)
 def test_mutated_alias_hash_fails(self):
  self.doc['aliases'][0]['sha256']='0'*64;self.write();self.assertFalse(G.verify_manifest(self.root)['ok'])
 def test_unknown_target_and_traversal_fail(self):
  for path in ('missing.py','../a.py'):
   self.doc['aliases'][0]['repository_path']=path;self.write();self.assertFalse(G.verify_manifest(self.root)['ok'])
 def test_duplicate_source_fails(self):
  self.doc['aliases']*=2;self.write();self.assertFalse(G.verify_manifest(self.root)['ok'])
 def test_alias_cannot_conflict_with_primary_source(self):
  self.doc['aliases'][0]['source']='/original/a.py';self.write()
  self.assertFalse(G.verify_manifest(self.root)['ok'])
 def test_stale_support_index_fails(self):
  p=self.root/'evidence/support-artifacts.json';p.write_text(json.dumps([{'path':'a.py','sha256':'0'*64,'size_bytes':4}]))
  b=p.read_bytes();self.doc['entries'].append({'path':'evidence/support-artifacts.json','sha256':hashlib.sha256(b).hexdigest(),'size_bytes':len(b)})
  self.write();self.assertFalse(G.verify_manifest(self.root)['ok'])
 def test_materialize_in_workspace_restores_aliases(self):
  destination=self.base/'.work'/'restored'
  r=M.materialize(self.root,'/original',destination)
  self.assertEqual(r['files'],2);self.assertEqual((destination/'other.py').read_bytes(),b'x=1\n');self.assertFalse(r['deployed'])
 def test_outside_workspace_refused_before_write(self):
  destination=self.base/'production'/'new'
  with self.assertRaises(ValueError):M.materialize(self.root,'/original',destination)
  self.assertFalse(destination.exists())
 def test_symlinked_workspace_refused(self):
  target=self.base/'outside';target.mkdir();(self.base/'.work').symlink_to(target,target_is_directory=True)
  with self.assertRaises(ValueError):M.materialize(self.root,'/original',self.base/'.work'/'new')
 def test_source_alias_escape_refused(self):
  self.doc['aliases'][0]['source']='/original/../escaped';self.write()
  with self.assertRaises(ValueError):M.materialize(self.root,'/original',self.base/'.work'/'new')
 def test_existing_output_refused(self):
  destination=self.base/'.work'/'old';destination.mkdir(parents=True)
  with self.assertRaises(ValueError):M.materialize(self.root,'/original',destination)

if __name__=='__main__':unittest.main()
