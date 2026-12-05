from pathlib import Path
import json,hashlib
p=Path('/opt/quant-fabric/09_configs/research_executor_v1/native_live_runtime.json')
b=p.read_bytes(); j=json.loads(b)
print('config_sha256',hashlib.sha256(b).hexdigest())
def scan(x,path=''):
 if isinstance(x,dict):
  for k,v in x.items():
   q=path+'/'+k
   if k in ('ohlcv_params','paginate','_ft_has_params','exchange_name'):
    if k=='paginate': print(q, v if type(v) is bool else 'nonboolean')
    elif isinstance(v,dict): print(q,'keys',sorted(v.keys()))
    elif k=='exchange_name': print(q,v)
   scan(v,q)
 elif isinstance(x,list):
  for v in x:scan(v,path+'/*')
scan(j)
