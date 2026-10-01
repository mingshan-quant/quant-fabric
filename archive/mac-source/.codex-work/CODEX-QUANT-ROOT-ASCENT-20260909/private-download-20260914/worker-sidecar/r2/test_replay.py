"""Focused actual Worker replay tests, reusing the prior accepted fixtures.

No sockets, dispatch or economic calculation. All fixture writes stay under r2.
The fixed GET now supplies the real child's phase=verified protocol member.
"""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
N = HERE.parents[1]
MISSION = N.parent
OLD_N = MISSION / 'live-preflight-20260913'
OLD = OLD_N / 'worker/test_live_preflight.py'
FROZEN = OLD_N / 'publication117/worker-v117'
CLIENT = N / 'source/11_packages/local-worker-client_windows_v1/local_worker_client.py'


class FixtureOverlay(ast.NodeTransformer):
    def visit_Dict(self, node):
        self.generic_visit(node)
        if {k.value for k in node.keys if isinstance(k, ast.Constant)} == {'ok', 'bytes'}:
            node.keys.append(ast.Constant('phase'))
            node.values.append(ast.Constant('verified'))
        return node

    def visit_Constant(self, node):
        if node.value == 'candidate/local_worker_client.py':
            node.value = str(CLIENT)
        return node


tree = FixtureOverlay().visit(ast.parse(OLD.read_bytes()))
for node in tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        value = {'HERE': HERE, 'N': OLD_N, 'MISSION': MISSION, 'FROZEN': FROZEN}.get(node.targets[0].id)
        if value is not None:
            node.value = ast.parse('Path(' + repr(str(value)) + ')', mode='eval').body
ast.fix_missing_locations(tree)
retained = types.ModuleType('retained_worker_fixture')
retained.__file__ = str(OLD)
exec(compile(tree, str(OLD), 'exec'), retained.__dict__)
W = retained.W


