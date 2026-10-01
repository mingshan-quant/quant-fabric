"""Real native claim bodies, frozen v7 declaration, local lock and memory commits."""
import ast
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import fcntl
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from build import BASE_SHA,LOOP,ATOMIC,RESULT,LOADER_OLD,LOADER_NEW,compose

HERE=Path(__file__).resolve().parent
INPUTS=HERE.parents[1]/'storage/initial-balance-audit/prospective-program/builder-v1/activation/followup-v4/inputs'
PROOFS={}


class Tests(unittest.TestCase):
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
        source=(HERE/('preimage_main.py' if preimage else 'candidate_main.py')).read_text()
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

    def test_preimage_reproduces_singer_drift_successor_blocks(self):
        self.node.update(worker_version='V1.1.23.109',package_hash='9'*64,runtime_source_hash='8'*64,manifest_identity_hash='7'*64)
        self.desired.update(worker_version='1.1.23.109',package_hash='9'*64,source_hash='8'*64)
        self.harness(preimage=True); self.assertEqual(self.claim()['status'],'claimed'); self.assertEqual(len(self.commands),1)
        self.harness(); self.blocked(self.claim(),'task_declared_runtime_version_mismatch')
        self.assertEqual(self.ns['parse_worker_version']('V1.1.23.108'),self.ns['parse_worker_version']('V1.1.23.109'))
        PROOFS['preimage_legitimate_desired109_claims_frozen108_successor_denies']=True

    def test_106_same_capabilities_and_matching_desired_cannot_claim108(self):
        self.node.update(worker_version='V1.1.23.106',package_hash='6'*64,runtime_source_hash='6'*64,manifest_identity_hash='6'*64)
        self.desired.update(worker_version='1.1.23.106',package_hash='6'*64,source_hash='6'*64)
        self.harness(); self.blocked(self.claim(),'task_declared_runtime_version_mismatch')

    def test_same_version_legitimate_new_desired_package_source_manifest_denied(self):
        for expected,actual,desired in (('package_hash','package_hash','package_hash'),('source_hash','runtime_source_hash','source_hash'),('manifest_identity_hash','manifest_identity_hash',None)):
            with self.subTest(field=expected):
                old=deepcopy(self.node); manifest=deepcopy(self.desired)
                self.node[actual]='f'*64
                if desired:self.desired[desired]='f'*64
                self.harness(); self.blocked(self.claim(),'task_declared_runtime_'+expected+'_mismatch')
                self.node=old; self.desired=manifest

    def test_runtime_source_not_declared_source_alias(self):
        self.node['source_hash']=self.pin['source_hash']; self.node['runtime_source_hash']='f'*64; self.desired['source_hash']='f'*64
        self.harness(); self.blocked(self.claim(),'task_declared_runtime_source_hash_mismatch')

    def test_absent_declaration_legacy_unchanged_even_new_desired(self):
        del self.task['params']['require_cashflow_worker_identity']
        self.node['worker_version']='V1.1.23.109'; self.desired['worker_version']='1.1.23.109'
        for preimage in (True,False):
            self.harness(preimage); self.assertEqual(self.claim()['status'],'claimed'); self.assertEqual(len(self.commands),1)
            self.assertEqual(self.fresh_reads,[])
        PROOFS['legacy_without_declaration_unchanged']=True

    def test_missing_and_malformed_requested_pin_fail_closed(self):
        variants=[None,False,[],{},'108',dict(self.pin,extra=True)]
        for key in self.pin:
            missing=dict(self.pin); missing.pop(key); variants.append(missing)
            variants.append(dict(self.pin,**{key:[]})); variants.append(dict(self.pin,**{key:''}))
        variants.extend(dict(self.pin,version=v) for v in ('1.1','V1.1.23.108','1.1.23.108.extra','1.1.23.123456'))
        for pin in variants:
            with self.subTest(pin=pin):
                self.task['params']['require_cashflow_worker_identity']=pin; self.harness()
                self.blocked(self.claim(),'task_declared_runtime_pin_malformed')
                self.assertEqual(self.fresh_reads,[])

    def test_canonical_fresh_authoritative_identity_required(self):
        for key,bad,code in (('canonical_authoritative',False,'not_authoritative'),
            ('canonical_runtime_observed_at',None,'not_fresh'),('canonical_runtime_observed_at','invalid','not_fresh'),
            ('canonical_runtime_observed_at',(self.now-timedelta(seconds=181)).isoformat(),'not_fresh'),
            ('canonical_runtime_observed_at',(self.now+timedelta(seconds=10)).isoformat(),'not_fresh'),
            ('canonical_runtime_observed_at','2026-09-09T14:00:00','not_fresh'),('identity_conflict',True,'identity_conflict')):
            with self.subTest(field=key,bad=bad):
                original=deepcopy(self.node); self.node[key]=bad; self.harness()
                self.blocked(self.claim(),'task_declared_runtime_'+code); self.node=original

    def test_canonical_read_errors_are_typed_no_task(self):
        self.harness(); self.ns['load_latest_node_state_file']=lambda **k:(_ for _ in ()).throw(OSError('fixture-read-error'))
        self.blocked(self.claim(),'task_declared_runtime_canonical_unavailable')

    def test_atomic_direct106_caller_cannot_claim_fresh108(self):
        self.harness(); response=self.ns['claim_task_atomically'](self.task['task_id'],'local-01','fixture-generation106')
        self.assertEqual(response['status'],'no_task'); self.assertIn('task_declared_runtime_caller_generation_mismatch',response['blockers'])
        self.assertEqual(self.commands,[])

    def test_paused_loop_then_generation_changes_atomic_rechecks(self):
        self.harness(); real=self.ns['claim_task_atomically']
        def changed(*args):
            self.node['runtime_instance_id']='new-generation-same108'; return real(*args)
        self.ns['claim_task_atomically']=changed
        self.blocked(self.claim(),'task_declared_runtime_caller_generation_mismatch')
        self.assertEqual(len(self.fresh_reads),2)
        PROOFS['loop_to_atomic_generation_change_no_fenced_append']=True

    def test_106_caller_then_canonical108_before_loop_guard(self):
        good=deepcopy(self.node); self.node.update(worker_version='V1.1.23.106',runtime_instance_id='fixture-generation106',runtime_source_hash='6'*64)
        self.desired.update(worker_version='1.1.23.106',source_hash='6'*64)
        self.harness(); self.ns['load_latest_node_state_file']=lambda **k:{'local-01':good}
        self.blocked(self.claim(),'task_declared_runtime_caller_generation_mismatch')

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

    def test_numeric_three_four_parts_not_a_platform_family(self):
        for version in ('2.0.0','3.14.15.926','1.1.23.108'):
            self.task['params']['require_cashflow_worker_identity']['version']=version
            self.task['require_worker_version']='V'+version
            self.task['params']['require_worker_version']='V'+version
            self.node['worker_version']='V'+version; self.desired['worker_version']=version
            self.harness(); self.assertEqual(self.claim()['status'],'claimed')

    def test_matching_new_caller_generation_after_canonical_change_is_allowed(self):
        self.node['runtime_instance_id']='new-canonical108-generation'; self.harness()
        self.assertEqual(self.claim()['status'],'claimed')
        self.assertEqual(self.commands[0]['metadata']['worker_generation'],'new-canonical108-generation')

    def test_timestamp_parser_exception_and_nonstring_naive_never_500(self):
        self.harness(); self.ns['parse_iso']=lambda value:(_ for _ in ()).throw(TypeError('fixture-parser'))
        self.blocked(self.claim(),'task_declared_runtime_not_fresh')
        for stamp in ([],{},17,datetime.now()):
            self.node['canonical_runtime_observed_at']=stamp; self.harness()
            self.blocked(self.claim(),'task_declared_runtime_not_fresh')

    def test_snapshot_lag_and_changed_read_no_new_rebuild_or_writer(self):
        for scenario in ('lag','changed','oversized','missing'):
            self.harness(); reads=[]
            def stat(path):
                if path==self.ns['LATEST_NODE_STATE']:
                    reads.append(path)
                    if scenario=='oversized':return(1,1048577)
                    if scenario=='missing':return(0,0)
                    return(1 if scenario!='changed' or len(reads)==1 else 2,1024)
                return(2 if scenario=='lag' else 1,1024)
            self.ns['stat_key']=stat
            self.ns['latest_node_state']=lambda **k:(_ for _ in ()).throw(AssertionError('rebuild must not run'))
            self.blocked(self.claim(),'task_declared_runtime_snapshot_not_current' if scenario in ('lag','changed') else 'task_declared_runtime_canonical_unavailable')

    def test_actual_native_loader_bounded_mode_default_unchanged(self):
        source=(HERE/'candidate_main.py').read_text()
        node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='load_latest_node_state_file')
        p=Path(self.tmp.name)/'snapshot.json'; p.write_text(json.dumps({'workers':{'local-01':self.node}}))
        ns={'LATEST_NODE_STATE':p,'json':json}; exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_snapshot_loader','exec'),ns)
        loader=ns['load_latest_node_state_file']; self.assertEqual(loader(),loader(max_bytes=1048576))
        self.assertEqual(loader(max_bytes=1),{})
        p.write_bytes(b'x'*1048577); self.assertEqual(loader(max_bytes=1048576),{})
        p.write_bytes(b'{"workers":[] }'); self.assertEqual(loader(max_bytes=1048576),{})

    def test_rollback_and_scope_existing_functions_only_three(self):
        base,candidate=compose(); start=candidate.index('def task_declared_runtime_pin_blockers('); end=candidate.index('def claim_task_atomically(',start)
        restored=(candidate[:start]+candidate[end:]).replace(LOOP,'',1).replace(ATOMIC,'',1).replace(RESULT,'',1)
        restored=restored.replace('def load_latest_node_state_file(max_bytes: int = 0) -> dict[str, dict]:',
            'def load_latest_node_state_file() -> dict[str, dict]:',1).replace(LOADER_NEW,LOADER_OLD,1)
        self.assertEqual(restored,base); self.assertEqual(hashlib.sha256(restored.encode()).hexdigest(),BASE_SHA)
        old={n.name:ast.dump(n) for n in ast.parse(base).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        new={n.name:ast.dump(n) for n in ast.parse(candidate).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        self.assertEqual([n for n in old if old[n]!=new[n]],['load_latest_node_state_file','claim_task_atomically','task_claim'])
        self.assertEqual(candidate,(HERE/'candidate_main.py').read_text())
        readback=json.loads((HERE/'LIVE_READBACK.json').read_text()); self.assertEqual(readback['sha256'],BASE_SHA)
        PROOFS['only_existing_functions_changed']=['load_latest_node_state_file','claim_task_atomically','task_claim']
        PROOFS['restored_preimage_sha256']=BASE_SHA


if __name__=='__main__':
    stream=io.StringIO(); result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    output=stream.getvalue(); print(output,end=''); (HERE/'TESTS.txt').write_text(output)
    (HERE/'VERIFICATION.json').write_text(json.dumps({'tests':result.testsRun,'passed':result.wasSuccessful(),'failures':len(result.failures),
        'errors':len(result.errors),'real_claims':0,'remote_writes':0,'scope':'native API bodies; frozen v7 task; synthetic node auth; local native lock; memory v8 effects',
        'proofs':PROOFS},indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
