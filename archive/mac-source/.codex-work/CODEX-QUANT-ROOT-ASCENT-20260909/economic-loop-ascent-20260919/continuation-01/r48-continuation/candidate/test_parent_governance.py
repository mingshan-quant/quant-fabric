"""Finite-parent transitions, isolated from production and economic evidence."""
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import test_legacy_governance as t

G, S, C = t.G, t.S, t.C


class ParentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=t.RUN, prefix='parent-')
        self.addCleanup(self.temp.cleanup)
        self.f = t.Fixture(Path(self.temp.name))
        for target, name, value in [(t.RUNTIME, 'program_runtime', self.f.runtime),
                                    (t.M, 'resolve', self.f.resolve),
                                    (G, 'inherited_feedback', lambda *args: [])]:
            p = patch.object(target, name, value); p.start(); self.addCleanup(p.stop)
        for _ in range(3):
            self.f.advance(); self.f.exhaust(self.f.selected())
        self.old = self.f.selected()
        self.old_ref = {k:self.f.registry['development_supply'][k] for k in ('path','sha256')}
        self.history = self.old['delegated_allocation']['prior_policies'] + [self.old_ref]
        self.native = {
            'role':'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR', 'owner_source_hash':self.f.owner['sha256'],
            'verdict':'REVISE__ADOPT_SUBALLOCATION_PATH_WITH_REDUCED_HORIZON_6_CHILDREN',
            'parent_limits':{'max_children':6,'max_proposals':12,'max_model_calls':12,
                'max_economic_runs':6,'max_model_seconds':3600,'max_task_seconds':1800,
                'max_total_worker_seconds':14400,'max_output_tokens_per_call':8192,
                'not_before':'2026-09-20T11:00:00Z','expires_at':t.EXPIRY,
                'concurrency':{'max_concurrent_children':1,'max_concurrent_executions':1}},
            'per_child_caps':{'max_proposals':2,'max_economic_runs':1,'max_model_seconds_per_call':300,'concurrency':1},
            'resource_authority_separation':{'no_refund':True,'no_refill':True,'no_new_payment':True}}
        self.base = copy.deepcopy(self.old); self.base.pop('delegated_allocation')
        self.base.update(policy_id='fixture-new-parent',not_before='2026-09-20T11:00:00Z')
        self.value = {'schema_version':G.PARENT_SCHEMA,'delegation_id':'fixture-new-parent',
            'owner_source':self.f.owner,'governance_decision':self.f.put('authority/parent-decision.json',self.native),
            'base_policy':self.f.put('authority/parent-base.json',self.base),
            'parent_limits':G.parent_limits(self.native),'caps':{'max_proposals':12,'max_economic_runs':6,'max_worker_seconds':14400},
            'child_caps':{'max_proposals':2,'max_economic_runs':1},'max_children':6,
            'expires_at':t.EXPIRY,'no_refund':True,'no_refill':True,
            'predecessor_envelope':self.f.ref,'predecessor_policy':self.old_ref,
            'history_policies':self.history,'old_charges':{'proposals':12,'economic_runs':0},
            'old_reserved_worker_seconds':9000,'worker_manifest':G.ref_at(self.f.root,self.f.root/G.WORKER_MANIFEST),
            'material_source_policy':self.f.base_ref,'material_descriptor':self.f.template}
        self.bind()

    def bind(self):
        self.ref=self.f.put('authority/parent-envelope.json',self.value)
        self.f.reload_registry()['development_governance']={'enabled':True,**self.ref}
        self.f.save_registry()

    def test_new_parent_not_old_refund(self):
        G.envelope(self.f.root,self.ref,t.NOW)
        before={r['path']:r['sha256'] for r in self.history}
        self.f.advance(); p=self.f.selected()
        self.assertEqual(p['delegated_allocation']['child_index'],1)
        self.assertEqual(p['delegated_allocation']['parent_resource_allocation'],self.ref)
        self.assertEqual(p['mission_source'],self.f.owner)
        for path,sha in before.items(): self.assertEqual(C.sha((self.f.root/path).read_bytes()),sha)

    def test_all_six_settlements_resume_then_stop(self):
        for i in range(1,7):
            self.f.advance(); p=self.f.selected()
            self.assertEqual(p['delegated_allocation']['child_index'],i)
            self.f.exhaust(p)
        before=self.f.inventory(); self.f.advance()
        self.assertEqual(self.f.inventory(),before)
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'],6)

    def test_repeat_restart_does_not_allocate_twice(self):
        self.f.advance(); before=self.f.inventory()
        self.f.advance(); self.f.advance()
        self.assertEqual(self.f.inventory(),before)

    def test_total_model_seconds_not_per_call(self):
        self.native['parent_limits']['max_model_seconds']=300
        with self.assertRaisesRegex(ValueError,'model_seconds_scope'): G.parent_limits(self.native)

    def test_changed_caps_rejected(self):
        for key in ('max_proposals','max_economic_runs','max_worker_seconds'):
            v=copy.deepcopy(self.value); v['caps'][key]+=1
            with self.assertRaisesRegex(ValueError,'cap_binding'): G.parent_envelope(self.f.root,v,t.NOW)

    def test_history_refund_and_omission_rejected(self):
        for key,value in [('old_reserved_worker_seconds',0),('old_charges',{'proposals':0,'economic_runs':0}),
                          ('no_refund',False),('no_refill',False),('history_policies',self.history[1:])]:
            v=copy.deepcopy(self.value);v[key]=value
            with self.assertRaises(ValueError):G.parent_envelope(self.f.root,v,t.NOW)

    def test_bad_hash_native_owner_and_input_scope(self):
        for key in ('owner_source','governance_decision','base_policy','worker_manifest','material_source_policy'):
            v=copy.deepcopy(self.value);v[key]['sha256']='0'*64
            with self.assertRaises(ValueError):G.parent_envelope(self.f.root,v,t.NOW)

    def test_inflight_blocks_transition(self):
        self.f.status='RUNNING';before=self.f.inventory();self.f.advance()
        self.assertEqual(self.f.inventory(),before)

    def test_no_technical_failure_retry(self):
        self.f.row(self.old,2,'EXECUTION_FAILURE');before=self.f.inventory();self.f.advance()
        self.assertEqual(self.f.inventory(),before)

    def test_expired_parent_fails_closed(self):
        with self.assertRaises(ValueError): G.envelope(self.f.root,self.ref,C.timestamp('2026-10-01T00:00:00Z'))

    def test_rollback_restores_legacy_boundary(self):
        self.f.registry['development_governance']={'enabled':True,**self.f.ref};self.f.save_registry()
        before=self.f.inventory();self.f.advance();self.assertEqual(self.f.inventory(),before)
        self.assertEqual(self.f.selected()['delegated_allocation']['envelope'],self.f.ref)


if __name__=='__main__':
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ParentTests))
    (t.RUN/'parent-tests.log').write_text(log.getvalue())
    (t.RUN/'parent-results.json').write_text(json.dumps({'tests':result.testsRun,'passed':result.wasSuccessful(),
        'failures':len(result.failures),'errors':len(result.errors),'network_calls':0,'economic_attempts':0,
        'stubs':['program_runtime','material_resolve','inherited_feedback; separately covered by raw integration'],
        'sources':t.SOURCES},indent=2))
    print(log.getvalue());print(t.RUN);raise SystemExit(not result.wasSuccessful())
