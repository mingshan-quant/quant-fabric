"""Public compiler grammar, mechanism identities, and cost-input binding metadata."""
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B))
from run_challenge import SSH,PY,VERIFY

CODE=VERIFY+r'''
import datetime,hashlib,json,pathlib,sqlite3
R=pathlib.Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in ('10_scripts/research_opportunity_compiler.py','09_configs/hermes/scripts/dispatch_cross_asset_blind_hypothesis_v3_20260912.py'):
 p=R/rel;b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
for name,keys in [
 ('research_opportunity_compiler_state.json',('status','reason','generated_at','policy','asset_input_diagnostics','external_blockers','independence_governance','sealed_oos_read','discovery_surface')),
 ('research_artifact_publication_state.json',('bindings','decisions','generated_at','canonical_owner')),
 ('research_identity_v7_state.json',('generated_at','rows'))]:
 p=R/'14_ledgers'/name;b=p.read_bytes();state=json.loads(b)
 if name=='research_identity_v7_state.json':
  state['rows']=[{k:r.get(k) for k in ('task_id','mechanism_lineage_id','economic_mechanism','mechanism_family','experiment_id','experiment_type','experiment_kind','research_semantic_sha256','research_identity','parameter_set','data_fingerprint','validation_window_id')} for r in state.get('rows',[]) if isinstance(r,dict)]
 out[name]={'sha256':hashlib.sha256(b).hexdigest(),'public_projection':{k:state.get(k) for k in keys}}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
out['head_commit']=c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
out['recent_authority_command_counts']=[{'type':r[0],'count':r[1]} for r in c.execute("SELECT command_type,COUNT(*) FROM commands WHERE command_type LIKE '%budget%' OR command_type LIKE '%allocation%' OR command_type LIKE '%grant%' OR command_type LIKE '%approval%' GROUP BY command_type")]
c.close();print(json.dumps(out,ensure_ascii=False))
'''

def main():
    r=subprocess.run(SSH+[PY+' -B -'],input=CODE,text=True,capture_output=True,check=True,timeout=45)
    data=json.loads(r.stdout)
    with (B/'grammar-readback.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    for rel,v in data['files'].items():
        p=B/'snapshot'/rel;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('x') as f:f.write(v['text'])
    print(json.dumps({k:data[k] for k in ('at','head_commit','recent_authority_command_counts')},indent=2))

if __name__=='__main__':main()
