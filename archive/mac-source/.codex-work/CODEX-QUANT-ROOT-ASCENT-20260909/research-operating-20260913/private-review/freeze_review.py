"""Freeze a read-only candidate plus explicit successor overlay and review it."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
N = HERE.parent
SOURCE = N / "private-artifact/candidate"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ref(path, role):
    return {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size, "role": role}


def save(path, value):
    data = value if isinstance(value, bytes) else (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    with path.open("xb") as handle:
        handle.write(data)
    return ref(path, path.name)


HUB_REGRESSION = '''import sys,unittest,tempfile
from unittest.mock import patch
from pathlib import Path
here=Path(sys.argv[1]);sys.path.insert(0,str(here))
import test_private_review as reviewer
original_temp=tempfile.TemporaryDirectory
with patch.object(tempfile,'TemporaryDirectory',lambda *a,**kw:original_temp(*a,dir=here,**kw)):
 result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(reviewer.fixtures))
assert result.testsRun == 39
raise SystemExit(not result.wasSuccessful())
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--overlay", type=Path)
    args = parser.parse_args()
    run = HERE / "verification" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    snapshot = run / "snapshot"
    snapshot.mkdir(parents=True)
    sources = {str(path.relative_to(SOURCE)): path for path in SOURCE.rglob("*.py")}
    if args.overlay:
        overlay = args.overlay.resolve(strict=True)
        overlay.relative_to(N / "private-artifact")
        for path in overlay.rglob("*.py"):
            relative = str(path.relative_to(overlay))
            if relative not in sources:
                raise ValueError("Unexpected runtime overlay: " + relative)
            sources[relative] = path
    before = {name: sha(path) for name, path in sources.items()}
    for name, source in sources.items():
        target = snapshot / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        assert sha(target) == before[name]
    fixed = [N / "hub-paired/program-compat/research_program_controller.py",
             N / "hub-paired/paired_program_runtime.py", N / "hub-paired/test_hub_paired.py",
             N / "hub-paired/test_paired_recovery_integration.py", N / "paired/qf_paired_calibration.py",
             N / "hub-paired/proposal/manifest.json", N / "hub-paired/STAGED-DELIVERY-R2.json"]
    dependencies_before = {str(p): sha(p) for p in fixed}
    env = dict(os.environ, PRIVATE_REVIEW_SNAPSHOT=str(snapshot), PYTHONDONTWRITEBYTECODE="1")
    commands = [
        ("private_security_consumer_and_recovery_18", [sys.executable, "-B", str(HERE / "test_private_review.py")]),
        ("existing_synthetic_hub_paired_regression_39", [sys.executable, "-B", "-c", HUB_REGRESSION, str(HERE)])]
    results = []
    for name, cmd in commands:
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
        log = save(run / (name + ".log"), result.stdout + result.stderr)
        results.append({"name": name, "exit_code": result.returncode, "raw_log": log})
    stable = before == {name: sha(path) for name, path in sources.items()}
    stable_dependencies = dependencies_before == {str(p): sha(p) for p in fixed}
    successful = stable and stable_dependencies and all(r["exit_code"] == 0 for r in results)
    report = {"schema": "qf_private_artifact_bounded_review_v1", "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "REVIEWER_LOCAL_SYNTHETIC_NOT_FORMAL_ACCEPTANCE",
        "status": "NO_OPEN_BLOCKER_IN_REVIEWED_SNAPSHOT" if successful else "REVIEW_INCOMPLETE_OR_FAILURE",
        "sources": [{"runtime_relative_path": name, "source": ref(path, "read_only_author_source"),
                     "snapshot": ref(snapshot / name, "reviewed_exact_bytes")} for name, path in sources.items()],
        "source_stable_during_review": stable, "dependencies_stable_during_review": stable_dependencies,
        "dependencies": [ref(path, "read_only_regression_dependency") for path in fixed],
        "tests": results, "findings_history": ref(HERE / "initial-findings.json", "original_failures_preserved"),
        "test_sources": [ref(HERE / name, "reviewer_fixture") for name in
                         ("test_private_review.py", "freeze_review.py", "probe_public_hardlink.py")],
        "coverage": ["Exact candidate verify_token/auth_required/require_node_auth bodies with synthetic tokens",
                     "Private node-only response, unknown/master/bootstrap/legacy refusal",
                     "Public/private symlink and hardlink denial with Hub/HTTP parity",
                     "Manifest revision, exact pins, receiver, mutation, duplicate JSON keys",
                     "Actual ApiClient.token attribute and pinned origin; no credential on public route",
                     "No redirects; child stdin not argv; bounded failure output excludes synthetic token",
                     "Private build/input/quality and authenticated synthetic result receipt consumption",
                     "Real synthetic CLI -> forced crash -> new maintenance claim -> no engine/fetch recovery -> one settlement -> replay",
                     "Existing synthetic Hub paired/FT distinction, authority refusal, replay and recovery regression"],
        "findings_disposition": {"PRIVATE-R1": "REPRODUCTION_REJECTED_ON_THIS_SNAPSHOT" if successful else "SEE_LOGS",
                                 "PRIVATE-R2": "REPRODUCTION_REJECTED_ON_THIS_SNAPSHOT" if successful else "SEE_LOGS"},
        "limits": ["HTTP handlers and authentication are exact extracted bodies; ASGI dependency execution not runtime-tested (FastAPI unavailable locally)",
                   "No production node credential, Windows filesystem, TLS service, or final115 activation used",
                   "No privileged controlled publisher compromise claim; publisher ownership remains existing authority boundary",
                   "Formal deployment/permission and final115 CAS/parity require Main and Hermes fresh checks"],
        "production_writes": False, "candidate_edits": False, "proposal_edits": False,
        "actual73_read_or_pnl": False, "real_allocations": 0, "actual_research_attempts": 0,
        "synthetic_fixture_authority": "Isolated existing synthetic test grants only, not registration in any real ledger",
        "formal_acceptance": "HERMES_REQUIRED", "next_receiver": "Main and Galileo"}
    receipt = save(run / "review.json", report)
    print(json.dumps({"receipt": receipt, "status": report["status"], "tests": results}))
    raise SystemExit(0 if successful else 1)


if __name__ == "__main__":
    main()
