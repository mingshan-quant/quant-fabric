"""Exact discovered user-side intake only; no model, transcript or tool replay."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save
CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric');H=R/'09_configs/hermes'
c=sqlite3.connect((H/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('pragma query_only=on')
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Exact previously discovered user intake records only. No reviewer/tool output or protected economic results.','messages':[]}
for row in c.execute('select id,session_id,role,timestamp,content,platform_message_id,active,compacted from messages where id in (92582,92626,92724,92726) order by id'):
 mid,sid,role,at,text,platform,active,compacted=row
 assert role=='user'
 x['messages'].append({'id':mid,'session_id':sid,'role':role,'timestamp':at,'sha256':hashlib.sha256((text or '').encode()).hexdigest(),'content_bytes':len((text or '').encode()),'content_exported':False,'platform_message_id_sha256':hashlib.sha256((platform or '').encode()).hexdigest() if platform else None,'active':active,'compacted':compacted})
sid='20260713_095816_b6be3838'
keys=['id','source','started_at','ended_at','end_reason','last_activity_at','handoff_state','handoff_platform','profile_name']
row=c.execute('select '+','.join(keys)+' from sessions where id=?',(sid,)).fetchone()
x['receiver_session']=dict(zip(keys,row)) if row else None
c.close()
print(json.dumps(x))
'''
if __name__=='__main__':
    result=run(CODE,30)
    save('governance/native-intake-refs.json',result)
    print(json.dumps(result,ensure_ascii=False))
