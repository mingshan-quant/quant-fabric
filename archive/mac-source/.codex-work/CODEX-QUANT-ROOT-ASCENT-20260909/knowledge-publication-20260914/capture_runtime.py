"""Bounded read-only receipts for existing natural consumers and protected identities."""
import json
import sys
from context import B, run, save

CODE = r'''
from pathlib import Path
import datetime, hashlib, json, os, subprocess
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
for p in [R/'00_root_seed/current_root_package.json',R/'11_packages/local-worker-client_windows_v1_manifest.json',
          R/'06_services/cloud-hub-api/main.py',R/'06_services/cloud-hub-api/worker_transport_mux.py',
          R/'10_scripts/observer_knowledge_projection.py',D/'knowledge/latest_handoff.md',D/'knowledge/publication.json',
          D/'knowledge/delivery-checkpoint.json',D/'private-download-20260914/frozen/delivery-manifest.json']:
    raw=p.read_bytes()
    row={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mtime_ns':p.stat().st_mtime_ns}
    if p.name in ('latest_handoff.md','publication.json','delivery-checkpoint.json'):
        row['text']=raw.decode()
    out['files'].append(row)
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID'],text=True)
out['observer_cron']=subprocess.check_output(['crontab','-l'],text=True).splitlines()
out['observer_cron']=[x for x in out['observer_cron'] if 'observer' in x or 'knowledge' in x]
state=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:state.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','worker_generation','current_task')}
out['default_google_auth_presence_only']={name:(R/'09_configs/hermes'/name).exists() for name in ('google_token.json','google_client_secret.json')}
out['load']=Path('/proc/loadavg').read_text()
out['memory']=[s for s in Path('/proc/meminfo').read_text().splitlines() if s.split(':')[0] in ('MemTotal','MemAvailable','SwapFree')]
print(json.dumps(out))
'''

if __name__ == '__main__':
    label=sys.argv[1]
    assert label.replace('-','').isalnum()
    result=run(CODE)
    path=save('runtime/'+label+'.json',result)
    print(json.dumps({'saved':str(path),'at':result['at'],'files':[{k:v for k,v in r.items() if k!='text'} for r in result['files']],
                      'worker':result['worker'],'observer_cron':result['observer_cron']},ensure_ascii=False))
