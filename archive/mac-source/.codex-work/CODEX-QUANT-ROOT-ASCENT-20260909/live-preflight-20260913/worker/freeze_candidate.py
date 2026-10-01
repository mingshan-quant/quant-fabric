"""Local two-file delivery packaging; no remote mutation or runtime deployment."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
N = HERE.parent
OLD = N / "preimage/11_packages/local-worker-client_windows_v1"
MEMBERS = ("local_worker_client.py", "qf_paired_worker.py")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def record(path, obj):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(obj, handle, sort_keys=True, indent=2); handle.write("\n")


def main():
    target = HERE / "delivery-v1"
    if target.exists():
        raise SystemExit("delivery-v1 already exists; frozen package is never overwritten")
    candidate = {name: (HERE / "candidate" / name).read_bytes() for name in MEMBERS}
    original = {name: (OLD / name).read_bytes() for name in MEMBERS}
    for name in MEMBERS:
        compile(candidate[name], name, "exec")
        compile(original[name], name, "exec")
    version = next(node.value.value for node in ast.parse(candidate["local_worker_client.py"]).body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets))
    assert version == "1.1.23.116", "Main alone integrates the117 release version"
    reports = []
    for pattern, count in (("tests-*.json", 25), ("legacy-tests-*.json", 7)):
        latest = max(HERE.glob(pattern))
        parsed = json.loads(latest.read_bytes())
        assert parsed["status"] == "PASS" and parsed["tests"] == count
        for name in MEMBERS:
            assert parsed["input_hashes"][str(HERE / "candidate" / name)] == digest(candidate[name])
        reports.append(latest)
    forward, reverse = [], []
    for name in MEMBERS:
        forward.extend(difflib.unified_diff(original[name].decode().splitlines(keepends=True),
            candidate[name].decode().splitlines(keepends=True), fromfile="a/" + name, tofile="b/" + name))
        reverse.extend(difflib.unified_diff(candidate[name].decode().splitlines(keepends=True),
            original[name].decode().splitlines(keepends=True), fromfile="a/" + name, tofile="b/" + name))
    with tempfile.TemporaryDirectory(prefix="reverse-check-", dir=HERE) as tmp:
        for name, raw in candidate.items():
            (Path(tmp) / name).write_bytes(raw)
        run = subprocess.run(["patch", "--batch", "-p1"], input="".join(reverse), text=True,
                             capture_output=True, cwd=tmp, timeout=15)
        assert run.returncode == 0, run.stdout + run.stderr
        restored = {name: (Path(tmp) / name).read_bytes() for name in MEMBERS}
        assert restored == original
        for name, raw in restored.items():
            compile(raw, name, "exec")
        rollback = {"scope": "ISOLATED_SOURCE_REVERSAL_ONLY", "command": "patch --batch -p1 < reverse.patch",
                    "returncode": run.returncode, "stdout": run.stdout, "stderr": run.stderr,
                    "restored_hashes": {name: digest(raw) for name, raw in restored.items()},
                    "restored_compile": True, "production_rollback_executed": False,
                    "windows_behavioral_rollback_proven": False}
    target.mkdir()
    for folder, values in (("candidate", candidate), ("preimage", original)):
        (target / folder).mkdir()
        for name, raw in values.items():
            with (target / folder / name).open("xb") as handle:
                handle.write(raw)
    for name, raw in (("forward.patch", "".join(forward)), ("reverse.patch", "".join(reverse))):
        with (target / name).open("x") as handle:
            handle.write(raw)
    (target / "tests").mkdir()
    for path in reports:
        shutil.copyfile(path, target / "tests" / path.name)
    for name in ("INTEGRATION.md", "test_live_preflight.py", "test_legacy_scoped.py", "freeze_candidate.py"):
        shutil.copyfile(HERE / name, target / name)
    record(target / "rollback-proof.json", rollback)
    index = {str(p.relative_to(target)): {"sha256": digest(p.read_bytes()), "bytes": p.stat().st_size}
             for p in sorted(target.rglob("*")) if p.is_file()}
    manifest = {"schema": "qf_worker_live_preflight_candidate_delivery_v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "status": "STAGED_FOR_MAIN_INTEGRATION",
        "overlay_members": list(MEMBERS), "candidate_version_string": version, "Main_release_version": "1.1.23.117",
        "builder_tests": {"focused": 25, "legacy_unchanged_assertions": 7, "failed": 0},
        "real73": "QUALITY_ONLY_NO_ECONOMIC_CALCULATION", "production_dispatch": False,
        "windows117_execution_proven": False, "formal_acceptance": False,
        "paths": index, "source_preimages": {name: {"path": str(OLD / name), "sha256": digest(raw)}
                                               for name, raw in original.items()},
        "limitations": ["Local source reversal is not native post-activation rollback",
                        "GET and upload endpoints are inert fixtures, not Windows live receipt proof",
                        "Original file absence does not prove never executed or permit another attempt",
                        "Cooperative deadlines cannot preempt blocked OS I/O"]}
    record(target / "manifest.json", manifest)
    receipt = {"schema": "qf_local_staged_delivery_receipt_v1", "at": datetime.now(timezone.utc).isoformat(),
        "manifest_path": str(target / "manifest.json"), "manifest_sha256": digest((target / "manifest.json").read_bytes()),
        "recipient": "Main release integrator", "acknowledgement_received": False,
        "transport_scope": "SHARED_MAC_WORKSPACE_ONLY", "Hub_staged": False,
        "candidate_sha256": {name: digest(raw) for name, raw in candidate.items()},
        "next_action": "Main integrate two overlays + VERSION117; preserve26-member inventory; verify fresh hashes and formal live preflight"}
    record(target / "receipt.json", receipt)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
