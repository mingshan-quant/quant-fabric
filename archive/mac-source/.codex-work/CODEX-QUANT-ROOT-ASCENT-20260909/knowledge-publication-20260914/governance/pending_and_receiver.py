"""Read existing pending/publication/receipt interfaces; do not invoke them."""
from discover import c, save
import json

CODE=r'''
import datetime,hashlib,json,re
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';C=R/'09_configs/hermes'
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidate_metadata':[],'source_interfaces':[]}
for root in [R/'14_ledgers',R/'04_reports',D/'knowledge/runtime']:
 for p in root.iterdir():
  if re.search(r'pending.*(?:transfer|publish|upload)|(?:transfer|publish|upload).*pending|knowledge.*(?:outbox|upload)|observer-publication-pending',p.name,re.I):o['candidate_metadata'].append({'path':str(p),'bytes':p.stat().st_size,'directory':p.is_dir()})
for p in [D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py',R/'10_scripts/observer_knowledge_projection.py',R/'09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',R/'10_scripts/canonical_delivery_registry.py']:
 raw=p.read_bytes();lines=raw.decode().splitlines();hits=[]
 for i,l in enumerate(lines,1):
  if re.search(r'pending|PENDING|transfer|outbox|queue|canonical_delivery|def (?:finalize|advance|validate)|SOURCE|TARGET|prior|readback|--refresh|--apply|notification_ack_grants_acceptance',l):hits.append({'line':i,'text':l[:350]})
 o['source_interfaces'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'matching_lines':hits[:160],'truncated':len(hits)>160})
p=D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py';txt=p.read_text();o['finalizer_functions']=[l for l in txt.splitlines() if l.startswith('def ')]
program_reg=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
entry=next(e for e in program_reg['programs'] if e.get('enabled') and 'w118' in e['path']);p=R/entry['path'];raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==entry['sha256'];v=json.loads(raw)
o['current_program']={'path':str(p),'sha256':entry['sha256'],'public_metadata':{k:v[k] for k in ['program_id','expires_at','budget','sample_class','review_consumer','owner_allocation','paired_governance'] if k in v}}
o['allocation_reopen']=[]
for ref in v['paired_governance'].values():
 p=Path(ref['path']);raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==ref['sha256'] and len(raw)<10000;o['allocation_reopen'].append({'path':str(p),'sha256':ref['sha256'],'value':json.loads(raw)})
for p in [R/'04_reports/canonical_delivery_notification_latest.json',D/'knowledge/runtime/observer-publication-state.json',D/'knowledge/runtime/observer-publication-pending.json']:
 if p.is_file() and p.stat().st_size<65536:
  raw=p.read_bytes();value=json.loads(raw);o.setdefault('readbacks',[]).append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'value':{k:x for k,x in value.items() if k not in ['target','message','send_stdout','send_stderr']}})
p=C/'cache/documents/doc_dccde9e8849e_20260914__GPT_TO_HERMES__Worker118独立验收与自动经济接续.txt';raw=p.read_bytes();o['w118_inbound_attachment']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'header':raw.decode().splitlines()[:8]}
o['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(o,ensure_ascii=False))
'''
if __name__=='__main__':
    x=c.run(CODE,40);save('pending-and-receiver.raw.json',x)
    print(json.dumps({'at':x['ended_at'],'candidate_metadata':x['candidate_metadata'],'current_program':x['current_program'],'allocation_reopen':x['allocation_reopen'],'readbacks':x.get('readbacks',[]),'w118_inbound_attachment':x['w118_inbound_attachment']},ensure_ascii=False))
