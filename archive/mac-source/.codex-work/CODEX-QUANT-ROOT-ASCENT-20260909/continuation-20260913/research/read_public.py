"""Feature-only public readpath and scoped authority inventory, without outcomes."""
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent.parent/'integrated-20260912'))
from context import SSH,PY

REMOTE=r'''
import datetime,hashlib,json,pathlib,socket,sqlite3,sys,urllib.request
R=pathlib.Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
identity={'hostname':socket.gethostname()}
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip();assert identity[k]==v
assert identity['hostname']=='cloud-hub-01'
sys.path.insert(0,str(R/'10_scripts'))
import v81_information_gain_controller as p
# load_panel computes only contemporaneous/lagged returns. Never call
# build_precommit, refresh, fast_screen, find_evidence, or an outcome consumer.
panel=p.load_panel();events=[]
for index in range(p.ROLLING_WINDOW,len(panel)):
 row=panel[index];window=panel[index-p.ROLLING_WINDOW:index+1]
 if any(b['timestamp_ms']-a['timestamp_ms']!=p.HOUR_MS for a,b in zip(window,window[1:])):continue
 z={pair:{name:p.zscore([r['assets'][pair][name] for r in window[:-1]],row['assets'][pair][name]) for name in ('basis_rate','taker_log_ratio','oi_change','price_return')} for pair in p.PAIRS}
 if any(v is None for a in z.values() for v in a.values()):continue
 residual={name:z[p.PAIRS[0]][name]-p.mean([z[pair][name] for pair in p.PAIRS[1:]]) for name in z[p.PAIRS[0]]}
 ops=[]
 if abs(residual['basis_rate'])>=1.25:ops.append('cross_asset_basis_crowding')
 if abs(residual['taker_log_ratio'])>=1.25 and residual['taker_log_ratio']*residual['oi_change']>0:ops.append('cross_asset_flow_crowding')
 if residual['oi_change']<=-1.25 and abs(residual['price_return'])>=0.75:ops.append('cross_asset_deleveraging')
 if not ops:continue
 sign=1 if (residual['price_return'] if 'cross_asset_deleveraging' in ops else residual['taker_log_ratio'] if 'cross_asset_flow_crowding' in ops else residual['basis_rate'])>=0 else -1
 events.append({'timestamp_ms':row['timestamp_ms'],'operator_candidates':ops,'event_sign':sign,'relative_basis_z':round(residual['basis_rate'],6),'relative_taker_flow_z':round(residual['taker_log_ratio'],6),'relative_oi_change_z':round(residual['oi_change'],6),'lagged_relative_return_z':round(residual['price_return'],6)})
visible=events[-96:]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':identity,'read_only':True,'outcomes_read':False,'reader':str(p.__file__),'reader_sha256':hashlib.sha256(pathlib.Path(p.__file__).read_bytes()).hexdigest(),'diagnostics':p.DATASET_READ_DIAGNOSTICS,'panel_count':len(panel),'first_panel_ms':panel[0]['timestamp_ms'],'last_panel_ms':panel[-1]['timestamp_ms'],'feature_event_count':len(events),'feature_rows':visible,'visible_summary':p.compact_visible_summary(visible),'all_feature_operator_counts':{op:sum(op in e['operator_candidates'] for e in events) for op in p.operator_ids()}}
files={}
def get(rel):
 q=R/rel;b=q.read_bytes();files[rel]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()};return json.loads(b) if q.suffix=='.json' else None
reg=get('09_configs/research_programs_v1.json')
for entry in reg['programs']:
 program=get(entry['path'])
 if program.get('owner_allocation',{}).get('source'):get(program['owner_allocation']['source'])
get(str((D/'research/calendar-control-20260911/settlement.json').relative_to(R)))
get(str((D/'MISSION.md').relative_to(R)))
for name in ('v8_canonical_kernel.py','research_identity_v7.py'):
 get('10_scripts/'+name)
state=json.loads((R/'14_ledgers/research_program_state.json').read_bytes())
out['research_state_public']={'generated_at':state.get('generated_at'),'programs':[{k:item.get(k) for k in ('program_id','status','reason','selection','expires_at','budget','program_sha256')} for item in state.get('programs',[])]}
out['public_identity_state_keys']=list(json.loads((R/'14_ledgers/research_identity_v7_state.json').read_bytes()))
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['head_commit']=c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
out['command_types']=[{'type':r[0],'count':r[1]} for r in c.execute('SELECT command_type,COUNT(*) FROM commands GROUP BY command_type')]
out['authority_commands']=[{'command_type':r[0],'command_id':r[1],'sha256':r[2],'data':json.loads(r[3]),'created_at':r[4]} for r in c.execute("SELECT command_type,command_id,payload_sha256,payload_json,created_at FROM commands WHERE command_type LIKE '%budget%' OR command_type LIKE '%allocation%' OR command_type LIKE '%owner%' OR command_type LIKE '%grant%' OR command_type LIKE '%approval%' ORDER BY created_at DESC")]
out['program_tasks']={}
for entry in reg['programs']:
 pid=json.loads(files[entry['path']]['text'])['program_id']
 out['program_tasks'][pid]=[{'commit':r[0],'sha256':r[1],'data':json.loads(r[2])} for r in c.execute("SELECT commit_seq,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND (json_extract(payload_json,'$.params.program_id')=? OR json_extract(payload_json,'$.params.research_program_id')=?) ORDER BY commit_seq DESC",(str(R/'14_ledgers/tasks.jsonl'),pid,pid))]
c.close();out['files']=files
print(json.dumps(out,ensure_ascii=False))
'''

def main():
    r=subprocess.run(SSH+[PY+' -B -'],input=REMOTE,text=True,capture_output=True,timeout=75)
    if r.returncode:
        print(r.stderr);r.check_returncode()
    data=json.loads(r.stdout)
    with (B/'public-data-authority.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    for rel,entry in data['files'].items():
        p=B/'snapshot'/rel
        if p.exists():
            assert p.read_text()==entry['text']
        else:
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('x') as f:f.write(entry['text'])
    print(json.dumps({k:data[k] for k in ('at','panel_count','first_panel_ms','last_panel_ms','feature_event_count','all_feature_operator_counts','research_state_public','head_commit','authority_commands','public_identity_state_keys')},indent=2))

if __name__=='__main__':main()
