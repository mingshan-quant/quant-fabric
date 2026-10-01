"""Bounded read-only current identity/receipt capture; no dispatch or signing."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'expression-r17/rollout-r18'

def raw(path,limit=2097152):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>limit:
        raise ValueError('bounded_physical_source:'+str(path))
    return path.read_bytes()

def ref(path):
    value=raw(path)
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(value).hexdigest(),bytes=len(value))

def main():
    manifest=json.loads(raw(HERE/'review/manifest.json'))
    registry=json.loads(raw(ROOT/'09_configs/research_programs_v1.json'))
    pointer=registry['development_supply']
    root=ROOT/Path(pointer['path']).parent
    requests=[]
    for directory in sorted((root/'requests').iterdir()):
        if not directory.is_dir():continue
        item=dict(sequence=directory.name)
        for name in ('request.json','dispatch.json','decision.json'):
            path=directory/name
            if path.exists():
                value=json.loads(raw(path));item[name]=ref(path)
                if name=='decision.json':
                    item['decision']={k:value.get(k) for k in
                        ('status','generated_at','at','reason','task_id','source_reference','reopen_if','candidate_id')}
                elif name=='request.json':
                    item['task_id']=value.get('task',{}).get('task_id')
        requests.append(item)
    nodes=json.loads(raw(ROOT/'14_ledgers/latest_node_state.json'))
    worker=nodes.get('workers',{}).get('local-01',{})
    fields=('node_id','worker_version','package_hash','runtime_source_hash','runtime_instance_id',
            'runtime_pid','canonical_runtime_observed_at','last_seen','current_task','current_claim_id',
            'status','identity_conflict','latest_observation_authoritative')
    owners={}
    for name in ('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service'):
        output=subprocess.run(['systemctl','show',name,'-p','MainPID','-p','ActiveState','-p','SubState'],
            check=True,capture_output=True,text=True,timeout=5).stdout
        owners[name]=dict(row.split('=',1) for row in output.splitlines() if '=' in row)
    st=os.statvfs(ROOT)
    state=dict(schema_version='bounded_r18_actual_runtime_capture_v1',at_utc=datetime.now(timezone.utc).isoformat(),
        consumer_manifest=ref(HERE/'review/manifest.json'),
        source21={name:dict(expected=pin,actual=ref(ROOT/'10_scripts'/name)['sha256'])
            for name,pin in manifest['consumer_migration_scope']['replacement_source_pins'].items()},
        pointer=pointer,requests=requests,worker={k:worker.get(k) for k in fields},owners=owners,
        report_source=ref(ROOT/'10_scripts/operating_report.py'),
        filesystem=dict(used_bytes=(st.f_blocks-st.f_bfree)*st.f_frsize,available_bytes=st.f_bavail*st.f_frsize,
            total_bytes=st.f_blocks*st.f_frsize,free_inodes=st.f_favail,same_mount='/'),
        builder_not_acceptor=True,economic_promotion=False,dispatch_called=False,model_called=False)
    directory=HERE/'observations';directory.mkdir(exist_ok=True)
    path=directory/('runtime-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as stream:stream.write((json.dumps(state,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode())
    summaries=[dict(sequence=row['sequence'],task_id=row.get('task_id'),
        status=row.get('decision',{}).get('status'),reason=row.get('decision',{}).get('reason'),
        source_reference={key:row.get('decision',{}).get('source_reference',{}).get(key)
            for key in ('task_id','claim_id','commit_seq','sha256')}) for row in requests]
    print(json.dumps(dict(capture=ref(path),at=state['at_utc'],all21_match=all(x['actual']==x['expected']
        for x in state['source21'].values()),requests=summaries,worker=state['worker'],filesystem=state['filesystem']),ensure_ascii=False))

if __name__=='__main__':main()
