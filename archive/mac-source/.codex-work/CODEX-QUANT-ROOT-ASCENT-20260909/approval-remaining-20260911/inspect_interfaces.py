"""Record existing interface source identities, not a permission probe or acceptance run."""
import hashlib,json,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
remote=r'''
import hashlib,json
from pathlib import Path
import yaml
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';H=R/'06_services/hermes/hermes-agent'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
cfg=yaml.safe_load((R/'09_configs/hermes/config.yaml').read_text())
sources=[H/'tools/approval.py',H/'tools/approval_context.py',H/'tools/approval_detection.py',R/'10_scripts/hub_canonical_accept.py',R/'10_scripts/canonical_delivery_registry.py']
relative=['research/claim-no-result-20260911/test_claim_reply.py','research/claim-no-result-20260911/test_custody.py','r3/reporting/test_reporting.py','r3/knowledge/test_review_regressions.py','r3/knowledge/test_live_facts.py','r3/knowledge/test_projection_integration.py','r3/attention/test_attention.py','r3/attention/test_delivery_reader.py','monitor-daily-20260911/tests/test_monitor_daily_closure.py','approval-interaction-20260911/test_native_pty_v2.py','approval-interaction-20260911/test_outcome.py','approval-interaction-20260911/test_launcher.py']
tests={rel:{'exists':(D/rel).exists(),'sha256':sha(D/rel) if (D/rel).is_file() else None} for rel in relative}
jobs=[]
for p in (R/'09_configs/hermes/cron').glob('*.json'):
 try: data=json.loads(p.read_text())
 except (OSError,ValueError):continue
 rows=data if isinstance(data,list) else data.get('jobs',[])
 if isinstance(rows,dict):rows=list(rows.values())
 for row in rows:
  if isinstance(row,dict) and 'canonical_delivery_registry' in json.dumps(row):
   jobs.append({'file':str(p),'file_sha256':sha(p),'job':{k:v for k,v in row.items() if k in ('id','name','enabled','state','schedule','next_run_at','last_run_at','last_status','no_agent','script','command')}})
out={'approvals':cfg.get('approvals'),'relevant_allowlist_entries':[v for v in cfg.get('command_allowlist',[]) if 'script execution' in str(v)],'sources':{str(p):{'sha256':sha(p),'text':p.read_text()} for p in sources},'test_inputs':tests,'registry_jobs':jobs,'operation':'SOURCE_INSPECTION_ONLY','tests_run':False,'signer_invoked':False,'secret_body_read':False}
print(json.dumps(out,ensure_ascii=False))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,timeout=30,check=True)
data=json.loads(p.stdout)
with (B/'interface-evidence.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in data.items() if k!='sources'},indent=2))
