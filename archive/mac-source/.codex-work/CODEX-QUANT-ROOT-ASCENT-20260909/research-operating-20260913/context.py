"""Same-Mission custody and bounded fresh facts; no dispatch or secret reads."""
import base64
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
B = Path(__file__).resolve().parent
SSH = ["ssh", "-F", "/dev/null", "-i", "/Users/dengmingshan/.ssh/aliyun_cloud_hub_01", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR", "root@47.239.19.85"]
PY = "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python"
GUARD = """
import socket,urllib.request
assert socket.gethostname() == 'cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
"""
def run(code, limit=120):
    p = subprocess.run(SSH+[PY+' -B -'], input=GUARD+code, text=True, capture_output=True, timeout=limit)
    if p.returncode:
        raise RuntimeError(p.stderr[-3000:]+'\n'+p.stdout[-1000:])
    return json.loads(p.stdout)
REMOTE = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research-operating-20260913"
def save(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    p = B / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        assert p.read_bytes() == raw, p
    else:
        with p.open("xb") as f:
            f.write(raw)
    return p
def stage_files(paths):
    payload = {str(p.relative_to(B)): base64.b64encode(p.read_bytes()).decode() for p in paths}
    return run("PAYLOAD="+repr(payload)+"\nBASE="+repr(REMOTE)+r'''
from pathlib import Path
import base64,datetime,hashlib,json
out=[]
for name,encoded in PAYLOAD.items():
 p=Path(BASE)/name
 assert p.is_relative_to(BASE) and ".." not in Path(name).parts and not p.is_symlink()
 p.parent.mkdir(parents=True,exist_ok=True)
 raw=base64.b64decode(encoded)
 if p.exists():assert p.read_bytes()==raw,str(p)
 else:
  with p.open("xb") as f:f.write(raw)
 out.append({"path":str(p),"bytes":len(raw),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
print(json.dumps({"at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"files":out}))
''')
CODE=r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path("/opt/quant-fabric");D=R/"04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
out={"at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"files":{}}
for p in [D/"MISSION.md",R/"00_root_seed/current_root_package.json",R/"14_ledgers/research_program_state.json",R/"14_ledgers/worker_upgrade_intervention_state.json",R/"04_reports/operating_daily/qf-daily-20260913-bj0600/current.json"]:
 if p.is_file():
  raw=p.read_bytes();out["files"][str(p)]={"sha256":hashlib.sha256(raw).hexdigest(),"text":raw.decode()}
n=json.loads((R/"14_ledgers/latest_node_state.json").read_bytes()).get("workers",{}).get("local-01",{})
out["worker"]={k:n.get(k) for k in ("timestamp","worker_version","runtime_source_hash","package_hash","manifest_identity_hash","current_task","startup_owner","worker_generation","runtime_instance_id")}
reg=json.loads((R/"14_ledgers/canonical_delivery_registry_state.json").read_bytes())
out["registry"]=[d for d in reg["deliveries"] if "20260912-INTEGRATED" in str(d.get("delivery_id")) or "20260913" in str(d.get("delivery_id"))]
jobs=json.loads((R/"09_configs/hermes/cron/jobs.json").read_bytes())["jobs"]
out["jobs"]=[j for j in jobs if j.get("id") in ("a0d694f41de7","d786d873fc34","fa3182fe5911") or any(s in str(j.get("name","")) for s in ("research","watchdog","information","knowledge"))]
c=sqlite3.connect((R/"14_ledgers/v8_canonical_core.sqlite3").as_uri()+"?mode=ro",uri=True,timeout=5);c.execute("PRAGMA query_only=ON")
out["canonical_head"]=c.execute("SELECT MAX(commit_seq) FROM outbox").fetchone()[0]
out["task_events"]=[{"commit":seq,"record":json.loads(raw)} for seq,raw in c.execute("SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>3160 AND ledger_path=? ORDER BY commit_seq,ordinal",(str(R/"14_ledgers/tasks.jsonl"),))]
out["budget_and_acceptance"]=[{"commit":seq,"ledger":ledger,"record":json.loads(raw)} for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>3160 AND (ledger_path LIKE '%budget%' OR ledger_path LIKE '%acceptance%' OR ledger_path LIKE '%allocation%') ORDER BY commit_seq,ordinal")]
c.close()
out["acceptance_reports"]=[]
for p in (R/"04_reports").iterdir():
 if p.is_file() and "20260913" in p.name and any(t in p.name for t in ("accept","ascent","capacity","evolution")) and p.stat().st_size<300000:
  raw=p.read_bytes();out["acceptance_reports"].append({"path":str(p),"sha256":hashlib.sha256(raw).hexdigest(),"text":raw.decode(errors="replace")})
out["services"]=subprocess.check_output(["systemctl","show","hermes-gateway-cloud-hub.service","cloud-hub-api.service","cloud-hub-api-tls.service","-p","Id","-p","ActiveState","-p","MainPID","-p","NRestarts"],text=True)
out["memory"]=Path("/proc/meminfo").read_text();out["load"]=Path("/proc/loadavg").read_text()
fs=os.statvfs(R);out["capacity"]={"total":fs.f_blocks*fs.f_frsize,"available":fs.f_bavail*fs.f_frsize,"free_inodes":fs.f_favail}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=="__main__":
    receipt = stage_files([B/"OWNER_CONTINUATION.txt",B/"OPERATING_PROFILE.received.md",B/"drive-source-metadata.json"])
    receipt.update({"mission":"CODEX-QUANT-ROOT-ASCENT-20260909","continuation":"QF-20260913-RESEARCH-OPERATING-CLOSURE-R1","source_url":"https://drive.google.com/file/d/19E8FoE2EYnB2G7cdlO_YoGA6YF5XhO2w/view","new_economic_allocation_granted":False})
    save("intake-receipt.json",receipt);stage_files([B/"intake-receipt.json"])
    p0=run(CODE,120);save("initial-p0.json",p0)
    print(json.dumps({k:v for k,v in p0.items() if k not in ("files","memory")},ensure_ascii=False))
