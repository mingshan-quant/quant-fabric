#!/usr/bin/env python3
"""Exercise the production artifact producer against a disposable root."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


PRODUCER = "/opt/quant-fabric/10_scripts/research_artifact_revision_producer.py"
PYTHON = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python"
START = 0
END = 3 * 60 * 60 * 1000
TIMESTAMPS = [0, 60 * 60 * 1000, 2 * 60 * 60 * 1000]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def binding(root: Path) -> dict[str, object]:
    components = []
    for name, values in (("price", [100.0, 101.0, 102.0]), ("funding", [0.01, 0.02, 0.03])):
        components.append({
            "component": name,
            "source_path": f"source/{name}.json",
            "artifact_path": f"data/{name}.json",
            "source_format": "json_rows_v1",
            "artifact_type": "quant_test_rows_v1",
            "expected_cadence_ms": 60 * 60 * 1000,
            "timestamp_alignment": "exact",
            "event_semantics": "utc_event_time",
            "value_columns": ["value"],
        })
        write_json(root / "source" / f"{name}.json", [[ts, value] for ts, value in zip(TIMESTAMPS, values)])
    return {
        "schema_version": "research_artifact_binding_registry_v1",
        "bindings": [{
            "binding_id": "test-binding-source-change",
            "enabled": True,
            "artifact_id": "test-source-change-artifact",
            "artifact_type": "quant_test_artifact_v1",
            "producer_node": "cloud-hub-01",
            "consumer_nodes": ["local-01"],
            "source_mode": "hub_prepared_offline",
            "source_identity": "disposable_test_source",
            "requested_window": {
                "start_inclusive_ms": START,
                "end_exclusive_ms": END,
                "semantics": "start_inclusive_end_exclusive_utc_v1",
            },
            "research_identity": {
                "candidate_id": "test-source-change-candidate",
                "strategy_artifact_sha256": "a" * 64,
            },
            "components": components,
            "expected_cadence_ms": {"price": 60 * 60 * 1000, "funding": 60 * 60 * 1000},
            "completeness_policy": "all_components_complete_required",
            "duplicate_policy": "duplicate_timestamp_reject",
            "missing_data_policy": "no_fill_fail_closed",
            "transformation_lineage": ["test_exact_source_resolution", "no_fill_no_interpolation"],
        }],
    }


def invoke(root: Path, dry_run: bool = False) -> dict[str, object]:
    env = os.environ.copy()
    env.update({
        "QF_ROOT": str(root),
        "QF_RESEARCH_ARTIFACT_BINDINGS": str(root / "bindings.json"),
        "QF_RESEARCH_ARTIFACT_PRODUCER_LOCK": str(root / "producer.lock"),
        "QF_FREQTRADE_PYTHON": PYTHON,
    })
    command = [PYTHON, PRODUCER]
    if dry_run:
        command.append("--dry-run")
    completed = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    if completed.returncode not in (0, 2):
        raise RuntimeError(completed.stderr or completed.stdout)
    payload = json.loads(completed.stdout)
    return {
        "returncode": completed.returncode,
        "status": payload.get("status"),
        "decision": (payload.get("decisions") or [{}])[0],
        "published_count": payload.get("published_count"),
        "fail_closed_count": payload.get("fail_closed_count"),
    }


def main() -> int:
    temp = Path(tempfile.mkdtemp(prefix="qf-artifact-revision-test-"))
    try:
        write_json(temp / "bindings.json", binding(temp))
        initial_dry_run = invoke(temp, dry_run=True)
        initial_publish = invoke(temp)

        price_path = temp / "source" / "price.json"
        rows = json.loads(price_path.read_text(encoding="utf-8"))
        rows[1][1] = 999.0
        write_json(price_path, rows)
        material_change_publish = invoke(temp)
        unchanged_replay = invoke(temp)

        rows = json.loads(price_path.read_text(encoding="utf-8"))
        rows.pop(1)
        write_json(price_path, rows)
        incomplete_source = invoke(temp)

        report = {
            "test": "source_fact_change_to_formal_artifact_revision",
            "producer": PRODUCER,
            "initial_dry_run": initial_dry_run,
            "initial_publish": initial_publish,
            "material_change_publish": material_change_publish,
            "unchanged_replay": unchanged_replay,
            "incomplete_source": incomplete_source,
            "assertions": {
                "dry_run_would_publish": initial_dry_run["decision"].get("status") == "WOULD_PUBLISH",
                "initial_v1_published": initial_publish["decision"].get("version") == "v1",
                "material_change_v2_published": material_change_publish["decision"].get("version") == "v2",
                "replay_unchanged": unchanged_replay["decision"].get("status") == "UNCHANGED",
                "incomplete_source_fail_closed": incomplete_source["decision"].get("status") == "FAIL_CLOSED",
                "no_fill_policy": incomplete_source["decision"].get("reason") == "source_or_data_quality_rejected",
            },
        }
        report["pass"] = all(report["assertions"].values())
        output = os.environ.get("QF_TEST_REPORT")
        if output:
            write_json(Path(output), report)
        print(json.dumps(report, sort_keys=True))
        return 0 if report["pass"] else 1
    finally:
        shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
