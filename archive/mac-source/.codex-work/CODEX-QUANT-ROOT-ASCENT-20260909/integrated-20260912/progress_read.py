"""Bounded fresh readbacks; no state, model, or task mutation."""
import json
import subprocess
from context import B, SSH, PY

SCRIPT = r'''
import datetime,json,pathlib,sqlite3,subprocess
R=pathlib.Path('/opt/quant-fabric');H=R/'09_configs/hermes'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
tid='root-ascent-20260909-dsh-runtime-attestation-20260912'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'attestation':[]}
for seq,ledger,payload in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC LIMIT 12",(tid,)):
 out['attestation'].append({'commit':seq,'ledger':ledger,'data':json.loads(payload)})
c.close()
out['service']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts','-p','ExecMainStartTimestamp','-p','DropInPaths'],text=True)
out['home_files']=[p.name for p in H.iterdir() if any(k in p.name for k in ('drain','ESTOP','pending','restart','gateway','lock'))]
for f in ['gateway_state.json','gateway.pid','cron/.tick.lock']:
 p=H/f
 if p.exists() and p.stat().st_size<40000:out[f]=p.read_text()
out['hermes_processes']=[]
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  args=(p/'cmdline').read_bytes().split(b'\0')
  if any(b'/hermes/' in x or b'hermes-gateway' in x for x in args):
   out['hermes_processes'].append({'pid':int(p.name),'ppid':(p/'stat').read_text().split()[3],'exe':str((p/'exe').resolve()),'cwd':str((p/'cwd').resolve()),'argv_shape':[x.decode(errors='replace') for x in args[:4]]})
 except (FileNotFoundError,PermissionError):pass
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
    p=subprocess.run(SSH+[PY+' -B -'],input=SCRIPT,text=True,capture_output=True,check=True,timeout=45)
    data=json.loads(p.stdout)
    target=B/('progress-'+data['at'].replace(':','-')+'.json')
    target.write_text(json.dumps(data,ensure_ascii=False,indent=2))
    print(json.dumps(data,ensure_ascii=False,indent=2))
