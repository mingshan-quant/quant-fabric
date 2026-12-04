import json,os,resource,socket,threading,time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from executor import r308_old as old
from executor import account_native_ordinary as new
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
listener=socket.socket();listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);listener.bind(('127.0.0.1',0));listener.listen(8);port=listener.getsockname()[1];stop=threading.Event();conns=[]
def accept():
 while not stop.is_set():
  try:listener.settimeout(.1);client,_=listener.accept();conns.append(client)
  except socket.timeout:continue
  except OSError:break
thread=threading.Thread(target=accept,daemon=True);thread.start()
def lookup(*a,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for name,mod in [('A',old),('C',new)]:
  root=Path(tmp,name).resolve();root.mkdir();b=mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root));before=time.monotonic()
  with patch.object(mod,'_HISTORY_RESOLVER',mod._HistoryResolver(lookup=lookup)):b.collect(B)
  out[name]={'seconds':time.monotonic()-before,'state':b.status(),'claims':len(list(root.glob('closed_history_attempt_*.json'))),'marker':(root/'closed_history_uncertain.json').exists()}
  if name=='A':assert out[name]['marker'] and out[name]['state']['state']=='UNKNOWN_PENDING'
  else:assert not out[name]['marker'] and out[name]['claims']==0 and out[name]['seconds']<3
stop.set();listener.close();thread.join();[c.close() for c in conns]
print(json.dumps({'cases':out,'accepted_connections':len(conns),'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
