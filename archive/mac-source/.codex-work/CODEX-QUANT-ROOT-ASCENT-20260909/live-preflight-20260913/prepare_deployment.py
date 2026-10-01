"""Freeze CAS delta and exercise restore behavior before any production write."""
import ast,hashlib,importlib.util,io,json,shutil,sys,tempfile,unittest
from pathlib import Path
from context import B,REMOTE,save,stage_files

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def main():
    tests=module('http_preflight_tests',B/'hub/test_live_boundary.py')
    output=io.StringIO();result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(tests))
    report={'tests':result.testsRun,'pass':result.wasSuccessful(),'output':output.getvalue(),
            'production_effects':False,'scope':'actual_endpoint_expression_to_actual_worker_claim_and_validator;canonical_probe_boundary'}
    report_path=save('hub/boundary-tests.json',report);assert result.wasSuccessful(),output.getvalue()
    files=[]
    for p in sorted((B/'hub/candidate').rglob('*.py')):
        rel=p.relative_to(B/'hub/candidate');old=B/'preimage'/rel
        if sha(p)==sha(old):continue
        files.append({'target':str(rel),'source':str(p.relative_to(B)),'before_sha256':sha(old),'after_sha256':sha(p)})
    assert len(files)==3
    plan={'batch':'paired-live-preflight-hub','root_pointer_sha256':sha(B/'originals/current_root_package.json'),
          'existing_locks':['/run/lock/quant-fabric-canonical-control-cycle.lock',
                            '/opt/quant-fabric/14_ledgers/.research_program_admission.lock',
                            '/opt/quant-fabric/14_ledgers/task_claim.lock'],'files':files}
    helper=module('existing_hub_CAS',B.parent/'research-operating-20260913/deployment-recovery/deploy_hub_delta.py')
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp).resolve();root=home/'root';stage=home/'stage'
        (root/'00_root_seed').mkdir(parents=True);stage.mkdir();lock=home/'existing.lock';lock.touch()
        shutil.copyfile(B/'originals/current_root_package.json',root/'00_root_seed/current_root_package.json')
        for row in files:
            live=root/row['target'];src=stage/row['source'];live.parent.mkdir(parents=True,exist_ok=True);src.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(B/'preimage'/row['target'],live);shutil.copyfile(B/row['source'],src)
        isolated=dict(plan,existing_locks=[str(lock)])
        a=helper.apply(root,stage,isolated,'dry-run');b=helper.apply(root,stage,isolated,'apply')
        wire=tests.endpoint_wire(root/'06_services/cloud-hub-api/main.py','claim_task',tests.ORIGINAL)
        w,t=tests.receive(wire);tests.old_worker.validate(w,t)
        c=helper.apply(root,stage,isolated,'restore-before-first-new-seal')
        for row in files:assert sha(root/row['target'])==row['before_sha256']
        legacy={'task_id':'isolated-legacy','task_type':'heartbeat_probe','target_node':'local-01','params':{}}
        assert tests.endpoint_wire(root/'06_services/cloud-hub-api/main.py','claim_task',legacy)==tests.endpoint_wire(B/'preimage/06_services/cloud-hub-api/main.py','claim_task',legacy)
        wire=tests.endpoint_wire(root/'06_services/cloud-hub-api/main.py','claim_task',tests.ORIGINAL)
        w,t=tests.receive(wire)
        try:tests.old_worker.validate(w,t)
        except tests.old_worker.ExecutionError as exc:assert str(exc)=='governed_program_required'
        else:raise AssertionError('preimage incident behavior not restored')
        recovery={'apply':b,'restore':c,'dry_run':a,'restored_all_exact_sources':True,
                  'restored_legacy_behavior':True,'known_old_paired_defect_returns':True,
                  'old_defect_does_not_count_as_healthy_paired_execution':True,'production_effects':False}
    paths=[report_path,save('hub-deployment/plan.json',plan),save('hub-deployment/isolated-rollback.json',recovery)]
    paths += [B/r['source'] for r in files]
    paths += [B/'preimage'/r['target'] for r in files]
    paths += [B/'prepare_deployment.py',B/'hub/test_live_boundary.py',B/'hub/run_regressions.py']
    paths += list((B/'hub').glob('retained-regression*.json'))
    receipt=stage_files(paths);save('hub-deployment/staging.json',receipt)
    print(json.dumps({'plan':plan,'rollback':'PASS','tests':result.testsRun}))

if __name__=='__main__':main()
