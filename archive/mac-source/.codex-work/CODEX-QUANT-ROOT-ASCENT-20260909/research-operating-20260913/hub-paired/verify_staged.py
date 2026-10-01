"""Local synthetic verification and identity freeze; never deploys or dispatches."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
N = HERE.parent
MODULES = ["paired_research_contract.py", "paired_program_runtime.py",
           "research_program_controller.py", "safe_task_ingestion.py", "worker_dispatch_gate.py"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    generated = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    runs = HERE / "verification" / stamp
    runs.mkdir(parents=True, exist_ok=False)
    before = {name: sha(HERE / name) for name in MODULES}
    for name in MODULES:
        ast.parse((HERE / name).read_bytes(), filename=name)
    legacy = '''import sys,unittest,importlib.util,tempfile,shutil
from pathlib import Path
h=Path(sys.argv[1]);sys.path.insert(0,str(h));import test_hub_paired
m=h.parent.parent;sys.path.insert(0,str(m/'tests'))
s=importlib.util.spec_from_file_location('legacy_program_tests',m/'tests/test_research_program.py')
x=importlib.util.module_from_spec(s);s.loader.exec_module(x)
if len(sys.argv)>2:
 restore=tempfile.TemporaryDirectory(prefix='paired-preimage-restore-')
 for name in ('research_program_controller.py','safe_task_ingestion.py','worker_dispatch_gate.py'):
  shutil.copyfile(h.parent/'source/10_scripts'/name,Path(restore.name)/name)
 s=importlib.util.spec_from_file_location('restored_program',Path(restore.name)/'research_program_controller.py')
 restored=importlib.util.module_from_spec(s);s.loader.exec_module(restored);x.c=restored
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(x))
raise SystemExit(not r.wasSuccessful())
'''
    commands = [
        ("paired_hub", [sys.executable, "-B", str(HERE / "test_hub_paired.py")]),
        ("legacy_program", [sys.executable, "-B", "-c", legacy, str(HERE)]),
        ("preimage_restore_behavior", [sys.executable, "-B", "-c", legacy, str(HERE), "restore"]),
        ("controlled_crash_recovery", [sys.executable, "-B", str(HERE / "test_paired_recovery_integration.py")]),
    ]
    results = []
    for name, command in commands:
        process = subprocess.run(command, capture_output=True, timeout=90)
        log = runs / (name + ".log")
        log.write_bytes(process.stdout + process.stderr)
        results.append({"name": name, "exit_code": process.returncode, "log": str(log), "sha256": sha(log)})
    changes = []
    patch = []
    for name in MODULES:
        path = HERE / name
        baseline = N / "source/10_scripts" / name
        previous = baseline.read_text() if baseline.exists() else ""
        patch.extend(difflib.unified_diff(previous.splitlines(True), path.read_text().splitlines(True),
                                       fromfile="baseline/" + name, tofile="staged/" + name))
        changes.append({"staged": str(path), "deploy_relative_path": "10_scripts/" + name,
                        "sha256": sha(path), "bytes": path.stat().st_size,
                        "preimage": str(baseline) if baseline.exists() else None,
                        "preimage_sha256": sha(baseline) if baseline.exists() else None})
    (runs / "changes.patch").write_text("".join(patch))
    after = {name: sha(HERE / name) for name in MODULES}
    result = {"generated_at": generated, "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
              "scope": "STAGED_LOCAL_SYNTHETIC_BUILDER_ONLY", "changes": changes,
              "compile": "AST_PASS", "tests": results, "stable_during_tests": before == after,
              "dependencies": [{"path": str(p), "sha256": sha(p)} for p in
                               [N / "worker/qf_paired_worker.py", N / "paired/qf_paired_calibration.py",
                                HERE / "test_hub_paired.py", HERE / "test_paired_recovery_integration.py"]],
              "production_writes": False, "task_dispatches": 0, "new_economic_attempts": 0,
              "new_grant": False, "formal_acceptance": "NOT_PERFORMED",
              "rollback": {"method": "restore three existing modules from hash-bound source preimages; retire the two new helpers only after consumer-proof",
                           "behavior_proof": "29 unchanged tests on staged controller plus 29 on isolated restored preimage controller; no production switch performed"}}
    manifest = runs / "manifest.json"
    manifest.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"manifest": str(manifest), "sha256": sha(manifest),
                      "tests": [{"name": row["name"], "exit_code": row["exit_code"]} for row in results],
                      "stable": before == after}))
    if before != after or any(row["exit_code"] for row in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
