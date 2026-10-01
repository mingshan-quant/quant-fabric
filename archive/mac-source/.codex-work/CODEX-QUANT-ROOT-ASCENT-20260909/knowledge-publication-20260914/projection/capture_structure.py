"""Read-only structural bound check; no source values or outcomes returned."""
from capture_consumers import c,HERE
import json
CODE=r'''
from pathlib import Path
import datetime,hashlib,json,os,time
p=Path('/opt/quant-fabric/14_ledgers/research_program_state.json');s=p.stat()
assert s.st_size<=16*1024*1024
raw=p.read_bytes();v=json.loads(raw);count=0;depth=0;stack=[iter((v,))];start=time.monotonic()
while stack:
 x=next(stack[-1],...)
 if x is ...:stack.pop();continue
 count+=1;depth=max(depth,len(stack))
 if isinstance(x,dict):stack.append(iter(x.values()))
 elif isinstance(x,list):stack.append(iter(x))
 assert count<=1000000 and depth<=64
a=p.stat()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'nodes':count,'max_depth':depth,'structural_scan_seconds':time.monotonic()-start,'stable':(s.st_ino,s.st_size,s.st_mtime_ns)==(a.st_ino,a.st_size,a.st_mtime_ns),'Hub_writes':0,'outcome_values_returned':False}))
'''
if __name__=='__main__':
 result=c.run(CODE,30)
 with (HERE/'current-structure.json').open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result))
