"""Whole reconstruction, complete namespace and fail-closed archive boundaries."""
import builtins
import dis
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import shutil
import tempfile
import types
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m
V = load('m_Source_validator', ROOT/'tools/validate_m_original_source.py')
B = load('m_Source_rebuild', ROOT/'tools/source_build/owned_v2/rebuild_historical_m_daemon.py')


class Contract(unittest.TestCase):
    def test_historical_full_source_rebuild_whole_twice_and_create_only(self):
        with tempfile.TemporaryDirectory() as d:
            outputs=[Path(d).resolve()/x for x in ('one.py','two.py')]
            for p in outputs:self.assertFalse(B.rebuild(ROOT,p)['runtime_GO'])
            self.assertEqual(outputs[0].read_bytes(),outputs[1].read_bytes())
            with self.assertRaisesRegex(ValueError,'NEW_EXTERNAL'):B.rebuild(ROOT,outputs[0])
            p=Path(d).resolve()/'alias';p.symlink_to(outputs[0])
            with self.assertRaisesRegex(ValueError,'NEW_EXTERNAL'):B.rebuild(ROOT,p)

    def test_exact_full_namespace_no_injected_re_and_expired_scope_refuses_before_IO(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'historical.py';path.write_bytes(B.source(ROOT))
            loader=runpy.run_path(str(ROOT/'tests/source_fixtures/owned_v2/R12/hook/full_module_test_loader.Source.py'))
            ns=loader['load_complete'](path)
            import re
            self.assertIs(ns['re'],re)
            missing=set()
            def walk(code):
                for ins in dis.get_instructions(code):
                    if ins.opname in {'LOAD_GLOBAL','LOAD_NAME'} and ins.argval not in ns and not hasattr(builtins,ins.argval):missing.add(ins.argval)
                for v in code.co_consts:
                    if isinstance(v,types.CodeType):walk(v)
            for v in ns.values():
                if isinstance(v,types.FunctionType) and v.__globals__ is ns:walk(v.__code__)
            self.assertEqual(missing,set())
            class Future(datetime):
                @classmethod
                def now(cls,tz):return cls(2050,1,1,tzinfo=timezone.utc)
            ns['datetime']=Future
            state={'fixed_r12_original_advance':{'outcome':'UNKNOWN'}}
            ns['run_fixed_r9_advance_tick'](state)
            self.assertEqual(state['fixed_r12_original_advance'],{'outcome':'UNKNOWN'})
            self.assertEqual(state[ns['_R9_KEY']]['observed_status'],'FINITE_SCOPE_EXPIRED')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        value=json.loads((ROOT/V.FORWARD).read_bytes())
        for name in {V.FORWARD,*value['refs']}:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)

    def repin(self, change):
        p=self.root/V.FORWARD;v=json.loads(p.read_bytes());change(v)
        raw=json.dumps(v).encode();p.write_bytes(raw)
        return patch.object(V,'FORWARD_SHA',hashlib.sha256(raw).hexdigest())

    def test_frozen_source_closure_and_default_unchanged(self):
        self.assertFalse(V.validate(self.root)['default_changed'])

    def test_bound_fragment_drift_refused(self):
        p=self.root/B.NEW;p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'SOURCE_WHOLE'):V.validate(self.root)

    def test_expired_authority_cannot_be_default_even_after_manifest_repin(self):
        with self.repin(lambda v:v.update(expired_m_authority_is_default=True)):
            with self.assertRaisesRegex(ValueError,'SOURCE_NOT_AUTHORITY'):V.validate(self.root)

    def test_original_apply_hold_cannot_be_accepted_or_replayed(self):
        with self.repin(lambda v:v['original_apply_HOLD'].update(replay_authorized=True)):
            with self.assertRaisesRegex(ValueError,'HOLD_NOT_REWRITTEN'):V.validate(self.root)

    def test_undeclared_adapter_edit_rejected_after_member_repin(self):
        name='tests/test_m_source_adopter.py';p=self.root/name;raw=p.read_bytes()+b'\n# hidden edit\n';p.write_bytes(raw)
        with self.repin(lambda v:v['refs'][name].update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())):
            with self.assertRaisesRegex(ValueError,'NO_UNDECLARED_TEST_CHANGES'):V.validate(self.root)


if __name__=='__main__':unittest.main()
