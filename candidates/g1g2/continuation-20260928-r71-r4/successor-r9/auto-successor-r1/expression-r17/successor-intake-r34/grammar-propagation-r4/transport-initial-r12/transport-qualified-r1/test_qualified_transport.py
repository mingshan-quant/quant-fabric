"""New bounded Source24 tests only. All effects are in TemporaryDirectory.

Original acceptance parser and recovery wrapper are exercised. Root crypto,
historical Source60 material and OS services are explicit fixture boundaries.
No synthetic signature is real acceptance; no old suite or live command runs.
"""
import ast
import copy
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import qualified_deploy as D

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'offline-loader-20261003'))
import test_loader_interface as T  # Imported fixture helpers; no old tests run.


def module(path):
    m = types.ModuleType('_isolated_' + path.stem)
    m.__file__ = str(path)
    exec(compile(path.read_bytes(),str(path),'exec',dont_inherit=True),m.__dict__)
    return m


M = module(HERE/'candidate/research_supply_migration.py')
G = module(HERE/'candidate/research_material_projection.py')


class RuntimeGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='source24-new-transport-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        with patch.object(T,'M',M):
            self.f = T.Fixture(self.root)
        f = self.f
        for name in M.INITIAL_TRANSPORT_CHANGED:
            body = (HERE/'candidate'/name).read_bytes()
            (self.root/'10_scripts'/name).write_bytes(body)
            f.new[name] = T.C.sha(body)
        for key in M.DESCRIPTORS:
            f.new_descriptors[key] = f.ref('fixture/new-'+key+'.json',dict(schema_version='SYNTHETIC_'+key,
                sources=[dict(path='10_scripts/'+n,sha256=v) for n,v in f.new.items()]))
        f.save()

    def pointer(self, **updates):
        path = self.root/'09_configs/research_programs_v1.json'
        value = json.loads(path.read_bytes())
        value['development_supply'].update(updates)
        path.write_bytes(T.C.encoded(value))

    def boundaries(self, stack):
        stack.enter_context(patch.object(M,'accepted_source60',side_effect=self.f.source_authority_stub))
        accept = stack.enter_context(patch.object(M,'signed_receipt',return_value={'OFFLINE_NOT_SIGNATURE':True}))
        imports = stack.enter_context(patch.object(M.importlib,'import_module',side_effect=self.f.imported))
        return accept,imports

    def test_held_enabled_pointer_resolves_but_initial_and_natural_admission_reject(self):
        self.pointer(initial_transport_admission_enabled=False)
        with ExitStack() as stack:
            self.boundaries(stack)
            self.assertEqual(M.resolve(self.root,self.f.policy),self.f.scope)
            for seq in (1,2):
                with self.assertRaisesRegex(ValueError,'transport_admission_held'):
                    M.transport_admission(self.root,self.f.policy,seq)
            with self.assertRaisesRegex(ValueError,'transport_admission_held'):
                M.initial_transport_marker(self.root,self.f.policy,2,self.f.context())
        self.assertEqual((self.root/self.f.prior['path']).read_bytes(),self.f.prior_bytes)

    def test_disabled_pointer_still_rejects_real_v4_resolver(self):
        self.f.save(enabled=False)
        with self.assertRaisesRegex(ValueError,'inactive_pointer'):
            M.resolve(self.root,self.f.policy)

    def test_missing_runtime_acceptance_cannot_be_replaced_by_migration_receipt(self):
        self.pointer(initial_transport_admission_enabled=True)
        with patch.object(M,'resolve',return_value=self.f.scope):
            with self.assertRaisesRegex(ValueError,'separate_runtime_acceptance'):
                M.transport_admission(self.root,self.f.policy,2)
            self.pointer(initial_transport_runtime=self.f.acceptance)
            with self.assertRaisesRegex(ValueError,'separate_runtime_acceptance'):
                M.transport_admission(self.root,self.f.policy,2)

    def test_real_resolve_pin_then_receipt_then_loaded_marker_order(self):
        with ExitStack() as stack:
            stack.enter_context(patch.object(M,'accepted_source60',side_effect=self.f.source_authority_stub))
            calls=[]
            def accept(*args):calls.append('receipt')
            def imported(name):calls.append('import');return self.f.imported(name)
            stack.enter_context(patch.object(M,'signed_receipt',side_effect=accept))
            stack.enter_context(patch.object(M.importlib,'import_module',side_effect=imported))
            M.resolve(self.root,self.f.policy)
            self.assertEqual(calls[0],'receipt')
            (self.root/'10_scripts/research_development_supply.py').write_bytes(b'OFFLINE_DRIFT')
            calls.clear()
            with self.assertRaisesRegex(ValueError,'source_before_import'):
                M.resolve(self.root,self.f.policy)
            self.assertEqual(calls,[])

    def runtime(self):
        f,root=self.f,self.root
        self.pointer(initial_transport_admission_enabled=True)
        targets=tuple(root/'OFFLINE_HOST'/str(i) for i in range(4))
        for p in targets:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'OFFLINE_LAUNCHER_NO_EXECUTION')
        deployment=f.ref(str(D.NS/'accepted/deployment.json'),dict(status='SOURCE24_TRANSPORT_DEPLOYED_HELD',
            scope_sha256=T.C.sha(T.C.encoded(f.scope)),replacement_source_pins=f.new,
            launcher_pins={str(p):T.C.sha(p.read_bytes()) for p in targets}))
        proof=f.ref('fixture/runtime-proof.json',dict(status='SOURCE24_V2_INTERFACE_PASS_NO_DISPATCH',
            scope_sha256=T.C.sha(T.C.encoded(f.scope)),replacement_source_pins=f.new,dispatch=False,paid_calls=0,Worker_runs=0))
        manifest=f.ref(str(D.NS/'runtime-review/manifest.json'),dict(OFFLINE_SYNTHETIC=True,
            scope='SOURCE24_INITIAL_TRANSPORT_V2_RUNTIME',registry_role='CURRENT_FROZEN_DELIVERY',
            consumer_migration_scope=f.scope,runtime_qualified=True,initial_transport_admission_enabled=True,
            policy=f.policy_ref,migration_acceptance=f.acceptance,replacement_source_pins=f.new,
            new_allocation=False,economic_allocation=False,deployment=deployment,runtime_proof=proof))
        identity=dict(manifest_path=str(root/manifest['path']),manifest_sha256=manifest['sha256'],
                      active_root_sha256='0'*64,delivery_identity='1'*64)
        signature=f.ref('15_hub_acceptance/OFFLINE_NOT_A_SIGNATURE.json',dict(identity,
            OFFLINE_NOT_A_SIGNATURE=True,reviewed_by='cloud-hub-01 / Hermes',decision='ACCEPTED_WITH_NOTES',
            reviewed_at=datetime.now(timezone.utc).isoformat(),p0_snapshot_sha256='0'*64,
            p1_snapshot_sha256='1'*64,p2_snapshot_sha256='2'*64))
        sig=json.loads((root/signature['path']).read_bytes())
        row=dict(identity,event_id='OFFLINE_EVENT',canonical_accepted=True,canonical_revalidation_required=False,
            canonical_decision=sig['decision'],event_type='CANONICAL_ACCEPTED',status='CANONICAL_ACCEPTED',
            source='signed_hub_acceptance_v3',acceptance_evidence_path=str(root/signature['path']),
            acceptance_evidence_sha256=signature['sha256'],
            **{k:sig[k] for k in ('reviewed_by','reviewed_at','p0_snapshot_sha256','p1_snapshot_sha256','p2_snapshot_sha256')})
        rowref=f.ref('fixture/runtime-registry.json',row)
        actor=f.ref('fixture/runtime-actor.json',dict(schema_version='research_supply_migration_acceptance_v1',
                  signature=signature,registry_readback=rowref))
        f.ref('14_ledgers/canonical_delivery_registry_state.json',dict(deliveries=[row]))
        (root/'14_ledgers/canonical_delivery_registry.jsonl').write_bytes((json.dumps(row)+'\n').encode())
        self.pointer(initial_transport_runtime=actor)
        crypto=types.SimpleNamespace(ROOT=root,acceptance_contract_errors=lambda sig:[] if sig.get('OFFLINE_NOT_A_SIGNATURE') else ['not synthetic'],
            root_sha256=lambda:'0'*64,manifest_identity=lambda *a,**k:identity)
        return targets,crypto,manifest,row

    def test_real_runtime_parser_and_marker_require_separate_current_acceptance(self):
        targets,crypto,manifest,row=self.runtime()
        with patch.object(M,'resolve',return_value=self.f.scope),patch.dict(sys.modules,canonical_delivery_registry=crypto),patch.object(M,'transport_launcher_targets',return_value=targets):
            marker=M.initial_transport_marker(self.root,self.f.policy,2,self.f.context())
            self.assertEqual(marker['runtime_manifest_sha256'],manifest['sha256'])
            self.assertEqual(M.verify_initial_transport(self.root,self.f.policy,2,dict(self.f.context(),initial_transport=marker)),marker)
            with (self.root/'14_ledgers/canonical_delivery_registry.jsonl').open('ab') as stream:
                stream.write((json.dumps(dict(row,event_id='NEW_RETRACTION',canonical_accepted=False))+'\n').encode())
            with self.assertRaisesRegex(ValueError,'runtime_exact_latest_event'):
                M.transport_admission(self.root,self.f.policy,2)

    def test_real_runtime_parser_rejects_current_launcher_drift(self):
        targets,crypto,_,_=self.runtime();targets[0].write_bytes(b'OFFLINE_LATER_WRITER')
        with patch.object(M,'resolve',return_value=self.f.scope),patch.dict(sys.modules,canonical_delivery_registry=crypto),patch.object(M,'transport_launcher_targets',return_value=targets):
            with self.assertRaisesRegex(ValueError,'runtime_current_launcher'):
                M.transport_admission(self.root,self.f.policy,2)

    def test_missing_runtime_pin_in_lossless_marker_is_rejected(self):
        marker=dict(schema_version=G.INITIAL_TRANSPORT,sequence=2,prior_sequence=1,prior_status='PROPOSAL_REJECTED',
            policy_id=self.f.policy['policy_id'],projection_reference=dict(path='fixture/p.json',sha256='0'*64),migration_scope_sha256='0'*64)
        with self.assertRaisesRegex(ValueError,'initial_transport_scope'):
            G.initial_lossless_enabled(self.f.policy,2,dict(initial_transport=marker), 'material_initial',marker['projection_reference'])

    def test_real_prepare_branch_returns_before_context_or_request_on_hold(self):
        tree=ast.parse((HERE/'candidate/research_development_supply.py').read_bytes())
        observer=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='observer_candidate')
        branch=next(n for n in ast.walk(observer) if isinstance(n,ast.If) and ast.unparse(n.test)=="choose['status'] == 'PREPARE_REQUEST'")
        # Execute the actual new guard prefix from the actual branch in a wrapper;
        # unrelated old recovery/model/history material is outside this fixture.
        prefix=branch.body[:2]
        prefix.append(ast.parse("raise AssertionError('context/request boundary reached')").body[0])
        function=ast.FunctionDef(name='guard',args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),body=prefix,decorator_list=[])
        code=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
        states=[];namespace=dict(root=self.root,policy=self.f.policy,choose=dict(sequence=2),publish_state=lambda *a,**k:states.append((a,k)))
        self.pointer(initial_transport_admission_enabled=False)
        with patch.dict(sys.modules,research_supply_migration=M):
            exec(compile(code,'<actual-prepare-guard>','exec'),namespace)
            self.assertIsNone(namespace['guard']())
        self.assertEqual(states[0][0][2],'WAIT_TRANSPORT_RUNTIME_QUALIFICATION')
        self.assertFalse((self.root/'11_packages/research_supply'/self.f.policy['policy_id']/'requests/002').exists())


