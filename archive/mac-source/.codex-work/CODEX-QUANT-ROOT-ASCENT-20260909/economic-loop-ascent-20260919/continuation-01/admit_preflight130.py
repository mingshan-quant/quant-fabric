"""One actual130 model-free preflight, through existing authenticated ingress."""
import argparse
import json
from context import REMOTE, run, save

p = argparse.ArgumentParser()
p.add_argument('--expected-manifest-sha256',required=True)
a = p.parse_args()
code = 'BASE='+repr(REMOTE)+'\nEXPECTED='+repr(a.expected_manifest_sha256)+r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from safe_task_ingestion import ingest_tasks
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
raw=(R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes();m=json.loads(raw)
if hashlib.sha256(raw).hexdigest()!=EXPECTED:raise RuntimeError('formal130manifest_changed')
if str(n.get('worker_version','')).lstrip('Vv')!='1.1.23.130' or n.get('package_hash')!=m['package_hash'] or n.get('runtime_source_hash')!=m['source_hash']:
 raise RuntimeError('actual130not_active')
tid='economic-loop-supply-c01-preflight-v130-001'
task={'task_id':tid,'task_type':'deepseek_harness_attestation','target_node':'local-01','priority':30,
 'require_worker_version':'1.1.23.130','required_capabilities':['deepseek_harness_attestation_v1123_63','dsh_routing_attestation_v1'],
 'task_risk_class':'OBSERVABILITY_READ_ONLY','params':{
 'activation_scope':'research_only','attestation_scope':'research_profile_v1',
 'authorization_scope':'read_only_diagnostic_no_model_no_trade','automatic_retry':False,'dedup_key':tid,
 'deploy_forbidden':True,'dry_run_forbidden':True,'expected_worker_version':'1.1.23.130',
 'live_forbidden':True,'max_attempts':1,'no_model_call':True,'parent_mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'read_only':True,'research_only':True,'side_effects_forbidden':True,'task_family':'read_only_runtime_identity',
 'task_source':'owner_authorized_integrated_mission','trading_forbidden':True,
 'value_gate':'Verify actual130 session-only non-thinking JSON composition and critical extension pins; no model/agent boot, temporary prepare files only, no persistent configuration/trade/economic effect'}}
receipt=B/'preflight130-admission.json'
if receipt.exists():raise RuntimeError('existing_receipt_inspect_do_not_repeat')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task':task,
 'worker':{k:n.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','worker_generation','current_task')},
 'admission':ingest_tasks([task],source='continuation01_model_free_profile_preflight',capacity_budget={'requested_bytes':1048576,'requested_inodes':10})}
with receipt.open('xb') as f:f.write((json.dumps(out,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode())
print(json.dumps(out))
'''
out = run(code,90)
save('preflight130-admission.json',out)
print(json.dumps(out))
