#!/usr/bin/env python3
"""Generate the current-root daily control report from canonical state."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import statistics
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jsonl_safe_reader import iter_jsonl_stream

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
sys.path.insert(0, str(ROOT / "10_scripts"))
from topology_policy import active_worker_nodes, load_topology  # noqa: E402
from research_lifecycle_truth import project as project_research_lifecycle_truth  # noqa: E402

LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
BJT = ZoneInfo("Asia/Shanghai")
V7_RESEARCH_ASSETS = {
    "BNB/USDT:USDT",
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def worker_row(node_state: dict[str, Any], node: str) -> dict[str, Any]:
    direct = node_state.get(node)
    if isinstance(direct, dict):
        return direct
    workers = node_state.get("workers")
    if isinstance(workers, dict) and isinstance(workers.get(node), dict):
        return workers[node]
    return {}


def worker_heartbeat(row: dict[str, Any], now: datetime) -> str:
    timestamp = parse_ts(row.get("last_seen") or row.get("timestamp"))
    if timestamp:
        age_seconds = max(0.0, (now - timestamp).total_seconds())
        return "OK" if age_seconds <= 180 else f"STALE({age_seconds / 60:.0f}m)"
    explicit = row.get("heartbeat_ok")
    if explicit is not None:
        return "OK_UNTIMED" if explicit else "STALE_UNTIMED"
    return "UNKNOWN"


def service_status(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def hermes_runtime_version() -> str:
    """Known active source metadata only; no CLI or running-SDK measurement."""
    import stat
    unknown = "UNKNOWN [SOURCE_METADATA]"
    expected = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/hermes-agent")
    if ROOT != Path("/opt/quant-fabric"):
        return unknown
    pointer = ROOT / "06_services/hermes/hermes-agent"
    stamp_path = expected / "install-stamp.json"
    def token(s):
        return (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    try:
        pointer_before = pointer.lstat()
        if (not stat.S_ISLNK(pointer_before.st_mode) or os.readlink(pointer) != str(expected)
                or pointer.parent.resolve(strict=True) != pointer.parent
                or expected.resolve(strict=True) != expected or not expected.is_dir()):
            return unknown
        fd = os.open(stamp_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= 65536:
                return unknown
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(65537)
            if (len(raw) != before.st_size or token(os.fstat(fd)) != token(before)
                    or token(stamp_path.lstat()) != token(before)):
                return unknown
        finally:
            os.close(fd)
        if hashlib.sha256(raw).hexdigest() != "fa7a6a033db896ed4658eafe5795a2dd752b43e96522e69adda8c0f2829db1a5":
            return unknown
        stamp = json.loads(raw)
        if (type(stamp) is not dict or stamp.get("schemaVersion") != 2
                or stamp.get("commit") != "818c13be1dc4fd28987e1e881a9408224afd4535"
                or stamp.get("baseVersion") != "0.21.6" or stamp.get("displayVersion") != "0.21.6"
                or stamp.get("dirty") is not False or stamp.get("distance") != 0):
            return unknown
        if (token(pointer.lstat()) != token(pointer_before) or os.readlink(pointer) != str(expected)
                or pointer.parent.resolve(strict=True) != pointer.parent
                or expected.resolve(strict=True) != expected or token(stamp_path.lstat()) != token(before)):
            return unknown
        return "v" + stamp["displayVersion"] + " [SOURCE_METADATA]"
    except (OSError, RuntimeError, ValueError):
        return unknown


def fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "UNKNOWN"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def root_report_generation(version: str) -> str:
    normalized = str(version).upper()
    if normalized.startswith("V9"):
        return "V9"
    if normalized.startswith("V8"):
        return "V8"
    if normalized.startswith("V7"):
        return "V7"
    return "V6"


def accepted_freqtrade_doctor_version(node_id: str) -> tuple[str, str]:
    """Use accepted worker evidence instead of a stale software projection."""
    index = LEDGERS / "evidence_index.jsonl"
    newest: tuple[datetime, dict[str, Any]] | None = None
    for row in iter_jsonl_stream(index, include_recovered=True):
        if row.get("node_id") != node_id or row.get("evidence_type") != "freqtrade_basic_doctor":
            continue
        observed = parse_ts(row.get("timestamp"))
        if observed and (newest is None or observed > newest[0]):
            newest = (observed, row)
    if newest is None:
        return "UNKNOWN_WITH_REASON:no_accepted_freqtrade_doctor", str(index)
    observed, row = newest
    stored_as = str(row.get("stored_as") or "")
    evidence_path = ROOT / "03_evidence" / "inbox" / stored_as
    payload = read_json(evidence_path)
    if payload.get("status_ok") is not True:
        return "UNKNOWN_WITH_REASON:doctor_not_success", str(evidence_path)
    version_text = str(payload.get("freqtrade_version") or "")
    match = re.search(r"Freqtrade Version:\s*freqtrade\s+([0-9][0-9.]+)", version_text)
    if not match:
        return "UNKNOWN_WITH_REASON:doctor_version_unparseable", str(evidence_path)
    return f"{match.group(1)} (accepted P0 {observed.isoformat()})", str(evidence_path)


FREQTRADE_EXECUTION_EVIDENCE_TYPES = {
    "freqtrade_basic_doctor",
    "freqtrade_min_backtest",
    "freqtrade_structured_backtest",
    "freqtrade_parameter_matrix",
    "freqtrade_fee_sensitivity",
    "freqtrade_walk_forward_validation",
    "freqtrade_lookahead_analysis",
    "freqtrade_recursive_analysis",
    "freqtrade_dry_run_lifecycle",
    "freqtrade_list_strategies",
}


def evidence_file_from_row(row: dict[str, Any]) -> Path:
    stored_as = str(row.get("stored_as") or "")
    candidate = Path(stored_as)
    if candidate.is_absolute():
        return candidate
    for path in (
        ROOT / "03_evidence" / "inbox" / stored_as,
        ROOT / "03_evidence" / stored_as,
        ROOT / stored_as,
    ):
        if path.exists():
            return path
    return ROOT / "03_evidence" / "inbox" / stored_as


def extract_freqtrade_version(payload: dict[str, Any]) -> str:
    strings: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            strings.append(value)
        elif isinstance(value, dict):
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(payload)
    explicit = re.compile(
        r"(?i)Freqtrade\s+Version:\s*(?:freqtrade\s+)?"
        r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)"
    )
    for value in strings:
        match = explicit.search(value)
        if match:
            return match.group(1)
    for key in ("stderr_tail", "list_strategies_stderr_tail", "stdout_tail"):
        value = payload.get(key)
        if isinstance(value, str):
            match = re.search(
                r"(?i)\bfreqtrade\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)",
                value,
            )
            if match:
                return match.group(1)
    return "UNKNOWN"


def latest_freqtrade_execution(node_id: str) -> dict[str, Any]:
    index = LEDGERS / "evidence_index.jsonl"
    newest: tuple[datetime, dict[str, Any]] | None = None
    for row in iter_jsonl_stream(index, include_recovered=True):
        if row.get("node_id") != node_id:
            continue
        if row.get("evidence_type") not in FREQTRADE_EXECUTION_EVIDENCE_TYPES:
            continue
        observed = parse_ts(row.get("timestamp"))
        if observed and (newest is None or observed > newest[0]):
            newest = (observed, row)
    if newest is None:
        return {
            "status": "UNKNOWN_NO_EXECUTION_EVIDENCE",
            "version": "UNKNOWN",
            "observed_at": None,
            "task_id": None,
            "path": str(index),
        }
    observed, row = newest
    evidence_path = evidence_file_from_row(row)
    payload = read_json(evidence_path)
    return {
        "status": payload.get("result_status") or payload.get("status") or "OBSERVED",
        "version": extract_freqtrade_version(payload),
        "observed_at": observed.isoformat(),
        "task_id": row.get("task_id"),
        "evidence_type": row.get("evidence_type"),
        "path": str(evidence_path),
    }


def hub_freqtrade_runtime() -> dict[str, Any]:
    launch_path = ROOT / "06_services" / "freqtrade" / "venv"
    resolved_path = Path(os.path.realpath(launch_path)) if launch_path.exists() else None
    executable = resolved_path / "bin" / "freqtrade" if resolved_path else None
    installed = "UNKNOWN_NO_ACTIVE_LAUNCH_PATH"
    if executable and executable.exists():
        try:
            probe = subprocess.run(
                [str(executable), "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            probe_output = f"{probe.stdout}\n{probe.stderr}"
            installed = extract_freqtrade_version({"probe": probe_output})
        except (OSError, subprocess.SubprocessError):
            installed = "UNKNOWN_PROBE_FAILED"
    processes: list[str] = []
    try:
        ps = subprocess.run(
            ["ps", "-eo", "pid=,args="],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        processes = [
            line.strip()
            for line in ps.stdout.splitlines()
            if "freqtrade" in line.lower()
            and "daily_report_v6.py" not in line
            and "grep" not in line
        ]
    except (OSError, subprocess.SubprocessError):
        processes = []
    loaded = "NOT_RUNNING" if not processes else "RUNNING_VERSION_UNKNOWN"
    if processes:
        running_version = extract_freqtrade_version({"processes": "\n".join(processes)})
        if running_version != "UNKNOWN":
            loaded = running_version
    return {
        "latest_available": "UNKNOWN_NOT_PROBED",
        "installed": installed,
        "loaded_running": loaded,
        "accepted": "UNKNOWN_NO_SEPARATE_ACCEPTANCE",
        "last_execution": latest_freqtrade_execution("cloud-hub-01_local"),
        "launch_path": str(launch_path),
        "resolved_path": str(resolved_path) if resolved_path else "UNKNOWN",
        "process_count": len(processes),
        "probe_source": str(executable) if executable else "UNKNOWN",
    }


def worker_freqtrade_runtime(node_id: str, node_state: dict[str, Any]) -> dict[str, Any]:
    accepted, accepted_path = accepted_freqtrade_doctor_version(node_id)
    execution = latest_freqtrade_execution(node_id)
    row = worker_row(node_state, node_id)
    current_task = str(row.get("current_task") or "")
    loaded = "RUNNING_VERSION_UNKNOWN" if current_task else "NOT_RUNNING"
    return {
        "latest_available": "UNKNOWN_NOT_PROBED",
        "installed": "UNKNOWN_NOT_REACHED",
        "loaded_running": loaded,
        "accepted": accepted,
        "accepted_source": accepted_path,
        "last_execution": execution,
        "launch_path": "UNKNOWN_WORKER_LOCAL_PATH",
        "resolved_path": "UNKNOWN_WORKER_LOCAL_PATH",
        "process_count": 0 if not current_task else 1,
        "probe_source": "Hub accepted evidence + canonical worker current_task",
    }


def wait_projection_truth(
    flow: dict[str, Any],
    data_route: dict[str, Any],
    durable: dict[str, Any],
    sleep_wake: dict[str, Any],
) -> dict[str, str | bool]:
    system_reason = "NONE"
    mode = str(sleep_wake.get("mode") or "")
    durable_status = str(durable.get("status") or "")
    route_gate = str(data_route.get("route_gate") or "")
    if mode in {
        "WAIT_FOR_WORKER_RECOVERY",
        "BLOCKED_NODE_OFFLINE",
        "ENGINEERING_DEGRADED",
    } or durable_status in {
        "BLOCKED_NODE_OFFLINE",
        "BLOCKED_ADMIN_RECOVERY_REQUIRED",
    } or route_gate == "WAIT_WITH_REASON":
        system_reason = (
            str(sleep_wake.get("reason") or "")
            or durable_status
            or route_gate
            or "SYSTEM_CAPABILITY_WAIT"
        )
    research_reason = (
        str(flow.get("wait_reason") or "UNKNOWN")
        if flow.get("waiting")
        else "NONE"
    )
    parts = []
    if system_reason != "NONE":
        parts.append(f"system={system_reason}")
    if research_reason != "NONE":
        parts.append(f"research={research_reason}")
    return {
        "system": system_reason,
        "research": research_reason,
        "display": "; ".join(parts) or "NONE",
        "any_wait": bool(parts),
    }


def row_time(row: dict[str, Any]) -> datetime | None:
    for key in ("timestamp", "completed_at", "finished_at", "created_at", "absorbed_at"):
        parsed = parse_ts(row.get(key))
        if parsed:
            return parsed
    return None


def in_bjt_window(row: dict[str, Any], start: datetime, end: datetime) -> bool:
    timestamp = row_time(row)
    if not timestamp:
        return False
    local = timestamp.astimezone(BJT)
    return start <= local < end


def research_flow_metrics(
    now: datetime,
    candidate_state: dict[str, Any],
    multi_asset: dict[str, Any],
    governor_state: dict[str, Any],
) -> dict[str, Any]:
    local_now = now.astimezone(BJT)
    today = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    windows = {
        "today": (today, today + timedelta(days=1)),
        "yesterday": (today - timedelta(days=1), today),
        "last_7d": (today - timedelta(days=6), today + timedelta(days=1)),
    }
    history_start, history_end = windows["last_7d"]
    reader_errors: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    research_task_ids: set[str] = set()
    research_tasks: list[dict[str, Any]] = []
    for row in iter_jsonl_stream(
        LEDGERS / "tasks.jsonl",
        include_recovered=True,
        errors=reader_errors,
        quarantined=quarantined,
    ):
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        pair = str(row.get("pair") or params.get("pair") or "")
        if (
            (row.get("research_only") is True or params.get("research_only") is True)
            and pair in V7_RESEARCH_ASSETS
        ):
            task_id = str(row.get("task_id") or "")
            if task_id:
                research_task_ids.add(task_id)
                if in_bjt_window(row, history_start, history_end):
                    research_tasks.append(row)

    def recent_research_rows(name: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for row in iter_jsonl_stream(
            LEDGERS / name,
            include_recovered=True,
            errors=reader_errors,
            quarantined=quarantined,
        ):
            task_id = str(row.get("task_id") or row.get("source_task_id") or "")
            if (
                task_id in research_task_ids
                and in_bjt_window(row, history_start, history_end)
            ):
                rows.append(row)
        return rows

    research_results = recent_research_rows("results.jsonl")
    research_evidence = recent_research_rows("evidence_index.jsonl")
    proposals = [
        row
        for row in iter_jsonl_stream(
            LEDGERS / "strategy_family_proposals.jsonl",
            include_recovered=True,
            errors=reader_errors,
            quarantined=quarantined,
        )
        if in_bjt_window(row, history_start, history_end)
    ]

    def unique_count(rows: list[dict[str, Any]], key: str, start: datetime, end: datetime) -> int:
        return len({
            str(row.get(key) or "") for row in rows
            if row.get(key) and in_bjt_window(row, start, end)
        })

    periods: dict[str, Any] = {}
    research_eq_rows: list[dict[str, Any]] = []
    evidence_times: dict[str, list[datetime]] = {}
    for row in research_evidence:
        task_id = str(row.get("task_id") or row.get("source_task_id") or "")
        timestamp = row_time(row)
        if task_id and timestamp:
            evidence_times.setdefault(task_id, []).append(timestamp)
    first_absorption_by_execution: dict[
        tuple[str, str, str], tuple[datetime, float]
    ] = {}
    correction_reprocessing_count = 0
    for row in iter_jsonl_stream(
        LEDGERS / "execution_quality_ledger.jsonl",
        include_recovered=True,
        errors=reader_errors,
        quarantined=quarantined,
    ):
        task_id = str(row.get("source_task_id") or row.get("task_id") or "")
        if task_id in research_task_ids and in_bjt_window(
            row, history_start, history_end
        ):
            research_eq_rows.append(row)
        absorbed_at = parse_ts(row.get("absorbed_at"))
        if task_id not in evidence_times or not absorbed_at:
            continue
        if row.get("supersedes_matrix_absorption_key") or row.get(
            "supersedes_bnb_min_backtest_absorption_key"
        ):
            correction_reprocessing_count += 1
            continue
        eligible = [item for item in evidence_times[task_id] if item <= absorbed_at]
        if eligible:
            execution_key = (
                task_id,
                str(row.get("parameter_set_id") or row.get("variant") or ""),
                str(row.get("candidate_stage") or row.get("research_axis") or ""),
            )
            sample = (
                absorbed_at,
                (absorbed_at - max(eligible)).total_seconds() / 60,
            )
            previous = first_absorption_by_execution.get(execution_key)
            if previous is None or sample[0] < previous[0]:
                first_absorption_by_execution[execution_key] = sample

    for name, (start, end) in windows.items():
        terminal = [
            row for row in research_results
            if str(row.get("status") or row.get("result_status") or "").lower()
            in {"success", "completed", "accepted", "partial", "failed", "cancelled"}
        ]
        failed = [
            row for row in research_results
            if str(row.get("status") or row.get("result_status") or "").lower()
            in {"failed", "cancelled"}
        ]
        proposal_ids = {
            str(row.get("candidate_id") or row.get("recipe_id") or "")
            for row in proposals if in_bjt_window(row, start, end)
            and (row.get("candidate_id") or row.get("recipe_id"))
        }
        periods[name] = {
            "blueprints": len(proposal_ids),
            "tasks": unique_count(research_tasks, "task_id", start, end),
            "completed": unique_count(terminal, "task_id", start, end),
            "failed": unique_count(failed, "task_id", start, end),
            "economic_rejected": len({
                str(row.get("source_task_id") or row.get("task_id") or "")
                for row in research_eq_rows
                if (row.get("source_task_id") or row.get("task_id"))
                and in_bjt_window(row, start, end)
                and (
                    str(row.get("verdict") or "").upper()
                    in {"NEGATIVE", "REJECT", "REJECTED"}
                    or row.get("candidate_gate_passed") is False
                )
            }),
            "evidence": unique_count(research_evidence, "task_id", start, end)
            or unique_count(research_evidence, "source_task_id", start, end),
        }
    latency_samples = sorted(
        first_absorption_by_execution.values(), key=lambda item: item[0]
    )
    latency_values = sorted(item[1] for item in latency_samples)
    latest_latency = latency_samples[-1][1] if latency_samples else None
    median_latency = statistics.median(latency_values) if latency_values else None
    stages = [str(row.get("stage") or "") for row in candidate_state.get("candidates") or []]
    return {
        "periods": periods,
        "radar_opportunities": int(multi_asset.get("candidate_count") or 0)
        + sum(
            1 for row in (governor_state.get("blueprint_evaluations") or [])
            if row.get("eligible")
        ),
        "cold_archived_total": sum(stage.startswith("COLD_ARCHIVE") for stage in stages),
        "waiting": governor_state.get("status") == "WAIT_WITH_REASON",
        "wait_reason": governor_state.get("reason") or "NONE",
        "evidence_to_eq_latency_latest_minutes": (
            round(latest_latency, 1) if latest_latency is not None else None
        ),
        "evidence_to_eq_latency_median_minutes": (
            round(median_latency, 1) if median_latency is not None else None
        ),
        "latency_sample_count": len(latency_samples),
        "latency_sample_status": (
            "SUFFICIENT_FOR_MEDIAN_TREND"
            if len(latency_samples) >= 5
            else "INSUFFICIENT_SAMPLE_FOR_TREND"
        ),
        "latency_window_start": history_start.isoformat(),
        "latency_window_end": history_end.isoformat(),
        "correction_reprocessing_count": correction_reprocessing_count,
        "latency_semantics": "first_canonical_absorption_per_execution",
        "stream_reader_error_count": len(reader_errors),
        "stream_quarantined_count": len(quarantined),
    }


def resource_snapshot() -> dict[str, Any]:
    memory: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, value = line.split(":", 1)
            memory[key] = int(value.strip().split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        load1 = float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        load1 = 0.0
    stat = os.statvfs(ROOT)
    disk_total = stat.f_blocks * stat.f_frsize
    disk_free = stat.f_bavail * stat.f_frsize
    return {
        "load1": load1,
        "cpu_count": os.cpu_count() or 1,
        "mem_available_gib": round(memory.get("MemAvailable", 0) / (1024 ** 3), 2),
        "swap_used_gib": round(
            (memory.get("SwapTotal", 0) - memory.get("SwapFree", 0)) / (1024 ** 3), 2
        ),
        "disk_used_pct": round(100 * (disk_total - disk_free) / disk_total, 1) if disk_total else 0,
    }


def generate(output: Path, drilldown: Path) -> None:
    from operating_report import generate as generate_operating
    return generate_operating(ROOT, output=output)
    # Retired legacy body retained for historical code review only.
    root = read_json(ROOT / "00_root_seed" / "current_root_package.json")
    factory_path = LEDGERS / "bnb_factory_state.json"
    factory = read_json(factory_path)
    multi_asset_path = LEDGERS / "multi_asset_factory_state_v7.json"
    multi_asset = read_json(multi_asset_path) or factory.get("multi_asset_v7") or {}
    node_path = LEDGERS / "latest_node_state.json"
    node_state = read_json(node_path)
    shadow_path = LEDGERS / "v6_evolution_shadow_state.json"
    shadow = read_json(shadow_path)
    model_path = REPORTS / "model_actual_usage_reconcile_latest.json"
    model = read_json(model_path)
    model_route_path = REPORTS / "v6_model_cost_routing_state.json"
    model_route = read_json(model_route_path)
    software_baseline_path = REPORTS / "current_software_baseline.json"
    legacy_freqtrade_version_path = REPORTS / "freqtrade_version_view_20260703.json"
    freqtrade_version_path = (
        software_baseline_path
        if software_baseline_path.exists()
        else legacy_freqtrade_version_path
    )
    freqtrade_version_view = read_json(freqtrade_version_path)
    freqtrade_workers = freqtrade_version_view.get("workers") or {}
    worker_freqtrade_versions = {
        node: accepted_freqtrade_doctor_version(node)
        for node in active_worker_nodes(ROOT)
    }
    freqtrade_runtime_truth = {
        "cloud-hub-01": hub_freqtrade_runtime(),
        **{
            node: worker_freqtrade_runtime(node, node_state)
            for node in active_worker_nodes(ROOT)
        },
    }
    hermes_version = hermes_runtime_version()
    durable_path = LEDGERS / "durable_worker_autonomy_state.json"
    durable = read_json(durable_path)
    sleep_wake_path = LEDGERS / "autonomy_sleep_wake_state.json"
    sleep_wake = read_json(sleep_wake_path)
    next_actions_path = REPORTS / "next_actions.json"
    next_actions = read_json(next_actions_path)
    try:
        research_lifecycle = project_research_lifecycle_truth(write=True)
    except Exception as exc:
        research_lifecycle = {
            "lifecycle_state": "UNKNOWN_PROJECTION_FAILED",
            "candidate_id": None,
            "task_id": None,
            "claim_id": None,
            "blocker": {
                "code": f"{type(exc).__name__}:{str(exc)[:160]}",
                "responsible_consumer": "research_lifecycle_truth",
            },
        }

    now = datetime.now(timezone.utc)
    local_now = now.astimezone(BJT)
    level = factory.get("level_gate") or {}
    next_trading_gate = level.get("next_gate") or {}
    autonomy = level.get("factory_autonomy_maturity") or {}
    scheduler = factory.get("scheduler") or {}
    temporal = factory.get("temporal_robustness") or {}
    radar = scheduler.get("strategy_family_radar") or {}
    cluster = scheduler.get("temporal_failure_cluster") or {}
    evolution = shadow.get("decision_to_evolution_loop") or {}
    candidate_state = factory.get("strategy_family_candidates") or {}
    frontend_state = factory.get("strategy_research_frontend") or {}
    governor_state = factory.get("strategy_hypothesis_governor") or {}
    failure_memory = factory.get("strategy_failure_memory") or {}
    trial_state = factory.get("research_trial_ledger") or {}
    opportunity_state = read_json(
        LEDGERS / "research_opportunity_compiler_state.json"
    )
    active_candidate = candidate_state.get("active_candidate") or {}
    candidate_rows = [
        row for row in candidate_state.get("candidates") or []
        if isinstance(row, dict)
    ]

    def candidate_observed_at(row):
        evaluations = row.get("evaluations") or {}
        observed = [
            str(value.get("observed_at") or "")
            for value in evaluations.values()
            if isinstance(value, dict) and value.get("observed_at")
        ]
        if observed:
            return max(observed)
        return str((row.get("artifact_lifecycle") or {}).get("validated_at") or "")

    # All artifact producers share one display owner: the newest canonical
    # economic observation.  Restricting this to the legacy proposer hid typed
    # compiler outcomes and made an older COLD parent look current.
    evaluated_candidates = [
        row for row in candidate_rows
        if any(
            isinstance(value, dict) and value.get("observed_at")
            for value in (row.get("evaluations") or {}).values()
        )
    ]
    display_pool = evaluated_candidates or candidate_rows
    display_pool.sort(key=candidate_observed_at, reverse=True)
    display_candidate = active_candidate or (display_pool[0] if display_pool else {})
    candidate_stage = (
        display_candidate.get("stage")
        or display_candidate.get("candidate_stage")
        or "NONE"
    )
    display_candidate_id = str(display_candidate.get("candidate_id") or "")
    candidate_is_terminal = candidate_stage.startswith(("COLD_ARCHIVE_", "RESEARCH_VALIDATED_"))
    frontend_status = frontend_state.get("status") or "UNKNOWN"
    frontend_active = str(frontend_state.get("active_candidate_id") or "")
    frontend_next = str(frontend_state.get("next_recipe_id") or "")
    governor_status = governor_state.get("status") or "UNKNOWN"
    governor_reason = governor_state.get("reason") or "NONE"
    governor_hypothesis = governor_state.get("selected_hypothesis_id") or "NONE"
    legacy_governor_status = governor_status
    legacy_governor_reason = governor_reason
    canonical_candidate_ahead = bool(
        display_candidate_id
        and frontend_active
        and frontend_active != display_candidate_id
    )
    control_plane_pending_refresh = bool(
        candidate_is_terminal
        and display_candidate_id
        and (
            display_candidate_id in {frontend_active, frontend_next}
            or display_candidate_id == str(governor_state.get("selected_candidate_id") or "")
        )
    )
    if control_plane_pending_refresh or canonical_candidate_ahead:
        frontend_status = "PENDING_OBSERVER_REFRESH"
        frontend_active = ""
        frontend_next = ""
        governor_status = "PENDING_OBSERVER_REFRESH"
        governor_reason = (
            "CANONICAL_CANDIDATE_STATE_AHEAD_OF_OBSERVER_TICK"
            if canonical_candidate_ahead
            else "CANONICAL_TERMINAL_EVIDENCE_AHEAD_OF_OBSERVER_TICK"
        )
        governor_hypothesis = "NONE"
    candidate_evaluations = display_candidate.get("evaluations") or {}
    candidate_evaluation = (
        candidate_evaluations.get("oos_validation")
        or candidate_evaluations.get("discovery")
        or {}
    )
    candidate_metrics = candidate_evaluation.get("metrics") or {}
    candidate_min_trades = (
        ((display_candidate.get("gates") or {}).get("discovery") or {}).get("minimum_trades")
    )
    discovery_pass_candidates = []
    for row in candidate_state.get("candidates") or []:
        evaluation = ((row.get("evaluations") or {}).get("discovery") or {})
        if evaluation.get("passed") is True:
            discovery_pass_candidates.append(row)
    discovery_pass_candidates.sort(
        key=lambda row: str(
            (((row.get("evaluations") or {}).get("discovery") or {}).get("observed_at"))
            or (((row.get("evaluations") or {}).get("discovery") or {}).get("evidence_ref"))
            or (((row.get("evaluations") or {}).get("discovery") or {}).get("source_task_id"))
            or ""
        ),
        reverse=True,
    )
    latest_discovery_pass = (
        discovery_pass_candidates[0] if discovery_pass_candidates else {}
    )
    latest_discovery_evaluation = (
        ((latest_discovery_pass.get("evaluations") or {}).get("discovery") or {})
    )
    latest_discovery_metrics = latest_discovery_evaluation.get("metrics") or {}
    latest_discovery_observed_at = parse_ts(
        latest_discovery_evaluation.get("observed_at")
    )
    latest_discovery_age_days = (
        round((now - latest_discovery_observed_at).total_seconds() / 86400, 1)
        if latest_discovery_observed_at
        else None
    )
    latest_discovery_stage = (
        latest_discovery_pass.get("stage")
        or latest_discovery_pass.get("candidate_stage")
        or "NONE"
    )
    scores = (factory.get("five_dimension") or {}).get("scores_0_10") or {}
    latest_v2_scores: dict[str, Any] = {}
    for row in iter_jsonl_stream(
        LEDGERS / "five_dimension_metrics_v2.jsonl",
        include_recovered=True,
    ):
        candidate_scores = row.get("scores")
        if (
            row.get("event") == "five_dimension_metrics_v2"
            and isinstance(candidate_scores, dict)
        ):
            latest_v2_scores = candidate_scores
    if latest_v2_scores:
        scores = latest_v2_scores
    root_version = root.get("current_root_package_version") or root.get("version") or "UNKNOWN"
    root_path = Path(str(root.get("path") or ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"))
    root_sha = sha256_file(root_path) or str(root.get("sha256") or "UNKNOWN")
    root_revision = root.get("review_revision") or root.get("revision") or "UNKNOWN"
    report_generation = root_report_generation(root_version)
    sleep_root = sleep_wake.get("root") or {}
    current_projection_reason = ""
    current_projection_source = ""
    if (
        sleep_root.get("sha256") == root_sha
        and sleep_wake.get("mode") in {
            "BLOCKED_EXTERNAL", "WAIT_FOR_WORKER_RECOVERY", "ENGINEERING_DEGRADED"
        }
    ):
        current_projection_reason = str(sleep_wake.get("reason") or "")
        current_projection_source = str(sleep_wake_path)
    elif str(next_actions.get("root_version") or "").upper() == str(root_version).upper():
        current_projection_reason = str(next_actions.get("reason") or "")
        current_projection_source = str(next_actions_path)
    elif sleep_root.get("sha256") == root_sha:
        current_projection_reason = str(sleep_wake.get("reason") or "")
        current_projection_source = str(sleep_wake_path)
    multi_asset_active = multi_asset.get("mode") == "ACTIVE"
    displayed_hot = multi_asset.get("hot_asset") if multi_asset_active else factory.get("asset")
    market_snapshot_path = Path(
        str(
            multi_asset.get("market_snapshot_path")
            or REPORTS / "binance_usdm_market_capability_v7.json"
        )
    )
    microstructure_state_path = Path(
        str(
            multi_asset.get("microstructure_state_path")
            or LEDGERS / "usdm_microstructure_1h_state.json"
        )
    )
    market_snapshot = read_json(market_snapshot_path)
    microstructure_state = read_json(microstructure_state_path)
    market_snapshot_at = parse_ts(market_snapshot.get("fetched_at"))
    microstructure_at = parse_ts(microstructure_state.get("fetched_at"))
    market_snapshot_age_minutes = (
        round((now - market_snapshot_at).total_seconds() / 60, 1)
        if market_snapshot_at
        else None
    )
    microstructure_age_minutes = (
        round((now - microstructure_at).total_seconds() / 60, 1)
        if microstructure_at
        else None
    )
    mechanism_grammar_version = (
        (governor_state.get("policy") or {}).get("mechanism_grammar_version")
        or governor_state.get("mechanism_grammar_version")
        or display_candidate.get("mechanism_grammar_version")
        or "LEGACY"
    )

    verified = factory.get("verified_positive", 0)
    forward = factory.get("forward_candidate", 0)
    live = factory.get("live_small_readiness", "NOT_READY")
    parent_state = (scheduler.get("next_experiment") or {}).get("state") or "UNKNOWN"
    parent_state_display = (
        candidate_stage
        if candidate_stage == "OOS_SEALED_WAIT_FOR_WINDOW"
        else parent_state
    )
    next_direction = current_projection_reason or scheduler.get("next_direction") or "WAIT_WITH_REASON"
    data_route = (
        ((multi_asset.get("worker_route_state") or {}).get("data_locality_route"))
        or {}
    )
    if next_direction.startswith("The bounded ADX selector also failed"):
        next_direction_display = "bounded ADX selector 已证伪；冷归档当前父系，等待真正的新策略族假说。"
    else:
        next_direction_display = next_direction
    candidate_thin_positive = bool(
        candidate_metrics
        and float(candidate_metrics.get("net_after_fee") or 0) > 0
        and float(candidate_metrics.get("profit_factor") or 0) > 1.0
        and int(candidate_metrics.get("total_trades") or 0) < int(candidate_min_trades or 20)
    )
    if candidate_stage.startswith("DISCOVERY_DATA_CONTINUITY_"):
        continuity = candidate_metrics.get("data_continuity") or {}
        proof = display_candidate.get("continuity_proof") or {}
        component_pass = proof.get("component_pass") or {}
        component_display = (
            component_pass
            if proof.get("proof_matches_candidate") is True
            else "待当前候选标准任务产证"
        )
        next_direction_display = (
            "新策略族 discovery fee 后为正，但数据连续性门未过："
            f"missing-fill={continuity.get('maximum_filled_missing_pct', 'UNKNOWN')}%"
            f"；OHLCV/mark/funding={component_display}。"
            f"当前阶段={candidate_stage}；仅保留研究候选身份，不进入 OOS。"
        )
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT" and candidate_thin_positive:
        next_direction_display = (
            f"新策略族样本内为正，但仅 {candidate_metrics.get('total_trades', 'UNKNOWN')} 笔"
            f" < {candidate_min_trades or 'required'} 笔样本门；已冷归档，不进入 OOS。"
        )
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT":
        next_direction_display = "新策略族未通过 fee 后 discovery gate；已经济证伪并进入 COLD，不复活同语义父系。"
    elif candidate_stage == "OOS_SEALED_WAIT_FOR_WINDOW":
        oos_seal = display_candidate.get("oos_seal") or {}
        next_direction_display = (
            f"新策略族 {display_candidate.get('candidate_id') or 'UNKNOWN'} "
            "已通过 discovery；独立 OOS 保持一次性封印，"
            f"最早于 {oos_seal.get('not_before') or 'UNKNOWN'} 开窗。"
            "此前不重复同 lineage，不以样本内正值打开交易硬门。"
        )
    elif candidate_state.get("status") == "CANDIDATE_READY":
        candidate_id = display_candidate.get("candidate_id") or "UNKNOWN"
        if data_route.get("route_gate") == "WAIT_WITH_REASON":
            heartbeat_age = data_route.get("heartbeat_age_seconds")
            age_text = (
                f"{float(heartbeat_age) / 60:.0f} 分钟"
                if heartbeat_age is not None
                else "未知时长"
            )
            next_direction_display = (
                f"V3 候选 {candidate_id} 已通过工程门；"
                f"等待 local-01 / 一号机新鲜心跳"
                f"（当前超过 {age_text}），恢复后由下一自然 observer 周期派发。"
            )
        else:
            next_direction_display = (
                f"V3 候选 {candidate_id} 已通过工程与资源门；"
                "由下一自然 observer 周期派发唯一 research-only discovery。"
            )
    frontend_next_display = frontend_next or "NONE"
    if not frontend_next and governor_reason == "CANDIDATE_READY_FOR_DISPATCH":
        frontend_status = "WAIT_WITH_REASON"
        frontend_next_display = (
            "WAIT_FOR_LOCAL01_FRESH_RUNTIME"
            if data_route.get("route_gate") == "WAIT_WITH_REASON"
            else "NEXT_NATURAL_OBSERVER_DISPATCH"
        )
    capacity = governor_state.get("proposal_capacity") or {}
    if governor_state.get("reason") == "DAILY_INFORMATION_BUDGET_EXHAUSTED":
        budget_day = governor_state.get("budget_day") or "LEGACY_STATE_PENDING_REFRESH"
        budget_timezone = governor_state.get("budget_timezone") or "Asia/Shanghai"
        next_direction_display += (
            f" 工厂日 {budget_day} 正交假说预算已用尽，"
            f"等待下一 {budget_timezone} 工厂日而非继续烧算力。"
        )
    elif governor_state.get("reason") == "ADAPTIVE_EVIDENCE_CAPACITY_WAIT":
        next_direction_display += (
            " 研究容量不再按固定每日次数发放；"
            f"当前有 {len(capacity.get('unresolved_proposal_ids') or [])} 枚尚未形成终态证据，"
            "吸收完成后自动补回下一个 research credit。"
        )
    elif governor_state.get("reason") == "ADAPTIVE_EVIDENCE_SAFETY_CEILING":
        next_direction_display += (
            f" 工厂日已到达 {capacity.get('safety_ceiling', 'UNKNOWN')} 枚安全上限；"
            "上限只防止失控，不作为常态吞吐目标。"
        )
    elif governor_state.get("reason") == "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED":
        next_direction_display += (
            " 独立 OOS 时间锁不再占用研究执行槽；当前没有尚未验证的受审经济机制。"
            "只有带数据门、证伪门和正交 lineage 的新机制，或新的历史市场输入就绪，"
            "才自动重开研究链，禁止换名复跑旧失败。"
        )
    durable_blocked_nodes = sorted(
        node_id
        for node_id, row in (durable.get("workers") or {}).items()
        if isinstance(row, dict) and row.get("blockers")
    )
    if durable.get("status") == "BLOCKED_ADMIN_RECOVERY_REQUIRED":
        next_direction_display = (
            "当前不是纯经济机制供给 WAIT："
            f"{','.join(durable_blocked_nodes) or '至少一台工蜂'} 的持久监督运行入口未通过 P0。"
            "先完成 SHA 固定的管理员恢复，再由 lease、result、evidence 和 canonical absorption "
            "证明当前双机控制面持续自治；此前不得把研究空间耗尽作为唯一等待原因。"
        )
    blocked_opportunities = [
        row for row in (opportunity_state.get("cards") or [])
        if isinstance(row, dict)
        and not row.get("already_observed")
        and row.get("blocked_by")
    ]
    if (
        frontend_status == "WAIT_WITH_REASON"
        and opportunity_state.get("reason")
        == "NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY"
        and blocked_opportunities
    ):
        blocked_summary = ", ".join(
            f"{row.get('mechanism_id')}:{row.get('blocked_by')}"
            for row in blocked_opportunities
        )
        next_direction_display += (
            " 已受审的下一组正交机制不是‘空间耗尽’，"
            f"而是显式等待标准工蜂特征桥：{blocked_summary}。"
        )
    if current_projection_reason:
        next_direction_display = current_projection_reason
    if current_projection_reason and legacy_governor_reason != current_projection_reason:
        governor_status_display = "LEGACY_NONCONTROLLING"
        governor_reason_display = legacy_governor_reason
    else:
        governor_status_display = governor_status
        governor_reason_display = governor_reason
    factory_ts = parse_ts(factory.get("timestamp"))
    factory_age_min = round((now - factory_ts).total_seconds() / 60, 1) if factory_ts else None
    flow = research_flow_metrics(now, candidate_state, multi_asset, governor_state)
    wait_truth = wait_projection_truth(flow, data_route, durable, sleep_wake)
    resources = resource_snapshot()
    today_flow = flow["periods"]["today"]
    yesterday_flow = flow["periods"]["yesterday"]
    week_flow = flow["periods"]["last_7d"]

    if verified:
        verdict = "已出现 verified_positive；仍需按独立证据门复验，不能自动进入 forward。"
    elif candidate_stage == "DISCOVERY_DATA_CONTINUITY_REPAIR":
        verdict = "发现 fee 后正 discovery，但 OHLCV/funding/mark 连续性未过；已冻结 OOS 并保持交易硬门关闭。"
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT" and candidate_thin_positive:
        verdict = "新策略族只形成薄样本正值；样本门未过，已拒绝晋级并保持硬门关闭。"
    elif candidate_stage == "COLD_ARCHIVE_DISCOVERY_REJECT":
        verdict = "新策略族 discovery 已经济证伪；失败已入记忆，硬门保持关闭。"
    elif candidate_stage == "OOS_SEALED_WAIT_FOR_WINDOW":
        not_before = (display_candidate.get("oos_seal") or {}).get("not_before")
        verdict = (
            "新策略族 discovery 已通过，但独立 OOS 尚未到期"
            f"（最早 {not_before or 'UNKNOWN'}）；保持 WAIT 与全部交易硬门关闭。"
        )
    elif candidate_state.get("status") == "CANDIDATE_READY":
        verdict = "旧父系已证伪；一枚可加载新策略族 artifact 已过工程门，进入 research-only 固定窗口证伪。"
    elif parent_state == "PARENT_COLD_ARCHIVE_READY":
        verdict = "当前父系与 bounded selector 已证伪；保持硬门关闭，等待真正的新策略族假说。"
    else:
        verdict = "证据链运行中；尚无可晋级的 fee 后独立正 edge。"
    if durable.get("status") == "BLOCKED_ADMIN_RECOVERY_REQUIRED":
        verdict = "工蜂运行入口存在真实工程阻塞；交易硬门未动，研究 WAIT 暂不具备纯经济归因资格。"
    elif wait_truth["system"] != "NONE":
        verdict = (
            f"当前未派发研究任务：系统等待={wait_truth['system']}；"
            f"研究侧等待={wait_truth['research']}。"
            "不把系统能力故障伪装成健康市场等待，待系统恢复条件满足后再重新评估。"
        )

    lines = [
        f"# 分布式量化协作组 {report_generation} 主日报 — {local_now:%Y-%m-%d}",
        "",
        f"**生成时间**: {local_now.isoformat()}",
        "**报告语义**: 本文件是生成时点的 canonical 快照，不代替实时控制面；实时事实以 P0/P1/P2 当前账本与运行态为准。",
        f"**一句话厂长裁决**: {verdict}",
        "",
        "## 核心控制面",
        "",
        "| 项目 | 当前值 |",
        "|---|---|",
        f"| Root | {root_version} / {root_revision} / `{root_sha[:16]}` |",
        f"| 交易证据等级 | {level.get('current_level') or 'UNKNOWN'} |",
        f"| 交易下一门 | {next_trading_gate.get('level') or 'UNKNOWN'} / {next_trading_gate.get('state') or 'UNKNOWN'} |",
        f"| 工程自治等级 | {autonomy.get('grade') or 'UNKNOWN'} ({fmt(autonomy.get('completion'))}) |",
        f"| 双机持续自治 | {durable.get('status') or 'UNKNOWN'} / wait={durable.get('wait_classification') or 'UNKNOWN'} |",
        f"| 自治休眠/唤醒 | {sleep_wake.get('mode') or 'UNKNOWN'} / reason={sleep_wake.get('reason') or 'UNKNOWN'} / next_check={((sleep_wake.get('wake_contract') or {}).get('next_check_not_after') or 'UNKNOWN')} |",
        f"| Current next_action projection | {next_actions.get('next_action') or 'UNKNOWN'} / source={current_projection_source or 'NO_FRESH_CURRENT_SOURCE'} |",
        (
            "| Research lifecycle truth | "
            f"{research_lifecycle.get('lifecycle_state') or 'UNKNOWN'} / "
            f"candidate={research_lifecycle.get('candidate_id') or 'NONE'} / "
            f"task={research_lifecycle.get('task_id') or 'NONE'} / "
            f"claim={research_lifecycle.get('claim_id') or 'NONE'} / "
            f"blocker={((research_lifecycle.get('blocker') or {}).get('code') or 'NONE')} |"
        ),
        f"| 运行等待分类 | {wait_truth['display']} |",
        f"| HOT lease | {displayed_hot or 'BNB/USDT:USDT'} / Binance USDT-M Futures |",
        f"| 多资产机会器官 | {multi_asset.get('mode') or 'NOT_PRESENT'} / candidates={multi_asset.get('candidate_count', 0)} |",
        f"| verified_positive | {verified} |",
        f"| forward_candidate | {forward} |",
        f"| live_small | {live} |",
        f"| 父系状态 | {parent_state_display} |",
        f"| evidence→EQ 最新首轮吸收延迟 | {fmt(flow.get('evidence_to_eq_latency_latest_minutes'), 1)} min |",
        f"| evidence→EQ 近7日首轮中位延迟 | {fmt(flow.get('evidence_to_eq_latency_median_minutes'), 1)} min / n={flow.get('latency_sample_count', 0)} / {flow.get('latency_sample_status')} / window={flow.get('latency_window_start')}..{flow.get('latency_window_end')} / correction_replays={flow.get('correction_reprocessing_count', 0)} |",
        f"| factory_state 快照年龄 | {fmt(factory_age_min, 1)} min |",
        f"| 历史流式读取健康 | errors={flow.get('stream_reader_error_count', 0)} / quarantined={flow.get('stream_quarantined_count', 0)} |",
        f"| 新策略族候选 | {display_candidate.get('candidate_id') or 'NONE'} / {candidate_stage} |",
        f"| 当前封存 discovery 真值 | {latest_discovery_pass.get('candidate_id') or 'NONE'} / {latest_discovery_stage} / observed={latest_discovery_evaluation.get('observed_at') or 'UNKNOWN'} / age={fmt(latest_discovery_age_days, 1)}d / 今日新增=否 |",
        f"| 研究机制语法 | {mechanism_grammar_version} |",
        f"| 当前市场快照年龄 | {fmt(market_snapshot_age_minutes, 1)} min / historical_evidence=否 |",
        (
            "| 1h 期货微结构短历史 | "
            f"age={fmt(microstructure_age_minutes, 1)} min / "
            f"rows={microstructure_state.get('total_row_count', 0)} / "
            f"last_append={microstructure_state.get('append_count', 0)} / "
            f"errors={len(microstructure_state.get('fetch_errors') or [])} / "
            "semantics=research_input_not_evidence |"
        ),
        f"| 工蜂路由门 | {data_route.get('route_gate') or 'UNKNOWN'} / selected={data_route.get('selected_node') or 'NONE'} |",
        f"| 研究前端 | {frontend_status} / next={frontend_next_display} |",
        f"| Hypothesis Governor | {governor_status_display} / reason={governor_reason_display} |",
        (
            "| 开放研究前沿 | "
            f"compiler={opportunity_state.get('schema_version') or 'UNKNOWN'} / "
            f"cards={len(opportunity_state.get('cards') or [])} / "
            f"selected={len(opportunity_state.get('selected_opportunity_ids') or [])} / "
            "identity=mechanism-family / parameter-cost-repair-replication-not-independent |"
        ),
        (
            "| 研究流自适应容量 | "
            f"state=PENDING_OBSERVER_REFRESH / terminal={display_candidate_id} |"
            if control_plane_pending_refresh
            else
            "| 研究流自适应容量 | "
            f"mode={capacity.get('mode') or 'LEGACY_FIXED'} / "
            f"used={capacity.get('proposal_count', governor_state.get('proposal_count_today', 0))} / "
            f"limit={capacity.get('effective_proposal_limit', governor_state.get('daily_proposal_limit', 0))} / "
            f"terminal_replenished={capacity.get('terminal_replenishment_count', 0)} / "
            f"credits={capacity.get('available_credits', 0)} |"
        ),
        (
            "| 全局试验账本 | "
            f"raw={trial_state.get('raw_structured_record_count', 0)} = "
            f"superseded={trial_state.get('superseded_record_count', 0)} + "
            f"duplicate snapshots={trial_state.get('duplicate_execution_snapshot_count', 0)} + "
            f"engine executions={trial_state.get('canonical_execution_count', 0)}["
            f"trades={trial_state.get('trade_producing_execution_count', 'UNKNOWN')},"
            f"zero={trial_state.get('zero_trade_execution_count', 'UNKNOWN')},"
            f"unknown_count={trial_state.get('trade_count_unknown_execution_count', 'UNKNOWN')},"
            f"sub_identity_pass={str(bool(trial_state.get('execution_trade_count_identity_pass'))).lower()}] + "
            f"non-execution envelopes={trial_state.get('non_execution_envelope_count', 0)} / "
            f"identity_pass={str(bool(trial_state.get('classification_identity_pass'))).lower()} / "
            f"unique experiments={trial_state.get('unique_experiment_count', 0)} / "
            f"independent mechanisms={trial_state.get('independent_mechanism_count', 'UNKNOWN')} / "
            f"executions-per-mechanism={trial_state.get('executions_per_independent_mechanism', 'UNKNOWN')} / "
            f"cutoff={trial_state.get('max_observed_window_end') or 'UNKNOWN'} |"
        ),
        f"| 轻中枢资源 | load1={fmt(resources.get('load1'), 2)}/{resources.get('cpu_count')} cores / MemAvailable={resources.get('mem_available_gib')}GiB / SwapUsed={resources.get('swap_used_gib')}GiB / disk={resources.get('disk_used_pct')}% |",
        "",
        "## 今日研究数控",
        "",
        "| 指标 | 今日 | 昨日 | 近7日 |",
        "|---|---:|---:|---:|",
        f"| radar 可执行机会 | {flow.get('radar_opportunities', 0)} | - | - |",
        f"| 新 blueprint / recipe | {today_flow['blueprints']} | {yesterday_flow['blueprints']} | {week_flow['blueprints']} |",
        f"| 进入工蜂任务 | {today_flow['tasks']} | {yesterday_flow['tasks']} | {week_flow['tasks']} |",
        f"| 完成或形成终态 | {today_flow['completed']} | {yesterday_flow['completed']} | {week_flow['completed']} |",
        f"| 工程失败 | {today_flow['failed']} | {yesterday_flow['failed']} | {week_flow['failed']} |",
        f"| 经济证伪 / 冷拒绝 | {today_flow['economic_rejected']} | {yesterday_flow['economic_rejected']} | {week_flow['economic_rejected']} |",
        f"| 证据入索引 | {today_flow['evidence']} | {yesterday_flow['evidence']} | {week_flow['evidence']} |",
        f"| COLD 父系总数 | {flow.get('cold_archived_total', 0)} | - | - |",
        f"| 当前等待 | {'是' if wait_truth['any_wait'] else '否'} ({wait_truth['display']}) | - | - |",
        "",
        "## 研究运行时真值（分层，不互相替代）",
        "",
        "| 节点 | latest_available | installed/launch | loaded/running | accepted | last_execution |",
        "|---|---|---|---|---|---|",
        *[
            (
                f"| {node} | {truth.get('latest_available') or 'UNKNOWN'} | "
                f"{truth.get('installed') or 'UNKNOWN'} | "
                f"{truth.get('loaded_running') or 'UNKNOWN'} | "
                f"{truth.get('accepted') or 'UNKNOWN'} | "
                f"{((truth.get('last_execution') or {}).get('version') or 'UNKNOWN')} "
                f"@ {((truth.get('last_execution') or {}).get('observed_at') or 'UNKNOWN')} |"
            )
            for node, truth in (
                [("cloud-hub-01", freqtrade_runtime_truth["cloud-hub-01"])]
                + [
                    (node, freqtrade_runtime_truth[node])
                    for node in active_worker_nodes(ROOT)
                ]
            )
        ],
        "",
        "字段语义：installed/launch 是已观测启动环境；loaded/running 仅表示当前活动进程或任务；accepted 只来自独立接受记录；last_execution 只表示最近一次正式执行。UNKNOWN/NOT_RUNNING 不得被其他层级覆盖。",
        "",
        "## 当前运行拓扑",
        "",
        "| 节点 | heartbeat | control version | Freqtrade runtime truth | current_task |",
        "|---|---|---|---|---|",
    ]
    for node, role in (
        [("cloud-hub-01", "阿里云中枢 cloud-hub-01 / Hermes")]
        + [(node, f"{node} / 一号机") for node in active_worker_nodes(ROOT)]
    ):
        if node == "cloud-hub-01":
            heartbeat = (
                f"api={service_status('cloud-hub-api.service')},"
                f"daemon={service_status('quant-fabric-self-operating-daemon.service')},"
                f"gateway={service_status('hermes-gateway-cloud-hub.service')}"
            )
            version = (
                f"{root.get('current_root_package_version') or 'UNKNOWN'}; "
                f"Hermes {hermes_version}"
            )
            truth = freqtrade_runtime_truth["cloud-hub-01"]
            freqtrade_version = (
                f"installed={truth.get('installed')}; "
                f"loaded={truth.get('loaded_running')}; "
                f"accepted={truth.get('accepted')}"
            )
            current_task = "-"
        else:
            durable_row = (durable.get("workers") or {}).get(node) or {}
            row = worker_row(node_state, node)
            # latest_node_state is the current runtime authority.  Durable
            # autonomy state may lag while a supervisor proof is pending and
            # must not overwrite a fresh heartbeat with an old version.
            if row:
                heartbeat = worker_heartbeat(row, now)
                version = row.get("worker_version") or row.get("version") or "UNKNOWN"
                current_task = row.get("current_task") or "-"
            elif durable_row:
                age_seconds = durable_row.get("heartbeat_age_seconds")
                heartbeat = "OK" if durable_row.get("heartbeat_fresh") else (
                    f"STALE({fmt(age_seconds / 60, 0)}m)"
                    if isinstance(age_seconds, (int, float)) and age_seconds >= 0
                    else "STALE(UNKNOWN_AGE)"
                )
                version = durable_row.get("worker_version") or "UNKNOWN"
                current_task = durable_row.get("current_task") or "-"
            else:
                heartbeat = "UNKNOWN"
                version = "UNKNOWN"
                current_task = "-"
            truth = freqtrade_runtime_truth.get(node) or {}
            freqtrade_version = (
                f"installed={truth.get('installed')}; "
                f"loaded={truth.get('loaded_running')}; "
                f"accepted={truth.get('accepted')}; "
                f"last={((truth.get('last_execution') or {}).get('version') or 'UNKNOWN')}"
            )
        lines.append(
            f"| {role} | {heartbeat} | {version} | {freqtrade_version} | {current_task} |"
        )

    topology = load_topology(ROOT)
    retired = topology.get("report_policy", {}).get(
        "retired_history_label",
        "local-02 / 二号机：永久退出当前运行拓扑，仅保留审计历史",
    )
    lines.append(f"| 历史审计 | {retired} | - | - | - |")

    if durable:
        desired = durable.get("desired_worker_identity") or {}
        # The durable state is keyed by active node. Keep the legacy singular
        # fallback for older snapshots, but never report PENDING merely because
        # the plural proof map is the current schema.
        lease_proofs = durable.get("lease_continuity_proofs") or {}
        lease_rows = list(lease_proofs.values())
        if not lease_rows:
            legacy_lease = durable.get("lease_continuity_proof") or {}
            if legacy_lease:
                lease_rows = [legacy_lease]
        lease_pass = bool(lease_rows) and all(row.get("pass") is True for row in lease_rows)
        lease_duration = max(
            (row.get("duration_seconds") for row in lease_rows
             if isinstance(row.get("duration_seconds"), (int, float))),
            default=None,
        )
        lease_heartbeats = sum(
            int(row.get("heartbeat_count_in_window") or 0)
            for row in lease_rows
        )
        lease_generations = sum(
            len(row.get("runtime_generations") or [])
            for row in lease_rows
        )
        lines.extend([
            "",
            "### 持久自治契约",
            "",
            f"- desired identity: `{desired.get('worker_version') or 'UNKNOWN'}` / package=`{str(desired.get('package_hash') or '')[:16]}` / source=`{str(desired.get('source_hash') or '')[:16]}`",
            f"- 长任务 lease 连续性: `{'PASS' if lease_pass else 'PENDING'}` / duration={fmt(lease_duration, 1)}s / heartbeats={lease_heartbeats} / generations={lease_generations}",
            f"- canonical closure eligible: `{str(bool(durable.get('canonical_closure_eligible'))).lower()}`",
        ])
        for node, state in sorted((durable.get("workers") or {}).items()):
            lines.append(
                f"- {node}: desired_match={str(bool(state.get('desired_identity_match'))).lower()} / "
                f"owner={state.get('startup_owner') or 'NONE'} / blockers=`{json.dumps(state.get('blockers') or [], ensure_ascii=False)}`"
            )

    if multi_asset:
        lines.extend([
            "",
            "## 资产角色与低成本证据缺口",
            "",
            "| 资产 | 角色 | score | identity | coverage | compute budget |",
            "|---|---|---:|---|---|---|",
        ])
        for asset, role in sorted((multi_asset.get("asset_roles") or {}).items()):
            identity = role.get("identity") or {}
            coverage = role.get("data_coverage") or {}
            lines.append(
                f"| {asset} | {role.get('role') or 'UNKNOWN'} | {fmt(role.get('role_score'))} | "
                f"{'PASS' if identity.get('identity_ok') else 'BLOCKED'} | "
                f"{coverage.get('status') or 'MISSING'} | {role.get('compute_budget') or 'UNKNOWN'} |"
            )
        lines.extend([
            "",
            "### 1h 期货微结构历史输入",
            "",
            "| 资产 | OI | 主动买卖量 | 基差 | 研究输入门 |",
            "|---|---|---|---|---|",
        ])
        micro_assets = microstructure_state.get("asset_state") or {}
        for asset in sorted((multi_asset.get("asset_roles") or {}).keys()):
            asset_micro = micro_assets.get(asset) or {}
            streams = asset_micro.get("streams") or {}
            stream_cells = []
            for metric in ("open_interest", "taker_buy_sell", "basis"):
                stream = streams.get(metric) or {}
                stream_cells.append(
                    f"{fmt(stream.get('span_days'), 1)}d/"
                    f"{fmt(stream.get('coverage_ratio'), 3)}"
                )
            lines.append(
                f"| {asset} | {stream_cells[0]} | {stream_cells[1]} | "
                f"{stream_cells[2]} | "
                f"{'PASS' if asset_micro.get('historical_input_ready') else 'WAIT'} |"
            )

    lines.extend(
        [
            "",
            "## 赚钱证据主表",
            "",
            "| 证据 | trades | net PnL | PF | stress net | 判定 |",
            "|---|---:|---:|---:|---:|---|",
            (
                f"| temporal aggregate | {fmt(temporal.get('total_trades'), 0)} | "
                f"{fmt(temporal.get('aggregate_net_pnl'))} | "
                f"{fmt(temporal.get('aggregate_profit_factor'))} | "
                f"{fmt(temporal.get('aggregate_net_after_fee_slippage_stress'))} | "
                f"{temporal.get('classification') or 'UNKNOWN'} |"
            ),
        ]
    )
    for row in (radar.get("rows") or [])[-5:]:
        lines.append(
            f"| {row.get('parameter_set_id') or 'candidate'} | {fmt(row.get('total_trades'), 0)} | "
            f"{fmt(row.get('net_pnl'))} | {fmt(row.get('profit_factor'))} | "
            f"{fmt(row.get('cost_adjusted_net'))} | "
            f"{'ELIGIBLE' if row.get('eligible') else 'REJECT/INSUFFICIENT'} |"
        )
    if candidate_metrics:
        candidate_verdict = (
            "DATA_CONTINUITY_BLOCKED"
            if candidate_stage == "DISCOVERY_DATA_CONTINUITY_REPAIR"
            else ("PASS" if candidate_evaluation.get("passed") else "REJECT/INSUFFICIENT")
        )
        lines.append(
            f"| strategy-family discovery | {fmt(candidate_metrics.get('total_trades'), 0)} | "
            f"{fmt(candidate_metrics.get('net_after_fee'))} | "
            f"{fmt(candidate_metrics.get('profit_factor'))} | "
            f"{fmt(candidate_metrics.get('slippage_stress_net'))} | "
            f"{candidate_verdict} |"
        )
    if (
        latest_discovery_metrics
        and latest_discovery_pass.get("candidate_id") != display_candidate.get("candidate_id")
    ):
        lines.append(
            f"| current sealed discovery truth ({latest_discovery_pass.get('candidate_id')}; observed={latest_discovery_evaluation.get('observed_at') or 'UNKNOWN'}; not-new-today) | "
            f"{fmt(latest_discovery_metrics.get('total_trades'), 0)} | "
            f"{fmt(latest_discovery_metrics.get('net_after_fee'))} | "
            f"{fmt(latest_discovery_metrics.get('profit_factor'))} | "
            f"{fmt(latest_discovery_metrics.get('slippage_stress_net'))} | "
            f"PASS / {latest_discovery_stage} |"
        )

    lines.extend(
        [
            "",
            f"## {report_generation} 进化链",
            "",
            f"- failure_cluster: `{cluster.get('state') or 'UNKNOWN'}`",
            f"- loss clusters: `{json.dumps(cluster.get('loss_cluster_counts') or {}, ensure_ascii=False)}`",
            f"- selector / affected-slice: `{(scheduler.get('next_experiment') or {}).get('type') or 'NONE'}`",
            f"- decision-to-evolution: `{evolution.get('status') or 'UNKNOWN'}`",
            f"- next_action: `{evolution.get('next_action') or 'WAIT_WITH_REASON'}`",
            f"- strategy artifact: `{display_candidate.get('candidate_id') or 'NONE'}`; stage=`{candidate_stage}`; novelty=`{display_candidate.get('declared_novelty') or 'NONE'}`",
            f"- current sealed discovery truth: `{latest_discovery_pass.get('candidate_id') or 'NONE'}`; stage=`{latest_discovery_stage}`; observed=`{latest_discovery_evaluation.get('observed_at') or 'UNKNOWN'}`; age_days=`{fmt(latest_discovery_age_days, 1)}`; new_today=`false`; evidence=`{latest_discovery_evaluation.get('evidence_ref') or 'NONE'}`",
            f"- strategy research frontend: `{frontend_status}`; active=`{frontend_active or 'NONE'}`; next_recipe=`{frontend_next_display}`; parked_oos={frontend_state.get('parked_candidate_count', 0)}",
            f"- hypothesis governor: `{governor_status_display}`; reason=`{governor_reason_display}`; hypothesis=`{governor_hypothesis}`",
            f"- failure memory: `{str(failure_memory.get('memory_fingerprint') or '')[:16] or 'NONE'}`; economic_rejects={failure_memory.get('economic_reject_count', 0)}; thin_positive_inconclusive={failure_memory.get('inconclusive_thin_positive_count', 0)}",
            f"- trial governance: observed windows=`historical_diagnostic`; sealed OOS=`{(display_candidate.get('oos_seal') or {}).get('state') or 'NONE'}`; knowledge_cutoff=`{display_candidate.get('knowledge_cutoff') or trial_state.get('max_observed_window_end') or 'UNKNOWN'}`",
            f"- experiment classes: `{json.dumps(trial_state.get('experiment_type_counts') or {}, ensure_ascii=False, sort_keys=True)}`; multiple-testing=`{json.dumps(trial_state.get('multiple_testing_governance') or {}, ensure_ascii=False, sort_keys=True)}`",
            f"- opportunity compiler: status=`{opportunity_state.get('status') or 'UNKNOWN'}`; reason=`{opportunity_state.get('reason') or 'UNKNOWN'}`; selected=`{json.dumps(opportunity_state.get('selected_opportunity_ids') or [], ensure_ascii=False)}`",
            f"- research lifecycle truth: `{research_lifecycle.get('lifecycle_state') or 'UNKNOWN'}`; candidate=`{research_lifecycle.get('candidate_id') or 'NONE'}`; task=`{research_lifecycle.get('task_id') or 'NONE'}`; claim=`{research_lifecycle.get('claim_id') or 'NONE'}`; blocker=`{((research_lifecycle.get('blocker') or {}).get('code') or 'NONE')}`",
            f"- artifact evaluation: `{json.dumps(candidate_evaluation, ensure_ascii=False, sort_keys=True)}`",
            "- artifact gate: fixed discovery -> disjoint OOS -> lookahead/recursive -> walk-forward review; no stage can auto-open forward/live.",
            f"- 当前唯一根: {next_direction_display}",
            "",
            "## Worker Value 与模型价值",
            "",
            f"- Active worker value policy: `{(shadow.get('worker_value_saturator') or {}).get('policy') or 'UNKNOWN'}`",
            f"- 模型真实会话(近{model.get('window_days', 'N/A')}天): {model.get('trace_sessions_in_window', 'UNKNOWN')}",
            f"- 估算成本(USD, 官方计价): {fmt(model.get('estimated_cost_usd'))}; CNY派生: {fmt(model.get('estimated_cost_cny_derived'))}",
            f"- DeepSeek计价: currency=`{model.get('pricing_currency') or 'UNKNOWN'}`; provider_peak_utc=`{json.dumps(model.get('provider_peak_windows_utc') or [], ensure_ascii=False)}`; snapshot=`{model.get('pricing_snapshot_sha256') or 'UNKNOWN'}`",
            f"- Pro / Flash sessions: {model.get('pro_sessions', 'UNKNOWN')} / {model.get('flash_sessions', 'UNKNOWN')}",
            f"- value attribution pending: {model.get('value_attribution_pending', 'UNKNOWN')}",
            f"- 模型路由: `{model_route.get('status') or 'UNKNOWN'}`; 价格刷新=`{model_route.get('pricing_refresh_status') or 'UNKNOWN'}`; 官方时段价=`{model_route.get('official_time_discount_status') or 'UNVERIFIED'}`。",
            "- 延后批处理只服务 Hub 负载整形；未经官方快照验证的谷峰倍率不进路由规则。",
            "",
            "## 五维",
            "",
            f"`{json.dumps(scores, ensure_ascii=False, sort_keys=True)}`",
            "",
            "## 归口",
            "",
            "- Hub: 保持证据吸收、硬门、COLD 隔离与 WAIT_WITH_REASON。",
            "- L01: 仅在出现可快速否决的一致性/轻量证据任务时承接。",
            "- local-02 / 二号机: 仅保留审计历史，不进入当前调度或任务池。",
            "- OpenAI Codex: 仅在出现可复现 handler/schema/runtime 工程根时接入。",
            "- 明山: 当前无 forward/live_small/实盘拍板项。",
            "",
            "## 下一处自然生长点",
            "",
            f"{next_direction_display}",
            "",
            "## Drilldown 与事实源",
            "",
            f"- 详细日报: `{drilldown}`",
            f"- factory_state: `{factory_path}`",
            f"- node_state: `{node_path}`",
            f"- Hub software baseline: `{freqtrade_version_path}`",
            f"- local-01 Freqtrade current evidence: `{worker_freqtrade_versions.get('local-01', ('UNKNOWN', ''))[1]}`",
            f"- current next_action projection: `{current_projection_source or 'NO_FRESH_CURRENT_SOURCE'}`",
            f"- V6 evolution shadow: `{shadow_path}`",
            f"- V7 multi-asset state: `{multi_asset_path}`",
            f"- Binance USDM current snapshot: `{market_snapshot_path}`",
            f"- Binance USDM 1h microstructure state: `{microstructure_state_path}`",
            f"- model actual usage: `{model_path}`",
            f"- model cost route: `{model_route_path}`",
            f"- durable worker autonomy: `{durable_path}`",
            f"- autonomy sleep/wake state: `{sleep_wake_path}`",
            "- 本报告只展示 canonical state，不成为新事实源。",
            "",
        ]
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, output)


def main() -> int:
    from operating_report import main as operating_main
    return operating_main()


if __name__ == "__main__":
    raise SystemExit(main())
