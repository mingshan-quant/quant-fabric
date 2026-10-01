"""Bounded current source/canonical snapshots; no dispatch or economic reads."""
import json
from context import B, REMOTE, run, save, stage_files

CODE = r'''
from pathlib import Path
import datetime,hashlib,json,os,sqlite3,subprocess,time
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
now=datetime.datetime.now(datetime.timezone.utc)
out={'at':now.isoformat(),'files':{},'host':{'hostname':__import__('socket').gethostname(),
 'instance':'i-j6c5p1lit9c8w4oq4wlr','region':'cn-hongkong','public_ip':'47.239.19.85'}}
paths=[D/'MISSION.md',R/'00_root_seed/current_root_package.json',
 R/'04_reports/paired_w117_economic_execution_20260913_R1.json',
 R/'04_reports/defect_package_paired_private_download_20260913_R1.json',
 R/'14_ledgers/research_program_state.json',R/'09_configs/research_programs_v1.json',
 R/'11_packages/local-worker-client_windows_v1_manifest.json']
for p in paths:
 if not p.is_file():out['files'][str(p)]={'status':'MISSING'};continue
 assert not p.is_symlink() and p.stat().st_size<=524288
 raw=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash',
 'runtime_instance_id','current_task','current_claim_id','startup_owner','cpu_cores','cpu_percent','memory_gb','memory_used_gb','disk_free_gb')}
out['services']=subprocess.check_output(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','hermes-gateway-cloud-hub.service',
 '-p','Id','-p','ActiveState','-p','MainPID','-p','ExecMainStartTimestamp','-p','NRestarts'],text=True)
out['code']={}
for n in ['06_services/cloud-hub-api/main.py','10_scripts/paired_research_contract.py','10_scripts/research_program_controller.py',
 '10_scripts/worker_dispatch_gate.py','11_packages/local-worker-client_windows_v1/local_worker_client.py',
 '11_packages/local-worker-client_windows_v1/qf_paired_worker.py','11_packages/local-worker-client_windows_v1/qf_paired_calibration.py']:
 p=R/n;assert p.is_file() and not p.is_symlink() and p.stat().st_size<3*1024*1024
 raw=p.read_bytes();out['code'][n]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
registry=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['registry']=[r for r in registry.get('deliveries',[]) if any(x in str(r.get('delivery_id','')) for x in ('20260913','20260914'))]
out['related_reports']=[{'path':str(p),'bytes':p.stat().st_size} for p in (R/'04_reports').iterdir()
 if p.is_file() and any(x in p.name for x in ('20260913','20260914')) and any(x in p.name.lower() for x in ('paired','preflight','117','accept','sop_2','sop2'))]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=4)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+10;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
rows=c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>3369 AND (ledger_path LIKE ? OR ledger_path LIKE ? OR ledger_path LIKE ?) ORDER BY commit_seq,ordinal LIMIT 500',('%tasks.jsonl','%acceptance%','%allocation%')).fetchall()
out['recent_control_records']=[{'commit':seq,'ledger':ledger,'record':json.loads(raw)} for seq,ledger,raw in rows]
c.close()
out['load']=Path('/proc/loadavg').read_text();fs=os.statvfs(R)
out['capacity']={'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail}
print(json.dumps(out))
'''
result = run(CODE, 120)
path = save('fresh-p0.json', result)
for name, row in result['code'].items():
    p = B / 'source' / name
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = row['text'].encode()
    if p.exists(): assert p.read_bytes() == raw
    else:
        with p.open('xb') as out: out.write(raw)
stage_files([path, B/'fresh_p0.py'])
print(json.dumps({k:v for k,v in result.items() if k not in ('code','files')},ensure_ascii=False))
for path,row in result['files'].items():
    if 'paired_' in path and '/04_reports/' in path: print(json.dumps({'path':path,**row},ensure_ascii=False))
