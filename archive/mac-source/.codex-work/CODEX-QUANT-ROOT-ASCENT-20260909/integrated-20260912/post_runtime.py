"""Fresh bounded runtime proof after cutover; never invokes an agent or a job."""
import json
import subprocess
from context import B,SSH,PY

SCRIPT=r'''
import datetime,hashlib,json,os,pathlib,sqlite3,subprocess,sys
R=pathlib.Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
B=D/'integrated-20260912';H=R/'09_configs/hermes'
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,services,health
pin=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':host_identity(),'api':services(),'health':health()}
raw=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts','-p','ExecMainStartTimestamp','-p','DropInPaths'],text=True)
out['hermes_service']=dict(x.split('=',1) for x in raw.splitlines())
pid=out['hermes_service']['MainPID'];proc=pathlib.Path('/proc')/pid
out['runtime_identity']={'cwd':str((proc/'cwd').resolve()),'exe':str((proc/'exe').resolve()),
'link':str((R/'06_services/hermes/hermes-agent').resolve()),'version_command':subprocess.check_output([str(R/'06_services/hermes/hermes-agent/venv/bin/hermes'),'--version'],text=True,timeout=15).strip()}
out['gateway_state']=json.loads((H/'gateway_state.json').read_text())
out['routing']={k:v for x in (proc/'environ').read_bytes().split(b'\0') if b'=' in x for k,v in [x.decode(errors='replace').split('=',1)] if k in ('HERMES_MODEL','HERMES_INFERENCE_MODEL','HERMES_INFERENCE_PROVIDER','OPENAI_BASE_URL')}
out['maintenance_released']={name:not (H/name).exists() for name in ('ESTOP','.drain_request.json')}
out['interlock_removed']=not pathlib.Path('/run/systemd/system/hermes-gateway-cloud-hub.service.d/99-codex-upgrade-interlock.conf').exists()
out['tick_heartbeat_mtime']=datetime.datetime.fromtimestamp((H/'cron/ticker_heartbeat').stat().st_mtime,datetime.timezone.utc).isoformat()
c=sqlite3.connect((H/'cron/executions.db').as_uri()+'?mode=ro',uri=True,timeout=4)
cols=[r[1] for r in c.execute('PRAGMA table_info(executions)')]
selected=[x for x in ('execution_id','job_id','status','created_at','claimed_at','started_at','finished_at','completed_at') if x in cols]
out['cron_recent']=[dict(zip(selected,r)) for r in c.execute('SELECT '+','.join(selected)+' FROM executions ORDER BY rowid DESC LIMIT 12')]
c.close()
node=json.loads((R/'14_ledgers/latest_node_state.json').read_text())['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','runtime_instance_id','worker_generation','startup_owner','current_task')}
out['root_pointer_sha256']=pin(R/'00_root_seed/current_root_package.json')
out['source_sha256']={n:pin(R/'10_scripts'/n) for n in ('blind_hypothesis_admission.py','safe_task_ingestion.py','v81_information_gain_controller.py','reporting_snapshot.py','operating_report.py','daily_control_plane.py')}
fs=os.statvfs(R);out['disk']={'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail}
out['research_remaining']=json.loads((D/'research/calendar-control-20260911/settlement.json').read_text())['remaining']
paths=['report-deployment.json','research-deployment-r2.json','hermes-upgrade/main-cutover-attempt1/receipt.json','hermes-upgrade/main-upgrade-attempt1/state.json','flash-migration/main-model-attempt1/journal.json']
out['receipts']={n:{'sha256':pin(B/n),'data':json.loads((B/n).read_text())} for n in paths}
dest=B/'post-runtime.json'
with dest.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
    p=subprocess.run(SSH+[PY+' -B -'],input=SCRIPT,text=True,capture_output=True,check=True,timeout=60)
    out=json.loads(p.stdout)
    with (B/'post-runtime.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in out.items() if k not in ('receipts','gateway_state')},ensure_ascii=False,indent=2))
