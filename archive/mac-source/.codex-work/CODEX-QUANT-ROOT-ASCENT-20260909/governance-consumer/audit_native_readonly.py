#!/usr/bin/env python3
"""Read source signatures/job metadata via the explicitly authorized SSH target.

No config/env/auth file contents, evidence, protected OOS or remote writes.
Only this sidecar's local native-audit.json is produced.
"""
import argparse
import json
import subprocess
from pathlib import Path

from research_governance_consumer import atomic

QUERY = r'''
import ast, hashlib, json, socket
from datetime import datetime, timezone
from pathlib import Path
root = Path("/opt/quant-fabric")
runtime = (root / "06_services/hermes/hermes-agent").resolve()
def inspect_source(path, functions):
    raw = path.read_bytes()
    tree = ast.parse(raw)
    signatures = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in functions:
            arguments = [arg.arg for arg in node.args.args + node.args.kwonlyargs]
            if node.name != "__init__" or "skip_context_files" in arguments:
                signatures[node.name] = arguments
    return {"sha256": hashlib.sha256(raw).hexdigest(), "signatures": signatures,
            "safe_mode_guard_present": b"HERMES_SAFE_MODE" in raw}
sources = {}
for name, names in {
    "run_agent.py": ["__init__"],
    "hermes_cli/oneshot.py": ["_resolve_model_and_provider"],
    "hermes_cli/runtime_provider.py": ["resolve_runtime_provider"],
    "hermes_cli/plugins.py": [], "agent/shell_hooks.py": [],
    "cron/jobs.py": ["create_job", "list_jobs"],
}.items():
    sources[name] = inspect_source(runtime / name, names)
job_path = root / "09_configs/hermes/cron/jobs.json"
raw = job_path.read_bytes()
data = json.loads(raw)
jobs = data.get("jobs", []) if isinstance(data, dict) else data
enabled = [j for j in jobs if j.get("enabled", True) and not j.get("paused", False)]
bindings = []
registry = json.loads((root / "09_configs/research_programs_v1.json").read_text())
for ref in registry["programs"]:
    if not ref.get("enabled"):
        continue
    path = (root / ref["path"]).resolve()
    path.relative_to(root)
    raw_program = path.read_bytes()
    if hashlib.sha256(raw_program).hexdigest() != ref["sha256"]:
        raise ValueError("program_hash_mismatch")
    program = json.loads(raw_program)
    if program["sample_class"] != "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS":
        raise ValueError("not_development_program")
    bindings.append({"program_id": program["program_id"], "program_sha256": ref["sha256"],
                     "proposal_scope": "FROZEN_TRIAL_REFERENCES_ONLY"})
controller_dependencies = {}
controller_tree = ast.parse((root / "10_scripts/research_program_controller.py").read_text())
for node in ast.walk(controller_tree):
    if isinstance(node, ast.ImportFrom) and node.module:
        dependency = root / "10_scripts" / (node.module + ".py")
        if dependency.is_file():
            controller_dependencies[dependency.name] = inspect_source(dependency, [])
print(json.dumps({
    "audited_at": datetime.now(timezone.utc).isoformat(), "host": socket.gethostname(),
    "runtime_path": str(runtime), "sources": sources,
    "jobs_sha256": hashlib.sha256(raw).hexdigest(), "total_jobs": len(jobs),
    "enabled_jobs": len(enabled), "enabled_no_agent_jobs": sum(bool(j.get("no_agent")) for j in enabled),
    "protected_jobs": [{k:j.get(k) for k in ("id", "name", "enabled", "paused", "no_agent")}
                       for j in jobs if j.get("id") == "d786d873fc34" or j.get("name") == "hub-self-operating-bridge"],
    "typed_compiler": inspect_source(root / "10_scripts/research_opportunity_compiler.py", ["normalize_typed_mechanism_dag", "build_typed_identity"]),
    "proposal_owner": inspect_source(root / "10_scripts/strategy_family_proposer.py", ["append_jsonl", "propose"]),
    "observer": inspect_source(root / "10_scripts/observer_candidate_bridge.py", ["main"]),
    "controller_dependencies": controller_dependencies,
    "controller": inspect_source(root / "10_scripts/research_program_controller.py", ["program_runtime", "canonical_program_rows"]),
    "program_bindings": bindings,
    "canonical_accept": inspect_source(root / "10_scripts/hub_canonical_accept.py", ["main"]),
    "remote_write_operations": 0, "model_calls": 0
}))
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage-disabled-policy", action="store_true",
                        help="Main only after final repair/revision approval; default is audit only")
    args = parser.parse_args()
    result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-i",
                             str(Path.home() / ".ssh/aliyun_cloud_hub_01"), "root@47.239.19.85",
                             "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python", "-"],
                            input=QUERY, capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise SystemExit("Read-only SSH audit failed; raw SSH output withheld")
    payload = json.loads(result.stdout)
    if payload["host"] != "cloud-hub-01":
        raise SystemExit("SSH target identity conflict")
    atomic(Path(__file__).with_name("native-audit.json"), payload)
    candidate = {
        "schema_version": "research_governance_consumer_v1", "enabled": False,
        "controller_sha256": payload["controller"]["sha256"],
        "controller_dependencies": {name: data["sha256"] for name, data in payload["controller_dependencies"].items()},
        "typed_compiler_sha256": payload["typed_compiler"]["sha256"],
        "proposal_receiver": "observer_candidate_bridge",
        "proposal_owner_sources": {"research_opportunity_compiler.py": payload["typed_compiler"]["sha256"],
                                   "strategy_family_proposer.py": payload["proposal_owner"]["sha256"]},
        "program_bindings": payload["program_bindings"]}
    if args.stage_disabled_policy:
        atomic(Path(__file__).with_name("consumer_policy_candidate.json"), candidate)
    print(json.dumps({key: payload[key] for key in
                      ("host", "runtime_path", "total_jobs", "enabled_jobs", "enabled_no_agent_jobs", "remote_write_operations", "model_calls")}))


if __name__ == "__main__":
    main()
