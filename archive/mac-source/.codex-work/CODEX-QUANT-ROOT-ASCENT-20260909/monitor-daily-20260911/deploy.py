"""CAS-bound deployment for monitor routing and daily-report truth correction."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path("/opt/quant-fabric")
HERE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/monitor-daily-20260911"
HELPER = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/deploy_api_pin_guard.py"
sys.path.insert(0, str(HELPER.parent))
from deploy_api_pin_guard import (deployment_lock, frozen, health, host_identity,
                                  install, metadata, record, require, services, sha)


def verify(rows, key):
    for row in rows:
        path = ROOT / row["target"]
        require(path.is_file() and not path.is_symlink(), "LIVE_TARGET_INVALID:" + row["target"])
        require(sha(path.read_bytes()) == row[key], "LIVE_CAS:" + row["target"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    host = host_identity()
    plan_path = HERE / "deployment-plan.json"
    raw = plan_path.read_bytes()
    require(sha(raw) == args.plan_sha256, "PLAN_CAS")
    plan = json.loads(raw)
    rows = plan["files"]
    allowed = {
        "10_scripts/worker_sleep_sentinel.sh", "10_scripts/owner_attention_gate.py",
        "10_scripts/reporting_snapshot.py", "10_scripts/operating_report.py",
    }
    require({row["target"] for row in rows} == allowed, "DEPLOY_SCOPE")
    verify(rows, "before_sha256")
    for row in rows:
        candidate = HERE / row["candidate"]
        require(HERE in candidate.resolve().parents and not candidate.is_symlink(), "CANDIDATE_PATH")
        data = candidate.read_bytes()
        require(sha(data) == row["after_sha256"], "CANDIDATE_CAS")
        if candidate.suffix == ".py":
            compile(data, str(candidate), "exec")
        else:
            subprocess.run(["/bin/bash", "-n", str(candidate)], check=True, timeout=10)
    for proof in plan["proofs"]:
        require(sha((HERE / proof["path"]).read_bytes()) == proof["sha256"], "PROOF_CAS")
    before = {"services": services(), "health": health()}
    if not args.apply:
        print(json.dumps({"status": "PREVIEW", "host": host, "before": before, "plan": plan}))
        return
    operation = HERE / ("transition-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    operation.mkdir(mode=0o700)
    saved = []
    changed = []
    with deployment_lock():
        for row in rows:
            target = ROOT / row["target"]
            info = metadata(target)
            preimage = operation / "preimage" / row["target"]
            preimage.parent.mkdir(parents=True, exist_ok=True)
            frozen(preimage, target.read_bytes())
            saved.append({**row, "metadata": info})
        record(operation / "PREIMAGE.json", {"host": host, "plan_sha256": sha(raw), "files": saved, "before": before})
        # Prove the exact install/restore operation on isolated files first.
        for row in saved:
            replica = operation / "isolated" / row["target"]
            replica.parent.mkdir(parents=True, exist_ok=True)
            install(replica, (HERE / row["candidate"]).read_bytes(), row["metadata"])
            install(replica, (operation / "preimage" / row["target"]).read_bytes(), row["metadata"],
                    expected_sha256=row["after_sha256"])
            require(sha(replica.read_bytes()) == row["before_sha256"], "ISOLATED_ROLLBACK")
        receipt = {
            "status": "DEPLOYED_BUILDER_TESTED_NOT_ACCEPTED", "host": host,
            "plan_sha256": sha(raw), "preimage": str(operation), "files": saved,
            "before": before, "isolated_rollback": "PASS", "proofs": plan["proofs"],
            "scheduler_changed": False, "services_restarted": False,
            "root_or_authority_changed": False, "research_tasks_created": 0,
            "independent_acceptance": False,
        }
        try:
            for row in saved:
                install(ROOT / row["target"], (HERE / row["candidate"]).read_bytes(), row["metadata"],
                        expected_sha256=row["before_sha256"])
                changed.append(row)
            verify(rows, "after_sha256")
            receipt["after"] = {"services": services(), "health": health()}
            record(operation / "receipt.json", receipt)
        except BaseException:
            for row in reversed(changed):
                target = ROOT / row["target"]
                require(sha(target.read_bytes()) == row["after_sha256"], "ROLLBACK_FOREIGN_CHANGE")
                install(target, (operation / "preimage" / row["target"]).read_bytes(), row["metadata"],
                        expected_sha256=row["after_sha256"])
            verify(rows, "before_sha256")
            receipt["status"] = "FAILED_RESTORED"
            receipt["after"] = {"services": services(), "health": health()}
            record(operation / "failure.json", receipt)
            raise
    print(json.dumps({"status": receipt["status"], "receipt": str(operation / "receipt.json"),
                      "receipt_sha256": sha((operation / "receipt.json").read_bytes())}))


if __name__ == "__main__":
    main()
