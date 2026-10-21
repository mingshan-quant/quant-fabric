"""Source-only Root control driver; default read-only preflight, one backend."""
from pathlib import Path
import argparse,datetime,hashlib,json,re,shlex,subprocess
HERE=Path(__file__).resolve().parent
PY='/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
def pin(b):return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def main():
 p=argparse.ArgumentParser();p.add_argument('--operation',choices=['preflight','apply'],default='preflight');p.add_argument('--backend',choices=['tls'],required=True);p.add_argument('--source-sha256',required=True);p.add_argument('--guard-sha256',required=True);a=p.parse_args()
 assert all(re.fullmatch('[0-9a-f]{64}',v)for v in [a.source_sha256,a.guard_sha256])
 source=(HERE/'root_original_TLS_only_rollout.Source.py').read_bytes();payload=(HERE/'FIXED_TLS_ONLY_STARTUP_PAYLOAD.tgz').read_bytes();guardraw=(HERE/'LOCAL_FINAL_PAYLOAD_FULL_GUARD.json').read_bytes();g=json.loads(guardraw)
 assert pin(source)['sha256']==a.source_sha256 and pin(guardraw)['sha256']==a.guard_sha256 and pin(payload)==g['archive']and 0<len(payload)<=65536
 assert g['all_members_complete_original_secret_UTF8_JSON_guard']is True and g['secret_pattern_findings']==0
 out=HERE/('Root-'+a.operation+'-'+a.backend+'-once');out.mkdir(mode=0o700)
 intent={'schema':'qf.Root-fixed-one-backend-original-API-control.v1','utc':now(),'operation':a.operation,'backend':a.backend,'source':pin(source),'payload':pin(payload),'guard':pin(guardraw),'automatic_retry':False,'positive_worker_route_proof_not_evaluated_by_this_driver':True}
 (out/'INTENT.json').write_text(json.dumps(intent,indent=2)+'\n');code=None;error=None
 cmd=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','ClearAllForwardings=yes','-o','ForwardAgent=no','-o','ControlMaster=no','-o','ControlPath=none','-o','ConnectTimeout=10','-p','443','cloud-hub-01',shlex.join([PY,'-I','-B','-S','-c',source.decode(),a.operation,a.backend])]
 try:
  with(out/'stdout').open('xb')as so,(out/'stderr').open('xb')as se:code=subprocess.run(cmd,input=payload,stdout=so,stderr=se,timeout=55).returncode
 except Exception as exc:error=type(exc).__name__
 files={n:pin((out/n).read_bytes())for n in ['stdout','stderr']};result=dict(intent,completed_utc=now(),exit=code,error=error,files=files,streams_within16384=all(x['bytes']<=16384 for x in files.values()))
 (out/'EXIT.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result));raise SystemExit(code if code is not None else 125)
if __name__=='__main__':main()