class CAS(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='source24-CAS-offline-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.calls=[]
        self.targets=[self.root/'10_scripts'/'OFFLINE.py',self.root/'OFFLINE_LAUNCHER']
        self.before=b'OFFLINE_ORIGINAL_REGISTRY';self.after=b'OFFLINE_HELD_REGISTRY'
        for p in self.targets+[self.root/D.REGISTRY]:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(self.before)
        self.locks=[self.root/('OFFLINE_LOCK_'+str(i)) for i in range(4)]
        for p in self.locks:p.touch()
        self.plan=dict(manifest=dict(OFFLINE=True),actor=dict(OFFLINE=True),scope=dict(replacement_source_pins={'OFFLINE.py':'0'*64}),
            changed={p:b'OFFLINE_INSTALLED' for p in self.targets},before=self.before,after=self.after,
            migration=b'OFFLINE_MIGRATION_NOT_ACCEPTANCE',migration_ref=dict(OFFLINE=True))
        self.fail=None;self.verify_calls=0
        def atomic(path,body,mode=0o600):
            # Explicit filesystem seam for missing R18.atomic, never a replacement
            # production kernel. Actual OS replace/fsync only in this temp root.
            self.assertTrue(path.is_relative_to(self.root));path.parent.mkdir(parents=True,exist_ok=True)
            for lock in self.locks:
                with lock.open('rb') as stream:
                    with self.assertRaises(BlockingIOError):fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            temp=path.with_name(path.name+'.OFFLINE_TMP');temp.write_bytes(body);temp.chmod(mode)
            with temp.open('rb') as stream:os.fsync(stream.fileno())
            os.replace(temp,path);self.calls.append(('atomic',str(path)))
            if self.fail==path:self.fail=None;raise KeyboardInterrupt('OFFLINE_INTERRUPTION')
        def restore(old,path,before,after):
            for p,(b,m) in old.items():atomic(p,b,m)
            atomic(path,before)
        self.R=types.SimpleNamespace(atomic=atomic,stop_owners=lambda:self.calls.append('stop'),
            command=lambda *a:self.calls.append(a),owner_readiness_budget=lambda:90,
            start_owners_serialized=lambda seconds:self.calls.append('restart') or {'OFFLINE_HEALTH':True},restore_files=restore)
        def recover(old,path,before,after,started,error):
            self.R.stop_owners()
            try:self.R.restore_files(old,path,before,after)
            except ValueError:return {'status':'RECOVERY_REQUIRED'}
            self.R.start_owners_serialized(90);return {'status':'RESTORED_TEMP_ONLY'}
        self.R.recover_after_failure=recover
        kernel=module(HERE.parent/'loader-integration-r1/prewrite_r14.py')
        self.assertEqual(D.sha((HERE.parent/'loader-integration-r1/prewrite_r14.py').read_bytes()),
                         'ca15df1fbaf50418a4221d49e152425b47ddd830b80be5f26d209e18c987deab')
        self.kernel=kernel
        def cas(path,before,after):
            for lock in self.locks:
                with lock.open('rb') as stream:
                    with self.assertRaises(BlockingIOError):fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            kernel.atomic_exact(path,before,after)
            self.calls.append(('CAS',str(path)))
            if self.fail==path:self.fail=None;raise KeyboardInterrupt('OFFLINE_INTERRUPTION')
        self.cas=cas
        body=(HERE/'fixtures/deployment-deploy.py').read_bytes()
        self.assertEqual(D.sha(body),D.PINS['recovery'][1])
        node=next(n for n in ast.parse(body).body if isinstance(n,ast.FunctionDef) and n.name=='guarded_recovery')
        ns=dict(require=D.require);exec(compile(ast.Module(body=[node],type_ignores=[]),'<original-guarded-recovery>','exec'),ns);self.recovery=ns['guarded_recovery']

    def verify(self):
        self.verify_calls+=1
        if self.verify_calls==3 and getattr(self,'drift',False):
            (self.root/D.REGISTRY).write_bytes(b'OFFLINE_LATER_WRITER')
            raise ValueError('OFFLINE_RECHECK_REJECTED')
        self.assertEqual((self.root/D.REGISTRY).read_bytes(),self.before)
        return self.plan

    def run_candidate(self):return D.transact(self.root,self.verify,lambda:None,self.R,self.recovery,self.locks,self.cas)

    def test_fenced_registry_last_CAS_is_held_and_cannot_reenter(self):
        result=self.run_candidate();self.assertFalse(result['runtime_qualified']);self.assertFalse(result['request002_release'])
        self.assertEqual(result['status'],'SOURCE24_TRANSPORT_DEPLOYED_HELD')
        atoms=[p for kind,p in (c for c in self.calls if isinstance(c,tuple) and len(c)==2 and c[0]=='CAS')]
        self.assertGreater(atoms.index(str(self.root/D.REGISTRY)),max(atoms.index(str(p)) for p in self.targets))
        self.assertEqual((self.root/D.REGISTRY).read_bytes(),self.after)

    def test_existing_attempt_blocks_before_stop_or_target_write(self):
        path=self.root/D.NS/'accepted/deployment-attempt.json';path.parent.mkdir(parents=True);path.write_bytes(b'OFFLINE_UNKNOWN_OLD_ATTEMPT')
        with self.assertRaisesRegex(ValueError,'attempt_exists_no_automatic_retry'):self.run_candidate()
        self.assertEqual(self.calls,[])
        for p in self.targets:self.assertEqual(p.read_bytes(),self.before)

    def test_interruption_restores_only_owned_bytes_with_original_wrapper(self):
        self.fail=self.targets[0]
        history=self.root/'OFFLINE_HISTORY';history.write_bytes(b'UNCHANGED_HISTORY')
        with self.assertRaisesRegex(KeyboardInterrupt,'OFFLINE_INTERRUPTION'):self.run_candidate()
        for p in self.targets+[self.root/D.REGISTRY]:self.assertEqual(p.read_bytes(),self.before)
        self.assertEqual(history.read_bytes(),b'UNCHANGED_HISTORY')
        self.assertTrue((self.root/D.NS/'accepted/deployment-attempt.json').exists())

    def test_later_registry_writer_preserved_and_owners_not_restarted(self):
        self.drift=True
        with self.assertRaisesRegex(ValueError,'OFFLINE_RECHECK_REJECTED'):self.run_candidate()
        self.assertEqual((self.root/D.REGISTRY).read_bytes(),b'OFFLINE_LATER_WRITER')
        self.assertNotIn('restart',self.calls)
        for p in self.targets:self.assertEqual(p.read_bytes(),self.before)

    def test_lock_contention_has_no_durable_writes(self):
        with self.locks[0].open('rb') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):self.run_candidate()
        self.assertEqual(self.calls,[])

    def test_original_byte_CAS_rejects_writer_between_temp_and_replace(self):
        original=self.kernel.read;count=0
        def read(path,*args):
            nonlocal count
            if path==self.targets[0]:
                count+=1
                if count==2:path.write_bytes(b'OFFLINE_RACE_BEFORE_REPLACE')
            return original(path,*args)
        self.kernel.read=read
        with self.assertRaisesRegex(ValueError,'config_changed_before_replace'):self.run_candidate()
        self.assertEqual(self.targets[0].read_bytes(),b'OFFLINE_RACE_BEFORE_REPLACE')
        self.assertNotIn('restart',self.calls)
        self.assertEqual((self.root/D.REGISTRY).read_bytes(),self.before)

    def test_held_registry_preserves_policy_and_enabled_but_blocks_all_new_admission(self):
        policy=dict(path='fixture/policy.json',sha256='0'*64)
        before=D.encode(dict(development_supply=dict(policy,enabled=True),OFFLINE_HISTORY='KEEP'))
        after=json.loads(D.held_registry(before,dict(policy=policy),dict(path='fixture/migration.json',sha256='1'*64)))
        self.assertTrue(after['development_supply']['enabled'])
        self.assertFalse(after['development_supply']['initial_transport_admission_enabled'])
        self.assertEqual(after['OFFLINE_HISTORY'],'KEEP')
        self.assertEqual({k:after['development_supply'][k] for k in policy},policy)


