"""Bounded read-only operating and registry snapshot for the exact delivery."""
import datetime
import json
from context import B, REMOTE, run, save, stage_files


def main():
    identity = json.loads((B / 'successor-frozen/identity.json').read_bytes())
    result = run('BASE=' + repr(REMOTE) + '\nIDENTITY=' + repr(identity['delivery_identity']) + r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def read(p):
 assert p.stat().st_size<=4*1024*1024, 'bounded_source_too_large:'+str(p)
 return json.loads(p.read_bytes())
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'delivery_identity':IDENTITY}
out['active_runtime']=str((R/'06_services/hermes/hermes-agent').resolve())
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True)
out['root_files']={}
for name in ('current_root_package.json','distributed_quant_self_operating_root_v9.txt'):
 p=R/'00_root_seed'/name;raw=p.read_bytes();out['root_files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
n=read(R/'14_ledgers/latest_node_state.json').get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','startup_owner','runtime_instance_id','current_task')}
s=read(R/'14_ledgers/research_program_state.json')
out['program_projection']={'generated_at':s.get('generated_at'),'bytes':(R/'14_ledgers/research_program_state.json').stat().st_size,'programs':[{k:v for k,v in p.items() if k not in ('evidence','trials','history')} for p in s.get('programs',[])]}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0];c.close()
registry=read(R/'14_ledgers/canonical_delivery_registry_state.json')
out['registry_generated_at']=registry.get('generated_at')
out['delivery_registry_rows']=[r for r in registry['deliveries'] if r.get('delivery_identity')==IDENTITY]
out['knowledge_publication']=read(R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/publication.json')
out['memory']={l.split(':')[0]:l.split(':')[1].strip() for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemTotal:','MemAvailable:','SwapTotal:','SwapFree:'))}
out['load']=Path('/proc/loadavg').read_text().strip()
f=os.statvfs(R);out['disk']={'total':f.f_blocks*f.f_frsize,'available':f.f_bavail*f.f_frsize,'free_inodes':f.f_favail}
print(json.dumps(out))
''', limit=50)
    name = 'operating-observations/' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json'
    save(name, result)
    save(name + '.stage.json', stage_files([B / name]))
    print(json.dumps({'path': str(B / name), **result}, indent=2))


if __name__ == '__main__':
    main()
