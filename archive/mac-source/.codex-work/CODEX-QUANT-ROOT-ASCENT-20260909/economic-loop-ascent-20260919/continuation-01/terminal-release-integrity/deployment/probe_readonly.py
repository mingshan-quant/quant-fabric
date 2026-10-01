"""Narrow read-only target/trust/consumer inspection, never stage or restart."""
import importlib.util
import json
from pathlib import Path

D = Path(__file__).resolve().parent
C = D.parent.parent
spec = importlib.util.spec_from_file_location('guarded_context', C/'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
CODE = r'''
from pathlib import Path
import datetime,hashlib,json,ssl,socket,subprocess,urllib.request
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'tls':{},'units':{}}
for rel in ['00_root_seed/current_root_package.json','06_services/cloud-hub-api/main.py',
            '10_scripts/reporting_snapshot.py','10_scripts/operating_report.py',
            '06_services/cloud-hub-api/run.sh','06_services/cloud-hub-api/run-tls.sh']:
 p=R/rel;raw=p.read_bytes()
 out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'symlink':p.is_symlink()}
 if rel.endswith('operating_report.py') or rel.startswith('00_root_seed/'):
  out['files'][rel]['text']=raw.decode()
for unit in ['cloud-hub-api.service','cloud-hub-api-tls.service']:
 raw=subprocess.check_output(['systemctl','show',unit,'-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','FragmentPath','-p','WorkingDirectory','-p','ExecStart'],text=True)
 row=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
 p=Path(row['FragmentPath']);row['fragment_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
 out['units'][unit]=row
folder=R/'09_configs/cloud-hub-api/tls'
out['tls']['public_certificate_files']=[p.name for p in folder.iterdir() if p.suffix in ('.pem','.crt') and 'key' not in p.name.lower()]
for name in out['tls']['public_certificate_files']:
 p=folder/name
 info=subprocess.run(['openssl','x509','-in',str(p),'-noout','-subject','-issuer','-dates','-ext','subjectAltName'],capture_output=True,text=True,timeout=5)
 if info.returncode==0:
  out['tls'][name]={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'public_identity':info.stdout}
try:
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 response=opener.open('http://127.0.0.1:18081/health',timeout=4)
 out['http_health']=json.loads(response.read(65536))
except Exception as exc:out['http_health']={'error_class':type(exc).__name__}
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ['timestamp','current_task','current_claim_id','worker_generation','worker_version',
 'canonical_authoritative','canonical_runtime_observed_at','canonical_runtime_freshness_proven','latest_observation_authoritative','identity_conflict']}
folder=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
out['natural_report']={}
for name in ['seal.json','current.json','revisions/0001.json','revisions/0001.md']:
 p=folder/name
 if p.is_file():out['natural_report'][name]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
print(json.dumps(out))
'''
if __name__ == '__main__':
    p0=context.run(CODE,60)
    path=context.save('terminal-release-integrity/deployment/preflight-p0.json',p0)
    print(json.dumps({'path':str(path),'at':p0['at'],'worker':p0['worker'],
                     'units':p0['units'],'tls':p0['tls'],'http_health':p0['http_health']},indent=2))
