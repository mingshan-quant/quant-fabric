"""Authenticate maintenance custody and locate the strict numeric mismatch."""
import hashlib,json,sys
from pathlib import Path
from decimal import Decimal
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save
v=run(r'''
import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from normal_run_recovery_custody import recovered_sources
a,b,c=recovered_sources(Path('/opt/quant-fabric'),'economic-loop-c01-governed-r9-child-01-run-01-trial-001','85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1')
print(json.dumps({'capsule_sha256':hashlib.sha256(a).hexdigest(),'body':b,'index':c}))
''',40)
save('resume-governance-r9/native-export-recovery/authenticated-recovered.json',v)
sys.path.insert(0,str(X/'preimage/10_scripts'))
from qf_research_cashflow import _number,CashflowError
raw=(X/'received/stats.json').read_bytes();value=json.loads(raw,parse_float=Decimal)
bad=[]
def walk(x,path):
    if isinstance(x,dict):
        for k,val in x.items():walk(val,path+[k])
    elif isinstance(x,list):
        for i,val in enumerate(x):walk(val,path+[i])
    elif type(x) is int or isinstance(x,Decimal):
        try:_number(x,'export.number')
        except CashflowError as e:bad.append({'path':path,'value':str(x),'code':e.code})
walk(value,[])
out={'stats_sha256':hashlib.sha256(raw).hexdigest(),'authenticated_capsule_sha256':v['capsule_sha256'],'numeric_rejections':bad,'native_trade_count':len(next(iter(value['strategy'].values()))['trades'])}
save('resume-governance-r9/native-export-recovery/exact-parser-root.json',out)
print(json.dumps(out,indent=2))