class QualifiedDrycheck(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='source24-drycheck-synthetic-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();root=self.root
        def put(path,body):
            p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
            return dict(path=str(path),sha256=D.sha(body))
        self.put=put
        policy_bytes=(HERE/'inputs/policy.json').read_bytes();policy=json.loads(policy_bytes)
        policy_ref=put('11_packages/research_supply/'+policy['policy_id']+'/policy.json',policy_bytes)
        policy_ref['bytes']=len(policy_bytes)  # Actual Source60 policy reference shape.
        registry=(HERE/'inputs/registry-before.json').read_bytes();put(D.REGISTRY,registry)
        receiver=put('09_configs/research_settlement_receiver.json',D.encode(dict(OFFLINE_SYNTHETIC=True,enabled=False)))
        original={};replacement={};candidate_sources={}
        names=list(M.INITIAL_TRANSPORT_CHANGED)+['OFFLINE_%02d.py'%n for n in range(21)]
        for n in names:
            body=('OFFLINE_OLD_'+n).encode();put('10_scripts/'+n,body);original[n]=D.sha(body);replacement[n]=D.sha(body)
            if n in M.INITIAL_TRANSPORT_CHANGED:
                candidate_sources[n]=put(D.NS/'candidate'/n,(HERE/'candidate'/n).read_bytes());replacement[n]=candidate_sources[n]['sha256']
        scope=dict(schema_version=M.INITIAL_TRANSPORT_SCHEMA,policy=policy_ref,policy_id=policy['policy_id'],
            original_source_pins=original,replacement_source_pins=replacement,prior_rejection={},replacement_descriptors={})
        for n in ('request','decision'):
            b=(HERE/'inputs'/('original001-'+n+'.json')).read_bytes()
            scope['prior_rejection'][n]=put('11_packages/research_supply/'+policy['policy_id']+'/requests/001/'+n+'.json',b)
        descriptors={}
        for key in M.DESCRIPTORS:
            b=D.encode(dict(OFFLINE_SYNTHETIC_DESCRIPTOR=True,sources=replacement));descriptors[key]=b
            scope['replacement_descriptors'][key]=put(D.NS/'review-v2'/(key+'.json'),b)
        old_prefix='OFFLINE_OLD_PREFIX';new_prefix='OFFLINE_NEW_PREFIX';launchers=[]
        for i in range(4):
            target=root/'OFFLINE_HOST'/str(i);before=b'OFFLINE_OLD_PREFIX --entry OFFLINE_NEVER_EXECUTE';put(target.relative_to(root),before)
            launchers.append(dict(target=str(target),before=before,after=before.replace(old_prefix.encode(),new_prefix.encode()),before_sha256=D.sha(before)))
        owner_body=b'OFFLINE_OWNER_BYTES';owned=put(D.NS/'candidate/pending_decision_adapter.py',owner_body)
        owner=dict(entrypoints={str(root/owned['path']):owned['sha256']})
        self.built=dict(scope=scope,policy=policy,owner=owner,adapter=owner_body,descriptors=descriptors,
            launchers=launchers,old_prefix=old_prefix,new_prefix=new_prefix,
            preconditions=dict(original_registry=dict(sha256=D.sha(registry))))
        for path,body in ((D.NS/'qualified_deploy.py',(HERE/'qualified_deploy.py').read_bytes()),
                          (D.NS/'assemble.py',(HERE/'assemble.py').read_bytes()),
                          (D.NS/'inputs/index.json',(HERE/'inputs/index.json').read_bytes()),
                          (D.NS.parent/'assemble_transport_candidate.py',(HERE.parent/'assemble_transport_candidate.py').read_bytes()),
                          (D.NS.parent/'loader-integration-r1/prewrite_r14.py',(HERE.parent/'loader-integration-r1/prewrite_r14.py').read_bytes()),
                          (D.NS.parent/'loader-reentry-r2/installed_sources34.py',(HERE.parent/'loader-reentry-r2/installed_sources34.py').read_bytes()),
                          (D.R4/D.PINS['common'][0],(HERE/'fixtures/pending-consumer-r8-deployment-common.py').read_bytes()),
                          (D.R4/D.PINS['recovery'][0],(HERE/'fixtures/deployment-deploy.py').read_bytes()),
                          (D.BASE/'rollout-r18/deploy_accepted.py',(HERE/'fixtures/r18-deploy_accepted.py').read_bytes()),
                          (D.BASE/'layout-resume-r24/deploy_accepted.py',(HERE/'fixtures/r24-deploy_accepted.py').read_bytes()),
                          (D.BASE/'rollout-r18/retained/deploy_accepted.py',(HERE/'fixtures/retained-deploy_accepted.py').read_bytes()),
                          (D.BASE/'rollout-r18/retained/legacy_terminal_guard.py',(HERE/'fixtures/retained-legacy_terminal_guard.py').read_bytes())):put(path,body)
        limits=dict(held_code_switches=1,paid_calls=0,Worker_runs=0,economic_executions=0)
        resource=dict(OFFLINE_SYNTHETIC_NOT_A_RESOURCE_GRANT=True,mission='CODEX-QUANT-ROOT-ASCENT-20260909',status='AUTHORIZED',
            issued_by='cloud-hub-01 / Hermes',created_at='2026-10-01T00:00:00Z',expires_at='2026-10-08T00:00:00Z',
            purposes={'transport-held-code-switch':dict(namespace=str(D.NS),deployer_sha256=D.sha((HERE/'qualified_deploy.py').read_bytes()),
                limits=limits,request002_release=False,new_allocation=False)})
        resource_ref=put('OFFLINE_RESOURCE.json',D.encode(resource))
        self.original_purposes=json.loads(json.dumps(resource['purposes']))
        self.value=dict(OFFLINE_SYNTHETIC_NOT_ACCEPTED=True,scope=D.SCOPE,registry_role='CURRENT_FROZEN_DELIVERY',
            deployment_authorization='INSTALL_EXACT_SOURCE24_V2_HELD',paid_calls=0,Worker_runs=0,
            request002_release=False,new_allocation=False,economic_dispatch=False,consumer_migration_scope=scope,
            consumer_owner_scope=owner,candidate_sources=candidate_sources,owner_adapter=owned,
            receiver_config_unchanged=receiver,
            engineering_permission=dict(resource=resource_ref,resource_snapshot=resource,limits=limits))
        self.value['files']=[dict(path=str(p.relative_to(root)),sha256=D.sha(p.read_bytes()),bytes=p.stat().st_size)
                             for p in root.rglob('*') if p.is_file()]
        self.actor=put('OFFLINE_ACTOR.json',D.encode(dict(OFFLINE_NOT_A_SIGNATURE=True)))
        self.factory=types.SimpleNamespace(installed=lambda *a:(None,dict(source_pins=original)),recheck=lambda *a:dict(source_pins=original))
        self.publish()

    def publish(self):self.manifest=self.put(D.NS/'review-v2/manifest.json',D.encode(self.value))

    def run_check(self):
        # Material/crypto success seams only. Every new precondition and physical
        # pin check in the real drycheck is executed, with genuine policy bytes.
        with patch.object(D,'acceptance',return_value=dict(OFFLINE_NOT_ACCEPTANCE=True)),patch.object(D.os,'statvfs',return_value=types.SimpleNamespace(f_bavail=D.FLOOR,f_frsize=1)):
            return D.drycheck(self.root,self.manifest,self.actor,self.factory,self.built)

    def test_real_drycheck_constructs_held_transition_without_runtime_receipt_or_writes(self):
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        plan=self.run_check();pointer=json.loads(plan['after'])['development_supply']
        self.assertTrue(pointer['enabled']);self.assertFalse(pointer['initial_transport_admission_enabled'])
        self.assertNotIn('initial_transport_runtime',pointer)
        self.assertEqual(len(plan['changed']),7)
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_wrong_scope_and_resource_reuse_or_expiry_reject_before_CAS(self):
        self.value['scope']='SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1';self.publish()
        with self.assertRaisesRegex(ValueError,'exact_held_engineering_permission'):self.run_check()
        self.value['scope']=D.SCOPE
        resource=self.value['engineering_permission']['resource_snapshot'];resource['purposes']={'retirement-only':{}}
        self.value['engineering_permission']['resource']=self.put('OFFLINE_RESOURCE.json',D.encode(resource));self.publish()
        with self.assertRaisesRegex(ValueError,'applicable_transport_permission'):self.run_check()
        resource['purposes']=self.original_purposes
        resource['expires_at']='2026-10-01T01:00:00Z'
        self.value['engineering_permission']['resource']=self.put('OFFLINE_RESOURCE.json',D.encode(resource));self.publish()
        with self.assertRaisesRegex(ValueError,'current_engineering_decision'):self.run_check()

    def test_current_receiver_must_remain_actually_retired(self):
        self.value['receiver_config_unchanged']=self.put('09_configs/research_settlement_receiver.json',
            D.encode(dict(OFFLINE_SYNTHETIC=True,enabled=True)))
        self.publish()
        with self.assertRaisesRegex(ValueError,'preserve_current_accepted_retired_receiver'):self.run_check()

    def test_real_drycheck_source_drift_rejects_and_original001_is_preserved(self):
        prior=self.built['scope']['prior_rejection']['request'];before=(self.root/prior['path']).read_bytes()
        (self.root/'10_scripts/research_development_supply.py').write_bytes(b'OFFLINE_SOURCE_DRIFT')
        with self.assertRaisesRegex(ValueError,'source_CAS'):self.run_check()
        self.assertEqual((self.root/prior['path']).read_bytes(),before)

    def test_original_acceptance_empty_actor_rejects_before_crypto_import(self):
        C=module(HERE/'fixtures/pending-consumer-r8-deployment-common.py');C.ROOT=self.root
        actor=self.put('OFFLINE_EMPTY_ACTOR.json',b'{}')
        with patch.object(C,'module') as imports:
            with self.assertRaisesRegex(ValueError,'actor_shape'):
                C.acceptance(None,actor,self.root/self.manifest['path'])
            imports.assert_not_called()


class RetainedHelperCompatibility(unittest.TestCase):
    def setUp(self):
        CAS.setUp(self)  # Fixture construction only; no prior CAS tests run.
        directory=self.root/D.BASE/'rollout-r18'
        for name,fixture in [('deploy_accepted.py','r18-deploy_accepted.py'),
                             ('retained/deploy_accepted.py','retained-deploy_accepted.py'),
                             ('retained/legacy_terminal_guard.py','retained-legacy_terminal_guard.py')]:
            p=directory/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((HERE/'fixtures'/fixture).read_bytes())
        U=D.load(directory/'deploy_accepted.py','259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73')
        U.ROOT=self.root;U.BASE=self.root/D.BASE
        self.R=U.retained_helpers();self.R.OUT=self.root/D.NS/'accepted'
        self.assertEqual(self.R.ROOT,self.root)
        self.assertEqual(self.R.SERVICES,('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service'))
        def command(*args,**kwargs):
            self.calls.append(args)
            if 'TimeoutStopUSec' in args:return '1min 30s'
            if 'TimeoutStartUSec' in args:return '90s'
            if 'ActiveState' in args:return 'inactive'
            return ''
        self.R.command=command  # Explicit OS-only seam: never systemctl.
        self.R.start_owners_serialized=lambda seconds:self.calls.append('restart') or dict(OFFLINE_HEALTH=True)
        # Actual atomic/stop/drain/budget/restore/recover implementations remain.
        self.verify=types.MethodType(CAS.verify,self)

    def test_real_retained_first_branch_interfaces_install_only_held_in_temp_root(self):
        result=CAS.run_candidate(self)
        self.assertEqual(result['status'],'SOURCE24_TRANSPORT_DEPLOYED_HELD')
        self.assertFalse(result['runtime_qualified']);self.assertFalse(result['request002_release'])
        self.assertIn(('systemctl','stop',*self.R.SERVICES),self.calls)

    def test_real_retained_recovery_preserves_old_bytes_and_history_after_interruption(self):
        self.fail=self.targets[0];history=self.root/'OFFLINE_HISTORY';history.write_bytes(b'KEEP_HISTORY')
        with self.assertRaisesRegex(KeyboardInterrupt,'OFFLINE_INTERRUPTION'):CAS.run_candidate(self)
        for p in self.targets+[self.root/D.REGISTRY]:self.assertEqual(p.read_bytes(),self.before)
        self.assertEqual(history.read_bytes(),b'KEEP_HISTORY')
        rollback=list(self.R.OUT.glob('rollback-*.json'));self.assertEqual(len(rollback),1)
        receipt=json.loads(rollback[0].read_bytes())
        self.assertEqual(receipt['status'],'AFFECTED_CODE_AND_OWNERS_RESTORED')
        self.assertFalse(receipt['database_restored'])


class ActualAssembly(unittest.TestCase):
    def test_real_pinned_assembly_has_only_three_replacements_and_four_prefix_changes(self):
        before={str(p):D.sha(p.read_bytes()) for p in (HERE/'inputs').rglob('*') if p.is_file()}
        built=D.A.build();scope=built['scope']
        self.assertEqual(len(scope['original_source_pins']),24)
        self.assertEqual({n for n in scope['original_source_pins']
                         if scope['original_source_pins'][n]!=scope['replacement_source_pins'][n]},set(M.INITIAL_TRANSPORT_CHANGED))
        self.assertEqual(len(built['launchers']),4)
        for row in built['launchers']:
            self.assertEqual(row['after'],row['before'].replace(built['old_prefix'].encode(),built['new_prefix'].encode(),1))
            self.assertEqual((HERE/'launchers-v2'/row['name']).read_bytes(),row['after'])
        self.assertEqual(D.sha(D.encode(scope)),json.loads((HERE/'review-v2/assembly-plan.json').read_bytes())['source_scope_reference']['sha256'])
        self.assertEqual(before,{str(p):D.sha(p.read_bytes()) for p in (HERE/'inputs').rglob('*') if p.is_file()})

    def test_implementation_delta_preserves_real_resolver_codec_and_archival_functions(self):
        permitted={'research_development_supply.py':{'observer_candidate','validate_request'},
                   'research_material_projection.py':{'initial_lossless_enabled'},
                   'research_supply_migration.py':{'initial_transport_marker','transport_admission','transport_launcher_targets'}}
        for name,allowed in permitted.items():
            def nodes(path):
                return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_bytes()).body
                        if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
            old,new=nodes(HERE.parent/'candidate'/name),nodes(HERE/'candidate'/name)
            self.assertEqual({n for n in set(old)|set(new) if old.get(n)!=new.get(n)},allowed)
        self.assertEqual((G.MAX_PROMPT_UTF8,G.MAX_ARGV_UTF16),(27000,30000))


