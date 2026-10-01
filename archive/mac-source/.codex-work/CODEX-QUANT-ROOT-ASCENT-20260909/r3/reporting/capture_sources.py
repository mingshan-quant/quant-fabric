"""Refresh only pinned, non-secret code preimages; never write the Hub."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
EDIT = [
    "10_scripts/daily_report.sh",
    "10_scripts/daily_report_v6.py",
    "09_configs/hermes/scripts/daily_report_deliver_existing.sh",
]
READ = [
    "09_configs/hermes/scripts/daily_report.sh",
    "06_services/hermes/hermes-agent/cron/scheduler.py",
    "06_services/hermes/hermes-agent/cron/scheduler_script.py",
    "06_services/hermes/hermes-agent/cron/scheduler_delivery.py",
    "06_services/hermes/hermes-agent/hermes_cli/send_cmd.py",
    "06_services/hermes/hermes-agent/tools/send_message_tool.py",
    "10_scripts/jsonl_safe_reader.py",
    "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/closure_R2_manifest.json",
]


def main():
    remote = """from pathlib import Path
import hashlib,json,urllib.request,subprocess
identity={k:urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode() for k in ['instance-id','region-id','eipv4']}
assert identity == {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}, 'TARGET_MISMATCH'
result={'host':identity,'sources':{}}
for n in EDIT+READ:
 p=Path('/opt/quant-fabric')/n;b=p.read_bytes()
 result['sources'][n]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
 if n in EDIT:result['sources'][n]['content']=b.decode()
cron=subprocess.run(['crontab','-l'],capture_output=True,text=True,check=True).stdout
jobfile=Path('/opt/quant-fabric/09_configs/hermes/cron/jobs.json')
jobs=json.loads(jobfile.read_text())['jobs']
selected=[j for j in jobs if j.get('id')=='fa3182fe5911']
assert len(selected)==1
j=selected[0]
safejob={k:j.get(k) for k in ['id','name','enabled','state','schedule','no_agent','script']}
safejob['destination_identity_sha256']=hashlib.sha256(json.dumps({k:j.get(k) for k in ['deliver','origin']},sort_keys=True).encode()).hexdigest()
result['graph']={'timezone':str(Path('/etc/localtime').resolve()),'producer_cron_lines':[l for l in cron.splitlines() if 'daily_report.sh' in l],
 'root_crontab_sha256':hashlib.sha256(cron.encode()).hexdigest(),'reserved_delivery_job':safejob,
 'reserved_job_contract_sha256':hashlib.sha256(json.dumps(safejob,sort_keys=True).encode()).hexdigest(),
 'new_module_absence':{n:not (Path('/opt/quant-fabric/10_scripts')/n).exists() for n in ['reporting_snapshot.py','operating_report.py']}}
print(json.dumps(result))
"""
    script = "EDIT=" + repr(EDIT) + "\nREAD=" + repr(READ) + "\n" + remote
    run = subprocess.run([
        "ssh", "-o", "BatchMode=yes", "-i", str(Path.home()/".ssh/aliyun_cloud_hub_01"),
        "root@47.239.19.85", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python", "-",
    ], input=script, text=True, capture_output=True, timeout=45, check=True)
    result = json.loads(run.stdout)
    result['observed_at'] = datetime.now(timezone.utc).isoformat()
    for name, item in result['sources'].items():
        if 'content' in item:
            content = item.pop('content').encode()
            assert hashlib.sha256(content).hexdigest() == item['sha256']
            path = BASE/'preimages'/name
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.read_bytes() != content:
                raise RuntimeError('PREIMAGE_DRIFT: ' + name)
            path.write_bytes(content)
    (BASE/'preimage_pins.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
