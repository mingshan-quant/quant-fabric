import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from producer import fine_analysis_plan_v4_research as V

class VersionedPlan(unittest.TestCase):
 def test_new_identity_legacy_and_loaded_source_binding(self):
  with tempfile.TemporaryDirectory() as name:
   root=Path(name).resolve();source_root=Path(V.__file__).resolve().parent.parent
   raw=json.dumps({'expression':'ret_1h'}).encode();h=hashlib.sha256(raw).hexdigest();packet=root/'freeze/coarse-books'/h/'PACKET.json';packet.parent.mkdir(parents=True);packet.write_bytes(raw)
   paths=('producer/fine_analysis_plan_v1.py','producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py','producer/expression_closed_comparison_research_v1.py','producer/fine_analysis_plan_v4_research.py','tools/alpha_factory.py','tools/vec_panel_screen.py')
   files={}
   for path in paths:
    b=(source_root/path).read_bytes();files[path]={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
   manifest=root/'NODE_SOURCE_MANIFEST.json';manifest.write_text(json.dumps({'files':files}));manifest_sha=hashlib.sha256(manifest.read_bytes()).hexdigest();kw={'source_root':source_root,'manifest_path':manifest,'manifest_sha256':manifest_sha}
   with patch.object(V.Legacy,'prepare',return_value={'fake':True}):
    with self.assertRaisesRegex(ValueError,'v4_loaded_function_changed'): V.prepare(root,'exp','input',**kw)
   with self.assertRaisesRegex(ValueError,'v4_manifest_changed'): V.prepare(root,'exp','input',**dict(kw,manifest_sha256='0'*64))
   import alpha_factory
   with patch.object(V.Preheat,'required',return_value={'lookback_hours':1}):
    with self.assertRaisesRegex(ValueError,'v4_loaded_function_changed'): V.prepare(root,'exp','input',**kw)
   with patch.object(alpha_factory,'lookback',return_value=1):
    with self.assertRaisesRegex(ValueError,'v4_loaded_function_changed'): V.prepare(root,'exp','input',**kw)
   with patch.object(alpha_factory,'__file__',str(root/'fake.py')):
    with self.assertRaisesRegex(ValueError,'v4_loaded_module_changed'): V.prepare(root,'exp','input',**kw)
   with patch.object(V.Legacy.Bridge,'request_for_terminal',side_effect=RuntimeError('legacy_entry_reached')):
    with self.assertRaisesRegex(RuntimeError,'legacy_entry_reached'): V.prepare(root,'exp','input',**kw)

if __name__=='__main__':unittest.main()
