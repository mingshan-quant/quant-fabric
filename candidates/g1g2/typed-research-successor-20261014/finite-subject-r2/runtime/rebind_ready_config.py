"""Exact one-field rebind of Main's actually prepared READY config; no activation.

Consumes the original1482-byte prepared candidate, never a current09 config.
All actual HOME/python/bootstrap/source/owner/script bindings stay byte-semantic
identical. The output is a new immutable candidate under04_reports, not authority.
"""
import argparse, hashlib, json, os, stat
from datetime import datetime,timezone
from pathlib import Path
BASE_SHA='5ba82f08e8b6f55f7bed90c06fe7a2fef47fc0ab454568370d615001a5de78e5'
BASE_SIZE=1482
OLD_REQUEST='0cf52e1fd8621c74a044dd3e96976db57ecc87945a0fcfca904f7d8133ea1782'
FIELDS={'schema_version','mission','home','script_sha256','owner_source','bootstrap','source_scope','owner_scope','python','request','wait_seconds'}
REFS_SHA='698a1fec1f1e4b691afff667c7330123bd37d7b932ee480686f59a366aaaa391'
PIN_READY='07bb6ca3520fab0d177f1e553bddd55e67ae014a5b71577a300add9b04022597'
PREFIX='04_reports/finite-research187-20261014-r2'
def need(ok,code):
 if not ok:raise ValueError('ready_rebind:'+code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encode(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def read(p,limit):
 p=Path(p).absolute();s=p.lstat()
 need(p.resolve(strict=True)==p and stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=limit,'physical_regular_bound')
 shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(s),'open_changed');raw=f.read(limit+1)
  need(len(raw)==s.st_size and shape(os.fstat(f.fileno()))==shape(s),'read_changed')
 need(shape(p.lstat())==shape(s),'path_changed');return raw
def rebind(raw,refs,scope,now):
 need(len(raw)==BASE_SIZE and sha(raw)==BASE_SHA,'actual_prepared_config_identity')
 cfg=json.loads(raw)
 need(type(cfg) is dict and set(cfg)==FIELDS and cfg['schema_version']=='hermes_no_agent_ready_exec_v2_isolated_sources','original_config_shape')
 need(cfg['mission']=='CODEX-QUANT-ROOT-ASCENT-20260909' and cfg['script_sha256']==PIN_READY and cfg['request']['sha256']==OLD_REQUEST,'old_source_binding')
 need(type(cfg['wait_seconds']) is int and 1<=cfg['wait_seconds']<=120,'original_wait_bound')
 need(refs['request']['path']==PREFIX+'/native-intake-request.json' and len(refs['request']['sha256'])==64,'new_request_ref')
 start=datetime.fromisoformat(scope['not_before']);end=datetime.fromisoformat(scope['expires_at'])
 need(start<=now<end,'new_scope_window')
 result=dict(cfg,request=refs['request'])
 need({k:v for k,v in cfg.items() if k!='request'}=={k:v for k,v in result.items() if k!='request'},'unrelated_field_changed')
 return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--prepared-config',type=Path,required=True);p.add_argument('--subject-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 root=a.subject_root.absolute();need(root.resolve(strict=True)==root,'root_physical')
 refs_raw=read(Path(__file__).resolve().parents[1]/'metadata/FINAL_INTAKE_INPUT_REFS.json',32768);need(sha(refs_raw)==REFS_SHA,'fixed_subject_refs_changed');refs=json.loads(refs_raw)
 mraw=read(root/refs['manifest']['path'],1048576);need(sha(mraw)==refs['manifest']['sha256'],'manifest_changed');scope=json.loads(mraw)['deterministic_issuer_delegation']
 rraw=read(root/refs['request']['path'],1048576);need(sha(rraw)==refs['request']['sha256'],'request_changed')
 req=json.loads(rraw);need(req=={'schema_version':'hermes_zero_model_delegation_request_v2',**{k:refs[k] for k in ('manifest','p0','p1','p2','criteria','judge_runtime_attestation','scope_before_sha256')}},'six_inputs_request_changed')
 result=rebind(read(a.prepared_config,16384),refs,scope,datetime.now(timezone.utc));raw=encode(result)
 target=a.output.absolute();need(target==root/PREFIX/'READY_CONFIG_CANDIDATE.json' and target.resolve()==target,'candidate_output_scope')
 fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 print(json.dumps({'status':'CONFIG_PREPARED_NOT_ACTIVATED','path':str(target),'bytes':len(raw),'sha256':sha(raw),'actual_base_sha256':BASE_SHA,'changed_fields':['request'],'native_authority':False,'config09_written':False,'activation':False}))
if __name__=='__main__':main()
