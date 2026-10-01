"""Read live/frozen identities and validate real input quality, never outcomes."""
from context import run, save, stage_files, B
import json

CODE = r'''
from pathlib import Path
import collections,datetime,hashlib,importlib.util,json,sys,time
R=Path('/opt/quant-fabric'); D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research-operating-20260913'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'no_economic_result_computed':True,'files':{}}
for p in [R/'10_scripts/qf_paired_calibration.py',R/'11_packages/local-worker-client_windows_v1/qf_paired_calibration.py',D/'frozen/sources/10_scripts/qf_paired_calibration.py',D/'frozen/sources/11_packages/local-worker-client_windows_v1/qf_paired_calibration.py']:
 raw=p.read_bytes(); lines=raw.decode().splitlines()
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'funding_parser_lines':[{'line':i+1,'text':line} for i,line in enumerate(lines) if 'rate_type' in line or 'rateType' in line or 'symbol fundingTime' in line]}
bundle=D/'paired/prepared/qf_research_artifact_ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131.json'
pins=D/'paired/prepared/task-bound-pins.json'
raw=bundle.read_bytes(); pin=json.loads(pins.read_bytes()); b=json.loads(raw)
assert hashlib.sha256(raw).hexdigest()==pin['bundle_sha256']=='ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131'
out['funding']=[{'pair':c['pair'],'rows':len(json.loads(c['artifact']['content'])),'row_keys':sorted(set(tuple(sorted(r)) for r in json.loads(c['artifact']['content']))),'rate_types':dict(collections.Counter(r.get('rateType','ABSENT') for r in json.loads(c['artifact']['content']))),'raw_sha256':c['artifact']['sha256']} for c in b['inputs'] if c['kind']=='funding']
sys.path.insert(0,str(R/'10_scripts'))
import qf_paired_calibration as q
out['loaded']={'path':q.__file__,'sha256':hashlib.sha256(Path(q.__file__).read_bytes()).hexdigest()}
try:
 result=q.validate_bundle(raw,pin,deadline_monotonic=time.monotonic()+30)
 out['quality']={'status':'PASS','events':result['events'],'no_economic_results_computed':result['no_economic_results_computed'],'file_integrity':result['file_integrity'],'provenance':result['provenance']}
except Exception as e:out['quality']={'status':'FAIL','error_type':type(e).__name__,'error':str(e)}
out['bundle_sha256']=hashlib.sha256(raw).hexdigest()
out['pins_sha256']=hashlib.sha256(pins.read_bytes()).hexdigest()
print(json.dumps(out))
'''
if __name__=='__main__':
 result=run(CODE,60)
 save('frozen-funding-fresh-proof.json',result)
 stage_files([B/'verify_frozen_input.py',B/'frozen-funding-fresh-proof.json'])
 print(json.dumps(result,ensure_ascii=False))
