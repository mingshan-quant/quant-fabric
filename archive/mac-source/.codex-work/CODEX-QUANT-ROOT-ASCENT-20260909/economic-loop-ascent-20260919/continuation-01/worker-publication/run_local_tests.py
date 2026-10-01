"""Run offline tests and preserve raw outputs with exact tested-source hashes."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import prepare_publication as prep

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-version", type=int)
    args = parser.parse_args()
    start = datetime.now(timezone.utc)
    out = HERE / "test-evidence" / start.strftime("%Y%m%dT%H%M%S.%fZ")
    commands = [(HERE, "test_prepare_publication")]
    sources = [HERE / name for name in (
        "prepare_publication.py", "test_prepare_publication.py", "run_local_tests.py", "publication_addition_tests.txt",
    )]
    if args.target_version is not None:
        prep.require(args.target_version not in prep.HELD_TARGETS, "target_on_hold")
        stage = HERE / "targets" / f"v{args.target_version}"
        prep.require((stage / "preparation-receipt.json").is_file(), "target_not_prepared")
        commands.append((stage, f"test_publication{args.target_version}"))
        sources.extend(stage / name for name in (
            f"publish_worker_v{args.target_version}.py", f"test_publication{args.target_version}.py",
            "preparation-receipt.json",
        ))
    pins = {str(path.relative_to(HERE)): prep.sha(prep.read(path)) for path in sources}
    runs = []
    for cwd, module in commands:
        command = [sys.executable, "-B", "-m", "unittest", module, "-v"]
        result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=180,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        for name, raw in ((module + ".stdout", result.stdout), (module + ".stderr", result.stderr)):
            prep.freeze(out / name, raw)
        runs.append({"command": command, "cwd": str(cwd), "exit_code": result.returncode,
                     "stdout_sha256": prep.sha(result.stdout), "stderr_sha256": prep.sha(result.stderr)})
    prep.require(all(prep.sha(prep.read(HERE / name)) == digest for name, digest in pins.items()),
                 "tested_sources_changed_during_run")
    receipt = {
        "schema_version": "worker_publication_offline_test_receipt_v1",
        "started_at": start.isoformat(), "finished_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version, "platform": platform.platform(), "sources": pins, "runs": runs,
        "status": "OFFLINE_TESTS_PASS" if all(r["exit_code"] == 0 for r in runs) else "OFFLINE_TESTS_FAIL",
        "target_version_tested": args.target_version,
        "synthetic_fixture_version": 9001, "synthetic_fixture_is_deployment": False,
        "native_worker_execution": False, "network_calls": 0, "production_calls": 0,
        "independent_acceptance": False,
    }
    raw = prep.enc(receipt) + b"\n"
    prep.freeze(out / "receipt.json", raw)
    print(json.dumps({"status": receipt["status"], "receipt": str(out / "receipt.json"),
                      "sha256": prep.sha(raw)}, indent=2))
    return 0 if receipt["status"] == "OFFLINE_TESTS_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
