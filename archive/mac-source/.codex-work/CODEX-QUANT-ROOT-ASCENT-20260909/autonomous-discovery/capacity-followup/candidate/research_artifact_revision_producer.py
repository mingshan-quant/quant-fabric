#!/usr/bin/env python3
"""Publish immutable Hub research-input revisions from explicit source bindings.

This is an artifact-supply projection, not a task writer or economic acceptor.
It never discovers source files by glob, never fills observations, and never
uses a producer-provided hash as the receiving-side truth.  A binding names the
exact source, transformation, identity and time window.  A material source
change either publishes a new immutable revision or records a fail-closed
decision.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric")).resolve()
BINDINGS = Path(os.environ.get(
    "QF_RESEARCH_ARTIFACT_BINDINGS",
    str(ROOT / "09_configs/research_artifact_bindings_v1.json"),
)).resolve()
ARTIFACT_DIR = ROOT / "11_packages/research_artifacts"
LEDGER_DIR = ROOT / "14_ledgers"
PUBLICATION_STATE = LEDGER_DIR / "research_artifact_publication_state.json"
PUBLICATION_LEDGER = LEDGER_DIR / "research_artifact_publication_ledger.jsonl"
LOCK_PATH = Path(os.environ.get(
    "QF_RESEARCH_ARTIFACT_PRODUCER_LOCK",
    "/run/lock/quant-fabric-research-artifact-producer.lock",
))
DEFAULT_PYTHON = Path(os.environ.get(
    "QF_FREQTRADE_PYTHON",
    str(ROOT / "06_services/freqtrade/venv/bin/python"),
))
SCHEMA_VERSION = "research_artifact_binding_registry_v1"
ARTIFACT_SCHEMA_VERSION = "quant_fabric_research_input_artifact_v1"
PUBLICATION_SCHEMA_VERSION = "research_artifact_publication_state_v1"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VERSION_RE = re.compile(r"^v([0-9]+)$")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def stable_hash(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in lines[-12000:]:
        try:
            value = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def append_once(path: Path, event: dict[str, Any]) -> bool:
    event_id = str(event.get("publication_id") or event.get("event_id") or "")
    if not event_id:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, ensure_ascii=True, sort_keys=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        for existing in handle:
            try:
                row = json.loads(existing)
            except (ValueError, TypeError):
                continue
            if str(row.get("publication_id") or row.get("event_id") or "") == event_id:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                return False
        handle.seek(0, os.SEEK_END)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True).encode("utf-8") + b"\n")
    os.replace(temporary, path)


def relative_source_path(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)).replace(os.sep, "/")


def resolve_source(path_value: Any) -> tuple[Path | None, str | None]:
    raw = Path(str(path_value or ""))
    candidate = raw if raw.is_absolute() else ROOT / raw
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(ROOT)
    except (OSError, ValueError):
        return None, "source_missing_or_outside_root"
    if not resolved.is_file():
        return None, "source_not_file"
    return resolved, None


def parse_ms(value: Any) -> int | None:
    try:
        integer = int(value)
    except (TypeError, ValueError):
        return None
    return integer


def existing_versions(artifact_id: str) -> list[tuple[int, Path]]:
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", artifact_id)
    found: list[tuple[int, Path]] = []
    for path in ARTIFACT_DIR.glob(f"qf_research_artifact_{safe_id}_v*.json"):
        match = re.search(r"_v([0-9]+)\.json$", path.name)
        if not match:
            continue
        found.append((int(match.group(1)), path))
    return sorted(found)


def read_tasks() -> list[dict[str, Any]]:
    return read_jsonl(LEDGER_DIR / "tasks.jsonl")


TERMINAL_TASK_STATUSES = {
    "completed",
    "failed",
    "partial",
    "archived",
    "superseded",
    "cancelled",
    "skipped",
}


def protected_revision(
    binding: dict[str, Any],
    version: str,
    existing_revisions: list[tuple[int, Path]],
) -> dict[str, Any] | None:
    guard = binding.get("current_run_protection")
    if not isinstance(guard, dict) or guard.get("mode") != "preserve_existing_revision":
        return None
    revisions = {str(item) for item in guard.get("revisions") or []}
    existing_names = {f"v{number}" for number, _ in existing_revisions}
    if version not in revisions and not (existing_names & revisions):
        return None
    task_ids = {str(item) for item in guard.get("task_ids") or [] if str(item)}
    if not task_ids:
        return {"reason": str(guard.get("reason") or "explicit_revision_protection")}
    latest_status: dict[str, str] = {}
    for row in read_tasks():
        task_id = str(row.get("task_id") or "")
        if task_id in task_ids:
            latest_status[task_id] = str(row.get("status") or "").strip().lower()
    active = {
        task_id
        for task_id, status in latest_status.items()
        if not status or status not in TERMINAL_TASK_STATUSES
    }
    if active:
        return {
            "reason": str(guard.get("reason") or "current_task_preservation"),
            "task_ids": sorted(active),
            "task_statuses": {task_id: latest_status[task_id] for task_id in sorted(active)},
        }
    return None


def _child_rows(source: Path, component: dict[str, Any], start_ms: int, end_ms: int) -> list[list[Any]]:
    """Read Feather only in the existing isolated Freqtrade research runtime."""
    script = r'''
import json, math, sys
import pandas as pd

source = sys.argv[1]
spec = json.loads(sys.argv[2])
start_ms = int(sys.argv[3])
end_ms = int(sys.argv[4])
df = pd.read_feather(source)
timestamp_column = str(spec.get("timestamp_column") or "date")
value_columns = [str(v) for v in spec.get("value_columns") or ["open", "high", "low", "close", "volume"]]
if timestamp_column not in df.columns or any(name not in df.columns for name in value_columns):
    raise ValueError("source_columns_missing")
rows = []
for record in df[[timestamp_column, *value_columns]].itertuples(index=False, name=None):
    raw_timestamp = record[0]
    timestamp = pd.Timestamp(raw_timestamp)
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    timestamp_ms = int(timestamp.value // 1_000_000)
    if not start_ms <= timestamp_ms < end_ms:
        continue
    values = []
    for value in record[1:]:
        if value is None:
            raise ValueError("source_null_or_nan")
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            raise ValueError("source_non_numeric")
        if not math.isfinite(numeric):
            raise ValueError("source_null_or_nan")
        values.append(numeric)
    rows.append([timestamp_ms, *values])
print(json.dumps(rows, ensure_ascii=True, separators=(",", ":"), allow_nan=False))
'''
    interpreter = Path(os.environ.get("QF_FREQTRADE_PYTHON", str(DEFAULT_PYTHON)))
    if not interpreter.is_file():
        raise RuntimeError("freqtrade_research_python_missing")
    completed = subprocess.run(
        [str(interpreter), "-c", script, str(source), json.dumps(component, sort_keys=True), str(start_ms), str(end_ms)],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "child_reader_failed")[-500:]
        raise RuntimeError(f"feather_reader_failed:{detail}")
    value = json.loads(completed.stdout)
    if not isinstance(value, list):
        raise ValueError("feather_reader_result_not_list")
    return value


def source_rows(source: Path, component: dict[str, Any], start_ms: int, end_ms: int) -> list[list[Any]]:
    source_format = str(component.get("source_format") or "")
    if source_format == "feather_pandas":
        rows = _child_rows(source, component, start_ms, end_ms)
        return align_rows(rows, component, start_ms, end_ms)
    if source_format != "json_rows_v1":
        raise ValueError("unsupported_source_format")
    value = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError("json_rows_source_not_list")
    result: list[list[Any]] = []
    for row in value:
        if not isinstance(row, list) or len(row) < 2:
            raise ValueError("json_rows_source_bad_row")
        timestamp = parse_ms(row[0])
        if timestamp is None:
            raise ValueError("json_rows_source_bad_timestamp")
        if start_ms <= timestamp < end_ms:
            values = []
            for item in row[1:]:
                if item is None or isinstance(item, bool):
                    raise ValueError("json_rows_source_null_or_boolean")
                try:
                    number = float(item)
                except (TypeError, ValueError):
                    raise ValueError("json_rows_source_non_numeric")
                if number != number or number in (float("inf"), float("-inf")):
                    raise ValueError("json_rows_source_nan_or_infinite")
                values.append(number)
            result.append([timestamp, *values])
    return align_rows(result, component, start_ms, end_ms)


def align_rows(
    rows: list[list[Any]],
    component: dict[str, Any],
    start_ms: int,
    end_ms: int,
) -> list[list[Any]]:
    """Apply only an explicitly declared, outcome-blind timestamp mapping.

    Exchange event feeds can carry small transport/serialization jitter around
    a deterministic cadence.  Such jitter is not a missing event.  The binding
    may authorize snapping to the expected grid within a bounded tolerance;
    every other component remains exact and fail-closed.
    """
    policy = str(component.get("timestamp_alignment") or "exact")
    if policy == "exact":
        return rows
    if policy != "snap_to_expected_grid_within_tolerance":
        raise ValueError("timestamp_alignment_policy_invalid")
    cadence = parse_ms(component.get("expected_cadence_ms"))
    tolerance = parse_ms(component.get("timestamp_tolerance_ms"))
    if cadence is None or cadence <= 0 or tolerance is None or tolerance < 0:
        raise ValueError("timestamp_alignment_parameters_invalid")
    aligned: list[list[Any]] = []
    for row in rows:
        timestamp = parse_ms(row[0]) if row else None
        if timestamp is None:
            raise ValueError("timestamp_alignment_timestamp_invalid")
        offset = timestamp - start_ms
        index = (offset + cadence // 2) // cadence
        expected = start_ms + index * cadence
        if abs(timestamp - expected) > tolerance or not start_ms <= expected < end_ms:
            raise ValueError("timestamp_alignment_tolerance_exceeded")
        aligned.append([expected, *row[1:]])
    return aligned


def validate_rows(rows: list[list[Any]], component: dict[str, Any], start_ms: int, end_ms: int) -> dict[str, Any]:
    cadence = parse_ms(component.get("expected_cadence_ms"))
    if cadence is None or cadence <= 0:
        return {"passed": False, "reason": "expected_cadence_invalid", "row_count": len(rows)}
    timestamps: list[int] = []
    malformed = 0
    for row in rows:
        if not isinstance(row, list) or not row or parse_ms(row[0]) is None:
            malformed += 1
            continue
        timestamps.append(int(row[0]))
    duplicates = len(timestamps) - len(set(timestamps))
    sorted_ok = timestamps == sorted(timestamps) and all(a < b for a, b in zip(timestamps, timestamps[1:]))
    out_of_window = sum(1 for timestamp in timestamps if not start_ms <= timestamp < end_ms)
    gaps = [b - a for a, b in zip(timestamps, timestamps[1:]) if b - a != cadence]
    expected_rows = (end_ms - start_ms) // cadence if (end_ms - start_ms) % cadence == 0 else None
    boundary_ok = bool(timestamps) and timestamps[0] == start_ms and timestamps[-1] == end_ms - cadence
    complete = bool(
        not malformed and not duplicates and sorted_ok and not out_of_window
        and not gaps and expected_rows is not None and len(timestamps) == expected_rows and boundary_ok
    )
    return {
        "passed": complete,
        "data_completeness": "complete" if complete else "partial",
        "row_count": len(rows),
        "expected_rows": expected_rows,
        "first_timestamp_ms": timestamps[0] if timestamps else None,
        "last_timestamp_ms": timestamps[-1] if timestamps else None,
        "duplicate_count": duplicates,
        "malformed_count": malformed,
        "out_of_window_count": out_of_window,
        "sorted": sorted_ok,
        "gap_count": len(gaps),
        "gap_samples_ms": gaps[:20],
        "boundary_ok": boundary_ok,
        "expected_cadence_ms": cadence,
        "timestamp_alignment": str(component.get("timestamp_alignment") or "exact"),
        "timestamp_tolerance_ms": parse_ms(component.get("timestamp_tolerance_ms")) or 0,
    }


def row_bytes(rows: list[list[Any]]) -> bytes:
    return json.dumps(rows, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def zip_bytes(members: list[tuple[str, bytes]]) -> bytes:
    from io import BytesIO

    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, payload in members:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, payload)
    return output.getvalue()


def build_manifest(
    binding: dict[str, Any],
    version: str,
    components: list[dict[str, Any]],
    material_signature: str,
    assembled_at: str,
) -> dict[str, Any]:
    coverage = {
        str(component["component"]): component["coverage"]
        for component in components
    }
    requested_window = dict(binding["requested_window"])
    requested_window.setdefault("semantics", "start_inclusive_end_exclusive_utc_v1")
    time_semantics = {
        "boundary": "start_inclusive_end_exclusive_utc_v1",
        "event_time_field": "row[0]",
        "timestamp_unit": "milliseconds",
        "timezone": "UTC",
    }
    return {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "artifact_id": binding["artifact_id"],
        "artifact_version": version,
        "artifact_type": binding.get("artifact_type") or "freqtrade_offline_research_input",
        "binding_id": binding["binding_id"],
        "publication_state": "IMMUTABLE_PUBLISHED",
        "assembled_at_utc": assembled_at,
        "producer_node": binding.get("producer_node") or "cloud-hub-01",
        "consumer_nodes": binding.get("consumer_nodes") or [],
        "source_mode": binding.get("source_mode") or "hub_prepared_offline",
        "source_identity": binding.get("source_identity") or "hub_retained_research_archive",
        "source_provenance": "Hub-local retained source files; no network fetch or fill during packaging",
        "acquisition": {
            "acquired_at_utc": assembled_at,
            "method": "hub_prepared_from_retained_archive",
            "network_fetch_during_packaging": False,
        },
        "material_signature_sha256": material_signature,
        "research_identity": binding.get("research_identity") or {},
        "research_identity_sha256": stable_hash(binding.get("research_identity") or {}),
        "requested_window": requested_window,
        "actual_coverage": coverage,
        "expected_cadence_ms": binding.get("expected_cadence_ms") or {},
        "completeness_policy": binding.get("completeness_policy") or "all_components_complete_required",
        "duplicate_policy": binding.get("duplicate_policy") or "duplicate_timestamp_reject",
        "missing_data_policy": binding.get("missing_data_policy") or "no_fill_fail_closed",
        "fill_policy": "forbidden",
        "future_data_policy": "requested_end_exclusive_reject",
        "time_semantics": time_semantics,
        "semantic_separation": {
            "file_integrity": "transport/member hashes",
            "data_completeness": "consumer continuity or declared exclusion semantics",
            "time_semantic_validity": "UTC boundaries and declared cadence/event semantics",
            "research_identity_validity": "task-bound identity hash",
            "economic_evidence": "not_proven_by_artifact",
        },
        "transformation_lineage": binding.get("transformation_lineage") or [
            "exact_source_path_resolution",
            "UTC_timestamp_ms_normalization",
            "window_filter_start_inclusive_end_exclusive",
            "freqtrade_json_rows_v1_serialization",
            "no_fill_no_interpolation",
        ],
        "components": components,
    }


def component_record(binding: dict[str, Any], component: dict[str, Any], source: Path, rows: list[list[Any]], payload: bytes, quality: dict[str, Any]) -> dict[str, Any]:
    start_ms = int(binding["requested_window"]["start_inclusive_ms"])
    end_ms = int(binding["requested_window"]["end_exclusive_ms"])
    artifact_path = str(component["artifact_path"])
    return {
        "component": component["component"],
        "artifact_path": artifact_path,
        "artifact_type": component.get("artifact_type") or "freqtrade_json_rows_v1",
        "pair": component.get("pair") or binding.get("pair"),
        "timeframe": component.get("timeframe") or binding.get("timeframe"),
        "event_semantics": component.get("event_semantics") or "utc_bar_open_time",
        "expected_cadence_ms": quality["expected_cadence_ms"],
        "timestamp_alignment": quality.get("timestamp_alignment") or "exact",
        "timestamp_tolerance_ms": quality.get("timestamp_tolerance_ms") or 0,
        "row_count": len(rows),
        "byte_size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "first_timestamp_ms": quality["first_timestamp_ms"],
        "last_timestamp_ms": quality["last_timestamp_ms"],
        "coverage": {
            "start_inclusive_ms": start_ms,
            "end_exclusive_ms": end_ms,
            "requested_window_start_ms": start_ms,
            "requested_window_end_exclusive_ms": end_ms,
            "first_timestamp_ms": quality["first_timestamp_ms"],
            "last_timestamp_ms": quality["last_timestamp_ms"],
        },
        "data_completeness": quality["data_completeness"],
        "quality": quality,
        "duplicate_policy": binding.get("duplicate_policy") or "duplicate_timestamp_reject",
        "missing_data_policy": binding.get("missing_data_policy") or "no_fill_fail_closed",
        "time_boundary": "start_inclusive_end_exclusive_utc_v1",
        "transformations": component.get("transformations") or [],
        "source": {
            "identity": binding.get("source_identity") or "hub_retained_research_archive",
            "producing_node": binding.get("producer_node") or "cloud-hub-01",
            "source_path": relative_source_path(source),
            "source_path_basename": source.name,
            "source_sha256": sha256_file(source),
            "observed_at_utc": now_iso(),
            "provenance": "Exact registry path; source bytes hashed at publication; no source glob or alternate-path fallback",
        },
    }


def publish(
    binding: dict[str, Any],
    previous: dict[str, Any],
    *,
    write: bool = True,
) -> dict[str, Any]:
    binding_id = str(binding.get("binding_id") or "")
    artifact_id = str(binding.get("artifact_id") or "")
    decision: dict[str, Any] = {
        "binding_id": binding_id,
        "artifact_id": artifact_id,
        "observed_at_utc": now_iso(),
        "status": "REJECTED",
        "published": False,
        "source_mode": binding.get("source_mode"),
    }
    if not binding.get("enabled", True):
        decision.update(status="DISABLED", reason=str(binding.get("disabled_reason") or "binding_disabled"))
        return decision
    if not binding_id or not artifact_id or not isinstance(binding.get("requested_window"), dict):
        decision.update(reason="binding_identity_or_window_invalid")
        return decision
    try:
        start_ms = int(binding["requested_window"]["start_inclusive_ms"])
        end_ms = int(binding["requested_window"]["end_exclusive_ms"])
    except (KeyError, TypeError, ValueError):
        decision.update(reason="binding_window_invalid")
        return decision
    if start_ms >= end_ms:
        decision.update(reason="binding_window_reversed")
        return decision
    components = binding.get("components")
    if not isinstance(components, list) or not components:
        decision.update(reason="binding_components_missing")
        return decision

    source_records: list[tuple[dict[str, Any], Path, list[list[Any]], bytes, dict[str, Any]]] = []
    errors: list[str] = []
    for component in components:
        if not isinstance(component, dict) or not component.get("component") or not component.get("artifact_path"):
            errors.append("component_binding_invalid")
            continue
        source, error = resolve_source(component.get("source_path"))
        if source is None:
            errors.append(f"{component.get('component')}:{error}")
            continue
        try:
            rows = source_rows(source, component, start_ms, end_ms)
            quality = validate_rows(rows, component, start_ms, end_ms)
            payload = row_bytes(rows)
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            errors.append(f"{component.get('component')}:source_read_failed:{type(exc).__name__}:{exc}")
            continue
        source_records.append((component, source, rows, payload, quality))
        if not quality.get("passed"):
            errors.append(f"{component.get('component')}:data_quality_incomplete")
    if errors or len(source_records) != len(components):
        decision.update(
            status="FAIL_CLOSED",
            reason="source_or_data_quality_rejected",
            errors=errors,
            source_records=len(source_records),
            required_records=len(components),
        )
        return decision

    records = [component_record(binding, c, source, rows, payload, quality) for c, source, rows, payload, quality in source_records]
    material_input = {
        "binding_id": binding_id,
        "artifact_id": artifact_id,
        "requested_window": binding["requested_window"],
        "research_identity": binding.get("research_identity") or {},
        "source_mode": binding.get("source_mode") or "hub_prepared_offline",
        "components": [
            {
                "component": record["component"],
                "source_path": record["source"]["source_path"],
                "rows_sha256": record["sha256"],
                "quality": record["quality"],
            }
            for record in records
        ],
    }
    material_signature = stable_hash(material_input)
    decision.update(
        material_signature_sha256=material_signature,
        source_hashes={record["component"]: record["source"]["source_sha256"] for record in records},
        component_quality={record["component"]: record["quality"] for record in records},
    )

    prior_binding = previous.get("bindings", {}).get(binding_id) if isinstance(previous.get("bindings"), dict) else {}
    prior_binding = prior_binding if isinstance(prior_binding, dict) else {}
    # Only a actually published revision is a material-signature baseline.
    # A protected observation must not be mistaken for publication, otherwise
    # removing the temporary preservation guard could permanently suppress the
    # revision that was intentionally held back.
    published_baseline = (
        str(prior_binding.get("material_signature_sha256") or "")
        if prior_binding.get("published") and isinstance(prior_binding.get("latest"), dict)
        else ""
    )
    if published_baseline == material_signature:
        decision.update(status="UNCHANGED", reason="material_signature_unchanged", latest=prior_binding.get("latest"))
        return decision

    revisions = existing_versions(artifact_id)
    max_version = max((number for number, _ in revisions), default=0)
    version = f"v{max_version + 1}"
    guard = protected_revision(binding, version, revisions)
    if guard:
        decision.update(status="PROTECTED_REVISION_HOLD", reason=guard.get("reason"), protected_task_ids=guard.get("task_ids") or [], candidate_revision=version, existing_revisions=[f"v{n}" for n, _ in revisions])
        return decision

    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", artifact_id)
    manifest_path = ARTIFACT_DIR / f"qf_research_artifact_{safe_id}_{version}.json"
    bundle_path = ARTIFACT_DIR / f"qf_research_artifact_{safe_id}_{version}.zip"
    manifest = build_manifest(binding, version, records, material_signature, now_iso())
    delivery_base_url = str(binding.get("delivery_base_url") or "").rstrip("/")
    manifest["distribution"] = {
        "manifest_filename": manifest_path.name,
        "bundle_filename": bundle_path.name,
        "manifest_url": f"{delivery_base_url}/{manifest_path.name}" if delivery_base_url else "",
        "bundle_url": f"{delivery_base_url}/{bundle_path.name}" if delivery_base_url else "",
        "delivery_mode": "static_authenticated_or_allowlisted_artifact_endpoint",
        "realtime_proxy": False,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    bundle_members = [(record["artifact_path"], payload) for (_, _, _, payload, _), record in zip(source_records, records)]
    bundle_members.append(("manifest.json", manifest_bytes))
    bundle_bytes = zip_bytes(bundle_members)
    if manifest_path.exists() or bundle_path.exists():
        decision.update(status="FAIL_CLOSED", reason="immutable_revision_path_already_exists", version=version)
        return decision
    if not write:
        decision.update(
            status="WOULD_PUBLISH",
            published=False,
            version=version,
            preview={
                "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
                "manifest_filename": manifest_path.name,
                "bundle_filename": bundle_path.name,
            },
        )
        return decision
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + f".{os.getpid()}.tmp")
    bundle_tmp = bundle_path.with_suffix(bundle_path.suffix + f".{os.getpid()}.tmp")
    try:
        bundle_tmp.write_bytes(bundle_bytes)
        os.replace(bundle_tmp, bundle_path)
        manifest_tmp.write_bytes(manifest_bytes)
        os.replace(manifest_tmp, manifest_path)
    except OSError as exc:
        for temporary in (manifest_tmp, bundle_tmp):
            try:
                temporary.unlink()
            except OSError:
                pass
        decision.update(status="FAIL_CLOSED", reason=f"atomic_publish_failed:{type(exc).__name__}", version=version)
        return decision

    publication = {
        "publication_id": "publication:" + stable_hash({"binding_id": binding_id, "material_signature_sha256": material_signature, "version": version})[:32],
        "event": "research_artifact_revision_published",
        "schema_version": PUBLICATION_SCHEMA_VERSION,
        "binding_id": binding_id,
        "artifact_id": artifact_id,
        "artifact_version": version,
        "manifest_filename": manifest_path.name,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "bundle_filename": bundle_path.name,
        "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
        "manifest_url": manifest["distribution"]["manifest_url"],
        "bundle_url": manifest["distribution"]["bundle_url"],
        "material_signature_sha256": material_signature,
        "research_identity_sha256": manifest["research_identity_sha256"],
        "research_identity": manifest["research_identity"],
        "requested_window": manifest["requested_window"],
        "time_semantics": manifest["time_semantics"],
        "artifact_type": manifest["artifact_type"],
        "source_mode": manifest["source_mode"],
        "required_components": [record["component"] for record in records],
        "source_hashes": decision["source_hashes"],
        "published_at_utc": now_iso(),
        "producer_node": manifest["producer_node"],
        "consumer_nodes": manifest["consumer_nodes"],
        "economic_evidence": False,
        "task_writer": False,
        "canonical_acceptor": False,
    }
    append_once(PUBLICATION_LEDGER, publication)
    decision.update(status="PUBLISHED", published=True, version=version, latest=publication)
    return decision


def publish_development_rebinding(root, data, identity, admission_id, created_at):
    """Opt-in native publication of identical reviewed members for a new DSL.

    No raw-source search, fetch, fill, binding-registry mutation or task writes.
    The caller has already reserved a hash-bound typed admission and budget.
    """
    import copy
    import autonomous_development as owner
    root = Path(root)
    policy = owner.policy(root)
    if data != owner.data_scope(root, policy, data['scope_id']):
        raise ValueError('development_publication_scope_changed')
    admitted = next((a for a in owner.admissions(root) if a['admission_id'] == admission_id), None)
    if not admitted or identity['candidate_id'] != admitted['candidate_id']:
        raise ValueError('development_publication_without_admission')
    manifest = owner.frozen(root, data['input_manifest'])
    archive = owner.g.scoped(root, data['input_bundle']['path'], ['11_packages/research_artifacts'])
    components = manifest.get('components') or []
    if not 1 <= len(components) <= 16:
        raise ValueError('development_member_budget')
    names = [c['artifact_path'] for c in components]
    if len(set(names)) != len(names) or any(Path(n).is_absolute() or '..' in Path(n).parts or '\\' in n for n in names):
        raise ValueError('development_member_path')
    members = []
    with zipfile.ZipFile(archive) as bundle:
        infos = bundle.infolist()
        if (len(infos) != len(names) + 1 or set(bundle.namelist()) != set(names) | {'manifest.json'} or
                sum(i.file_size for i in infos) > 64 * 1024 * 1024 or
                any(i.file_size > 32 * 1024 * 1024 for i in infos)):
            raise ValueError('development_archive_members_or_byte_budget')
        if hashlib.sha256(bundle.read('manifest.json')).hexdigest() != data['input_manifest']['sha256']:
            raise ValueError('development_embedded_manifest_changed')
        for component in components:
            payload = bundle.read(component['artifact_path'])
            if (hashlib.sha256(payload).hexdigest() != component['sha256'] or
                    component.get('quality', {}).get('passed') is not True):
                raise ValueError('development_component_hash_or_quality')
            rows = json.loads(payload, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite_source')))
            start = int(datetime.strptime(data['window'][:8], '%Y%m%d').replace(tzinfo=timezone.utc).timestamp() * 1000)
            end = int(datetime.strptime(data['window'][9:], '%Y%m%d').replace(tzinfo=timezone.utc).timestamp() * 1000)
            if not isinstance(rows, list) or not 1 <= len(rows) <= 100000:
                raise ValueError('development_row_budget_or_format')
            stamps = [r[0] for r in rows if isinstance(r, list) and len(r) >= 2]
            if (len(stamps) != len(rows) or any(type(s) is not int or not start <= s < end for s in stamps) or
                    any(left >= right for left, right in zip(stamps, stamps[1:]))):
                raise ValueError('development_member_time_boundary_or_duplicates')
            members.append((component['artifact_path'], payload))
    derived = copy.deepcopy(manifest)
    artifact_id = 'auto-dev-' + admission_id[:24]
    prefix = 'qf_research_artifact_' + artifact_id + '_v1'
    template_spec = data['task_template']['params']['research_input_artifact']
    from urllib.parse import urlsplit
    parsed = urlsplit(template_spec['manifest_url'])
    if parsed.scheme != 'https' or parsed.query or parsed.fragment or parsed.path.rsplit('/', 1)[0] != '/api/research-artifact':
        raise ValueError('development_delivery_endpoint')
    base_url = parsed.scheme + '://' + parsed.netloc + '/api/research-artifact/'
    derived.update(artifact_id=artifact_id, artifact_version='v1', binding_id=artifact_id,
                   research_identity=identity, research_identity_sha256=stable_hash(identity),
                   assembled_at_utc=created_at, development_rebinding={
                       'admission_id': admission_id, 'parent_manifest_sha256': data['input_manifest']['sha256'],
                       'parent_bundle_sha256': data['input_bundle']['sha256'], 'members_unchanged': True,
                       'execution_scope': 'DEVELOPMENT_ONLY', 'economic_evidence': False})
    derived['distribution'] = dict(manifest_filename=prefix + '.json', bundle_filename=prefix + '.zip',
        manifest_url=base_url + prefix + '.json', bundle_url=base_url + prefix + '.zip',
        delivery_mode='static_authenticated_or_allowlisted_artifact_endpoint', realtime_proxy=False)
    manifest_bytes = json.dumps(derived, ensure_ascii=True, indent=2, sort_keys=True).encode() + b'\n'
    bundle_bytes = zip_bytes(members + [('manifest.json', manifest_bytes)])
    from autonomous_development_capacity import ENVELOPE, require_publication
    if (len(bundle_bytes) > ENVELOPE['max_rebound_bundle_bytes'] or
            len(manifest_bytes) > 1024**2):
        raise ValueError('development_publication_capacity_size_bound')
    require_publication(root, policy, data)
    destination = root / '11_packages/research_artifacts'
    destination.mkdir(parents=True, exist_ok=True)
    # Both byte strings are deterministic, so interrupted two-file publication
    # repairs missing files and refuses conflicts without issuing another version.
    for filename, payload in ((prefix + '.json', manifest_bytes), (prefix + '.zip', bundle_bytes)):
        path = destination / filename
        if path.exists() and path.read_bytes() != payload:
            raise ValueError('development_immutable_publication_conflict')
        if not path.exists():
            temporary = path.with_name('.' + filename + '.pending')
            with temporary.open('wb') as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
    spec = {**template_spec, 'artifact_id': artifact_id, 'artifact_version': 'v1',
            'manifest_url': derived['distribution']['manifest_url'], 'bundle_url': derived['distribution']['bundle_url'],
            'manifest_sha256': hashlib.sha256(manifest_bytes).hexdigest(),
            'bundle_sha256': hashlib.sha256(bundle_bytes).hexdigest(), 'research_identity': identity,
            'research_identity_sha256': stable_hash(identity)}
    append_once(root / '14_ledgers/research_artifact_publication_ledger.jsonl', {
        'publication_id': 'development-rebinding:' + admission_id, 'event': 'research_artifact_revision_published',
        'schema_version': PUBLICATION_SCHEMA_VERSION, **spec, 'source_mode': 'hub_prepared_offline',
        'execution_scope': 'DEVELOPMENT_ONLY', 'economic_evidence': False, 'task_writer': False,
        'canonical_acceptor': False, 'source_scope_sha256': owner.g.digest(data)})
    return spec


def load_bindings() -> tuple[list[dict[str, Any]], str | None]:
    value = read_json(BINDINGS)
    if not isinstance(value, dict) or value.get("schema_version") != SCHEMA_VERSION:
        return [], "binding_registry_missing_or_invalid"
    bindings = value.get("bindings")
    if not isinstance(bindings, list):
        return [], "binding_registry_bindings_invalid"
    return [row for row in bindings if isinstance(row, dict)], None


def run(*, write: bool = True) -> dict[str, Any]:
    bindings, error = load_bindings()
    previous = read_json(PUBLICATION_STATE, {})
    previous = previous if isinstance(previous, dict) else {}
    result: dict[str, Any] = {
        "event": "research_artifact_revision_producer_run",
        "schema_version": PUBLICATION_SCHEMA_VERSION,
        "producer": "research_artifact_revision_producer_v1",
        "generated_at": now_iso(),
        "binding_registry": str(BINDINGS),
        "status": "OK" if error is None else "FAIL_CLOSED",
        "error": error,
        "decisions": [],
    }
    if error is None:
        for binding in bindings:
            result["decisions"].append(publish(binding, previous, write=write))
    result["published_count"] = sum(1 for item in result["decisions"] if item.get("published"))
    result["fail_closed_count"] = sum(1 for item in result["decisions"] if item.get("status") == "FAIL_CLOSED")
    if write:
        state_bindings = dict(previous.get("bindings") or {}) if isinstance(previous.get("bindings"), dict) else {}
        for item in result["decisions"]:
            binding_id = str(item.get("binding_id") or "")
            if not binding_id:
                continue
            prior = state_bindings.get(binding_id) if isinstance(state_bindings.get(binding_id), dict) else {}
            latest = item.get("latest") if item.get("published") else prior.get("latest")
            # A projection is a current observation, not an append-only merge
            # of old diagnostics.  Retain only the immutable latest pointer;
            # stale errors/decisions must not survive a fresh successful
            # validation and mislead readiness readers.  A protected source
            # observation is retained separately from the last publication
            # baseline so releasing the guard can publish the held revision.
            current = {**item, "latest": latest}
            # `published` describes the projection's latest pointer, not
            # whether this invocation emitted bytes.  Keeping it true for an
            # UNCHANGED observation preserves the idempotency baseline.
            current["published"] = bool(isinstance(latest, dict) and latest)
            if item.get("status") == "PROTECTED_REVISION_HOLD":
                if prior.get("material_signature_sha256") and prior.get("published") and prior.get("latest"):
                    current["material_signature_sha256"] = prior["material_signature_sha256"]
                else:
                    current.pop("material_signature_sha256", None)
                current["observed_material_signature_sha256"] = item.get("material_signature_sha256")
            state_bindings[binding_id] = current
        state = {
            "event": "research_artifact_publication_state",
            "schema_version": PUBLICATION_SCHEMA_VERSION,
            "generated_at": result["generated_at"],
            "projection_only_not_canonical": True,
            "task_writer": "observer_candidate_bridge_existing_cron",
            "canonical_owner": "cloud-hub-01",
            "bindings": state_bindings,
            "decisions": result["decisions"],
        }
        state["state_fingerprint"] = stable_hash({k: v for k, v in state.items() if k != "generated_at"})
        atomic_json(PUBLICATION_STATE, state)
        result["state_path"] = str(PUBLICATION_STATE)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="validate and plan without publishing or writing projection")
    args = parser.parse_args()
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("w", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        result = run(write=not args.dry_run)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
    return 0 if result.get("status") == "OK" else 2


if __name__ == "__main__":
    raise SystemExit(main())
