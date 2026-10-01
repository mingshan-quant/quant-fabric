"""Synthetic unit call of installed funding arithmetic, not an engine run."""
import ast
import hashlib
import json
import math
from pathlib import Path
import sys

import pandas as pd


def deny(event, args):
    if event in ('subprocess.Popen','os.system','socket.connect'):
        raise RuntimeError('forbidden_effect:'+event)
    if event == 'open' and isinstance(args[2],int) and args[2] & (1|2|64|512|1024):
        raise RuntimeError('writes_forbidden')


sys.addaudithook(deny)
source=Path('/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.8-20260902T001001+0800/freqtrade/exchange/exchange.py')
raw=source.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='7789f81eb7420bdfa8f3fe108f624351c04e34a53b007b0f2b6f0b4dc35a2d21'
tree=ast.parse(raw)
method=next(n for c in tree.body if isinstance(c,ast.ClassDef) and c.name=='Exchange' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='calculate_funding_fees')
namespace={'Timestamp':pd.Timestamp,'isnan':math.isnan}
module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),method],type_ignores=[])
exec(compile(ast.fix_missing_locations(module),str(source),'exec'),namespace)
fn=namespace['calculate_funding_fees']
base=pd.Timestamp('2020-01-01T00:00:00Z')
df=pd.DataFrame({'date':[base+pd.Timedelta(hours=h) for h in (-1,0,1,2)],'open_fund':[1.,.01,.02,1.],'open_mark':[100.]*4})
out={'scope':'synthetic arithmetic unit only; no economic task or actual market values','source_sha256':hashlib.sha256(raw).hexdigest(),'cases':[]}
for label,opened,short,expected in [('long_both_boundaries',base,False,-6.),('short_both_boundaries',base,True,6.),('one_microsecond_after_open',base+pd.Timedelta(microseconds=1),False,-4.)]:
 value=fn(None,df,2.,short,opened,base+pd.Timedelta(hours=1))
 assert abs(value-expected)<1e-12
 out['cases'].append({'id':label,'actual':value,'expected':expected,'pass':True})
out['boundary']='open_inclusive_close_inclusive; successive isolated positions can both include a shared settlement timestamp'
out['network_calls']=0;out['engine_runs']=0;out['model_calls']=0
print(json.dumps(out,indent=2))
