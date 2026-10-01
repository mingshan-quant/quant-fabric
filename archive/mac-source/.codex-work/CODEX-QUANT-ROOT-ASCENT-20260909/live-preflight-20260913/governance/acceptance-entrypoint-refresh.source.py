"""Final bounded source confirmation, no control-socket or API requests."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save
CODE=r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';C=R/'09_configs/hermes'
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'missing':[]}
for p in [H/'gateway/control_socket.py',H/'gateway/platforms/qqbot.py',H/'gateway/platforms/api_server.py',C/'scripts/verify_paired_readiness_20260913.py',C/'scripts/generate_paired_readiness_acceptance_20260913.py',C/'scripts/query_registry_state_20260913.py']:
 if not p.is_file():x['missing'].append(str(p));continue
 assert not p.is_symlink() and p.stat().st_size<900000
 raw=p.read_bytes();x['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
stanza=[];on=False
for line in (C/'config.yaml').read_text().splitlines():
 if line.startswith('approvals:'):on=True;stanza.append(line);continue
 if on and line and not line.startswith((' ','#')):break
 if on:stanza.append(line)
x['approval_stanza']={'text':'\n'.join(stanza),'sha256':hashlib.sha256('\n'.join(stanza).encode()).hexdigest(),'scope':'only nonsecret approvals stanza'}
P=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116'
x['old_authority_hash_readback']=[{'path':str(P/n),'sha256':hashlib.sha256((P/n).read_bytes()).hexdigest()} for n in ['OWNER_GRANT.txt','allocation.json','reopen.json','program.json']]
print(json.dumps(x))
'''
if __name__=='__main__':
    x=run(CODE,40);save('governance/acceptance-entrypoint-refresh.raw3.json',x)
    print(json.dumps({'at':x['at'],'files':[(r['path'],r['sha256']) for r in x['files']],'missing':x['missing'],'old_authority':x['old_authority_hash_readback']}))
