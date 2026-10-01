"""Read exact capacity implementation/recovery sources, excluding session state."""
import hashlib,json,os,socket,urllib.request
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
out={'identity':identity,'files':{}}
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_text())
out['selected_job_metadata']=[{k:j.get(k) for k in ('id','name','enabled','script','schedule','last_run_at','last_status')} for j in jobs['jobs'] if any(n in str(j.get('script',''))+str(j.get('name','')) for n in ('retention','capacity','maintenance','freqtrade'))]
p=R/'10_scripts/pre_mutation_consumer_proof.py'
out['mutation_lock_source']={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'lines':[{'line':i+1,'text':s} for i,s in enumerate(p.read_text().splitlines()) if any(n in s for n in ('def mutation_lock','LOCK','lock_path','flock'))]}
paths=[R/'09_configs/hermes/scripts/purge_cron_logs_20260912.py',R/'04_reports/capacity_purge_hermes_20260912_R1.json',R/'09_configs/hermes/scripts/maintenance_retention_v2.py',R/'10_scripts/fast_fail_precheck.sh',R/'10_scripts/capacity_guard.py',R/'10_scripts/daily_report.sh',R/'10_scripts/daily_report_v5_drilldown.sh',D/'integrated-20260912/hermes-upgrade/cold_store_tests.py',D/'integrated-20260912/hermes-upgrade/retained_cutover_store.py',D/'integrated-20260912/hermes-upgrade/cold-store-tests1/results.json',D/'integrated-20260912/frozen/delivery-manifest.json']
for p in paths:
    if p.is_file():
        b=p.read_bytes();assert len(b)<300000
        out['files'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
fixture=D/'integrated-20260912/hermes-upgrade/cold-store-tests1'
out['fixture_inventory']=[]
for parent,dirs,files in os.walk(fixture):
    for name in files:
        p=Path(parent)/name;s=p.lstat()
        row={'path':str(p),'size':s.st_size,'allocated':s.st_blocks*512,'inode':s.st_ino,'nlink':s.st_nlink}
        if name.endswith('.json') and s.st_size<100000:row['text']=p.read_text()
        out['fixture_inventory'].append(row)
out['capacity_state_files']=[]
for p in (R/'14_ledgers').iterdir():
    if any(n in p.name for n in ('capacity','retention')) and p.suffix=='.json' and p.stat().st_size<100000:
        b=p.read_bytes();out['capacity_state_files'].append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'content':json.loads(b)})
print(json.dumps(out,ensure_ascii=False))
