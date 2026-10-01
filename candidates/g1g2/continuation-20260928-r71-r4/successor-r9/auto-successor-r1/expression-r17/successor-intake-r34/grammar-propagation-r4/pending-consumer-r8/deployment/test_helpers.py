"""Isolated synthetic tests: no Hub, authority verification, service or model call."""
import ast
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location('_test_r8_'+name, HERE/(name+'.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


C, D, P = load('common'), load('deploy'), load('prepare')


class Helpers(unittest.TestCase):
    def test_fresh_manifest_excludes_all_historical_runtime_facts(self):
        prior = dict(schema_version='s', task_id='t', builder='b', actual_probe={'fake':1},
            deployment={'old':1}, reopen_candidate={}, material_reopen_enabled=False,
            current_deployment_state='old', historical_runtime_probe_passed=True,
            qualification={'old':1}, status='DEPLOYED')
        self.assertEqual(C.fresh_manifest(prior), dict(schema_version='s', task_id='t', builder='b'))
        tree = ast.parse((HERE/'prepare.py').read_bytes())
        assignments = [n for n in ast.walk(tree) if isinstance(n,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id=='manifest' for t in n.targets)]
        self.assertEqual(len(assignments),1)
        self.assertEqual(ast.unparse(assignments[0].value),'C.fresh_manifest(prior)')

    def test_common_dependency_exact_bytes(self):
        pin = C.sha((HERE/'common.py').read_bytes())
        for name in ('prepare','deploy','runtime_probe'):
            self.assertIn(pin,(HERE/(name+'.py')).read_text())
            self.assertNotIn('import common as C',(HERE/(name+'.py')).read_text())

    def test_owner_delta_leaves_prior_and_source_imports_unchanged(self):
        prior = {'entrypoints':{str(C.ROOT/'10_scripts/observer_candidate_bridge.py'):C.BRIDGE_OLD},
            'import_modules':{'main':'a','uvicorn':'b'},'schema_version':'research_consumer_owner_scope_v1'}
        original = json.loads(json.dumps(prior))
        result = C.owner_delta(prior,C.BRIDGE_PIN,C.ADAPTER_PIN,'p')
        self.assertEqual(prior,original)
        self.assertEqual(result['import_modules'],prior['import_modules'])
        self.assertEqual(len(result['entrypoints']),3)

    def test_wrong_owner_candidate_rejected(self):
        with self.assertRaises(ValueError):
            C.owner_delta({},'foreign',C.ADAPTER_PIN,'p')

    def test_prefix_change_only(self):
        body = b'head\nold-prefix --scope oldscope\ntail\n'
        self.assertEqual(C.prefix_only(body,C.sha(body),'old-prefix','new-prefix'),
            b'head\nnew-prefix --scope oldscope\ntail\n')

    def test_duplicate_prefix_and_wrong_preimage_rejected(self):
        for body,pin in ((b'xx', 'bad'),(b'xx',C.sha(b'xx'))):
            with self.assertRaises(ValueError):
                C.prefix_only(body,pin,'x','z')

    def test_foreign_actor_rejected_before_authority_or_stop(self):
        with self.assertRaisesRegex(ValueError,'exact_new_actor_namespace'):
            D.transition({'path':'foreign','sha256':'x'},{'path':'foreign','sha256':'y'})

    def test_expired_resource_rejected(self):
        m = {'scoped_review_resource':{'created_at':'2026-10-01T00:00:00+00:00',
            'expires_at':'2026-10-01T01:00:00+00:00'}}
        with self.assertRaisesRegex(ValueError,'resource_window'):
            C.gate(m,datetime(2026,10,1,2,tzinfo=timezone.utc))

    def test_budget_expansion_rejected(self):
        now = datetime(2026,10,1,2,tzinfo=timezone.utc)
        m = {'scoped_review_resource':{'created_at':'2026-10-01T00:00:00+00:00',
            'expires_at':'2026-10-01T04:00:00+00:00'},
            'consumer_migration_scope':{'policy':{}}}
        policy = {'not_before':'2026-10-01T00:00:00Z','expires_at':'2026-10-01T04:00:00Z',
            'policy_id':'economic-loop-c01-finite-governed-successor-11',
            'budget':{'max_proposals':3,'max_economic_executions':1}}
        with patch.object(C,'checked',return_value=json.dumps(policy).encode()):
            with self.assertRaisesRegex(ValueError,'no_resource_or_policy_expansion'):
                C.gate(m,now)

    def proof(self):
        return dict(status='R8_ORIGINAL002_RECONSTRUCTION_AND_REJECTION_PASS',
            manifest={'path':'m','sha256':'p'},request={'sha256':D.C.REQUEST2_PIN},
            rejection=D.C.EXPECTED_ERROR,authentic_original_worker_custody=True,
            adapter_derived_not_invoked=True,decision_written=False,economic_executions=0,
            dispatch=False,model_calls=0,registry_unchanged=True,history_unchanged=True)

    def test_inert_proof_exact_identity(self):
        D.inert_proof(self.proof(),{'path':'m','sha256':'p'})

    def test_inert_proof_rejects_wrong_target_or_side_effect(self):
        for field,value in (('manifest',{}),('model_calls',1),('dispatch',True),
            ('decision_written',True),('rejection','different'),('authentic_original_worker_custody',False)):
            proof = self.proof(); proof[field]=value
            with self.subTest(field=field),self.assertRaises((ValueError,KeyError)):
                D.inert_proof(proof,{'path':'m','sha256':'p'})

    def perform_fixture(self, stage):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp).resolve(); own = root/'own'; own.mkdir()
            target = root/'code.py'; target.write_bytes(b'old')
            registry = root/'09_configs/research_programs_v1.json'; registry.parent.mkdir(); registry.write_bytes(b'R')
            locks = [root/('lock'+str(i)) for i in range(4)]
            stack.enter_context(patch.multiple(D.C,ROOT=root,HERE=own,FLOOR=0))
            stack.enter_context(patch.object(D.C,'lock_paths',return_value=locks))
            trans = stack.enter_context(patch.object(D,'transition',return_value=({}, {target:b'new'}, b'R')))
            stack.enter_context(patch.object(D,'quiescent'))
            stack.enter_context(patch.object(D,'command',return_value=['INERT_SYNTHETIC']))
            capture = stack.enter_context(patch.object(D,'capture',side_effect=ValueError('probe_failure')))
            recover = stack.enter_context(patch.object(D,'recovery'))
            R = types.SimpleNamespace(stop_owners=Mock(),atomic=Mock(),command=Mock(),
                start_owners_serialized=Mock(),owner_readiness_budget=Mock())
            if stage=='preflight':
                trans.side_effect=[({}, {target:b'new'},b'R'),ValueError('preflight')]
            elif stage=='partial_stop':
                R.stop_owners.side_effect=ValueError('partial_stop')
            elif stage=='post_drain':
                trans.side_effect=[({}, {target:b'new'},b'R'),({}, {target:b'new'},b'R'),ValueError('post_drain')]
            with self.assertRaises(ValueError):
                D.perform(R,{'path':'m','sha256':'p'},{'path':'a','sha256':'q'})
            self.assertTrue((own/'run/attempt.json').is_file())
            if stage=='preflight':
                R.stop_owners.assert_not_called();recover.assert_not_called()
            else:
                R.stop_owners.assert_called_once();recover.assert_called_once()
                self.assertEqual(recover.call_args.args[4], stage=='post_write')
            R.start_owners_serialized.assert_not_called()
            if stage=='post_write':
                R.atomic.assert_called_once()
                capture.assert_called_once()

    def test_preflight_failure_never_stops_healthy_owners(self):
        self.perform_fixture('preflight')

    def test_partial_stop_failure_recovers(self):
        self.perform_fixture('partial_stop')

    def test_post_drain_failure_recovers_without_code_restore(self):
        self.perform_fixture('post_drain')

    def test_post_write_probe_failure_recovers_before_restart(self):
        self.perform_fixture('post_write')

    def test_guarded_restore_never_writes_registry_or_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); target = root/'code.py'; target.write_bytes(b'new')
            registry = root/'09_configs/research_programs_v1.json'; registry.parent.mkdir(); registry.write_bytes(b'R')
            calls = []
            R = types.SimpleNamespace(restore_files=Mock(),atomic=lambda p,b,m:calls.append((p,b,m)))
            def original_recovery(old,path,before,after,started,error):
                R.restore_files(old,path,before,after)
            R.recover_after_failure=original_recovery
            previous = R.restore_files
            with patch.object(D.C,'ROOT',root):
                D.recovery(R,{target:(b'old',0o600)},{target:b'new'},b'R',True,ValueError())
            self.assertEqual(calls,[(target,b'old',0o600)])
            self.assertIs(R.restore_files,previous)
            self.assertEqual(registry.read_bytes(),b'R')

    def test_later_registry_writer_refuses_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); registry=root/'09_configs/research_programs_v1.json'
            registry.parent.mkdir();registry.write_bytes(b'LATER')
            R=types.SimpleNamespace(restore_files=Mock(),atomic=Mock())
            R.recover_after_failure=lambda old,p,b,a,s,e:R.restore_files(old,p,b,a)
            with patch.object(D.C,'ROOT',root),self.assertRaisesRegex(ValueError,'recovery_registry_CAS'):
                D.recovery(R,{}, {},b'R',True,ValueError())
            R.atomic.assert_not_called()

    def test_timeout_custody_and_no_second_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with patch.multiple(D.C,ROOT=root,HERE=root),patch.object(D.subprocess,'run',
                side_effect=subprocess.TimeoutExpired(['INERT_SYNTHETIC'],240)) as run:
                with self.assertRaisesRegex(ValueError,'probe_failed'):
                    D.capture(['INERT_SYNTHETIC'])
                receipt=json.loads((root/'run/runtime-exit.json').read_bytes())
                self.assertTrue(receipt['timeout']);self.assertIsNone(receipt['returncode'])
                self.assertTrue(receipt['no_retry'])
                for field in ('stdout','stderr'):
                    D.C.checked(receipt[field])
                with self.assertRaises(FileExistsError):
                    D.capture(['INERT_SYNTHETIC'])
                run.assert_called_once()

    def test_current_compiler_rejects_exact_original002_without_reordering(self):
        g=HERE.parents[1]; compiler=g/'active-dsl-readback.py'
        evidence=g/'worker-proposal002-evidence.json';request=g/'request002/request.json'
        for path,pin in ((compiler,'7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300'),
            (evidence,C.MODEL_PIN),(request,C.REQUEST2_PIN)):
            self.assertEqual(C.sha(path.read_bytes()),pin)
        module=C.module(compiler,C.sha(compiler.read_bytes()))
        before=evidence.read_bytes()
        model=json.loads(before)['model_response']
        with self.assertRaisesRegex(module.ContractError,'^'+C.EXPECTED_ERROR+'$'):
            module.validate_execution_contract(model['freqtrade_followup']['execution_contract'])
        self.assertEqual(evidence.read_bytes(),before)

    def test_no_paid_or_authority_actions_in_helpers(self):
        for name in ('common','prepare','deploy','runtime_probe'):
            tree=ast.parse((HERE/(name+'.py')).read_bytes())
            attributes={n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call)
                and isinstance(n.func,ast.Attribute)}
            self.assertTrue(attributes.isdisjoint({'register','enqueue','sign','build_proposal_package'}))
        source=(HERE/'runtime_probe.py').read_text()
        self.assertNotIn('numpy',source);self.assertNotIn('pandas',source)
        self.assertNotIn('owner.observe(',source)

    def test_receipt_last_and_no_prior_runtime_clone(self):
        source=(HERE/'deploy.py').read_text()
        self.assertLess(source.index("C.exclusive(C.HERE/'runtime-review/manifest.json'"),
            source.index('C.exclusive(receipt_path, receipt_body)'))
        self.assertNotIn('dict(prior)',(HERE/'prepare.py').read_text())


if __name__=='__main__':
    unittest.main(verbosity=2)
