#!/usr/bin/env python3
"""Local tests, syntax checks and hash-bound delivery report; zero provider calls."""
import ast
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from research_governance_consumer import atomic, sha


def main():
    here = Path(__file__).resolve().parent
    os.chdir(here)
    output = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(here), pattern="test_*.py")
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    subprocess.run(["bash", "-n", str(here / "research_governance_tick.sh")], check=True)
    files = sorted(p for p in here.iterdir() if p.is_file() and p.suffix in {".py", ".sh", ".md", ".json", ".patch"}
                   and p.name != "verification.json")
    files += sorted((here / "owner-source").glob("*"))
    for path in files:
        if path.suffix == ".py":
            ast.parse(path.read_text())
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "status": "PASS" if result.wasSuccessful() else "FAIL",
              "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "test_output": output.getvalue(), "model_boundary": "HERMES_API_STUBBED_NO_PROVIDER_CALLS",
              "real_process_timeout_test": True, "real_main_controller_sqlite_fixture_test": True,
              "real_owner_functions_source_extracted_tests": True, "staged_observer_hook_executed_in_fixture": True,
              "controller_dependencies_tested": {p.name: sha(p) for p in
                  (here.parent / "candidate").glob("*.py") if p.name in
                  {"development_economic_interpretation.py", "research_program_recovery.py"}},
              "live_installation": False, "live_native_cron_changes": False,
              "provider_semantic_quality_verified": False, "independent_acceptance": "NOT_PERFORMED",
              "files": {path.relative_to(here).as_posix(): sha(path) for path in files},
              "main_controller_tested_sha256": sha(here.parent / "candidate/research_program_controller.py")}
    atomic(here / "verification.json", report)
    print(json.dumps({k: report[k] for k in ("status", "tests_run", "failures", "errors", "live_installation", "provider_semantic_quality_verified")}))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
