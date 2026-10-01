"""Freeze/readback local recovery artifacts only, after the inherited25 tests."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent
N = H.parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    verification = max(H.glob("VERIFICATION_*.json"))
    tested = json.loads(verification.read_bytes())
    assert tested["status"] == "ISOLATED_PASS" and tested["tests"] == 25
    assert tested["failures"] == tested["errors"] == 0
    assert tested["input_hashes_unchanged"]
    pre = json.loads((H / "source-preimage.json").read_bytes())
    assert all(sha(Path(p)) == expected for p, expected in pre["input_hashes"].items())
    for name in ("post_activation_rollback.py", "test_recovery.py"):
        assert tested["files"][name] == sha(H / name)
        compile((H / name).read_bytes(), name, "exec")
    previous = N.parent / "live-preflight-20260913/worker/post-activation-recovery117"
    funcs = lambda p: {node.name: ast.dump(node) for node in ast.parse(p.read_bytes()).body
                        if isinstance(node, ast.FunctionDef)}
    assert funcs(H / "post_activation_rollback.py") == funcs(previous / "post_activation_rollback.py")
    source = json.loads((N / "publication118-final/build-receipt.json").read_bytes())
    files = {p.name: {"sha256": sha(p), "bytes": p.stat().st_size}
             for p in sorted(H.iterdir()) if p.is_file()}
    manifest = {"schema": "qf_explicit_postactivation_recovery_candidate_v1",
        "at": datetime.now(timezone.utc).isoformat(), "status": "STAGED_TESTED_RECOVERY_ONLY",
        "reverse_pair": [118, 117], "source": source["target"], "target": source["base"],
        "tests": 25, "failed": 0, "helper_protocol_unchanged": True,
        "all_helper_function_bodies_identical": True,
        "publication_root_sha256": pre["publication_root_sha256"],
        "publication_transaction_sha256": pre["publication_transaction_sha256"],
        "inventory": {"from_members": 26, "to_members": 26, "added": [], "removed": [],
                      "changed": source["changed_members"]},
        "production_apply": False, "production_native_downgrade": False,
        "windows_supervisor_execution": "NOT_RUN", "formal_acceptance": False,
        "files": files, "functional_proof": verification.name}
    save(H / "RECOVERY_MANIFEST.json", manifest)
    assert json.loads((H / "RECOVERY_MANIFEST.json").read_bytes()) == manifest
    readback = {name: sha(H / name) for name in files}
    assert all(readback[name] == meta["sha256"] for name, meta in files.items())
    save(H / "READBACK.json", {"manifest_sha256": sha(H / "RECOVERY_MANIFEST.json"),
        "all_files_match": True, "files": readback, "source_dependencies_unchanged": True,
        "scope": "LOCAL_FROZEN_DELIVERY_READBACK_NOT_HUB_OR_WINDOWS"})
    print(json.dumps({"status": manifest["status"], "tests": 25,
        "manifest": str(H / "RECOVERY_MANIFEST.json"), "manifest_sha256": sha(H / "RECOVERY_MANIFEST.json"),
        "readback_sha256": sha(H / "READBACK.json"), "production_rollback": "NOT_RUN"}, indent=2))


if __name__ == "__main__":
    main()
