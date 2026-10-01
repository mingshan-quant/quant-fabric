#!/usr/bin/env python3
"""Exact offline checks, with command exit codes and task/commit-bound evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def run(task, output):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", task):
        raise ValueError("INVALID_TASK_ID")
    if output.exists():
        raise ValueError("REPORT_ALREADY_EXISTS")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    tests = ("test_baseline_guard.py", "test_import_mappings.py", "test_cloud_delivery.py")
    commands = [[sys.executable, "-I", "-B", "tools/baseline_guard.py", "verify", str(ROOT)]]
    commands += [[sys.executable, "-I", "-B", str(ROOT / "tests" / name), "-v"] for name in tests]
    checks = []
    for command in commands:
        try:
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=120)
            count = re.search(r"\bRan (\d+) tests?\b", result.stderr)
            executed = int(count.group(1)) if count else None
            is_test = command[-1] == "-v"
            checks.append({"command": command, "exit_code": result.returncode,
                           "tests_executed": executed, "ok": result.returncode == 0 and
                           (not is_test or (executed is not None and executed > 0)),
                           "stdout": result.stdout, "stderr": result.stderr})
        except subprocess.TimeoutExpired:
            checks.append({"command": command, "exit_code": None, "ok": False, "error": "TIMEOUT"})
    syntax = []
    for name in ("tools/cloud_delivery.py", "deploy/cloud/check.py", "tests/test_cloud_delivery.py"):
        raw = (ROOT / name).read_bytes()
        compile(raw, name, "exec")
        syntax.append({"path": name, "sha256": hashlib.sha256(raw).hexdigest()})
    report = {"schema": "quant-fabric/cloud-check/1", "at_utc": datetime.now(timezone.utc).isoformat(),
              "task_id": task, "commit": commit, "working_tree_dirty": bool(dirty),
              "python": sys.version, "checks": checks, "compiled_files": syntax,
              "ok": all(item["ok"] for item in checks), "hub_connectivity_verified": False,
              "production_execution": False}
    with output.open("x") as handle:
        json.dump(report, handle, ensure_ascii=True, indent=2)
        handle.write("\n")
    print(json.dumps({"ok": report["ok"], "commit": commit, "working_tree_dirty": bool(dirty),
                      "tests_executed": sum(c.get("tests_executed") or 0 for c in checks),
                      "report": str(output)}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    raise SystemExit(run(args.task, args.output))
