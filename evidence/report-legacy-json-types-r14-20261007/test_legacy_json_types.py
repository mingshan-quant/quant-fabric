"""Only the R13 legacy JSON-type regression; synthetic custody, no sends."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
R13=HERE.parent/'report-closure-upgrade-r13-20261007'
sys.path.insert(0,str(R13))
import test_affected_boundaries as fixtures
old=fixtures.report
fixed=fixtures.load('_r14_json_type_report',HERE/'candidate/operating_report.py')
snapshot=fixtures.snapshot
END=snapshot.stamp(fixtures.compat.END)


class LegacyJsonTypes(unittest.TestCase):
    def test_r13_revision_bool_and_float_reproduced_then_fixed(self):
        for value in (True,1.0):
            with self.subTest(value=repr(value)),tempfile.TemporaryDirectory() as root:
                folder,body,delivery=fixtures.legacy(root)
                self.assertIs(type(body['revision']),int)
                body['owner_first_screen']['revision']=value
                fixtures.bind_body(folder,body,delivery)
                self.assertTrue(old._known_legacy_front(body))
                self.assertIsNotNone(old.read_ready(folder,END))
                self.assertIsNone(fixtures.old_report.read_ready(folder,END))
                before={str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
                self.assertFalse(fixed._known_legacy_front(body))
                self.assertIsNone(fixed.read_ready(folder,END))
                self.assertEqual(before,{str(p.relative_to(folder)):p.read_bytes() for p in folder.rglob('*') if p.is_file()})
                print('PRESERVED_R13_LEGACY_TYPE: front.revision='+repr(value)+' accepted through exact synthetic custody')

    def test_nested_numeric_coercion_reproduced_then_fixed(self):
        for value in (False,0.0):
            with self.subTest(value=repr(value)),tempfile.TemporaryDirectory() as root:
                folder,body,delivery=fixtures.legacy(root)
                original=body['owner_first_screen']['items'][0]['economic_runs']['observed_count']
                self.assertIs(type(original),int);self.assertEqual(original,0)
                body['owner_first_screen']['items'][0]['economic_runs']['observed_count']=value
                fixtures.bind_body(folder,body,delivery)
                self.assertTrue(old._known_legacy_front(body))
                self.assertIsNotNone(old.read_ready(folder,END))
                self.assertFalse(fixed._known_legacy_front(body))
                self.assertIsNone(fixed.read_ready(folder,END))
                print('PRESERVED_R13_LEGACY_TYPE: nested observed_count='+repr(value)+' coerced to zero')

    def test_report_and_front_noninteger_revision_cannot_self_agree(self):
        for value in (True,1.0,False,0.0,'1',None):
            with self.subTest(value=repr(value)),tempfile.TemporaryDirectory() as root:
                _,body,_=fixtures.legacy(root)
                body['revision']=value;body['owner_first_screen']['revision']=value
                self.assertFalse(fixed._known_legacy_front(body))

    def test_front_noninteger_revision_rejected_with_bound_custody(self):
        for value in (False,0.0,'1',None,[],{}):
            with self.subTest(value=repr(value)),tempfile.TemporaryDirectory() as root:
                folder,body,delivery=fixtures.legacy(root)
                body['owner_first_screen']['revision']=value
                fixtures.bind_body(folder,body,delivery)
                self.assertFalse(fixed._known_legacy_front(body))
                self.assertIsNone(fixed.read_ready(folder,END))

    def test_full_known_legacy_roundtrip_and_key_order_remain_compatible(self):
        with tempfile.TemporaryDirectory() as root:
            folder,body,delivery=fixtures.legacy(root)
            body=json.loads(json.dumps(body,ensure_ascii=False))
            front=body['owner_first_screen']
            body['owner_first_screen']={key:front[key] for key in reversed(list(front))}
            fixtures.bind_body(folder,body,delivery)
            self.assertIs(type(body['owner_first_screen']['revision']),int)
            self.assertTrue(fixed._known_legacy_front(body))
            self.assertIsNotNone(fixed.read_ready(folder,END))
            self.assertEqual(old._KNOWN_LEGACY_FRONT_SOURCE,fixed._KNOWN_LEGACY_FRONT_SOURCE)
            with self.assertRaisesRegex(ValueError,'OWNER_FIRST_SCREEN_JSON_DRIFT'):
                fixed.render_markdown(body)
            (folder/'delivery.json').unlink()
            self.assertIsNone(fixed.read_ready(folder,END))


if __name__=='__main__':unittest.main(verbosity=2)
