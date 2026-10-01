#!/usr/bin/env python3
"""Build/verify local candidate artifacts. Never write shared or remote paths."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
MISSION = AUDIT.parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


patches = []
deltas = {}
target_files = sorted((HERE / "patched").glob("*.py"))
for path in target_files:
    ast.parse(path.read_text())
    base = HERE / "base" / path.name
    before = base.read_text().splitlines(keepends=True) if base.exists() else []
    delta = list(difflib.unified_diff(before, path.read_text().splitlines(keepends=True),
        fromfile="a/" + path.name if base.exists() else "/dev/null", tofile="b/" + path.name))
    deltas[path.name] = "".join(delta)
    patches.extend(delta)
patch_path = HERE / "candidate.patch"
patch_path.write_text("".join(patches))
(HERE / "hub-consumer.patch").write_text("".join(delta for name, delta in deltas.items()
                                               if name != "local_worker_client.py"))
(HERE / "worker-percent-future.patch").write_text(deltas["local_worker_client.py"])
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", GIT_CEILING_DIRECTORIES=str(HERE))
env.pop("GIT_DIR", None)
env.pop("GIT_WORK_TREE", None)
with tempfile.TemporaryDirectory(prefix="patch-check-", dir=HERE) as tmp:
    target = Path(tmp)
    for path in (HERE / "base").glob("*.py"):
        shutil.copyfile(path, target / path.name)
    for args in (("--check",), ()):
        subprocess.run(["git", "apply", *args, str(patch_path)], cwd=target, env=env, check=True, capture_output=True)
    for path in target_files:
        assert sha(path) == sha(target / path.name), path.name
with tempfile.TemporaryDirectory(prefix="hub-only-check-", dir=HERE) as tmp:
    target = Path(tmp)
    for path in (HERE / "base").glob("*.py"):
        shutil.copyfile(path, target / path.name)
    subprocess.run(["git", "apply", str(HERE / "hub-consumer.patch")], cwd=target,
                   env=env, check=True, capture_output=True)
    for path in target_files:
        expected = HERE / "base" / path.name if path.name == "local_worker_client.py" else path
        assert sha(expected) == sha(target / path.name), path.name

result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(HERE / "tests"), "-v"],
                        cwd=HERE, env=env, capture_output=True, text=True)
(HERE / "builder_test_output.txt").write_text(result.stdout + result.stderr)
base_manifest = json.loads((HERE / "base_manifest.json").read_text())
drift = [{"source": row["source"], "base_sha256": row["base_sha256"],
          "current_sha256": sha(Path(row["source"])),
          "unchanged_since_staging": sha(Path(row["source"])) == row["base_sha256"]}
         for row in base_manifest["sources"]]
references = [MISSION / "worker-candidate/qf_research_cashflow.py",
              MISSION / "worker-candidate/cashflow_task_params.example.json",
              AUDIT / "source/canonical_research_evidence.py",
              AUDIT / "source/research_identity_v7.py"]
original = json.loads((AUDIT / "manifest.json").read_text())
original_hashes = {row["path"]: row["sha256"] for row in original["files"]}
corrections = {"reason": "Owner correction: carry 168h/336h is Main Builder autonomous design, not Owner-binding HOW",
    "original_audit_manifest_preserved": True,
    "reports": [{"path": str(AUDIT / name), "original_manifest_sha256": original_hashes[name],
                 "corrected_sha256": sha(AUDIT / name)} for name in ("AUDIT.md", "HERMES_REUSE.md")]}
(HERE / "report_corrections.json").write_text(json.dumps(corrections, indent=2) + "\n")
receipt = {"created_at": datetime.now(timezone.utc).isoformat(), "status": "BUILDER_TESTS_PASS" if result.returncode == 0 else "BUILDER_TESTS_FAILED",
    "formal_acceptance": False, "production_deployed": False, "remote_writes": False,
    "frozen_acceptor_or_testbench_modified": False, "patch_roundtrip_verified": True,
    "hub_only_patch_roundtrip_verified": True, "hub_only_patch_preserves_worker": True,
    "patch_sha256": sha(patch_path), "test_output_sha256": sha(HERE / "builder_test_output.txt"),
    "hub_patch_sha256": sha(HERE / "hub-consumer.patch"),
    "worker_future_patch_sha256": sha(HERE / "worker-percent-future.patch"),
    "source_drift": drift, "read_only_test_references": [{"path": str(p), "sha256": sha(p)} for p in references]}
(HERE / "builder_results.json").write_text(json.dumps(receipt, indent=2) + "\n")
manifest = {"files": [{"path": str(p.relative_to(HERE)), "sha256": sha(p), "bytes": p.stat().st_size}
    for p in sorted(HERE.rglob("*")) if p.is_file() and p.name != "candidate_manifest.json"]}
(HERE / "candidate_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps({"status": receipt["status"], "patch_roundtrip_verified": True,
                  "shared_source_drift": any(not r["unchanged_since_staging"] for r in drift),
                  "formal_acceptance": False, "patch": str(patch_path)}, indent=2))
raise SystemExit(result.returncode)
