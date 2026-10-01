#!/usr/bin/env python3
"""Read source/config identity only; no outcome reads, writes or dispatch on Hub."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REMOTE = r'''
import hashlib, json, pathlib, socket, sys
from datetime import datetime, timezone
sys.dont_write_bytecode = True
assert socket.gethostname() == "cloud-hub-01"
root = pathlib.Path("/opt/quant-fabric")
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
registry_path = root / "09_configs/research_programs_v1.json"
registry = json.loads(registry_path.read_text())
active = [r for r in registry["programs"] if r.get("enabled")]
assert len(active) == 1
reference = active[0]
program_path = (root / reference["path"]).resolve()
assert program_path == root / "11_packages/research_programs/carry-cashflow-development-20260909-v4/program.json"
assert sha(program_path) == reference["sha256"] == "4356e6db9d3c04061bcf29375818f636e2162ba64673e6447484fa55340d0444"
program = json.loads(program_path.read_text())
allowed = set("candidate_stage research_only live_forbidden deploy_forbidden dry_run_forbidden task_family candidate_id pair timeframe timerange fee slippage_assumption stake_amount max_open_trades require_trade_cashflows cashflow_evidence_contract evidence_authority_class success_gates strategy_class required_market_inputs informative_pairs feature_sidecars".split())
tasks = []
for trial in program["trials"]:
    p = (root / trial["task_payload_path"]).resolve()
    assert str(p).startswith(str(program_path.parent) + "/")
    assert sha(p) == trial["task_payload_sha256"]
    task = json.loads(p.read_text())
    tasks.append({"trial_id":trial["trial_id"],"path":str(p),"sha256":sha(p),
        "task_id":task["task_id"],"task_type":task["task_type"],
        "params":{k:v for k,v in task["params"].items() if k in allowed},
        "required_capabilities":task.get("required_capabilities")})
sources = [{"path":str(root/"10_scripts"/n),"sha256":sha(root/"10_scripts"/n)} for n in
           ("research_program_controller.py","evidence_index_bnb_min_backtest_absorber.py")]
print(json.dumps({"snapshot_at":datetime.now(timezone.utc).isoformat(),"sources":sources,
    "registry_sha256":sha(registry_path),"program_path":str(program_path),"program_sha256":sha(program_path),
    "program_id":program["program_id"],"sample_class":program["sample_class"],"tasks":tasks,
    "outcomes_read":False,"remote_writes":False},sort_keys=True,indent=2))
'''
result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-i",
    str(Path.home()/".ssh/aliyun_cloud_hub_01"), "root@47.239.19.85", "python3", "-B", "-"],
    input=REMOTE, text=True, capture_output=True)
if result.returncode:
    raise SystemExit(result.stderr)
data = json.loads(result.stdout)
(HERE / "deployed_contract.json").write_text(json.dumps(data, indent=2) + "\n")
print(json.dumps({k:v for k,v in data.items() if k != "tasks"}, indent=2))
