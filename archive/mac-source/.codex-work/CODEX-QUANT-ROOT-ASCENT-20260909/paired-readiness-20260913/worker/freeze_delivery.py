"""Local frozen member/hash inventory and isolated source rollback proof."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

B = Path(__file__).resolve().parent
C = B / "candidate"


def sha(raw): return hashlib.sha256(raw).hexdigest()


def save(name, obj):
    with (B / name).open("x") as f:
        json.dump(obj, f, indent=2); f.write("\n")


if __name__ == "__main__":
    test = json.loads((B / "test-run-final.json").read_bytes())
    assert test["returncode"] == 0 and "Ran 33 tests" in test["stderr"]
    for name, expected in test["source_sha256"].items():
        assert sha((B / name).read_bytes()) == expected
    manifest = json.loads((B / "preimage/published_manifest.json").read_bytes())
    baseline = {item["path"]: item["sha256"] for item in manifest["files"]}
    current = {p.name: sha(p.read_bytes()) for p in C.iterdir() if p.is_file()}
    assert len(baseline) == 24 and len(current) == 26
    added = sorted(set(current) - set(baseline))
    changed = sorted(name for name in baseline if baseline[name] != current[name])
    assert added == ["qf_paired_readiness.py", "qf_paired_readiness_synthetic.json"]
    assert changed == ["local_worker_client.py"]
    compiled = []
    for p in sorted(C.glob("*.py")):
        compile(p.read_bytes(), str(p), "exec"); compiled.append(p.name)
    # Restore only our isolated candidate copy, not a production release.
    with tempfile.TemporaryDirectory(dir=B) as temporary:
        target = Path(temporary)
        for p in C.iterdir():
            if p.is_file(): shutil.copyfile(p, target / p.name)
        patch = (B / "local_worker_client.patch").read_bytes()
        reverse = subprocess.run(["patch", "-R", "-p1", "--batch"], cwd=target,
                                 input=patch, capture_output=True, timeout=15)
        assert reverse.returncode == 0, reverse.stderr
        for name in added: (target / name).unlink()
        assert {p.name for p in target.iterdir()} == set(baseline)
        assert {p.name: sha(p.read_bytes()) for p in target.iterdir()} == baseline
        compile((target / "local_worker_client.py").read_bytes(), "restored115", "exec")
        rollback = {"scope": "ISOLATED_MEMBER_RESTORE_NOT_PRODUCTION_ROLLBACK",
            "method": "reverse exact client diff and remove only 2 successor members",
            "members_restored": 24, "all_baseline_hashes_match": True,
            "source_sha256": sha((target / "local_worker_client.py").read_bytes()),
            "stdout": reverse.stdout.decode(), "stderr": reverse.stderr.decode(),
            "runtime_reverse_gate_test": "Main-owned, not performed by this sub-Builder"}
    save("rollback-proof.json", rollback)
    record = {"mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "at": datetime.now(timezone.utc).isoformat(),
        "status": "FROZEN_LOCAL_WORKER_OVERLAY_READY_FOR_MAIN_INTEGRATION",
        "version": "1.1.23.116", "old_version": "1.1.23.115", "members": 26,
        "changed": changed, "added": added, "unchanged_members": 23,
        "core_unchanged": current["qf_paired_calibration.py"],
        "module_dependency_source": "qf_native_execution_contract.py local bytes match fresh deployed manifest SHA",
        "tests": {"count": 33, "failures": 0, "errors": 0, "raw": "test-run-final.json",
                  "raw_sha256": sha((B / "test-run-final.json").read_bytes()), "compiled": compiled},
        "patch": "local_worker_client.patch", "integration": "INTEGRATION.md",
        "no_Hub_writes": True, "no_Windows_control": True, "no_dispatch": True,
        "no_model_calls": True, "no_real_cashflow_calculation": True,
        "economic_evidence_increment": 0, "independent_acceptance": "NOT_PERFORMED",
        "runtime_gaps": ["actual Windows formal claim/private download", "actual new-release loaded proof",
                         "Main final publication identities and rollback adapter", "independent Hermes acceptance"],
        "handoff": "Main reviews and CAS publishes; new non-economic task only after legitimate activation/idle",
        "freeze_rule": "Do not mutate candidate after this handoff without an explicit successor notice"}
    save("DELIVERY.json", record)
    files = []
    for p in sorted(B.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and not any(x.startswith("tmp") for x in p.relative_to(B).parts):
            files.append({"path": str(p.relative_to(B)), "sha256": sha(p.read_bytes()), "bytes": p.stat().st_size})
    save("FROZEN_MANIFEST.json", {"schema": "qf_bounded_builder_artifact_manifest_v1", "files": files})
    print(json.dumps({"delivery_sha256": sha((B / "DELIVERY.json").read_bytes()),
        "manifest_sha256": sha((B / "FROZEN_MANIFEST.json").read_bytes()),
        "client_sha256": current["local_worker_client.py"],
        "helper_sha256": current["qf_paired_readiness.py"],
        "fixture_sha256": current["qf_paired_readiness_synthetic.json"], "members": len(current)}, indent=2))