class RetainedTransportBounds(unittest.TestCase):
    def test_exact_old_material_48_plus_48_grid_and_missing_rows_reject(self):
        # Typed offline codec view only: no request building/reservation/dispatch.
        path=HERE/'inputs/original001-request.json';before=path.read_bytes()
        source=json.loads(before)['context']['material_projection'];view=copy.deepcopy(source)
        self.assertEqual([len(source['ohlcv']['rows']),len(source['feature_materials'][0]['rows'])],[48,48])
        view['source_projection_contract']=view['contract'];view['contract']='development_model_material_lossless_grid_v2'
        view['transport_view']=dict(mode='lossless_uniform_timestamp_grid_v2',
            source_projection_reference_location='frozen_material_projection.projection_reference',source_rows=48,shown_rows=48,
            omitted_rows=0,omitted_values=0,executor_unchanged=True,
            timestamp_ms=dict(formula='start_ms + zero_based_row_index * cadence_ms',start_ms=source['ohlcv']['rows'][0][0],cadence_ms=3600000))
        for item in [view['ohlcv']]+view['feature_materials']:
            item['columns']=item['columns'][1:];item['rows']=[r[1:] for r in item['rows']];item['timestamp_encoding']='transport_view.timestamp_ms'
        for excerpt in view['parent']['excerpts']:excerpt.pop('semantic_ast')
        self.assertEqual(G.reconstruct_initial_grid(view,source),source)
        view['feature_materials'][0]['rows'].pop()
        with self.assertRaisesRegex(ValueError,'initial_grid_member_shape'):G.reconstruct_initial_grid(view,source)
        self.assertEqual(path.read_bytes(),before)

    def test_real_transport_proof_multibyte_utf8_and_exact_utf16_boundary(self):
        # Only prompt text is a success seam; actual quoting/encoding/limits run.
        task=dict(task_id='OFFLINE_CODEC_NOT_A_REQUEST',params=dict(research_request='',input_artifact={},freqtrade_reference={},challenge_nonce='OFFLINE'))
        for prompt in ('界'*9000,'"'*13975):
            with patch.object(G,'worker130_prompt',return_value=prompt):
                proof=G.request_transport_proof(task)
            if prompt.startswith('界'):self.assertEqual(proof['prompt_utf8_bytes'],27000)
            else:self.assertEqual(proof['conservative_argv_utf16_units'],29999)
        for prompt in ('界'*9001,'"'*13975+'a'):
            with patch.object(G,'worker130_prompt',return_value=prompt):
                with self.assertRaisesRegex(ValueError,'prompt_resource_or_utf16_bound'):G.request_transport_proof(task)


if __name__ == '__main__':unittest.main()
