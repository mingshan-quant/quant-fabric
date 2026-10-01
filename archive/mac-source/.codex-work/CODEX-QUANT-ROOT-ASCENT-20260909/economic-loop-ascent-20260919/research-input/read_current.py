"""Builder-only bounded reads through the batch's guarded Hub transport."""
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", HERE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import datetime, hashlib, json, sqlite3
from pathlib import Path
R = Path('/opt/quant-fabric')
paths = [
 '10_scripts/research_program_controller.py',
 '10_scripts/research_program_recovery.py',
 '10_scripts/research_identity_v7.py',
 '10_scripts/research_data_time_contract.py',
 '10_scripts/paired_research_contract.py',
 '10_scripts/paired_program_runtime.py',
 '10_scripts/qf_paired_calibration.py',
 '10_scripts/strategy_research_frontend.py',
 '10_scripts/research_opportunity_compiler.py',
 '10_scripts/strategy_family_candidate_engine.py',
 '10_scripts/strategy_family_proposer.py',
 '11_packages/local-worker-client_windows_v1/local_worker_client.py',
 '11_packages/local-worker-client_windows_v1/qf_paired_worker.py',
 '11_packages/local-worker-client_windows_v1/qf_research_cashflow.py',
 '11_packages/local-worker-client_windows_v1/qf_research_artifact_transport.py',
 '09_configs/research_programs_v1.json',
 '09_configs/research_artifact_bindings_v1.json',
 '14_ledgers/research_trial_ledger_state.json',
 '14_ledgers/research_lifecycle_truth_state.json',
 '14_ledgers/strategy_research_frontend_state.json',
 '14_ledgers/strategy_hypothesis_supply_state.json',
]
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': {}}
for rel in paths:
 p = R / rel
 assert p.stat().st_size <= 700000
 raw = p.read_bytes()
 out['files'][rel] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw), 'text': raw.decode()}
n = json.loads((R/'14_ledgers/latest_node_state.json').read_text()).get('workers',{}).get('local-01',{})
out['worker'] = {k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','capabilities','runtime_instance_id')}
c = sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
out['tables'] = c.execute("SELECT name,sql FROM sqlite_master WHERE type='table'").fetchall()
out['canonical_head'] = c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['latest_task_events'] = [json.loads(v) for (v,) in c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 22',(str(R/'14_ledgers/tasks.jsonl'),))]
c.close()
print(json.dumps(out))
'''

if __name__ == "__main__":
    result = context.run(CODE)
    (HERE / "current-read.json").write_text(json.dumps(result, indent=2) + "\n")
    for name, item in result["files"].items():
        target = HERE / "snapshot" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["text"])
    print(json.dumps({k:v for k,v in result.items() if k != "files"}, indent=2))
