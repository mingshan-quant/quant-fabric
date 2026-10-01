"""Capture the two size-verified pre-execution Owner-side request records."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import run,save
CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3
p=Path('/opt/quant-fabric/09_configs/hermes/state.db')
c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('pragma query_only=on')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'database':str(p),'scope':'Only exact two previously observed pre-execution user requests; not review/tool/economic outcome transcript','records':[]}
for row in c.execute('select id,session_id,role,timestamp,content from messages where id in (92582,92626) order by id'):
 mid,sid,role,at,content=row;assert role=='user' and len(content.encode())<4096
 out['records'].append({'message_id':mid,'session_id':sid,'role':role,'timestamp':at,'bytes':len(content.encode()),'sha256':hashlib.sha256(content.encode()).hexdigest(),'text':content})
c.close();print(json.dumps(out))
'''
if __name__=='__main__':
    x=run(CODE,25);save('governance/owner-intake-originals.json',x);print(json.dumps(x,ensure_ascii=False))
