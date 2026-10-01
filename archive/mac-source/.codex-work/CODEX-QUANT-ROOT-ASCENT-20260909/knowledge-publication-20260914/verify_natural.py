"""Verify existing cron consumption; retain one hash-matched Hub-only source snapshot."""
import json
from context import B, REMOTE, run, save

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,os,stat
K=Path(K);D=K.parent;R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
sha=lambda raw:hashlib.sha256(raw).hexdigest()
pub=(D/'knowledge/publication.json').read_bytes();manifest=json.loads(pub)
raw=(D/'knowledge/latest_handoff.md').read_bytes()
assert sha(raw)==manifest['documents'][0]['sha256'],'PUBLICATION_PAIR_CHANGED'
header=raw.splitlines()[0].decode();assert header.startswith('<!-- quant-handoff ') and header.endswith(' -->')
meta=json.loads(header[len('<!-- quant-handoff '):-4])
assert meta['revision']==manifest['revision'] and meta['canonical'] is False
out.update(revision=meta['revision'],document_sha256=sha(raw),document_bytes=len(raw),manifest_sha256=sha(pub),
           source_generated_at=meta.get('source_generated_at'),published_by_builder=False)
if meta['revision']<=412 or 'program_state_provenance' not in meta:
 out['status']='WAIT_EXISTING_NATURAL_CONSUMER'
else:
 p=R/'14_ledgers/research_program_state.json'
 fd=os.open(str(p),os.O_RDONLY|os.O_NOFOLLOW)
 with os.fdopen(fd,'rb') as f:
  before=os.fstat(f.fileno());assert stat.S_ISREG(before.st_mode) and before.st_size<=16*1024*1024
  source=f.read(16*1024*1024+1);after=os.fstat(f.fileno())
 key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
 assert key(before)==key(after)==key(p.stat(follow_symlinks=False)),'SOURCE_CHANGED_DURING_CAPTURE'
 source_sha=sha(source);out['current_source_sha256']=source_sha
 if source_sha!=meta['program_state_provenance']['sha256']:
  out['status']='WAIT_EXACT_PUBLICATION_SOURCE_SNAPSHOT'
 else:
  target=K/'runtime'/('source-snapshot-'+source_sha+'.json')
  if target.exists():assert sha(target.read_bytes())==source_sha
  else:
   with target.open('xb') as f:f.write(source);f.flush();os.fsync(f.fileno())
   target.chmod(0o400)
  state=json.loads(source)
  log=R/'05_logs/cron/research_observer.log'
  with log.open('rb') as f:
   start=max(0,log.stat().st_size-262144);f.seek(start);tail=f.read()
  text=tail.decode(errors='replace');keytext='"knowledge_publication":';pos=text.rfind(keytext)
  helper,_=json.JSONDecoder().raw_decode(text[pos+len(keytext):].lstrip()) if pos>=0 else ({},0)
  out['natural_helper']={'log_path':str(log),'tail_start':start,'tail_sha256':sha(tail),'record':helper}
  out['source_custody']={'path':str(target),'sha256':source_sha,'bytes':len(source),
                        'generated_at':state.get('generated_at'),'scope':'HUB_ONLY_FULL_SOURCE_NOT_GOOGLE_PAYLOAD'}
  out['status']='NATURAL_PROJECTION_VERIFIED' if (helper.get('revision')==meta['revision'] and
    helper.get('sha256')==sha(raw) and helper.get('readback_verified') is True and helper.get('canonical') is False) else 'WAIT_MATCHED_NATURAL_HELPER_RECEIPT'
  out['economic_attempts_by_builder']=0
  out['scheduler_changed']=False
  out['source_body_exported']=False
assert (D/'knowledge/publication.json').read_bytes()==pub and (D/'knowledge/latest_handoff.md').read_bytes()==raw,'PAIR_CHANGED_DURING_CAPTURE'
print(json.dumps(out))
'''

if __name__=='__main__':
    obj=run('K='+repr(REMOTE)+'\n'+CODE)
    if obj['status']=='NATURAL_PROJECTION_VERIFIED':save('runtime/natural-proof.json',obj)
    print(json.dumps(obj,ensure_ascii=False))
