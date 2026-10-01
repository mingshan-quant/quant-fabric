"""Bounded read-only Hermes receipt lookup. No dispatch, approval or Hub writes."""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE = r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');C=R/'09_configs/hermes'
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
conn=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5)
conn.execute('PRAGMA query_only=ON')
stop=time.monotonic()+20
conn.set_progress_handler(lambda: int(time.monotonic()>stop),10000)
conn.execute('BEGIN')
out['session_schema']=[r[1] for r in conn.execute('pragma table_info(sessions)')]
head=conn.execute('select max(id) from messages').fetchone()[0]
out['scope']={'head':head,'exclusive_lower':max(0,head-4000),'roles':['user','assistant'],'read_only':True}
terms=['QF-20260914-W117-ACCEPT-ECONOMIC-CONTINUITY-R1','QF-20260913-PAIRED-LIVE-PREFLIGHT-CLOSURE-R1','d148d520','LIVE-PREFLIGHT-KNOWLEDGE-APPENDIX','SOP-2.13','SOP2.13','PRIVATE-DOWNLOAD','paired_live_preflight_acceptance','live_preflight_knowledge_appendix_acceptance']
out['matches']=[]
for mid,sid,role,ts,content,calls in conn.execute('select id,session_id,role,timestamp,content,tool_calls from messages where id>? and role in (?,?) order by id',(max(0,head-4000),'user','assistant')):
 text=(content or '')+'\n'+(calls or '')
 hits=[t for t in terms if t in text]
 if hits:
  out['matches'].append({'id':mid,'session_id':sid,'role':role,'timestamp':ts,'terms':hits,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest(),'content_bytes':len((content or '').encode()),'tool_calls_sha256':hashlib.sha256((calls or '').encode()).hexdigest()})
assert len(out['matches'])<160
conn.close()
p=R/'14_ledgers/canonical_delivery_registry_state.json';raw=p.read_bytes();reg=json.loads(raw)
out['registry']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'records':[x for x in reg['deliveries'] if x.get('delivery_id') in ['QF-20260913-PAIRED-LIVE-PREFLIGHT-CLOSURE-R1','QF-20260913-LIVE-PREFLIGHT-KNOWLEDGE-APPENDIX']]}
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 50)
    save('governance-sidecar/native-receipt-discovery.json', result)
    print(json.dumps(result, ensure_ascii=False))
