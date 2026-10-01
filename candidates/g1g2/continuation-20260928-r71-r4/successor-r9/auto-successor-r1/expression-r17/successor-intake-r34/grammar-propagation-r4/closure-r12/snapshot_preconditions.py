"""Small immutable deployment inputs; no live DB copy or mutation."""
import hashlib
import json
import os
from pathlib import Path
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34'
HERE=Path(__file__).resolve().parent
EXPECTED=BASE/'grammar-propagation-r4/closure-r12'
PRIOR=BASE/'grammar-propagation-r4/pending-consumer-r8/deployment/runtime-review/manifest.json'
PIN='a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6'

def require(ok,why):
    if not ok:raise ValueError('preconditions:'+why)

def read(path):
    require(path.resolve()==path and path.is_file(),'physical_file')
    with path.open('rb') as stream:body=stream.read(2097153)
    require(len(body)<=2097152,'bounded_file')
    return body

def ref(path):
    body=read(path)
    name=str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
    return dict(path=name,sha256=hashlib.sha256(body).hexdigest(),bytes=len(body))

def save(path,body):
    require(path.is_relative_to(HERE) and path.resolve()==path,'owned_snapshot')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        require(read(path)==body,'owned_resume_exact_only')
        return
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(),0o600);stream.write(body);stream.flush();os.fsync(stream.fileno())

def main():
    require(HERE==EXPECTED and HERE.resolve()==HERE,'actual_only')
    factory_path=BASE/'installed_sources34.py'
    body=read(factory_path)
    require(hashlib.sha256(body).hexdigest()=='a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211','factory')
    factory=types.ModuleType('_snapshot_original_factory');factory.__file__=str(factory_path)
    exec(compile(body,str(factory_path),'exec',dont_inherit=True),factory.__dict__)
    f,proof=factory.installed(ROOT,PRIOR,PIN)
    prior=json.loads(read(PRIOR));plan=prior['launcher_plan']
    registry=ROOT/'09_configs/research_programs_v1.json'
    value=json.loads(read(registry));pointer=value['development_supply']
    require(pointer.get('enabled') is True and pointer['path']=='11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json'
        and pointer['sha256']=='cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c'
        and 'consumer_migration' not in pointer,'same_registered12')
    policy=json.loads(read(ROOT/pointer['path']));f.verify_policy(ROOT,policy,{},for_admission=False)
    paths=[PRIOR,registry,ROOT/'09_configs/research_settlement_receiver.json',
        ROOT/pointer['path'],ROOT/pointer['initial_material']['path'],
        ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/requests/001/request.json',
        ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/requests/001/decision.json',
        ROOT/'10_scripts/observer_candidate_bridge.py',
        BASE/'grammar-propagation-r4/independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py']
    paths += [ROOT/'10_scripts'/name for name in proof['source_pins']]
    paths += [ROOT/policy[key]['path'] for key in ('consumer_version','proposal_interface','material_contract')]
    paths += [Path(row['target']) for row in plan['launchers']]
    paths=list(dict.fromkeys(paths))
    inventory=[]
    for path in paths:
        reference=ref(path);body=read(path)
        require(hashlib.sha256(body).hexdigest()==reference['sha256'],'stable_read')
        name=path.relative_to(ROOT) if path.is_relative_to(ROOT) else Path('__host__')/str(path).lstrip('/')
        target=HERE/'preimage'/name
        save(target,body)
        inventory.append(dict(source=reference,snapshot=ref(target)))
    factory.recheck(ROOT,proof)
    for row in inventory:require(ref(ROOT/row['source']['path'])==row['source'],'snapshot_race')
    require(not (ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/requests/002/request.json').exists(),'no_new_reservation')
    report=dict(schema_version='small_post_F12_deployment_preconditions_v1',
        source_proof=proof,original_registry=ref(registry),policy=ref(ROOT/pointer['path']),
        source_rows=inventory,database_copied=False,production_mutated=False,paid_calls=0,
        atomic_snapshot=False,all_referenced_files_double_read=True)
    save(HERE/'preconditions.actual.json',(json.dumps(report,sort_keys=True,indent=2)+'\n').encode())
    print(json.dumps(dict(report=ref(HERE/'preconditions.actual.json'),bytes=sum(row['snapshot']['bytes'] for row in inventory),file_count=len(inventory))))

if __name__=='__main__':main()
