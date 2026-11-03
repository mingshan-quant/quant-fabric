"""Current deployed reader update, current rollback and protected config reads."""
from pathlib import Path
import ast
import copy
import importlib.util
import json
import os
import stat
import hashlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from executor.reporting_intake_v1 import _ri_json
spec = importlib.util.spec_from_file_location('current_report_build', ROOT/'tools/r55_current_report_assemble.py')
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
M = json.loads(B.MANIFEST.read_bytes())
ADDON = B.ADDON.read_bytes()
SYNTHETIC = b"""import hashlib
CURRENT_CAPACITY_SHA = 'previous'
def _current_capacity(root):
    return _current_document(root/'capacity.json',4096,CURRENT_CAPACITY_SHA)
def preserved_history():
    return 'DO_NOT_REWRITE'
"""


def fixture():
    captured={n:b"def untouched(): return 'SYNTHETIC'\n" for n in M['external_five']}
    captured['reporting_snapshot.py']=SYNTHETIC
    previous={n:{'size_bytes':len(raw),'sha256':B.pin(raw)['sha256']} for n,raw in captured.items()}
    spec={'old':copy.deepcopy(previous),'new':copy.deepcopy(previous)}
    sid=B.pin(B.encoded(spec))['sha256']
    shim=('_SPEC_ID = '+repr(sid)+'\n_SPEC = '+repr(spec)+"\ndef keep_entry(): return 'same'\n").encode()
    snap=B.compose_snapshot(SYNTHETIC,ADDON)
    new=copy.deepcopy(spec);new['old']=copy.deepcopy(spec['new'])
    new['new']['reporting_snapshot.py']={'size_bytes':len(snap),'sha256':B.pin(snap)['sha256']}
    specraw=B.encoded(new);newid=B.pin(specraw)['sha256']
    entry=('_SPEC_ID = '+repr(newid)+'\n_SPEC = '+repr(new)+"\ndef keep_entry(): return 'same'\n").encode()
    active=B.encoded({'generation':'new','schema':'quant-fabric/report-closure-pointer/1','spec_id':newid})
    manifest={'external_five':{n:B.pin(raw) for n,raw in captured.items()},'external_entry_shim':B.pin(shim),'external_spec_id':sid,'git_inputs':{'addon':{'pin':B.pin(ADDON)}},'outputs':{k:B.pin(v) for k,v in [('snapshot',snap),('spec',specraw),('entry',entry),('active',active)]}}
    return captured,shim,manifest


class CurrentReportBuild(unittest.TestCase):
    def test_recipe_matches_current_sources_and_has_no_historical_shim_dependency(self):
        self.assertEqual(B.pin(ADDON),M['git_inputs']['addon']['pin'])
        self.assertEqual(M['external_dependency_state'],'CURRENT_DEPLOYED_SOURCE_READBACK')
        self.assertNotIn('capacity_reader',M['git_inputs'])
        self.assertEqual(M['external_five']['reporting_snapshot.py']['sha256'],'22cb8ee69f3c59b09069c837992d79ed67c90c3d5643e8fb0fcff1239c01061a')
        self.assertNotEqual(M['outputs']['snapshot'],M['external_five']['reporting_snapshot.py'])

    def test_complete_current_generation_is_rollback_and_only_capacity_changes(self):
        captured,shim,manifest=fixture()
        out=B.build(captured,ADDON,shim,manifest)
        self.assertEqual(out['generations/old/reporting_snapshot.py'],SYNTHETIC)
        self.assertNotIn(b'CURRENT_CAPACITY_SHA',out['generations/new/reporting_snapshot.py'])
        for name,raw in captured.items():
            self.assertEqual(out['generations/old/'+name],raw)
            if name!='reporting_snapshot.py':self.assertEqual(out['generations/new/'+name],raw)
        before=next(n for n in ast.parse(SYNTHETIC).body if isinstance(n,ast.FunctionDef) and n.name=='preserved_history')
        after=next(n for n in ast.parse(out['generations/new/reporting_snapshot.py']).body if isinstance(n,ast.FunctionDef) and n.name=='preserved_history')
        self.assertEqual(ast.dump(before),ast.dump(after))
        self.assertEqual(out,B.build(captured,ADDON,shim,manifest))

    def test_incomplete_or_changed_current_inputs_refuse(self):
        captured,shim,manifest=fixture()
        for names,source,entry,reason in (({},ADDON,shim,'COMPLETE_EXTERNAL_FIVE'),(dict(captured,**{'operating_report.py':b'changed'}),ADDON,shim,'EXTERNAL_FIVE_PIN'),(captured,ADDON+b'\n',shim,'ADDON_PIN'),(captured,ADDON,shim+b'\n','ENTRY_SHIM_PIN')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                B.build(names,source,entry,manifest)

    def test_capacity_function_must_be_unambiguous(self):
        for source in (SYNTHETIC.replace(b'def _current_capacity(',b'def retired_capacity('), SYNTHETIC+b'\ndef _current_capacity(root): return None\n'):
            with self.assertRaisesRegex(ValueError,'EXACT_CURRENT_CAPACITY_FUNCTION'):
                B.compose_snapshot(source,ADDON)

    def test_changed_config_is_read_without_relaxing_physical_json_protection(self):
        tree=ast.parse(ADDON)
        body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_current_document','_current_capacity')]
        namespace=dict(Path=Path,os=os,stat=stat,hashlib=hashlib,_ri_json=_ri_json)
        exec(compile(ast.Module(body=body,type_ignores=[]),'<current-reader>','exec'),namespace)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();p=root/'09_configs/research_intake_v1/result_capacity_v1.json';p.parent.mkdir(parents=True)
            p.write_text('{"schema_version":1,"results":8192}');p.chmod(0o600)
            first,old=namespace['_current_capacity'](root)
            replacement=p.with_suffix('.next');replacement.write_text('{"schema_version":1,"results":16384}');replacement.chmod(0o600);replacement.replace(p)
            current,new=namespace['_current_capacity'](root)
            self.assertEqual((first['results'],current['results']),(8192,16384));self.assertEqual(new['status'],'READ');self.assertNotEqual(old['sha256'],new['sha256'])
            for raw,mode in ((b'{"results":1,"results":2}',0o600),(b'{broken',0o600),(b'{"results":16384}',0o666)):
                p.write_bytes(raw);p.chmod(mode);doc,src=namespace['_current_capacity'](root)
                self.assertIsNone(doc);self.assertEqual(src['status'],'UNKNOWN')
            p.chmod(0o600);p.unlink();other=root/'other.json';other.write_text('{"results":16384}');p.symlink_to(other)
            self.assertIsNone(namespace['_current_capacity'](root)[0])

    def test_symlink_input_refuses_and_cli_requires_arguments(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();(root/'physical.py').write_bytes(b'SYNTHETIC');(root/'alias.py').symlink_to(root/'physical.py')
            self.assertEqual(B.physical_read(root/'physical.py'),b'SYNTHETIC')
            with self.assertRaisesRegex(ValueError,'PHYSICAL_INPUT'):B.physical_read(root/'alias.py')
        with self.assertRaises(SystemExit),patch.object(B,'physical_read',side_effect=AssertionError('read before args')):B.main([])


if __name__=='__main__':unittest.main(verbosity=2)
