"""Freeze a source-hash-bound staged candidate. Read-only fresh Hub comparison."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
N = HERE.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, value):
    raw = value if isinstance(value, bytes) else (json.dumps(value, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, str(path)
    else:
        with path.open("xb") as handle:
            handle.write(raw)
    return {"path": str(path.relative_to(HERE)), "sha256": sha(raw), "bytes": len(raw)}


def main():
    receipt_path = HERE / "verification/20260913T040613235252Z/receipt.json"
    receipt = json.loads(receipt_path.read_bytes())
    assert receipt["passed"] and receipt["tests"] == 42
    for row in receipt["candidate"]:
        assert sha((HERE / row["path"]).read_bytes()) == row["sha256"], row["path"]
    mapping = {
        "06_services/cloud-hub-api/main.py": "06_services/cloud-hub-api/main.py",
        "10_scripts/paired_research_contract.py": "10_scripts/paired_research_contract.py",
        "worker/qf_paired_worker.py": "worker/qf_paired_worker.py",
        "worker/qf_research_artifact_transport.py": "publication114/worker-v114/qf_research_artifact_transport.py",
    }
    expected = {
        "06_services/cloud-hub-api/main.py": {"research_artifact_download", "private_research_artifact_download"},
        "10_scripts/paired_research_contract.py": {"contract", "input_bundle"},
        "worker/qf_paired_worker.py": {"_execute_locked", "input_download_auth"},
        "worker/qf_research_artifact_transport.py": {"request_headers", "download_atomic", "fetch_once"},
    }
    changes = []
    for name, old_name in mapping.items():
        old = (HERE / "preimage" / old_name).read_bytes()
        new = (HERE / "candidate" / name).read_bytes()
        def functions(raw):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        before, after = functions(old), functions(new)
        modified = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
        assert modified == expected[name], (name, modified)
        delta = "".join(difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                                           fromfile="a/" + name, tofile="b/" + name))
        delta_ref = save(HERE / "diffs" / (name.replace("/", "__") + ".patch"), delta.encode())
        changes.append({"target": name, "base_sha256": sha(old), "candidate_sha256": sha(new),
                        "changed_functions": sorted(modified), "diff": delta_ref})
    helper = HERE / "candidate/10_scripts/private_paired_artifact.py"
    changes.append({"target": "10_scripts/private_paired_artifact.py", "base": "ABSENT_NEW_HELPER",
                    "candidate_sha256": sha(helper.read_bytes())})
    run = runpy.run_path(str(N / "context.py"), run_name="readonly_context")["run"]
    current = run('''
import datetime,hashlib,json
from pathlib import Path
out={"cutoff":datetime.datetime.now(datetime.timezone.utc).isoformat(),"files":{}}
for name in ["06_services/cloud-hub-api/main.py", "10_scripts/paired_research_contract.py"]:
 raw=(Path("/opt/quant-fabric")/name).read_bytes()
 out["files"][name]={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
out["new_helper_exists"]=(Path("/opt/quant-fabric/10_scripts/private_paired_artifact.py")).exists()
print(json.dumps(out))
''', 60)
    for row in changes:
        name = row["target"]
        if name in current["files"]:
            row["fresh_current_sha256"] = current["files"][name]["sha256"]
            row["cas_base_matches"] = row["base_sha256"] == row["fresh_current_sha256"]
    save(HERE / "current-hash-check.json", current)
    save(HERE / "public-link-inventory-reference.json", {
        "path": str(N / "public-artifact-link-inventory.json"),
        "sha256": sha((N / "public-artifact-link-inventory.json").read_bytes()),
        "record": json.loads((N / "public-artifact-link-inventory.json").read_bytes())})
    save(HERE / "changes.json", changes)
    exclude = {".venv", "__pycache__"}
    rows = []
    for p in sorted(HERE.rglob("*")):
        rel = p.relative_to(HERE)
        if any(part in exclude for part in rel.parts) or not p.is_file():
            continue
        data = p.read_bytes()
        rows.append({"path": str(rel), "sha256": sha(data), "bytes": len(data)})
    manifest = save(HERE / "manifest.json", {"schema": "staged_private_artifact_candidate_v1",
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "N/private-artifact only", "objects": rows})
    delivery = save(HERE / "STAGED-DELIVERY.json", {"status": "READY_FOR_MAIN_INTEGRATION_NOT_ACCEPTED",
        "manifest": manifest, "candidate_files": changes, "tests": str(receipt_path.relative_to(HERE)),
        "passed": 42, "failed": 0, "worker_release": "integrate two members into SAME115; no extra release",
        "hub_write": False, "publication": False, "dispatch": False, "budget_granted": False,
        "report_touched": False, "real_economic_results": 0,
        "gaps": ["full API startup/integration", "Windows package115 identity and receiver parity", "live private route rollout", "formal independent acceptance"]})
    print(json.dumps({"manifest": manifest, "delivery": delivery, "candidate": changes}, indent=2))


if __name__ == "__main__":
    main()
