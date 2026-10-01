"""Local isolated repair tests; Q.validate/quiet/transport/observe are explicit mocks."""
import ast
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent


def module(path):
    spec = importlib.util.spec_from_file_location('_test_'+path.stem, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


R = module(HERE/'recover_preintent_submission_r9_v2.py')
INTAKE = HERE.parents[3]
GUARD_PATH = INTAKE/'bounded_receiver_resource34_r2.py'
assert hashlib.sha256(GUARD_PATH.read_bytes()).hexdigest() == '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee'


class Repair(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        here = root/'reports/p8/qualification'; here.mkdir(parents=True)
        control = root/'09_configs/scoped-reviews-pending-consumer-r8'
        control.mkdir(parents=True,mode=0o700)
        resource = control/'resource-v1.json'
        resource.write_bytes((HERE.parent/'resource-v1-readback.json').read_bytes());resource.chmod(0o600)
        self.guard = module(GUARD_PATH)
        self.guard.quiet = Mock()
        template = root/'template.json'
        template.write_bytes(self.guard.encoded({'args':['--max-turns','20','--run-budget','1','--timeout','2']}))
        self.guard.NATIVE_TEMPLATE = self.guard.reference(root,template)
        self.depth = 0
        @contextmanager
        def locked(path):
            self.assertEqual(path,root/'09_configs/.native-call-reservations.lock')
            self.depth += 1
            try: yield
            finally: self.depth -= 1
        self.relay = types.SimpleNamespace(locked=locked,sha=lambda b:hashlib.sha256(b).hexdigest(),
            now=lambda:'2026-10-01T12:00:00+00:00')
        def args(root,folder,template,request,authorization,run,turns):
            self.assertEqual(turns,24)
            self.assertEqual(template,['--max-turns','24','--run-budget','300','--timeout','330'])
            return ['SYNTHETIC_NEVER_EXECUTED',run,authorization,request], 'unit-'+run
        self.runner = types.SimpleNamespace(inline_arguments=args)
        phases = {phase:('pending-consumer-r8-'+phase+'-qual',root/'reports/p8/deployment'/
            ('review' if phase=='qualification' else 'runtime-review')/'manifest.json')
            for phase in ('qualification','runtime')}
        self.Q = types.SimpleNamespace(ROOT=root,HERE=here,CONTROL=control,RESOURCE=resource,
            STATE=root/'09_configs',PHASES=phases,run=Mock(),
            subprocess=types.SimpleNamespace(run=Mock(return_value=types.SimpleNamespace(
                returncode=0,stdout='submitted',stderr=''))))
        self.Q.intent=lambda phase:control/phases[phase][0]/'native-attempts/acceptor/launch-intent.json'
        self.states = {}
        self.pin = 'a'*64
        for phase in phases:
            request = here/(phase+'-request.txt');request.write_bytes((phase+' exact request').encode())
            target = phases[phase][1]
            self.states[phase]=(self.guard,self.relay,self.runner,json.loads(resource.read_bytes()),
                dict(path=str(target.relative_to(root)),sha256=self.pin),self.guard.reference(root,request))
        self.Q.validate=Mock(side_effect=lambda phase:self.states[phase])
        (here/'preintent-launch-failure.raw.txt').write_bytes((HERE.parent/'preintent-launch-failure.raw.txt').read_bytes())
        self.partial('qualification')

    def partial(self, phase):
        folder=self.Q.HERE/'native'/phase;folder.mkdir(parents=True)
        state=self.states[phase];request=self.guard.checked(self.Q.ROOT,state[5])
        args,unit=self.runner.inline_arguments(self.Q.ROOT,folder,
            ['--max-turns','24','--run-budget','300','--timeout','330'],request.decode(),
            'manifest-sha256:'+self.pin,self.Q.PHASES[phase][0],24)
        invocation=dict(args=args,template=self.guard.NATIVE_TEMPLATE,
            request_sha256=self.relay.sha(request),automatic_from_settlement=False)
        self.guard.freeze(folder/'request.txt',request)
        self.guard.freeze(folder/'invocation.json',invocation)

    def run(self, result=None):
        # unittest.TestCase.run must remain its runner entry; use continue_phase below.
        return super().run(result)

    def continue_phase(self,phase='qualification',mode='resume-preintent'):
        R.recover(self.Q,phase,mode,self.pin)

    def test_exact_two_file_resume_submits_once_then_observe_only(self):
        folder=self.Q.HERE/'native/qualification'
        before={p.name:p.read_bytes() for p in folder.iterdir()}
        self.continue_phase()
        self.Q.subprocess.run.assert_called_once()
        self.Q.run.assert_called_once_with('qualification',observe=True)
        for name,body in before.items():self.assertEqual((folder/name).read_bytes(),body)
        intent=self.Q.intent('qualification')
        self.assertEqual(intent.parent.stat().st_mode & 0o777,0o700)
        self.assertEqual(self.guard.raw(intent.parent/'invocation.json'),before['invocation.json'])
        debit=json.loads(intent.read_bytes())
        self.assertEqual(debit['resource_revision']['sha256'],R.RESOURCE_PIN)
        self.assertEqual(debit['authorization_ref'],'manifest-sha256:'+self.pin)

    def test_fresh_runtime_creates_only_empty_parent_then_original_run(self):
        def original_run(phase,observe):
            self.assertEqual(self.depth,0);self.assertFalse(observe)
            self.assertEqual(list(self.Q.intent(phase).parent.iterdir()),[])
            self.assertFalse((self.Q.HERE/'native'/phase).exists())
        self.Q.run.side_effect=original_run
        self.continue_phase('runtime','initial-fresh')
        self.Q.subprocess.run.assert_not_called()
        self.Q.run.assert_called_once_with('runtime',observe=False)
        self.assertFalse(self.Q.intent('runtime').exists())

    def test_initial_fresh_rejects_partial_native_folder(self):
        with self.assertRaisesRegex(ValueError,'fresh_native_namespace'):
            self.continue_phase(mode='initial-fresh')
        self.Q.run.assert_not_called();self.Q.subprocess.run.assert_not_called()

    def test_runtime_partial_same_exact_pattern(self):
        self.partial('runtime');self.continue_phase('runtime')
        self.Q.run.assert_called_once_with('runtime',observe=True)

    def test_existing_intent_forbids_any_resubmit(self):
        intent=self.Q.intent('qualification');intent.parent.mkdir(parents=True,mode=0o700)
        intent.write_bytes(b'prior unknown effects')
        with self.assertRaisesRegex(ValueError,'intent_exists'):
            self.continue_phase()
        self.Q.subprocess.run.assert_not_called();self.Q.run.assert_not_called()

    def test_timeout_after_intent_preserves_submission_and_refuses_reentry(self):
        self.Q.subprocess.run.side_effect=subprocess.TimeoutExpired(['SYNTHETIC'],20,output=b'partial',stderr=b'failure')
        with self.assertRaises(subprocess.TimeoutExpired):self.continue_phase()
        receipt=json.loads((self.Q.HERE/'native/qualification/submission.json').read_bytes())
        self.assertTrue(receipt['timeout']);self.assertIsNone(receipt['exit_code'])
        self.assertEqual(receipt['stdout'],'partial')
        with self.assertRaisesRegex(ValueError,'intent_exists'):self.continue_phase()
        self.Q.subprocess.run.assert_called_once();self.Q.run.assert_not_called()

    def test_nonzero_submission_keeps_intent_no_observe_or_second_launch(self):
        self.Q.subprocess.run.return_value.returncode=1
        with self.assertRaisesRegex(ValueError,'submission_failure'):self.continue_phase()
        with self.assertRaisesRegex(ValueError,'intent_exists'):self.continue_phase()
        self.Q.subprocess.run.assert_called_once();self.Q.run.assert_not_called()

    def test_foreign_native_file_or_capture_rejected(self):
        folder=self.Q.HERE/'native/qualification'
        for name in ('submission.json','foreign.json','capture'):
            p=folder/name;p.write_bytes(b'foreign')
            with self.assertRaisesRegex(ValueError,'exact_two_files'):self.continue_phase()
            p.unlink()
        self.Q.subprocess.run.assert_not_called()

    def test_wrong_invocation_request_or_noncanonical_projection_rejected(self):
        folder=self.Q.HERE/'native/qualification'
        for name in ('request.txt','invocation.json'):
            p=folder/name;old=p.read_bytes();p.write_bytes(old+b' ')
            with self.assertRaisesRegex(ValueError,'partial_bytes'):self.continue_phase()
            p.write_bytes(old)
        self.Q.subprocess.run.assert_not_called()

    def test_foreign_control_file_refused(self):
        parent=self.Q.intent('qualification').parent
        R.make_parent(self.Q,{'parent':parent})
        (parent/'invocation.json').write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError,'foreign_control'):self.continue_phase()
        self.Q.subprocess.run.assert_not_called()

    def test_symlink_parent_or_native_folder_refused(self):
        purpose=self.Q.CONTROL/self.Q.PHASES['qualification'][0]
        actual=self.Q.ROOT/'elsewhere';actual.mkdir(mode=0o700);purpose.symlink_to(actual,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'exact_protected_purpose'):self.continue_phase()
        self.Q.subprocess.run.assert_not_called()

    def test_unprotected_control_directory_refused(self):
        self.Q.CONTROL.chmod(0o755)
        with self.assertRaisesRegex(ValueError,'protected_directory_mode'):self.continue_phase()
        self.Q.subprocess.run.assert_not_called()

    def test_foreign_purpose_intent_path_refused(self):
        self.Q.intent=lambda phase:self.Q.CONTROL/'foreign/launch-intent.json'
        with self.assertRaisesRegex(ValueError,'exact_protected_purpose'):self.continue_phase()
        self.Q.subprocess.run.assert_not_called()

    def test_wrong_manifest_or_mutated_resource_refused(self):
        with self.assertRaisesRegex(ValueError,'manifest_pin'):
            R.recover(self.Q,'qualification','resume-preintent','b'*64)
        self.Q.RESOURCE.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'immutable_resource'):self.continue_phase()
        self.Q.subprocess.run.assert_not_called()

    def test_second_validate_failure_never_creates_parent(self):
        self.Q.validate.side_effect=[self.states['qualification'],self.states['qualification'],ValueError('expiry')]
        with self.assertRaisesRegex(ValueError,'expiry'):self.continue_phase()
        self.assertFalse(self.Q.intent('qualification').parent.exists())
        self.Q.subprocess.run.assert_not_called()

    def test_quiet_race_changes_prior_file_is_detected(self):
        self.guard.quiet.side_effect=lambda *a:(self.Q.HERE/'native/qualification/request.txt').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'partial_bytes'):self.continue_phase()
        self.assertFalse(self.Q.intent('qualification').parent.exists())
        self.Q.subprocess.run.assert_not_called()

    def test_missing_original_failure_refuses_partial_before_mkdir_or_intent(self):
        (self.Q.HERE/'preintent-launch-failure.raw.txt').unlink()
        with self.assertRaisesRegex(ValueError,'original_failure_required'):
            self.continue_phase()
        self.assertFalse(self.Q.intent('qualification').parent.exists())
        self.Q.subprocess.run.assert_not_called();self.Q.run.assert_not_called()

    def test_fresh_runtime_allows_no_failure_log(self):
        (self.Q.HERE/'preintent-launch-failure.raw.txt').unlink()
        self.continue_phase('runtime','initial-fresh')
        self.Q.subprocess.run.assert_not_called()
        self.Q.run.assert_called_once_with('runtime',observe=False)

    def test_failure_log_exact_custody_or_rejection(self):
        source=HERE.parent/'preintent-launch-failure.raw.txt'
        target=self.Q.HERE/source.name;target.write_bytes(source.read_bytes())
        prepared=R.check_state(self.Q,'qualification','resume-preintent',self.pin,self.states['qualification'])
        self.assertEqual(prepared['failure']['sha256'],R.FAILURE_PIN)
        target.write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'failure_custody'):self.continue_phase()

    def test_frozen_Q55_source_pin_and_partial_branch_no_false_run(self):
        source=HERE.parent/'scoped_review_r8.py'
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),R.Q_PIN)
        tree=ast.parse((HERE/'recover_preintent_submission_r9_v2.py').read_bytes())
        calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
            and isinstance(n.func.value,ast.Name) and n.func.value.id=='Q' and n.func.attr=='run']
        self.assertEqual(len(calls),1)
        self.assertEqual(ast.unparse(calls[0].keywords[0].value),"mode == 'resume-preintent'")
        self.assertEqual(hashlib.sha256((HERE.parent/'resource-v1-readback.json').read_bytes()).hexdigest(),R.RESOURCE_PIN)


if __name__=='__main__':
    unittest.main(verbosity=2)
