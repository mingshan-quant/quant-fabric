"""Read native session metadata and exact acceptance-reference bytes only."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric');H=R/'09_configs/hermes'
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'snapshot_checks':[]}
ap=R/'15_hub_acceptance/4126a33119cdbf8699ec38a9b9c961488da252014b182156750af43c492335c4.paired_readiness_acceptance.json'
a=json.loads(ap.read_bytes())
for name in ['p0_snapshot','p1_snapshot','p2_snapshot','manifest']:
 p=Path(a[name+'_path']);p.relative_to(R);assert not p.is_symlink()
 raw=p.read_bytes();actual=hashlib.sha256(raw).hexdigest()
 x['snapshot_checks'].append({'role':name,'path':str(p),'bytes':len(raw),'sha256':actual,'expected':a[name+'_sha256'],'match':actual==a[name+'_sha256']})
s=sqlite3.connect((H/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);s.execute('pragma query_only=on');s.execute('BEGIN')
x['latest_sessions']=[dict(zip(['id','source','started_at','ended_at','end_reason','message_count','tool_call_count','handoff_state','handoff_platform'],row)) for row in s.execute('select id,source,started_at,ended_at,end_reason,message_count,tool_call_count,handoff_state,handoff_platform from sessions order by started_at desc limit 8')]
head=s.execute('select max(id) from messages').fetchone()[0] or 0
terms=['QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1','QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913','live-preflight-20260913','620b42b9e73a15f4']
x['user_intake_matches']=[]
for row in s.execute('select id,session_id,role,timestamp,content from messages where id>? and role=? order by id',(max(0,head-4000),'user')):
 mid,sid,role,at,content=row;hits=[t for t in terms if t in (content or '')]
 if hits:x['user_intake_matches'].append({'message_id':mid,'session_id':sid,'role':role,'timestamp':at,'matching_identities':hits,'content_sha256':hashlib.sha256((content or '').encode()).hexdigest(),'content_not_exported':True})
x['native_query_scope']={'message_id_exclusive_lower':max(0,head-4000),'message_id_inclusive_upper':head,'role':'user','truncated':False,'limitation':'This state.db bounded query is not all possible Gateway history; no transcript bodies, tool arguments or protected outcomes exported.'}
s.close()
x['governance_entrypoint_candidates']=[p.name for p in (R/'10_scripts').iterdir() if p.is_file() and any(t in p.name for t in ('research_program','paired','allocation','reopen','grant'))]
print(json.dumps(x))
'''
if __name__=='__main__':
    result=run(CODE,45)
    save('governance/native-metadata.json',result)
    print(json.dumps(result))