class ReplayTests(retained.LivePreflightTests):
    def evidence_path(self):
        return next((self.worker.work_dir / 'paired_live_preflight').rglob('evidence.json'))

    def test_replay_details_bytes_upload_identity_and_no_new_get(self):
        first = self.execute()
        self.assertEqual(first['status'], 'success', first)
        original = self.evidence_path().read_bytes()
        self.assertFalse(first['preflight_invocation']['cache_hit'])
        self.assertTrue(first['preflight_invocation']['fresh_download_observed'])
        self.assertFalse(first['preflight_invocation']['replayed_evidence'])
        with patch.object(W, 'original_custody_snapshot', side_effect=AssertionError('do not replace historical snapshot')):
            second = self.execute()
        self.assertEqual(second['status'], 'success', second)
        self.assertEqual(first['details'], second['details'])
        self.assertEqual(self.evidence_path().read_bytes(), original)
        self.assertEqual(len(self.get_calls), 1)
        self.assertEqual(len(set(row['sha256'] for row in self.uploads)), 1)
        self.assertTrue(second['preflight_invocation']['cache_hit'])
        self.assertTrue(second['preflight_invocation']['replayed_evidence'])
        self.assertFalse(second['preflight_invocation']['fresh_download_observed'])
        self.assertEqual(second['preflight_invocation']['download_attempts'], 0)
        self.assertIn('no new GET', second['summary'])
        # The original receipt is historical and unchanged, NOT this invocation.
        self.assertFalse(second['details']['transport']['cache_hit'])

    def test_partial_upload_retry_reuses_original_evidence(self):
        real_upload = self.worker._upload_evidence_once
        self.worker._upload_evidence_once = lambda *args, **kw: {'status': 'timeout'}
        first = self.execute()
        self.assertEqual(first['status'], 'partial', first)
        original = self.evidence_path().read_bytes()
        self.worker._upload_evidence_once = real_upload
        second = self.execute()
        self.assertEqual(second['status'], 'success', second)
        self.assertEqual(first['details'], second['details'])
        self.assertEqual(self.evidence_path().read_bytes(), original)
        self.assertEqual(len(self.get_calls), 1)
        self.assertTrue(second['preflight_invocation']['replayed_evidence'])
        self.assertEqual(second['preflight_invocation']['download_attempts'], 0)

    def test_crash_after_input_before_evidence_is_honest_cached_quality(self):
        immutable = W.immutable
        def fail_before_record(path, value):
            if path.name == 'evidence.json' and 'paired_live_preflight' in path.parts:
                raise OSError('INERT_CRASH_BEFORE_RECEIPT')
            return immutable(path, value)
        with patch.object(W, 'immutable', side_effect=fail_before_record):
            failed = self.execute()
        self.assertEqual(failed['status'], 'failed')
        root = self.worker.work_dir / 'paired_live_preflight'
        self.assertEqual(len(list(root.rglob('input.json'))), 1)
        self.assertEqual(list(root.rglob('evidence.json')), [])
        next_result = self.execute()
        self.assertEqual(next_result['status'], 'success', next_result)
        self.assertEqual(next_result['details']['transport'],
                         {'mode':'EXISTING_CUSTODY_REVERIFIED_NO_REQUEST','cache_hit':True,'attempts':0})
        self.assertTrue(next_result['preflight_invocation']['cache_hit'])
        self.assertFalse(next_result['preflight_invocation']['fresh_download_observed'])
        again = self.execute()
        self.assertEqual(again['status'], 'success', again)
        self.assertEqual(again['details'], next_result['details'])
        self.assertTrue(again['preflight_invocation']['replayed_evidence'])
        self.assertEqual(len(self.get_calls), 1)

    def test_replay_wrong_binding_fails_without_get_or_overwrite(self):
        self.assertEqual(self.execute()['status'], 'success')
        p = self.evidence_path()
        record = json.loads(p.read_bytes())
        record['preflight_binding']['current_claim']['claim_id'] = 'foreign-claim'
        mutated = W.canonical_bytes(record)
        p.write_bytes(mutated)
        self.assert_rejected('preflight_evidence_binding_mismatch')
        self.assertEqual(len(self.get_calls), 1)
        self.assertEqual(p.read_bytes(), mutated)

    def test_replay_invalid_schema_or_flags_fail_closed(self):
        self.assertEqual(self.execute()['status'], 'success')
        p=self.evidence_path(); original=p.read_bytes()
        for key, value in (('schema','forged'),('engine_started',True),('allocation_created',True),
                           ('quality',{'no_economic_results_computed':True,'events':0})):
            with self.subTest(field=key):
                changed=json.loads(original); changed[key]=value
                mutated=W.canonical_bytes(changed);p.write_bytes(mutated)
                self.assert_rejected('preflight_evidence_replay_conflict')
                self.assertEqual(p.read_bytes(),mutated)
                self.assertEqual(len(self.get_calls),1)
        p.write_bytes(original)

    def test_replay_missing_input_refuses_fetch(self):
        self.assertEqual(self.execute()['status'], 'success')
        p=self.evidence_path(); before=p.read_bytes()
        p.with_name('input.json').unlink()
        self.assert_rejected('preflight_replay_input_missing')
        self.assertEqual(len(self.get_calls),1)
        self.assertEqual(p.read_bytes(),before)

    def test_replay_nested_transport_extras_or_secret_are_rejected(self):
        self.assertEqual(self.execute()['status'],'success')
        p=self.evidence_path();original=p.read_bytes()
        for kind in ('event_extra','observation_extra','credential'):
            with self.subTest(kind=kind):
                changed=json.loads(original)
                event=changed['transport']['events'][0]
                if kind=='event_extra':
                    event['unreviewed']={'url':'PRIVATE_TEXT_NOT_TO_EXPORT'}
                    code='preflight_transport_event_invalid'
                elif kind=='observation_extra':
                    event['observation']={'schema':'qf_artifact_attempt_observation_v1','headers':{'debug':'PRIVATE_TEXT_NOT_TO_EXPORT'}}
                    code='preflight_transport_event_projection'
                else:
                    event['unreviewed']=self.worker.client.token
                    code='preflight_evidence_secret_rejected'
                changed_raw=W.canonical_bytes(changed);p.write_bytes(changed_raw)
                result=self.assert_rejected(code)
                self.assertNotIn('PRIVATE_TEXT_NOT_TO_EXPORT',json.dumps(result))
                self.assertEqual(p.read_bytes(),changed_raw)
                self.assertEqual(len(self.get_calls),1)

    def test_replay_stale_claim_and_runtime_still_rejected(self):
        self.assertEqual(self.execute()['status'], 'success')
        self.claim['worker_generation']='old-generation'
        self.assert_rejected('stale_generation')
        self.claim['worker_generation']=self.worker._runtime_instance_id
        self.worker._local_package_identity=lambda **kw:{'identity_proven':False}
        self.assert_rejected('runtime_identity_unproven')
        self.assertEqual(len(self.get_calls),1)

    def test_economic_execute_and_recovery_bodies_unchanged(self):
        old=ast.parse((HERE.parent/'candidate/qf_paired_worker.py').read_bytes())
        new=ast.parse((HERE/'candidate/qf_paired_worker.py').read_bytes())
        names={'execute','_execute_locked','recover','validate','active_claim','validate_live_preflight_contract'}
        extract=lambda tree:{n.name:ast.dump(n,include_attributes=False) for n in tree.body
                            if isinstance(n,ast.FunctionDef) and n.name in names}
        self.assertEqual(extract(old),extract(new))


if __name__ == '__main__':
    selected = [
        'test_cached_claim_replay_no_new_download_or_economic_attempt',
        'test_upload_wrong_receipt_cannot_claim_confirmed',
        'test_replay_details_bytes_upload_identity_and_no_new_get',
        'test_partial_upload_retry_reuses_original_evidence',
        'test_crash_after_input_before_evidence_is_honest_cached_quality',
        'test_replay_wrong_binding_fails_without_get_or_overwrite',
        'test_replay_invalid_schema_or_flags_fail_closed',
        'test_replay_missing_input_refuses_fetch',
        'test_replay_nested_transport_extras_or_secret_are_rejected',
        'test_replay_stale_claim_and_runtime_still_rejected',
        'test_economic_execute_and_recovery_bodies_unchanged',
    ]
    suite=(unittest.defaultTestLoader.loadTestsFromTestCase(retained.LivePreflightTests)
           if sys.argv[1:]==['--retained'] else unittest.TestSuite(ReplayTests(name) for name in selected))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
