"""Finite safe stage persistence; mock SDK only, never installed SDK/Provider."""
import ast
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import inspect_child as child
import namespace_profile as namespace
import sdk_call as sdk
import controlled_once


class Progress(unittest.TestCase):
    def test_every_finite_stage_persists_clock_before_public_emit(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory);progress=child.Progress(out,200.0)
            def emitted(row):
                saved=json.loads(progress.path.read_bytes().splitlines()[-1])
                self.assertEqual(saved,child.public_frame(row));self.assertEqual(saved['monotonic_seconds'],100.0)
                self.assertEqual(saved['remaining_seconds'],100.0)
                self.assertEqual(set(saved),{'type','phase','observed_at_utc','monotonic_seconds','remaining_seconds'})
            with patch.object(child.time,'monotonic',return_value=100.0),patch.object(child,'emit',side_effect=emitted):
                for phase in sorted(child.PROGRESS_PHASES):progress(phase)
            self.assertEqual(len(progress.path.read_bytes().splitlines()),len(child.PROGRESS_PHASES))

    def test_partial_timeout_is_not_session_or_final_qualification(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory);progress=child.Progress(out,10.0)
            with patch.object(child.time,'monotonic',return_value=11.0),patch.object(child,'emit'):
                with self.assertRaisesRegex(ValueError,'outer_deadline'):progress('SDK_IMPORT_ENTER')
            row=json.loads(progress.path.read_bytes());self.assertLess(row['remaining_seconds'],0)
            self.assertFalse((out/'native-start.json').exists());self.assertFalse((out/'qualification-result-original.json').exists())
            self.assertEqual(row['phase'],'SDK_IMPORT_ENTER')

    def test_unknown_secret_phase_and_nonfinite_clock_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            progress=child.Progress(Path(directory),100.0)
            with self.assertRaisesRegex(ValueError,'public_phase'):progress('SECRET_CONFIG_VALUE')
            self.assertEqual(progress.path.read_bytes(),b'')
            with patch.object(child.time,'monotonic',return_value=float('nan')),patch.object(child,'emit'):
                with self.assertRaisesRegex(ValueError,'public_progress_clock'):progress('SDK_IMPORT_ENTER')
            self.assertEqual(progress.path.read_bytes(),b'')

    def test_cleanup_stages_are_persisted_even_after_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            progress=child.Progress(Path(directory),10.0)
            with patch.object(child.time,'monotonic',return_value=11.0),patch.object(child,'emit'):
                progress('SDK_CLOSE_ENTER');progress('SDK_CLOSE_RETURN')
            self.assertEqual(len(progress.path.read_bytes().splitlines()),2)

    def test_fixture_constructor_conversation_inspection_stop_close_exact_order_no_send(self):
        class InspectionStop(BaseException):pass
        class Agent:
            __module__='_SYNTHETIC_BOUND_SDK'
            def __init__(self,**kwargs):self.tools=[];self.session_id='SYNTHETIC_SESSION';self.args=kwargs
            def run_conversation(self,*a,**k):raise InspectionStop()
            def close(self):closed.append(True)
        closed=[];phases=[]
        guard=types.SimpleNamespace(inspect_only=True,_installed=True,marker='SYNTHETIC_MARKER',inspection_exception=InspectionStop)
        once=types.SimpleNamespace(clock=lambda:dt.datetime(2026,10,7,1,tzinfo=dt.timezone.utc),binding={})
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);installed=root/'installation';installed.mkdir();(installed/'run_agent.py').write_text('# SYNTHETIC PINNED SDK\n')
            module=types.ModuleType(Agent.__module__);module.__file__=str(installed/'run_agent.py')
            with patch.dict(sys.modules,{Agent.__module__:module}),patch.object(sdk,'sha',return_value=sdk.RUN_AGENT_SHA),patch.object(sdk,'observe',return_value=[]):
                result,code=sdk.run_sdk(Agent,guard,None,b'SYNTHETIC_PROMPT',root,root,installed,once,progress=phases.append)
            self.assertIsNone(result);self.assertEqual(code,0);self.assertEqual(closed,[True])
            self.assertEqual(phases,['SDK_CONSTRUCTOR_ENTER','SDK_CONSTRUCTOR_RETURN','SDK_CONVERSATION_ENTER',
                'SDK_INSPECTION_STOP_OBSERVED','SDK_CLOSE_ENTER','SDK_CLOSE_RETURN'])
            self.assertFalse((root/'provider-response.raw').exists())

    def test_noninspection_caller_refused_before_sdk_constructor(self):
        with self.assertRaisesRegex(ValueError,'inspection_progress_only'):
            sdk.run_sdk(None,types.SimpleNamespace(inspect_only=False),None,b'',Path('/tmp'),None,None,None,progress=lambda p:None)

    def test_namespace_caps_expiry_mounts_and_native_reserve_functions_frozen(self):
        old=HERE.parent/'source24-zero-egress-compat-r6-20261007'
        def function(path,name):return next(ast.dump(n,include_attributes=False) for n in ast.parse(path.read_bytes()).body
            if isinstance(n,ast.FunctionDef) and n.name==name)
        for name in ('budget','argv_for','mount_plan','prepare','release'):
            self.assertEqual(function(old/'namespace_profile.py',name),function(HERE/'namespace_profile.py',name))
        for name in ('check_os','sdk_directories','effective_mount','mount_for_fd','signal_boundary','terminal','artifacts'):
            self.assertEqual(function(old/'inspect_child.py',name),function(HERE/'inspect_child.py',name))
        self.assertEqual(hashlib.sha256((HERE/'controlled_once.py').read_bytes()).hexdigest(),
            '57dbb2529b33c78fb28789afca0eaef4ad3db8ed7f2a55201738da67ebd4702b')
        self.assertEqual(namespace.PINS['sdk'],hashlib.sha256((HERE/'sdk_call.py').read_bytes()).hexdigest())
        self.assertEqual(namespace.budget(dt.datetime(2026,10,7,1,tzinfo=dt.timezone.utc)),150)
        self.assertEqual(namespace.budget(dt.datetime(2026,10,7,3,59,55,tzinfo=dt.timezone.utc)),5)


if __name__=='__main__':unittest.main(verbosity=2)
