"""Five existing native guard cases, exact bodies and only private fixture writes.

Fixture authentication and surrounding service callbacks are synthetic; this is
additional guard/atomic proof, not live authentication or a new acceptance.
"""
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[5]/'research/task-execution-pin-guard'
INPUTS = HERE.parent/'followup-v4/inputs'
CANDIDATE_SHA = '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
PREIMAGE_SHA = 'ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780'
PROOFS = {}


class NativeGuard(unittest.TestCase):
    def setUp(self):
        program_path=INPUTS/'11_packages/research_programs/carry-cashflow-development-20260909-v7/program.json'
        program=json.loads(program_path.read_text())
        payload=INPUTS/program['trials'][0]['task_payload_path']
        self.task=json.loads(payload.read_text()); self.task.update(status='pending',target_node='local-01')
        self.pin=deepcopy(self.task['params']['require_cashflow_worker_identity'])
        self.assertEqual(self.pin['version'],'1.1.23.108')
        self.now=datetime.now(timezone.utc)
        self.node={'canonical_authoritative':True,'canonical_runtime_observed_at':self.now.isoformat(),
            'runtime_instance_id':'fixture-generation108','worker_version':'V'+self.pin['version'],
            'package_hash':self.pin['package_hash'],'runtime_source_hash':self.pin['source_hash'],
            'manifest_identity_hash':self.pin['manifest_identity_hash'],
            'supported_task_types':[self.task['task_type']],
            'capabilities':self.task['params'].get('required_capabilities') or self.task.get('required_capabilities') or []}
        self.desired={'worker_version':self.pin['version'],'package_hash':self.pin['package_hash'],'source_hash':self.pin['source_hash']}
        self.tmp=tempfile.TemporaryDirectory(prefix='isolated-',dir=HERE); self.addCleanup(self.tmp.cleanup)
        PROOFS['frozen_v7_payload']={'path':str(payload),'sha256':hashlib.sha256(payload.read_bytes()).hexdigest(),'declared_identity':self.pin}

    def harness(self,preimage=False):
        source=(SOURCE/('preimage_main.py' if preimage else 'candidate_main.py')).read_text()
        expected = PREIMAGE_SHA if preimage else CANDIDATE_SHA
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), expected)
        names={'task_claim','claim_task_atomically','task_matches_worker','task_worker_version_state','task_capability_state',
               'normalize_worker_version','parse_worker_version','parse_iso','worker_at_target_package','task_lease_seconds'}
        if not preimage:names.add('task_declared_runtime_pin_blockers')
        nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in names]
        self.assertEqual({n.name for n in nodes},names)
        for n in nodes:n.decorator_list=[]
        self.states={self.task['task_id']:deepcopy(self.task)}; self.commands=[]; self.other=[]; self.fresh_reads=[]
        root=Path(self.tmp.name)
        def noop(*a,**k):return None
        def fresh(max_bytes=0):
            self.fresh_reads.append(max_bytes); return {'local-01':deepcopy(self.node)}
        def commit(command_id,kind,effects,**kwargs):
            self.assertEqual(kind,'task_claim'); self.assertEqual(len(effects),2)
            self.commands.append({'kind':kind,'effects':deepcopy(effects),'metadata':deepcopy(kwargs['metadata'])})
            for path,row in effects:
                self.assertEqual(path,root/'memory-tasks'); self.states[row['task_id']]=deepcopy(row)
        ns={'datetime':datetime,'timedelta':timedelta,'timezone':timezone,'fcntl':fcntl,'hashlib':hashlib,'json':json,'re':re,
            'uuid':SimpleNamespace(uuid4=lambda:SimpleNamespace(hex='fixture-claim-only')),
            'secrets':SimpleNamespace(token_hex=lambda n:'fixture-token-not-authentication'),
            'TaskClaimRequest':object,'Request':object,'Depends':lambda v:None,'auth_required':None,
            'require_node_auth':lambda auth,node:auth,'require_secure_bootstrap_transport':noop,
            'v8_project_pending':noop,'PROJECT_ROOT':root,'reconcile_task_states':lambda:[],
            'worker_state_info':lambda node:{'state_stale':False},'recover_stale_current_task_if_needed':noop,
            'archive_orphan_worker_state_reset_tasks':lambda *a:[],'worker_identity_status':lambda *a,**k:{'ok':True},
            'record_worker_identity_governance_transition':noop,'latest_node_record':lambda node:deepcopy(self.node),
            'load_latest_node_state_file':fresh,'stat_key':lambda path:(1,1024),
            'LATEST_NODE_STATE':root/'snapshot.json','NODES_LEDGER':root/'nodes.jsonl','HEARTBEATS_LEDGER':root/'heartbeats.jsonl',
            'HEARTBEAT_STALE_SECONDS':180,'current_worker_manifest':lambda:deepcopy(self.desired),
            'latest_task_states':lambda:deepcopy(self.states),'active_asset_hot_lane':lambda:{},'task_protected_hot':lambda *a:False,
            'bootstrap_pointer_task_allowed':lambda *a:False,'classify_task_risk':lambda *a:'RESEARCH_OFFLINE',
            'worker_claim_gate':lambda *a:{'decision':'ALLOW','blockers':[]},'MAINTENANCE_TASK_TYPES':{'worker_self_update','worker_state_reset'},
            'task_dependencies_met':lambda *a:True,'TASK_CLAIM_LOCK':root/'claim.lock','TASKS_LEDGER':root/'memory-tasks',
            'v8_submit_command':commit,'now_iso':lambda:datetime.now(timezone.utc).isoformat(),
            'ensure_worker_upgrade_task':lambda *a:self.other.append('upgrade'),
            'mark_task_need_worker_upgrade':lambda *a:self.other.append('mark_upgrade')}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'native_claim_body_isolated','exec'),ns)
        self.ns=ns; self.body=SimpleNamespace(node_id='local-01',worker_generation=self.node['runtime_instance_id'],runtime_source_hash=self.node['runtime_source_hash'])
        return ns

    def claim(self):
        return self.ns['task_claim'](self.body,object(),{'scope':'node_bound','node_id':'local-01'})

    def blocked(self,response,code=None):
        self.assertEqual(response['status'],'no_task'); self.assertEqual(self.commands,[]); self.assertEqual(self.other,[])
        codes=[c for gate in response.get('blocked_candidate_gates',[]) for c in gate['blockers']]
        if code:self.assertIn(code,codes)
        self.assertEqual(self.states[self.task['task_id']]['status'],'pending')

    def test_legitimate108_fenced_claim_and_replay_once(self):
        self.harness(); response=self.claim(); self.assertEqual(response['status'],'claimed')
        self.assertEqual(len(self.commands),1); self.assertEqual([r['status'] for _,r in self.commands[0]['effects']],['claimed','running'])
        self.assertEqual(response['worker_generation'],self.body.worker_generation)
        self.assertTrue(all(self.fresh_reads)); self.assertEqual(len(self.fresh_reads),2)
        self.assertEqual(self.claim()['status'],'no_task'); self.assertEqual(len(self.commands),1)
        PROOFS['legitimate108_once_with_unchanged_fenced_effects']=True

    def test_same_version_legitimate_new_desired_package_source_manifest_denied(self):
        for expected,actual,desired in (('package_hash','package_hash','package_hash'),('source_hash','runtime_source_hash','source_hash'),('manifest_identity_hash','manifest_identity_hash',None)):
            with self.subTest(field=expected):
                old=deepcopy(self.node); manifest=deepcopy(self.desired)
                self.node[actual]='f'*64
                if desired:self.desired[desired]='f'*64
                self.harness(); self.blocked(self.claim(),'task_declared_runtime_'+expected+'_mismatch')
                self.node=old; self.desired=manifest

    def test_original_coupled_desired_runtime_drift_now_denied_at_entry_and_atomic(self):
        frozen = deepcopy(self.task['params']['require_cashflow_worker_identity'])
        self.node.update(package_hash='f'*64, runtime_source_hash='e'*64)
        self.desired.update(package_hash='f'*64, source_hash='e'*64)
        self.harness(preimage=True)
        self.assertEqual(self.claim()['status'], 'claimed')
        self.assertEqual(len(self.commands), 1)
        self.harness()
        self.blocked(self.claim(), 'task_declared_runtime_package_hash_mismatch')
        direct = self.ns['claim_task_atomically'](self.task['task_id'], 'local-01', self.body.worker_generation)
        self.assertEqual(direct['status'], 'no_task')
        self.assertIn('task_declared_runtime_source_hash_mismatch', direct['blockers'])
        self.assertEqual(self.commands, [])
        self.assertEqual(self.task['params']['require_cashflow_worker_identity'], frozen)
        PROOFS['original_coupled_drift_preimage_claims_candidate_entry_and_atomic_deny'] = True

    def test_paused_loop_then_generation_changes_atomic_rechecks(self):
        self.harness(); real=self.ns['claim_task_atomically']
        def changed(*args):
            self.node['runtime_instance_id']='new-generation-same108'; return real(*args)
        self.ns['claim_task_atomically']=changed
        self.blocked(self.claim(),'task_declared_runtime_caller_generation_mismatch')
        self.assertEqual(len(self.fresh_reads),2)
        PROOFS['loop_to_atomic_generation_change_no_fenced_append']=True

    def test_inside_atomic_changed_runtime_after_lease_construction_before_append(self):
        self.harness()
        def token(_):
            self.node['runtime_source_hash']='f'*64
            return 'fixture-token-not-authentication'
        self.ns['secrets']=SimpleNamespace(token_hex=token)
        self.blocked(self.claim(),'task_declared_runtime_source_hash_mismatch')
        PROOFS['last_atomic_guard_after_construction_before_commit']=True

    def test_atomic_reloads_changed_task_pin(self):
        self.harness(); real=self.ns['claim_task_atomically']
        def changed(*args):
            self.states[self.task['task_id']]['params']['require_cashflow_worker_identity']=None; return real(*args)
        self.ns['claim_task_atomically']=changed
        self.blocked(self.claim(),'task_declared_runtime_pin_malformed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
