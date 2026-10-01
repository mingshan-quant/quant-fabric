"""Fresh identity, bounded program history, resources and retained grant references."""
import json
from context import B,REMOTE,run,save,stage_files

CODE='BASE='+repr(REMOTE)+r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json,os,sqlite3,time
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch
from research_program_controller import canonical_program_rows
def ref(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
paths=['06_services/cloud-hub-api/main.py','10_scripts/paired_research_contract.py','10_scripts/research_program_controller.py',
 '10_scripts/reporting_snapshot.py','10_scripts/reporting_dimensions.py','10_scripts/operating_report.py',
 '11_packages/local-worker-client_windows_v1/local_worker_client.py','11_packages/local-worker-client_windows_v1/qf_paired_worker.py',
 '11_packages/local-worker-client_windows_v1/qf_paired_calibration.py']
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
program_path=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116/program.json'
program=json.loads(program_path.read_bytes());start=time.monotonic()
tasks,evidence=canonical_program_rows(program,R,deadline_monotonic=time.monotonic()+12)
probe=json.loads((B/'runtime-proof/task.json').read_bytes())
assert probe['task_id'] not in {t['task_id'] for t in tasks}
alloc_path=R/program['paired_governance']['allocation']['path'];reopen_path=R/program['paired_governance']['reopen']['path']
allocation=json.loads(alloc_path.read_bytes());reopen=json.loads(reopen_path.read_bytes())
for p,expected in [(alloc_path,program['paired_governance']['allocation']['sha256']),(reopen_path,program['paired_governance']['reopen']['sha256'])]:
 assert ref(p)['sha256']==expected
now=datetime.datetime.now(datetime.timezone.utc);valid=now<datetime.datetime.fromisoformat(allocation['expires_at'].replace('Z','+00:00'))
mem={line.split(':')[0]:line.split(':')[1].strip() for line in (R.parent.parent/'proc/meminfo').read_text().splitlines()}
fs=os.statvfs(R)
out={'at':now.isoformat(),'root':ref(R/'00_root_seed/current_root_package.json'),'deployed':[ref(R/p) for p in paths],
 'worker_manifest':ref(R/'11_packages/local-worker-client_windows_v1_manifest.json'),
 'worker_archive':ref(R/'11_packages/local-worker-client_windows_v1.zip'),
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash',
 'runtime_instance_id','startup_owner','current_task','current_claim_id','cpu_cores','cpu_percent','memory_gb','memory_used_gb','disk_free_gb')},
 'dispatch_gate':evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.117',
 required_capabilities=['research_paired_calibration_v1','paired_live_preflight_v1'],task_risk_class='RESEARCH_EXECUTION',task_type='research_paired_calibration'),
 'program':ref(program_path),'canonical_program_reader':{'raw_returned_tasks':len(tasks),'evidence_rows':len(evidence),
 'task_ids':sorted({t['task_id'] for t in tasks}),'validated_engineering_probe_excluded':True,'elapsed_seconds':time.monotonic()-start},
 'original_grant':{'allocation':ref(alloc_path),'reopen':ref(reopen_path),'expires_at':allocation['expires_at'],
 'not_expired_at_cutoff':valid,'single_allocation':allocation['allocation'],'runtime116_intent_preserved':allocation['execution_intent_sha256'],
 'new_grant_issued':False,'builder_settlement_or_revocation':False,'current117_carryforward_authorized':False,
 'next_consumer':'Qualified Hermes independent acceptance then existing governance verifies original grant and explicit runtime-repair carryforward; not silently reusable'},
 'resources':{'cpu_count':os.cpu_count(),'load_1_5_15':os.getloadavg(),'memory':{k:mem[k] for k in ('MemTotal','MemAvailable','SwapTotal','SwapFree')},
 'available_bytes':fs.f_bavail*fs.f_frsize,'total_bytes':fs.f_blocks*fs.f_frsize,'free_inodes':fs.f_favail},
 'economic_result_increment':0,'new_economic_attempts':0,'independent_acceptance':False}
assert out['root']['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
print(json.dumps(out))
'''
out=run(CODE,90);stamp=out['at'].replace(':','').replace('.','')
p=save('verification/runtime-'+stamp+'.json',out);stage_files([p,B/'final_runtime.py'])
print(json.dumps({'receipt':str(p),'worker':out['worker'],'resources':out['resources'],'grant':out['original_grant'],
 'program_reader':out['canonical_program_reader']}))
