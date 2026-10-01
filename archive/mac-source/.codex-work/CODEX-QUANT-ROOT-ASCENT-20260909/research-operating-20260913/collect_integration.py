"""Capture only current integration sources and governance identities."""
from context import B, run, save
from pathlib import Path
import hashlib,json
CODE=r'''
from pathlib import Path
import hashlib,json,sqlite3
R=Path("/opt/quant-fabric")
paths=["10_scripts/research_program_controller.py","10_scripts/safe_task_ingestion.py",
"10_scripts/research_program_recovery.py","10_scripts/development_economic_interpretation.py",
"10_scripts/research_execution_budget.py","10_scripts/native_execution_result_custody.py",
"10_scripts/hypothesis_execution_gate.py","10_scripts/research_artifact_registry.py",
"10_scripts/worker_dispatch_gate.py","10_scripts/canonical_delivery_notification_dispatch.py",
"10_scripts/canonical_delivery_registry.py","10_scripts/hub_canonical_accept.py",
"09_configs/research_programs_v1.json","09_configs/canonical_delivery_acceptance_policy.json",
"11_packages/local_worker_client.py","11_packages/local-worker-client_windows_v1_manifest.json"]
out={"files":{}}
for rel in paths:
 p=R/rel
 if p.is_file():
  raw=p.read_bytes();out["files"][rel]={"sha256":hashlib.sha256(raw).hexdigest(),"text":raw.decode()}
out["related_scripts"]=[str(p.relative_to(R)) for parent in (R/"10_scripts",R/"09_configs/hermes/scripts") for p in parent.iterdir() if p.is_file() and any(s in p.name for s in ("budget","allocation","accept","delivery","approval"))]
out["related_states"]=[p.name for p in (R/"14_ledgers").iterdir() if any(s in p.name for s in ("budget","allocation","accept","delivery","approval","reopen"))]
registry=json.loads((R/"09_configs/research_programs_v1.json").read_bytes())
out["programs"]=[]
for ref in registry.get("programs",[]):
 p=R/ref["path"]
 if p.is_file():
  d=json.loads(p.read_bytes())
  out["programs"].append({"reference":ref,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"program_id":d.get("program_id"),"expires_at":d.get("expires_at"),"owner_contract":d.get("owner_contract"),"owner_allocation":d.get("owner_allocation"),"budget":d.get("budget")})
print(json.dumps(out))
'''
if __name__=="__main__":
 d=run(CODE);save("integration-source-custody.json",d)
 for rel,f in d["files"].items():
  p=B/"source"/rel;p.parent.mkdir(parents=True,exist_ok=True)
  if p.exists():assert hashlib.sha256(p.read_bytes()).hexdigest()==f["sha256"]
  else:p.write_text(f["text"])
 print(json.dumps({k:v for k,v in d.items() if k!="files"},indent=2))
