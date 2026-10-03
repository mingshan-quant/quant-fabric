"""Read-only comparison of the current and candidate durable proof selector."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / "10_scripts"))
    original_path = args.root / "10_scripts/durable_worker_autonomy_monitor.py"
    original = module(original_path, "original_durable_lease_probe")
    candidate = module(args.candidate, "candidate_durable_lease_probe")
    state = json.loads((args.root / "14_ledgers/durable_worker_autonomy_state.json").read_bytes())
    tasks = original.tail_json(args.root / "14_ledgers/tasks.jsonl", 16000000)
    evidence = original.tail_json(args.root / "14_ledgers/evidence_index.jsonl", 12000000)
    desired = state["desired_worker_identity"]
    old = original.lease_canary_proof("local-01", tasks, [], evidence, desired)
    new = candidate.lease_canary_proof("local-01", tasks, [], evidence, desired)
    print(json.dumps(dict(schema="durable-lease-selector-readonly-probe/1",
        current_source_sha256=hashlib.sha256(original_path.read_bytes()).hexdigest(),
        candidate_source_sha256=hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
        original=old, candidate=new, production_writes=False, economic_result=False), ensure_ascii=False))


if __name__ == "__main__":
    main()
