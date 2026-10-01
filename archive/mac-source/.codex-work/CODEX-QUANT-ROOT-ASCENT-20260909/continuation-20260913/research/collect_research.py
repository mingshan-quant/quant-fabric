"""Read-only custody for bounded Builder challenge; never execute producer refresh."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent.parent / 'integrated-20260912'))
from context import SSH, PY

REMOTE = r'''
import datetime,hashlib,json,pathlib,socket,sqlite3,urllib.request
R=pathlib.Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
identity={'hostname':socket.gethostname()}
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip();assert identity[k]==v
assert identity['hostname']=='cloud-hub-01'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':identity,'files':{},'read_only':True}
paths=['10_scripts/'+n for n in ('blind_hypothesis_admission.py','v81_information_gain_controller.py','safe_task_ingestion.py','observer_candidate_bridge.py','jsonl_safe_reader.py','worker_dispatch_gate.py','research_program_controller.py','research_identity_v7.py','research_trial_ledger.py')]
paths += ['11_packages/local-worker-client_windows_v1/'+n for n in ('local_worker_client.py','deepseek_harness_canary.py')]
paths += ['09_configs/research_programs_v1.json','11_packages/research_programs/carry-cashflow-development-20260909-v10/program.json','14_ledgers/usdm_microstructure_1h_state.json','04_reports/integrated_ascent_accept_capacity_20260912_R1.json']
paths += [str((D/'integrated-20260912/frozen'/n).relative_to(R)) for n in ('ACCEPTANCE.md','DELIVERY.md','delivery.json','budget-candidate.json','registry-discovery-receipt.json')]
for rel in paths:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
p=R/'14_ledgers/v81_information_gain_state.json';b=p.read_bytes();s=json.loads(b)
public={k:s.get(k) for k in ('phase','candidate_id','economic_candidate_id','family_id','pending_candidate','pending_candidate_sha256','source_artifact_sha256','validation_escrow_sha256','active_operator_ids','next_reopen_at','orthogonal_frontier','updated_at')}
public['observed_family_operator_ids']=[t.get('operator_id') for t in s.get('family_trials',[])]
public['metadata']={k:s.get('metadata',{}).get(k) for k in ('dataset_sha256','latest_timestamp_ms','validation_cutoff_timestamp_ms','event_counts','visible_prompt_event_counts','data_time_policy','dataset_records_read','dataset_parse_errors','excluded_hours','duplicate_rows_removed')}
out['public_precommit']={'path':str(p),'source_file_sha256':hashlib.sha256(b).hexdigest(),'projection':public,'excluded_fields':['family_trial_outcomes','fast_screen','escrow_records','worker_evidence']}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['schema']={r[0]:[x[1] for x in c.execute('PRAGMA table_info('+r[0]+')')] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'") if r[0].replace('_','').isalnum()}
out['head_commit']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['ledger_paths']=[r[0] for r in c.execute('SELECT DISTINCT ledger_path FROM outbox')]
out['recent_research_tasks']=[{'commit':r[0],'sha256':r[1],'data':json.loads(r[2])} for r in c.execute("SELECT commit_seq,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND (json_extract(payload_json,'$.type') LIKE '%research%' OR json_extract(payload_json,'$.task_type') LIKE '%blind%' OR json_extract(payload_json,'$.task_id') LIKE '%carry%' OR json_extract(payload_json,'$.task_id') LIKE '%cross-asset%') ORDER BY commit_seq DESC LIMIT 25",(str(R/'14_ledgers/tasks.jsonl'),))]
c.close()
print(json.dumps(out,ensure_ascii=False))
'''

def main():
    result = subprocess.run(SSH + [PY + ' -B -'], input=REMOTE, text=True,
                            capture_output=True, check=True, timeout=60)
    data = json.loads(result.stdout)
    with (B / 'readback-initial.json').open('x') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for rel, entry in data['files'].items():
        if entry.get('missing'):
            continue
        target = B / 'snapshot' / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('x') as f:
            f.write(entry['text'])
        assert hashlib.sha256(target.read_bytes()).hexdigest() == entry['sha256']
    print(json.dumps({k: data[k] for k in ('at','identity','schema','head_commit','ledger_paths')}, indent=2))

if __name__ == '__main__':
    main()
