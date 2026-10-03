"""Only R2 mapping counterexamples. Real pinned helpers in temporary Hub layout.

No deployment main, signature, service, native probe, model or old suite runs.
OS service/restart and acceptance remain explicitly untested boundaries.
"""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import bindings as B
import runtime_plan as A
import qualified_deploy as D

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'transport-qualified-r1'


class Mapping(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='source24-real-path-map-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        def put(relative,body):
            p=self.root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body);return p
        self.put=put
        self.index=json.loads((HERE/'source-index.json').read_bytes())
        for row in self.index['runtime_owned_files']:
            source=HERE/Path(row['hub_path']).relative_to(B.REVIEW) if Path(row['hub_path']).is_relative_to(B.REVIEW) else OLD/Path(row['hub_path']).relative_to(B.PAYLOAD)
            put(row['hub_path'],source.read_bytes())
        put(B.REVIEW/'source-index.json',(HERE/'source-index.json').read_bytes())
        fixtures={str(B.R4/'deployment/deploy.py'):'deployment-deploy.py',str(B.R4/'pending-consumer-r8/deployment/common.py'):'pending-consumer-r8-deployment-common.py',
                  str(B.BASE/'rollout-r18/deploy_accepted.py'):'r18-deploy_accepted.py',str(B.BASE/'layout-resume-r24/deploy_accepted.py'):'r24-deploy_accepted.py',
                  str(B.BASE/'rollout-r18/retained/deploy_accepted.py'):'retained-deploy_accepted.py',str(B.BASE/'rollout-r18/retained/legacy_terminal_guard.py'):'retained-legacy_terminal_guard.py'}
        for path,name in fixtures.items():put(path,(OLD/'fixtures'/name).read_bytes())
        put(B.CAS_PATH,(HERE.parent/'loader-integration-r1/prewrite_r14.py').read_bytes())
        put(B.FACTORY_PATH,(HERE.parent/'loader-reentry-r2/installed_sources34.py').read_bytes())
        self.assertEqual(hashlib.sha256((self.root/B.FACTORY_PATH).read_bytes()).hexdigest(),B.FACTORY_SHA)
        self.sites=D.retained_functions(self.root)

    def rows(self):
        paths=[r['hub_path'] for r in self.index['runtime_owned_files']]+[str(B.REVIEW/'source-index.json')]+list(B.EXTERNAL_CODE)
        return dict(files=[dict(path=p,sha256=hashlib.sha256((self.root/p).read_bytes()).hexdigest(),bytes=(self.root/p).stat().st_size) for p in paths])

    def test_actual_accepted_factory_and_signed_rows_use_rootR4_no_shadow_loader(self):
        factory,R,_=D.native_helpers(self.root)
        self.assertEqual(Path(factory.__file__),self.root/B.FACTORY_PATH)
        self.assertEqual(R.ROOT,self.root)
        self.assertEqual(D.lock_paths(self.root),(Path('/run/lock/quant-fabric-research-observer.lock'),self.root/'14_ledgers/.research_development_supply.lock',self.root/'14_ledgers/.research_program_admission.lock',self.root/'09_configs/research_settlement_receiver_state/.lock'))
        signed=B.signed_paths(self.root,self.rows())
        self.assertIn(B.FACTORY_PATH,signed);self.assertIn(B.CAS_PATH,signed)
        self.assertFalse((self.root/B.PAYLOAD.parent/'loader-reentry-r2/installed_sources34.py').exists())
        self.assertEqual(sum(self.sites.values()),6)

    def test_byte_identical_shadow_cannot_satisfy_actual_signed_loader_path(self):
        rows=self.rows();wrong=B.PAYLOAD.parent/'loader-reentry-r2/installed_sources34.py'
        self.put(wrong,(self.root/B.FACTORY_PATH).read_bytes())
        for row in rows['files']:
            if row['path']==str(B.FACTORY_PATH):row['path']=str(wrong)
        with self.assertRaisesRegex(ValueError,'signed_actual_path'):
            B.signed_paths(self.root,rows)
        (self.root/B.FACTORY_PATH).unlink()
        with self.assertRaisesRegex(ValueError,'physical_file'):
            D.native_helpers(self.root)

    def test_qualification_path_and_original_signature_reader_bind_actual_R4(self):
        factory,_,_=D.native_helpers(self.root)
        with self.assertRaisesRegex(ValueError,'owned_qualification_path'):
            D.drycheck(self.root,dict(path=str(B.PAYLOAD/'review-v2/manifest.json'),sha256='0'*64),{},factory)
        body=b'{}';p=self.put('OFFLINE_EMPTY_ACTOR.json',body);original=D.load;loaded=[]
        def helper(path,pin):
            loaded.append(path);m=original(path,pin)
            m.ROOT=self.root  # Explicit temp Root seam; same pinned common reader.
            return m
        with patch.object(D,'load',side_effect=helper):
            with self.assertRaisesRegex(ValueError,'actor_shape'):
                D.acceptance(self.root,factory,dict(path='OFFLINE_EMPTY_ACTOR.json',sha256=hashlib.sha256(body).hexdigest()),dict(path=str(B.REVIEW/'review-v2/manifest.json'),sha256='0'*64))
        self.assertEqual(loaded,[self.root/B.R4/'pending-consumer-r8/deployment/common.py'])

    def cas_setup(self):
        _,R,_=D.native_helpers(self.root);R.command=lambda *a,**k:'1min 30s' if 'TimeoutStopUSec' in a else ('inactive' if 'ActiveState' in a else ('90s' if 'TimeoutStartUSec' in a else ''))
        R.start_owners_serialized=lambda seconds:dict(OFFLINE_HEALTH_ONLY=True)
        locks=[self.put('OFFLINE_LOCK_'+str(i),b'') for i in range(4)]
        target=self.put('10_scripts/OFFLINE.py',b'BEFORE');self.put(D.REGISTRY,b'BEFORE_REGISTRY')
        plan=dict(manifest=dict(OFFLINE=True),actor=dict(OFFLINE=True),scope=dict(replacement_source_pins={'OFFLINE.py':'0'*64}),
                  changed={target:b'AFTER'},before=b'BEFORE_REGISTRY',after=b'HELD_REGISTRY',migration=b'OFFLINE_NOT_ACCEPTANCE',migration_ref=dict(OFFLINE=True))
        return R,locks,target,plan

    def test_real_default_CAS_reads_actual_accepted_path_under_original_fences(self):
        import fcntl
        R,locks,target,plan=self.cas_setup();calls=[];original=D.load
        def loaded(path,pin):
            calls.append(path);module=original(path,pin)
            if path==self.root/B.CAS_PATH:
                old=module.atomic_exact
                def cas(*args):
                    for lock in locks:
                        with lock.open('rb') as stream:
                            with self.assertRaises(BlockingIOError):fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    return old(*args)
                module.atomic_exact=cas
            return module
        with patch.object(D,'load',side_effect=loaded):
            result=D.transact(self.root,lambda:plan,lambda:None,R,D.guarded_recovery(self.root),locks=locks)
        self.assertEqual(calls,[self.root/B.CAS_PATH]);self.assertEqual(target.read_bytes(),b'AFTER')
        self.assertFalse(result['runtime_qualified']);self.assertFalse(result['request002_release'])

    def test_actual_CAS_pin_drift_rejects_before_attempt_even_with_valid_shadow(self):
        R,locks,_,plan=self.cas_setup();body=(self.root/B.CAS_PATH).read_bytes()
        self.put(B.PAYLOAD.parent/'loader-integration-r1/prewrite_r14.py',body)
        (self.root/B.CAS_PATH).write_bytes(b'OFFLINE_DRIFT')
        with self.assertRaisesRegex(ValueError,'helper_pin'):
            D.transact(self.root,lambda:plan,lambda:None,R,D.guarded_recovery(self.root),locks=locks)
        self.assertFalse((self.root/B.PAYLOAD/'accepted/deployment-attempt.json').exists())

    def runtime_inputs(self):
        scope=json.loads((OLD/'review-v2/consumer_migration_scope.json').read_bytes())
        self.put(A.SOURCE_AUTHORITY['manifest']['path'],(OLD/'inputs/source60-manifest.actual.json').read_bytes())
        self.put(scope['policy']['path'],(OLD/'inputs/policy.json').read_bytes())
        for key,ref in scope['original_descriptors'].items():self.put(ref['path'],(OLD/'inputs'/(key+'.json')).read_bytes())
        self.put(B.R4/'independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py',(OLD/'inputs/original-adapter.py').read_bytes())
        for key,ref in scope['prior_rejection'].items():self.put(ref['path'],(OLD/'inputs'/('original001-'+key+'.json')).read_bytes())
        targets={}
        for row in json.loads((OLD/'review-v2/assembly-plan.json').read_bytes())['launchers']:
            target=self.put('OFFLINE_HOST/'+Path(row['target']).name,(OLD/'preimage/launchers-v2'/Path(row['target']).name).read_bytes());targets[row['target']]=target
        return targets,scope

    def test_live_artifact_plan_needs_no_construction_capture_or_pure_assembler(self):
        targets,scope=self.runtime_inputs()
        with patch.object(B,'target',side_effect=lambda root,path:targets[path]):built=A.build(self.root)
        self.assertEqual(built['scope'],scope);self.assertEqual(len(built['launchers']),4)
        self.assertFalse((self.root/B.PAYLOAD/'inputs').exists())
        self.assertFalse((self.root/B.PAYLOAD.parent/'assemble_transport_candidate.py').exists())
        with self.assertRaisesRegex(ValueError,'physical_missing'):
            A.construction(self.root)

    def test_explicit_git_construction_mapping_matches_runtime_artifact_plan(self):
        targets,_=self.runtime_inputs();construction=self.index['construction']
        self.put(construction['original_assembler']['hub_materialize_path'],(HERE.parent/'assemble_transport_candidate.py').read_bytes())
        self.put(construction['existing_assembly_wrapper']['hub_materialize_path'],(OLD/'assemble.py').read_bytes())
        for p in (OLD/'inputs').iterdir():
            if p.is_file():self.put(B.PAYLOAD/'inputs'/p.name,p.read_bytes())
        pure=A.construction(self.root)
        with patch.object(B,'target',side_effect=lambda root,path:targets[path]):runtime=A.build(self.root)
        for key in ('scope','owner','adapter','descriptors','old_prefix','new_prefix'):self.assertEqual(pure[key],runtime[key])
        self.assertFalse((self.root/B.PAYLOAD.parent/'loader-integration-r1/prewrite_r14.py').exists())

    def test_runtime_subset_has_19_members_and_keeps_full51_archive_explicit(self):
        self.assertEqual(len(self.index['runtime_owned_files'])+1,19);self.assertLessEqual(19,32)
        self.assertEqual(self.index['engineering_archive']['files'],51)
        self.assertTrue(all('/fixtures/' not in r['hub_path'] and '/inputs/' not in r['hub_path'] and '/preimage/' not in r['hub_path'] for r in self.index['runtime_owned_files']))
        self.assertEqual(self.index['existing_code'],B.EXTERNAL_CODE)


if __name__=='__main__':unittest.main()
