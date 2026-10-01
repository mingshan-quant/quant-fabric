#!/usr/bin/env python3
"""Run the bounded builder-side tests and persist only their summaries."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
STAGE = Path("/tmp/qf-sidecar-dq-time-boundary-20260830")
DELIVERY = ROOT / "04_reports" / "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
PYTHON = ROOT / "06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def run(name: str, argv: list[str], *, env: dict[str, str] | None = None) -> dict[str, object]:
    completed = subprocess.run(argv, text=True, capture_output=True, env=env, check=False)
    output = completed.stdout + completed.stderr
    return {
        "name": name,
        "argv": argv,
        "returncode": completed.returncode,
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "output_sha256": digest(output),
        "output_tail": output[-2000:],
    }


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = f"{STAGE}:{ROOT / '10_scripts'}"
    tests = [
        run("research_data_time_contract", [str(PYTHON), str(STAGE / "test_research_data_time_contract.py")], env=environment),
        run("research_time_task_admission", [str(PYTHON), str(STAGE / "test_research_time_task_admission.py")], env=environment),
        run("observer_terminal_generic_dedup", [str(PYTHON), str(STAGE / "test_observer_terminal_generic_dedup.py")], env=environment),
        run("sidecar_data_quality_semantics", [str(PYTHON), str(STAGE / "test_sidecar_data_quality_semantics.py")], env=environment),
        run(
            "live_source_compile",
            [
                str(PYTHON), "-m", "py_compile",
                str(ROOT / "10_scripts/research_data_time_contract.py"),
                str(ROOT / "10_scripts/research_opportunity_compiler.py"),
                str(ROOT / "10_scripts/strategy_research_frontend.py"),
                str(ROOT / "10_scripts/strategy_family_candidate_engine.py"),
                str(ROOT / "10_scripts/observer_candidate_bridge.py"),
                str(ROOT / "10_scripts/safe_task_ingestion.py"),
            ],
        ),
    ]
    value = {
        "task_id": "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "scope": "builder-side safety and admission checks only; not independent acceptance",
        "tests": tests,
        "all_pass": all(test["status"] == "PASS" for test in tests),
    }
    DELIVERY.mkdir(parents=True, exist_ok=True)
    write_json(DELIVERY / "BUILDER_TEST_RESULTS.json", value)
    print("builder_tests=" + ("PASS" if value["all_pass"] else "FAIL"))
    return 0 if value["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
