"""Freeze and read back this local recovery-only delivery."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

H = Path(__file__).resolve().parent
N = H.parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x") as f:
        json.dump(value, f, indent=2, sort_keys=True); f.write("\n")


def main():
    verification = max(H.glob("VERIFICATION_*.json"))
    tested = json.loads(verification.read_bytes())
    assert tested["status"] == "ISOLATED_PASS" and tested["tests"] == 25
    assert tested["input_hashes_unchanged"]
    pre = json.loads((H / "source-preimage.json").read_bytes())
    assert all(sha(Path(p)) == expected for p, expected in pre["input_hashes"].items())
    for name in ("post_activation_rollback.py", "test_recovery.py"):
        assert tested["files"][name] == sha(H / name)
        compile((H / name).read_bytes(), str(H / name), "exec")
    source = json.loads((N / "publication117/build-receipt.json").read_bytes())
    files = {p.name: {"sha256": sha(p), "bytes": p.stat().st_size}
             for p in sorted(H.iterdir()) if p.is_file()}
    manifest = {"schema": "qf_explicit_postactivation_recovery_candidate_v1",
        "at": datetime.now(timezone.utc).isoformat(), "status": "STAGED_TESTED_RECOVERY_ONLY",
        "reverse_pair": [117, 116], "source": source["target"], "target": source["base"],
        "tests": 25, "failed": 0, "helper_protocol_unchanged": True,
        "production_apply": False, "production_native_downgrade": False,
        "windows_supervisor_execution": "NOT_RUN", "formal_acceptance": False,
        "files": files, "functional_proof": verification.name}
    save(H / "RECOVERY_MANIFEST.json", manifest)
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
