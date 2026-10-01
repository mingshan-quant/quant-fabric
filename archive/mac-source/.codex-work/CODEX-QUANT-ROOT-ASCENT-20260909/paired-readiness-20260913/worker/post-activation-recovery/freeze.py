"""Freeze this local recovery candidate and its existing proof; no deployment."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def save(name, obj):
    raw = (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()
    path = HERE / name
    with path.open("xb") as stream:
        stream.write(raw)
    return sha(raw)


if __name__ == "__main__":
    reports = sorted(HERE.glob("VERIFICATION_*.json"))
    latest = reports[-1]
    proof = json.loads(latest.read_bytes())
    assert proof["status"] == "ISOLATED_PASS" and proof["tests"] == 25
    assert proof["failures"] == proof["errors"] == 0
    assert proof["input_hashes_unchanged"]
    for name, digest in proof["files"].items():
        assert sha((HERE / name).read_bytes()) == digest, name
    for name, digest in proof["input_sha256"].items():
        assert sha((MISSION / name).read_bytes()) == digest, name
    source_readback = json.loads((HERE / "source-readback-corrected.json").read_bytes())
    actual = {entry["path"]: entry for entry in source_readback["files"]}
    base = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913"
    assert actual[base + "/publication116/transaction/transaction.json"]["sha256"] == (
        "e29c61cb66ff368a3803d0baa13db7d106cf89ba0d0cc4f6c0e7741a1076bdc0")
    old = MISSION / "research-operating-20260913/recovery115/post_activation_rollback.py"
    new = HERE / "post_activation_rollback.py"
    delta = "".join(difflib.unified_diff(old.read_text().splitlines(True),
                     new.read_text().splitlines(True),
                     fromfile="recovery115/post_activation_rollback.py",
                     tofile="post-activation-recovery/post_activation_rollback.py"))
    with (HERE / "helper.patch").open("x", encoding="utf-8") as stream:
        stream.write(delta)
    worker_source = MISSION / "paired-readiness-20260913/worker/candidate/local_worker_client.py"
    wanted = {"_execute_worker_self_update", "_perform_update_handoff_if_ready",
              "_activate_staged_release_and_handoff", "supported_task_types"}
    locations = {n.name: {"line": n.lineno, "end_line": n.end_lineno}
                 for n in ast.walk(ast.parse(worker_source.read_bytes()))
                 if isinstance(n, ast.FunctionDef) and n.name in wanted}
    save("source-preimage.json", {
        "source_dependencies_sha256": proof["input_sha256"],
        "original_helper": str(old), "original_helper_sha256": sha(old.read_bytes()),
        "deployed_116_method_locations": locations,
        "worker_host_selection_lines": [68, 96],
        "worker_host_previous_release_automatic_fallback": "NOT_IMPLEMENTED_OR_CLAIMED",
        "original_publication_receipt": "../../publication116/publish-transport-receipt.json",
        "original_publication_receipt_sha256": sha((HERE.parents[1] / "publication116/publish-transport-receipt.json").read_bytes()),
        "source_scope_correction": "default transaction directory was absent; actual explicit publication116/transaction verified; both probe results retained",
        "production_writes": [], "production_rollback": "NOT_RUN"})
    files = []
    for path in sorted(HERE.iterdir()):
        assert not path.is_symlink() and path.is_file(), path
        raw = path.read_bytes()
        files.append({"path": path.name, "bytes": len(raw), "sha256": sha(raw)})
    manifest_sha = save("RECOVERY_MANIFEST.json", {
        "schema": "explicit_post_activation_recovery_candidate_v1",
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reverse_pair": [116, 115], "files": files,
        "verification": latest.name, "verification_sha256": sha(latest.read_bytes()),
        "stage_scope": base + "/worker/post-activation-recovery",
        "status": "CANDIDATE_ONLY", "production_rollback": "NOT_RUN",
        "production_dry_run": "NOT_RUN", "formal_acceptance": False})
    delivery_sha = save("DELIVERY.json", {
        "status": "RECOVERY_CANDIDATE_READY", "manifest": "RECOVERY_MANIFEST.json",
        "manifest_sha256": manifest_sha, "tests": 25, "failures": 0, "errors": 0,
        "verification": latest.name, "procedure": "README.md",
        "helper_sha256": sha(new.read_bytes()), "source_preimage": "source-preimage.json",
        "restored_current_members": 24, "retained_116_members": 26,
        "removed_from_current_only": ["qf_paired_readiness.py", "qf_paired_readiness_synthetic.json"],
        "native_task_version_fields": ["target_version", "target_worker_version"],
        "production_apply": False, "production_task_created": False,
        "windows_rollback": "NOT_RUN", "supervisor_restart": "NOT_RUN",
        "independent_acceptance": "NOT_CLAIMED",
        "remaining": "Main reviews candidate; any future recovery requires fresh idle/identity/claim checks and formal updater result plus actual restored runtime proof"})
    print(json.dumps({"manifest_sha256": manifest_sha, "delivery_sha256": delivery_sha,
                      "helper_sha256": sha(new.read_bytes()), "files": len(files) + 2}))
