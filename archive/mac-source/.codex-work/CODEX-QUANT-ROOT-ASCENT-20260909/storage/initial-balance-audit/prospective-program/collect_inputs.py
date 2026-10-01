"""Read only exact frozen public inputs and source; write only this review root."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
SOURCES = (
    "candidate/research_program_controller.py",
    "candidate/development_economic_interpretation.py",
    "research/FundingCarryTemplate.py",
    "research/build_frozen_program.py",
    "worker-v107/runtime-binding/HANDOFF.md",
)
REMOTE = r'''
import hashlib, json, socket, urllib.request
from pathlib import Path
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
identity = {'hostname': socket.gethostname()}
for key in ('region-id', 'instance-id', 'eipv4'):
    with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=5) as r:
        identity[key] = r.read(256).decode().strip()
assert identity == {'hostname':'cloud-hub-01', 'region-id':'cn-hongkong',
    'instance-id':'i-j6c5p1lit9c8w4oq4wlr', 'eipv4':'47.239.19.85'}
root = Path('/opt/quant-fabric')
base = root / '11_packages/research_programs/carry-cashflow-development-20260909-v6'
def exact(path, expected=None):
    assert not path.is_symlink() and base.resolve() in path.resolve().parents
    assert path.is_file() and path.stat().st_size < 262144
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert expected is None or sha == expected
    return raw, sha
raw, program_sha = exact(base / 'program.json',
    '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79')
program = json.loads(raw)
trial = next(t for t in program['trials'] if t['trial_id'] == 'baseline')
raw, task_sha = exact(root / trial['task_payload_path'], trial['task_payload_sha256'])
task = json.loads(raw)
raw, contract_sha = exact(root / trial['strategy_contract_path'], trial['strategy_contract_sha256'])
contract = json.loads(raw)
raw, strategy_sha = exact(base / contract['artifact_file'], contract['artifact_sha256'])
p = task['params']
assert hashlib.sha256(p['strategy_file_content'].encode()).hexdigest() == strategy_sha
assert p['strategy_file_sha256'] == strategy_sha
allow = ('initial_balance', 'stake_amount', 'max_open_trades', 'leverage', 'freqtrade_version',
    'timeframe', 'timerange', 'backtest_cache_policy', 'fee', 'slippage_assumption',
    'stress_slippage_assumption', 'cost_model', 'cashflow_evidence_contract', 'parameter_set',
    'pair', 'market_type', 'trading_mode', 'margin_mode', 'timeout_seconds', 'research_only',
    'require_trade_cashflows', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden',
    'external_fetch_forbidden', 'candidate_stage', 'strategy_class',
    'require_cashflow_worker_identity', 'data_fingerprint')
contract_allow = ('schema_version', 'strategy_class', 'artifact_file', 'artifact_sha256',
    'sample_class', 'cost_model', 'time_semantics', 'data_requirements',
    'parent_lineage', 'fresh_reason', 'experiment_type', 'independent_mechanism_increment')
print(json.dumps({'identity': identity, 'program': program, 'program_sha256': program_sha,
    'baseline': {'task_id': task['task_id'], 'task_path': trial['task_payload_path'],
        'task_sha256': task_sha, 'params': {k:p[k] for k in allow if k in p},
        'contract_path': trial['strategy_contract_path'], 'contract_sha256': contract_sha,
        'contract': {k:contract[k] for k in contract_allow if k in contract},
        'strategy_sha256': strategy_sha, 'strategy_source': raw.decode()}}))
'''


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise RuntimeError("immutable_collision:" + str(path))
        return
    with path.open("xb") as stream:
        stream.write(data)


def main():
    record = {"observed_at": datetime.now(timezone.utc).isoformat(), "local_sources": {}}
    for reference in SOURCES:
        raw = (MISSION / reference).read_bytes()
        write_new(HERE / "source" / reference, raw)
        record["local_sources"][reference] = hashlib.sha256(raw).hexdigest()
    command = ["ssh", "-i", str(Path.home() / ".ssh/aliyun_cloud_hub_01"),
        "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "root@47.239.19.85", "python3 -B -"]
    result = subprocess.run(command, input=REMOTE, text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError("read_only_collection_failed:" + result.stderr[-1000:])
    body = json.loads(result.stdout)
    strategy = body["baseline"].pop("strategy_source").encode()
    write_new(HERE / "source/frozen/QFCarryDevelopmentBaseline.py", strategy)
    record.update(remote_command=command, host_identity=body.pop("identity"),
        program_sha256=body["program_sha256"], remote_scope="exact v6 public baseline input artifacts only",
        outcomes_read=False, ledger_rows_read=False, remote_writes=False)
    write_new(HERE / "frozen_inputs.json", (json.dumps(body, indent=2, sort_keys=True) + "\n").encode())
    write_new(HERE / "source_inventory.json", (json.dumps(record, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps({"status": "READ_ONLY_INPUTS_PINNED", "source_count": len(SOURCES),
        "program_sha256": record["program_sha256"],
        "baseline_strategy_sha256": body["baseline"]["strategy_sha256"], "outcomes_read": False}))


if __name__ == "__main__":
    main()
