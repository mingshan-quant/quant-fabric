"""Recompute only the pure native body guard; never send, render or rewrite a report."""
import hashlib
import json
from inspect_natural_delivery import B, c

CODE=r'''
import ast,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');folder=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
source=(R/'10_scripts/operating_report.py').read_bytes();raw=(folder/'revisions/0001.md').read_bytes()
node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='_single_body_guard')
namespace={'_sha':lambda x:hashlib.sha256(x).hexdigest(),'UNKNOWN':'UNKNOWN'}
exec(compile(ast.Module(body=[node],type_ignores=[]),'<pure-body-guard>','exec'),namespace)
try:
 result=namespace['_single_body_guard'](raw,raw.decode().strip(),None);error=None
except ValueError as exc:result=None;error=str(exc)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'network_sends':0,
 'report_id':folder.name,'source_sha256':hashlib.sha256(source).hexdigest(),
 'body_sha256':hashlib.sha256(raw).hexdigest(),'body_bytes':len(raw),'body_characters':len(raw.decode()),
 'stripped_characters':len(raw.decode().strip()),'highest_permitted_cap':4000,
 'isolated_guard_error':error,'isolated_guard_result':result,
 'delivery_artifacts':{n:(folder/n).exists() for n in ('delivery.json','delivery_message.md','provider-response.json','delivery_preflight.json')},
 'historical_exact_exception_recorded':False,
 'conclusion':'NATURAL_JOB_FAILED_WITHOUT_DELIVERY_PROOF; BODY_CAP_REPRODUCED_READ_ONLY' if error else 'BODY_CAP_NOT_REPRODUCED'}
print(json.dumps(out))
'''
if __name__=='__main__':
    result=c.run(CODE,60)
    raw=(json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode()
    path=B/'body-limit-proof.json'
    with path.open('xb') as f:f.write(raw)
    print(json.dumps({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),**result}))
