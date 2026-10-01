"""Bounded Hub lifecycle and frozen-surface proof; stdout only, no mutations."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import urllib.request
from datetime import datetime

B=Path('/opt/quant-fabric')
M=B/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'

def main():
    identity={'hostname':socket.gethostname()}
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for key in ('instance-id','region-id','eipv4'):
        with opener.open('http://100.100.100.200/latest/meta-data/'+key,timeout=2) as stream:
            identity[key]=stream.read(256).decode().strip()
    expected={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    if identity!=expected:raise RuntimeError('HOST_IDENTITY_MISMATCH')
    files={}
    for rel in ['monitor-daily-20260911/builder_delivery.json',
                'monitor-daily-20260911/independent_acceptance_package.json',
                'monitor-daily-20260911/manifest.json',
                'approval-20260910-055218/launch_end.json','offline-collaboration-20260911/reception-receipt.json']:
        p=M/rel
        files[rel]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} if p.is_file() else {'status':'MISSING'}
    active_files={}
    for name in ('worker_sleep_sentinel.sh','owner_attention_gate.py','reporting_snapshot.py','operating_report.py'):
        p=B/'10_scripts'/name
        active_files[name]=hashlib.sha256(p.read_bytes()).hexdigest()
    services={}
    for unit in ('hermes-gateway-cloud-hub.service','cloud-hub-api.service','quant-fabric-self-operating-daemon.service'):
        props=subprocess.check_output(['systemctl','show',unit,'--property=MainPID,ActiveState,SubState,ExecMainStartTimestamp,ControlGroup']).decode()
        fields=dict(x.split('=',1) for x in props.splitlines() if '=' in x)
        pid=fields.get('MainPID','0')
        stat=Path('/proc')/pid/'stat'
        if stat.exists():fields['os_parent_pid']=int(stat.read_text().rsplit(')',1)[1].split()[1])
        services[unit]=fields
    a=json.loads((B/'14_ledgers/autonomy_sleep_wake_state.json').read_text())
    handoff=(M/'knowledge/latest_handoff.md').read_text()
    meta=json.loads(handoff.splitlines()[0][len('<!-- quant-handoff '):-4])
    out={'at':datetime.utcnow().isoformat()+'Z','identity':identity,'services':services,
         'frozen_files':files,'mature_active_code':active_files,'root':a.get('root'),'gates':a.get('hard_gates'),
         'autonomy_generated_at':a.get('generated_at'),'mode':a.get('mode'),
         'active_task_count':a.get('task_state',{}).get('active_count'),
         'handoff_revision':meta['revision'],'handoff_source_at':meta.get('source_generated_at'),
         'handoff_sha256':hashlib.sha256(handoff.encode()).hexdigest(),
         'parentage_scope':'HUB_SYSTEM_SERVICES_NOT_CHILDREN_OF_THIS_SSH_SESSION',
         'mac_power_off_test':'NOT_PERFORMED','economic_attempts':0}
    print(json.dumps(out,ensure_ascii=True))

if __name__=='__main__':main()
