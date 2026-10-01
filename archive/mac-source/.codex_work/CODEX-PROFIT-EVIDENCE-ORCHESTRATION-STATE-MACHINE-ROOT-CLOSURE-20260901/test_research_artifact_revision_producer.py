#!/usr/bin/env python3
"""Offline tests for material research-input revision production."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import tempfile
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
PRODUCER = HERE / "research_artifact_revision_producer.py"


def load_producer(root: Path):
    os.environ["QF_ROOT"] = str(root)
    os.environ["QF_RESEARCH_ARTIFACT_BINDINGS"] = str(root / "09_configs/research_artifact_bindings_v1.json")
    os.environ["QF_FREQTRADE_PYTHON"] = str(Path(os.sys.executable))
    spec = importlib.util.spec_from_file_location("qf_test_revision_producer", PRODUCER)
    if spec is None or spec.loader is None:
        raise RuntimeError("producer_import_spec_missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")


def make_binding(root: Path) -> None:
    rows = [[0, 1], [1000, 2], [2000, 3]]
    for name in ("a", "b"):
        write_json(root / "sources" / f"{name}.json", rows)
    binding = {
        "schema_version": "research_artifact_binding_registry_v1",
        "bindings": [{
            "enabled": True,
            "binding_id": "test-binding",
            "artifact_id": "test-artifact",
            "artifact_type": "test_input",
            "producer_node": "cloud-hub-01",
            "consumer_nodes": ["local-01"],
            "source_mode": "hub_prepared_offline",
            "source_identity": "hub_retained_research_archive",
            "delivery_base_url": "https://hub.example/api/research-artifact",
            "requested_window": {
                "start_inclusive_ms": 0,
                "end_exclusive_ms": 3000,
            },
            "research_identity": {
                "candidate_id": "test-candidate",
                "strategy_contract_sha256": "contract",
            },
            "time_semantics": "start_inclusive_end_exclusive_utc_v1",
            "components": [
                {
                    "component": name,
                    "source_path": f"sources/{name}.json",
                    "source_format": "json_rows_v1",
                    "artifact_path": f"data/{name}.json",
                    "expected_cadence_ms": 1000,
                    "timestamp_alignment": "snap_to_expected_grid_within_tolerance",
                    "timestamp_tolerance_ms": 5,
                    "value_columns": ["value"],
                }
                for name in ("a", "b")
            ],
        }],
    }
    write_json(root / "09_configs/research_artifact_bindings_v1.json", binding)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="qf-revision-test-") as directory:
        root = Path(directory)
        make_binding(root)
        producer = load_producer(root)

        preview = producer.run(write=False)
        assert preview["status"] == "OK", preview
        assert preview["decisions"][0]["status"] == "WOULD_PUBLISH", preview
        assert not (root / "11_packages/research_artifacts").exists()

        first = producer.run(write=True)
        decision = first["decisions"][0]
        assert decision["status"] == "PUBLISHED", first
        assert decision["version"] == "v1", first
        latest = decision["latest"]
        manifest_path = root / "11_packages/research_artifacts" / latest["manifest_filename"]
        bundle_path = root / "11_packages/research_artifacts" / latest["bundle_filename"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert latest["manifest_sha256"] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        assert latest["bundle_sha256"] == hashlib.sha256(bundle_path.read_bytes()).hexdigest()
        assert manifest["distribution"]["manifest_url"].endswith(manifest_path.name)
        assert manifest["schema_version"] == "quant_fabric_research_input_artifact_v1"
        assert manifest["source_identity"] == "hub_retained_research_archive"
        assert manifest["source_provenance"] == "Hub-local retained source files; no network fetch or fill during packaging"
        assert manifest["acquisition"] == {
            "acquired_at_utc": manifest["assembled_at_utc"],
            "method": "hub_prepared_from_retained_archive",
            "network_fetch_during_packaging": False,
        }
        assert manifest["requested_window"]["semantics"] == "start_inclusive_end_exclusive_utc_v1"
        assert manifest["time_semantics"] == {
            "boundary": "start_inclusive_end_exclusive_utc_v1",
            "event_time_field": "row[0]",
            "timestamp_unit": "milliseconds",
            "timezone": "UTC",
        }
        assert manifest["semantic_separation"] == {
            "file_integrity": "transport/member hashes",
            "data_completeness": "consumer continuity or declared exclusion semantics",
            "time_semantic_validity": "UTC boundaries and declared cadence/event semantics",
            "research_identity_validity": "task-bound identity hash",
            "economic_evidence": "not_proven_by_artifact",
        }
        assert all("first_timestamp_ms" in item and "last_timestamp_ms" in item for item in manifest["components"])
        with zipfile.ZipFile(bundle_path) as archive:
            assert sorted(archive.namelist()) == ["data/a.json", "data/b.json", "manifest.json"]
            assert archive.read("manifest.json") == manifest_path.read_bytes()

        # Small exchange-event timestamp jitter is explicitly normalized to
        # the declared grid, without creating a new material revision.
        write_json(root / "sources/a.json", [[0, 1], [1001, 2], [2000, 3]])
        jitter = producer.run(write=True)
        assert jitter["decisions"][0]["status"] == "UNCHANGED", jitter

        # Jitter outside the declared bound is a hard data-quality failure.
        write_json(root / "sources/a.json", [[0, 1], [1010, 2], [2000, 3]])
        rejected_jitter = producer.run(write=False)
        assert rejected_jitter["decisions"][0]["status"] == "FAIL_CLOSED", rejected_jitter

        # A source mutation outside the bound research window is provenance
        # noise, not a material input change and must not create a revision.
        write_json(root / "sources/a.json", [[0, 1], [1000, 2], [2000, 3], [9000, 999]])
        unchanged = producer.run(write=True)
        assert unchanged["decisions"][0]["status"] == "UNCHANGED", unchanged

        # A value mutation inside the bound window is material and publishes
        # a new immutable revision while retaining v1.
        write_json(root / "sources/a.json", [[0, 1], [1000, 22], [2000, 3], [9000, 999]])
        second = producer.run(write=True)
        decision2 = second["decisions"][0]
        assert decision2["status"] == "PUBLISHED", second
        assert decision2["version"] == "v2", second
        assert manifest_path.exists(), "v1 was overwritten or removed"
        assert len(list((root / "11_packages/research_artifacts").glob("*.json"))) == 2

        # The receiving-side bundle identity is the content hash, not a
        # producer-supplied claim.
        assert decision2["latest"]["bundle_sha256"] == hashlib.sha256(
            (root / "11_packages/research_artifacts" / decision2["latest"]["bundle_filename"]).read_bytes()
        ).hexdigest()

    # A protected in-flight lineage holds a material observation but must not
    # advance the last-published baseline.  Releasing the guard later must
    # publish the held material revision rather than report it unchanged.
    with tempfile.TemporaryDirectory(prefix="qf-protected-revision-test-") as directory:
        root = Path(directory)
        make_binding(root)
        producer = load_producer(root)
        assert producer.run(write=True)["decisions"][0]["status"] == "PUBLISHED"
        registry_path = root / "09_configs/research_artifact_bindings_v1.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        registry["bindings"][0]["current_run_protection"] = {
            "mode": "preserve_existing_revision",
            "revisions": ["v1"],
            "task_ids": ["active-task"],
        }
        write_json(registry_path, registry)
        write_json(root / "14_ledgers/tasks.jsonl", {"task_id": "active-task", "status": "running"})
        first_state = json.loads((root / "14_ledgers/research_artifact_publication_state.json").read_text())
        first_sig = first_state["bindings"]["test-binding"]["material_signature_sha256"]
        write_json(root / "sources/a.json", [[0, 1], [1000, 22], [2000, 3]])
        held = producer.run(write=True)["decisions"][0]
        assert held["status"] == "PROTECTED_REVISION_HOLD", held
        held_state = json.loads((root / "14_ledgers/research_artifact_publication_state.json").read_text())
        held_binding = held_state["bindings"]["test-binding"]
        assert held_binding["material_signature_sha256"] == first_sig
        assert held_binding["observed_material_signature_sha256"] != first_sig
        # A terminal task no longer protects an in-flight revision.  The
        # producer must be able to publish the material input that was held
        # while the task was active, without requiring manual guard removal.
        write_json(root / "14_ledgers/tasks.jsonl", {"task_id": "active-task", "status": "failed"})
        released_after_terminal = producer.run(write=True)["decisions"][0]
        assert released_after_terminal["status"] == "PUBLISHED", released_after_terminal
        assert released_after_terminal["version"] == "v2", released_after_terminal
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        registry["bindings"][0].pop("current_run_protection")
        write_json(registry_path, registry)
        released = producer.run(write=True)["decisions"][0]
        assert released["status"] == "UNCHANGED", released

    print("research_artifact_revision_producer: PASS")


if __name__ == "__main__":
    main()
