"""Bounded read-only observation; never runs observer, publisher, mirror or Hermes."""
import hashlib,json,shlex,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0,str(D/'research'));from deploy_api_pin_guard import host_identity
host=host_identity();log=R/'05_logs/cron/research_observer.log'
with log.open('rb') as f:
    f.seek(max(0,log.stat().st_size-300000));tail=f.read().decode('utf-8',errors='replace')
decoder=json.JSONDecoder();objects=[];pos=0
while pos<len(tail):
    start=tail.find('{',pos)
    if start<0:break
    try:
        x,end=decoder.raw_decode(tail[start:]);raw=tail[start:start+end];pos=start+end
        if isinstance(x,dict) and 'knowledge_cloud_publication' in x:
            objects.append({'local':x.get('knowledge_publication'),'cloud':x['knowledge_cloud_publication'],
                'raw_object_sha256':hashlib.sha256(raw.encode()).hexdigest()})
    except ValueError:pos=start+1
program=json.loads((R/'14_ledgers/research_program_state.json').read_bytes())
stopped=json.loads((D/'approval-20260910-055218/launch_end.json').read_bytes())
print(json.dumps({'at':datetime.now(timezone.utc).isoformat(),'host':host,
    'consumer_state':json.loads((D/'knowledge/native-publication/consumer-state.json').read_bytes()),
    'natural_observer_events':objects[-2:],'log':str(log),'tail_bytes_max':300000,
    'programs':[{k:x.get(k) for k in ['program_id','status','next_consumer']} for x in program.get('programs',[])],
    'program_generated_at':program.get('generated_at'),
    'stopped_review':stopped,
    'native_token_exists':(R/'09_configs/hermes/google_token.json').exists(),
    'native_client_exists':(R/'09_configs/hermes/google_client_secret.json').exists(),
    'bridge_sha256':hashlib.sha256((R/'10_scripts/observer_candidate_bridge.py').read_bytes()).hexdigest()}))
'''
p=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10',
    'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)],capture_output=True,timeout=30)
if p.returncode:raise SystemExit(p.stderr.decode())
hub=json.loads(p.stdout)
sys.path.insert(0,str(A.parent/'knowledge'));import mac_handoff_pull as pull
raw=pull.ssh_read(None)
state=json.loads((pull.STATE_DIR/'pull-state.json').read_bytes())
last=json.loads((pull.STATE_DIR/'last-run.json').read_bytes());note=pull.ENTRY.read_bytes();body=note.split(b'\n\n',1)[1]
new_ref='eeab9da6bbf0d6f4c7e80ff1f3c8fb356985058d082326dc1a97b914fa533f7c'
result={'at':datetime.now(timezone.utc).isoformat(),'initiator':'BUILDER_READ_ONLY_NO_CONSUMER_RUN','hub':hub,
        'publication':{k:v for k,v in raw.items() if k!='content'},'mac_checkpoint':state,'mac_last_run':last,
        'mac_note_verified':hashlib.sha256(note).hexdigest()==state['entry_sha256'],
        'mac_body_verified':hashlib.sha256(body).hexdigest()==state['remote_sha256'],
        'hub_has_sop_reference':new_ref in raw['content'],'mac_has_sop_reference':new_ref.encode() in body,
        'same_snapshot':body==raw['content'].encode()}
name=sys.argv[1];assert name in {'before','natural','final'}
for name,b in [('observation-'+name+'.json',(json.dumps(result,indent=2)+'\n').encode()),('handoff-'+name+'.md',raw['content'].encode())]:
    with (A/name).open('xb') as f:f.write(b)
print(json.dumps(result,indent=2))
