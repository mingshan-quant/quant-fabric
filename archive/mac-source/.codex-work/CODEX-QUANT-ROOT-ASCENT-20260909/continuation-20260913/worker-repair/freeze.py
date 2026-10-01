"""Freeze only this local successor candidate and deterministic evidence."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
OLD = B.parent / "worker"


def identity(path):
    raw = path.read_bytes()
    return {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


tests = json.loads((B / "test-results.json").read_bytes())
assert tests["status"] == "PASS" and tests["errors"] == tests["failures"] == 0
for key in ("helper", "client", "test", "preimage_helper", "preimage_client", "raw112"):
    item = tests["inputs"][key]
    assert identity(Path(item["path"]))["sha256"] == item["sha256"], key
members = ("deepseek_harness_canary.py", "local_worker_client.py")
changed = []
patch = []
for name in members:
    before, after = (OLD / name).read_text(), (B / name).read_text()
    compile(after, str(B / name), "exec")
    changed.append({"member": name, "preimage": identity(OLD / name), "candidate": identity(B / name)})
    patch.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                    fromfile="a/" + name, tofile="b/" + name))
(B / "candidate-112-to-113.patch").write_text("".join(patch))
old_functions = {n.name: ast.dump(n) for n in ast.parse((OLD / members[0]).read_text()).body if isinstance(n, ast.FunctionDef)}
new_functions = {n.name: ast.dump(n) for n in ast.parse((B / members[0]).read_text()).body if isinstance(n, ast.FunctionDef)}
unchanged = [name for name, value in old_functions.items() if new_functions.get(name) == value]
assert set(old_functions) - set(unchanged) == {"effective_routing_attestation"}
refs = [identity(B / name) for name in ("test_routing.py", "test-results.json", "integration.md",
                                       "candidate-112-to-113.patch", "freeze.py")]
refs += [identity(path) for path in sorted((B / "merged-response-proof").rglob("*.json"))]
home_module = OLD / "test-runtime/node_modules/@deepseek-ai/dsh-home-paths"
refs += [identity(home_module / name) for name in ("package.json", "lib/index.js")]
manifest = {
    "schema_version": "worker_113_local_home_successor_candidate_v1",
    "status": "FROZEN_LOCAL_CANDIDATE_FOR_MAIN_INTEGRATION",
    "version": "1.1.23.113", "base_version": "1.1.23.112",
    "generated_at": tests["generated_at"], "changed_members": changed, "references": refs,
    "unchanged_helper_function_asts": unchanged,
    "capability": "dsh_routing_attestation_v1", "scope": "effective_routing_v1",
    "side_effects_forbidden": True, "read_only": True, "no_model_call": True,
    "explicit_dsh_home_required": False,
    "resolver": "installed app-boot dependency resolveDshHome; no configured override argument",
    "actual_windows_execution": "NOT_RUN_THIS_BRANCH", "model_requests": 0,
    "package_publications": 0, "cloud_writes": 0,
    "test_methods": tests["tests"], "failure_count": 0,
    "production_writer": "MAIN_THREAD_ONLY",
    "rollback": "Main existing publisher restores the two hash-bound 112 members; no config/state migration",
}
(B / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(json.dumps({"manifest": identity(B / "manifest.json"), "changed_members": changed}, indent=2))
