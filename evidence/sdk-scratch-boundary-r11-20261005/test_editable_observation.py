"""Use the actual upstream setuptools 83 finder template in synthetic roots."""
import hashlib
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch
from editable_observation import MODULE,PLACEHOLDER,observe_editable

class EditableObservation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.installation=self.root/'installation';self.installation.mkdir()
        self.venv=self.installation/'venv';self.venv.mkdir()
        self.source=self.venv/(MODULE+'.py')
        mapping={name:str(self.installation/name) for name in ('agent','hermes_cli','tools')}
        template=Path(__file__).with_name('fixture-editable-template.txt').read_text()
        self.source.write_text(template.format(name='__editable__.hermes_agent-0.21.5.finder',
                                              mapping=mapping,namespaces={'synthetic_namespace':[]}))
        self.module=ModuleType(MODULE);self.module.__file__=str(self.source)
        exec(compile(self.source.read_bytes(),str(self.source),'exec'),self.module.__dict__)
        # The real venv can already contain this editable finder. Replace that
        # registration in the isolated fixture rather than appending duplicates.
        for name,value in (('path',[p for p in sys.path if p != PLACEHOLDER]+[PLACEHOLDER]),
                           ('path_hooks',[h for h in sys.path_hooks
                             if getattr(getattr(h, '__func__', h), '__module__', None) != MODULE]
                             +[self.module._EditableNamespaceFinder._path_hook])):
            ctx=patch.object(sys,name,value);ctx.start();self.addCleanup(ctx.stop)
        ctx=patch.dict(sys.modules,{MODULE:self.module});ctx.start();self.addCleanup(ctx.stop)

    def observe(self):return observe_editable(self.installation,self.venv)

    def test_registered_upstream_template_and_mapping_source_are_bound(self):
        result=self.observe()
        self.assertEqual(result['allowed_virtual_paths'],[PLACEHOLDER])
        self.assertEqual(result['source_sha256'],hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertIn('no filesystem read',result['meaning'])

    def test_no_placeholder_does_not_invent_a_registration(self):
        sys.path.remove(PLACEHOLDER)
        self.assertEqual(self.observe(),{'status':'NOT_REGISTERED','allowed_virtual_paths':[]})

    def test_string_without_registered_hook_fails(self):
        sys.path_hooks.pop()
        with self.assertRaisesRegex(ValueError,'editable_registration_binding'):self.observe()

    def test_mapping_to_other_installation_fails(self):
        self.module.MAPPING['agent']=str(self.root/'other'/'agent')
        with self.assertRaisesRegex(ValueError,'editable_registration_binding'):self.observe()

    def test_matching_filename_outside_actual_venv_fails(self):
        outside=self.root/(MODULE+'.py');outside.write_bytes(self.source.read_bytes())
        self.module.__file__=str(outside)
        with self.assertRaisesRegex(ValueError,'editable_registration_binding'):self.observe()

    def test_loaded_code_and_source_location_cannot_differ(self):
        other=self.venv/'other'/(MODULE+'.py');other.parent.mkdir();other.write_bytes(self.source.read_bytes())
        self.module.__file__=str(other)
        with self.assertRaisesRegex(ValueError,'editable_registration_binding'):self.observe()

if __name__=='__main__':unittest.main()
