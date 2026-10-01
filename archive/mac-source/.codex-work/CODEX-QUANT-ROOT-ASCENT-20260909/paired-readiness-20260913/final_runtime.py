"""Fresh scoped identity and non-economic recovery receipt; no execution or acceptance."""
import json
from context import run, save, stage_files

CODE = r'''
from pathlib import Path
import datetime,hashlib,json,os,sqlite3,subprocess,sys
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';N=D/'paired-readiness-20260913'
sys.path.insert(0,str(R/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch
from paired_research_contract import CAPABILITY
def ref(p):
 b=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'deployed':[]}
for item in json.loads((N/'hub-deployment/plan.json').read_bytes())['files']:
 row=ref(R/item['target']);assert row['sha256']==item['after_sha256'];x['deployed'].append(row)
x['root']=ref(R/'00_root_seed/current_root_package.json')
assert x['root']['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
x['previous_frozen']=ref(D/'research-operating-20260913/frozen/delivery-manifest.json')
assert x['previous_frozen']['sha256']=='bc5f1a19560fc5fe4fc6ae6d3aff561bca9aafb8d720ccb2bd52ce433d16efc7'
m=R/'11_packages/local-worker-client_windows_v1_manifest.json';x['worker_manifest']=ref(m)
assert x['worker_manifest']['sha256']=='1a1e4f9262204081304bfbf9d29c3a77fb05cf1d2a03d4bfa24ebd92a17481ca'
for row in json.loads(m.read_bytes())['files']:
 p=R/'11_packages/local-worker-client_windows_v1'/row['path'];item=ref(p)
 assert item['sha256']==row['sha256'];x['deployed'].append(item)
x['worker_archive']=ref(R/'11_packages/local-worker-client_windows_v1.zip')
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
x['worker']={k:n.get(k) for k in ('timestamp','worker_version','current_task','runtime_source_hash','package_hash','manifest_identity_hash','runtime_instance_id','startup_owner')}
x['research_dispatch_gate']=evaluate_worker_dispatch('local-01',root=R,require_idle=True,
    required_version='V1.1.23.116',required_capabilities=[CAPABILITY],task_risk_class='RESEARCH_EXECUTION',task_type='research_paired_calibration')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
x['canonical_head']=c.execute('select max(commit_seq) from outbox').fetchone()[0]
x['new_economic_tasks']=[];x['recovery_records']=[];x['update_records']=[]
for seq,ledger,raw in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>3274 ORDER BY commit_seq,ordinal'):
 r=json.loads(raw);tid=r.get('task_id','')
 if r.get('task_type')=='research_paired_calibration':x['new_economic_tasks'].append({'commit':seq,'task_id':tid})
 if tid=='root-ascent-20260909-paired-readiness-recovery-116-001':
  x['recovery_records'].append({'commit':seq,'ledger':ledger,'record':r})
 if tid=='worker-self-update-local-01-001-098':
  x['update_records'].append({'commit':seq,'ledger':ledger,'record':r})
c.close();assert not x['new_economic_tasks']
rr=[r for r in x['recovery_records'] if r['ledger'].endswith('/results.jsonl')]
if rr and rr[-1]['record']['status']=='success':
 e=rr[-1]['record']['details'];original=json.loads((N/'runtime-proof/worker-original-evidence.json').read_bytes())
 assert e['original_binding_sha256']==original['original_binding_sha256']
 assert e['synthetic_output_sha256']==original['synthetic_output_sha256']
 assert e['synthetic_original']==original['synthetic_original']
 assert e['private_transport']==original['private_transport']
 assert e['real_input_cashflow_calculated'] is False and e['economic_trial_increment']==0
 x['stored_original_cross_claim_recovery']='VERIFIED_SAME_ORIGINAL_NO_RECALCULATION'
else:x['stored_original_cross_claim_recovery']='NOT_YET_PROVEN'
x['registry']=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
x['registry_ref']=ref(R/'09_configs/research_programs_v1.json')
x['program_state']=json.loads((R/'14_ledgers/research_program_state.json').read_bytes())
x['services']=subprocess.check_output(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','hermes-gateway-cloud-hub.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True)
fs=os.statvfs(R);x['capacity']={'available':fs.f_bavail*fs.f_frsize,'total':fs.f_blocks*fs.f_frsize,'free_inodes':fs.f_favail}
x['knowledge_index']=json.loads((D/'knowledge/delivery-checkpoint.json').read_bytes());x['knowledge_index_ref']=ref(D/'knowledge/delivery-checkpoint.json')
print(json.dumps(x))
'''

if __name__ == '__main__':
    result = run(CODE, 90)
    stamp = result['at'].replace(':', '').replace('.', '')
    path = save('verification/final-runtime-' + stamp + '.json', result)
    stage_files([path])
    print(json.dumps({'path':str(path),'worker':result['worker'],
        'research_blockers':result['research_dispatch_gate']['blockers'],
        'recovery':result['stored_original_cross_claim_recovery'], 'capacity':result['capacity']}))
