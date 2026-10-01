#!/usr/bin/env python3
"""Publish one auditable worker capability contract and explicit hash semantics."""
# LEDGER_READER_MODE: bounded_tail
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
PACKAGES = ROOT / "11_packages"
MANIFEST = PACKAGES / "local-worker-client_windows_v1_manifest.json"
ZIP = PACKAGES / "local-worker-client_windows_v1.zip"
SOURCE = PACKAGES / "local-worker-client_windows_v1/local_worker_client.py"
STATE = LEDGERS / "latest_node_state.json"
ROOT_POINTER = ROOT / "00_root_seed/current_root_package.json"
OUT = LEDGERS / "worker_capability_ledger.json"


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def serialized_json(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def atomic_json(path, data, *, write_if_changed=False):
    payload = serialized_json(data)
    if write_if_changed and path.exists():
        if path.read_text(encoding="utf-8") == payload:
            return False
    with tempfile.NamedTemporaryFile(
        prefix=path.name + ".", dir=str(path.parent), mode="w",
        encoding="utf-8", delete=False
    ) as handle:
        handle.write(payload)
        temporary = handle.name
    os.replace(temporary, str(path))
    return True


def tail_jsonl(path, max_bytes=16 * 1024 * 1024):
    if not path.exists():
        return []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        payload = handle.read()
    if start:
        cut = payload.find(b"\n")
        payload = payload[cut + 1:] if cut >= 0 else b""
    rows = []
    for line in payload.decode("utf-8", "replace").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def latest_success(rows, node, task_types):
    matches = []
    for row in rows:
        details = row.get("details") or {}
        task_type = details.get("task_type") or row.get("task_type")
        if (
            row.get("node_id") == node
            and row.get("status") == "success"
            and task_type in task_types
        ):
            matches.append(row)
    return matches[-1] if matches else {}


def parse_timestamp(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def main():
    generated_at = datetime.now(timezone.utc)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    package_hash = digest(ZIP)
    source_hash = digest(SOURCE)
    manifest_capabilities = set(manifest.get("capabilities") or [])
    if package_hash != manifest.get("package_hash"):
        raise RuntimeError("package hash drift")
    if source_hash != manifest.get("source_hash"):
        raise RuntimeError("source hash drift")

    hash_semantics = manifest.get("hash_semantics") or {
        "package_hash": "sha256 of local-worker-client_windows_v1.zip",
        "source_hash": "sha256 of local_worker_client.py inside source tree and ZIP",
        "heartbeat_package_hash": "ZIP package_hash after V1.1.23.19",
        "manifest_hash": "not used as worker identity",
    }
    package_endpoints = manifest.get("package_endpoints") or {
        "zip": "/api/package/local-worker-client_windows_v1.zip",
        "manifest": "/api/package/local-worker-client_windows_v1_manifest.json",
        "arbitrary_source_download": False,
        "note": "400 Invalid package filename is expected for non-whitelisted names",
    }
    capability_layers = manifest.get("capability_layers") or {
        "manifest_capabilities": "Hub-routable worker protocol and evidence fields",
        "environment_capabilities": "machine-installed CLI/library features require node evidence before task routing",
    }
    # Release manifests are immutable identities. Runtime observations belong
    # only in this capability ledger; mutating the manifest after publication
    # invalidates task-pinned self-update and rollback proofs.
    manifest_updated = False

    state = json.loads(STATE.read_text(encoding="utf-8"))
    root_pointer = json.loads(ROOT_POINTER.read_text(encoding="utf-8"))
    configured_topology = list(root_pointer.get("active_topology") or [])
    active_nodes = [node for node in configured_topology if node != "cloud-hub-01"]
    if not active_nodes:
        active_nodes = ["local-01"]
    observed_nodes = [
        node
        for node, row in (state.get("workers") or {}).items()
        if node != "all"
        and isinstance(row, dict)
        and (row.get("node_id") == node or node.startswith("local-"))
    ]
    configured_retired_nodes = list(root_pointer.get("retired_worker_nodes") or [])
    known_nodes = list(
        dict.fromkeys(active_nodes + observed_nodes + configured_retired_nodes)
    )
    retired_nodes = [node for node in known_nodes if node not in active_nodes]
    result_rows = tail_jsonl(LEDGERS / "results.jsonl")
    workers = {}
    for node in known_nodes:
        row = (state.get("workers") or {}).get(node) or {}
        capabilities = set(row.get("capabilities") or [])
        package_identity_matches = row.get("package_hash") == package_hash
        heartbeat_at = row.get("last_seen") or row.get("timestamp")
        heartbeat_timestamp = parse_timestamp(heartbeat_at)
        heartbeat_age_seconds = (
            max(0, int((generated_at - heartbeat_timestamp).total_seconds()))
            if heartbeat_timestamp
            else None
        )
        heartbeat_fresh = (
            heartbeat_age_seconds is not None and heartbeat_age_seconds <= 900
        )
        dispatchable_capabilities = (
            sorted(capabilities & manifest_capabilities)
            if package_identity_matches
            else []
        )
        structured = latest_success(
            result_rows,
            node,
            {"freqtrade_structured_backtest", "freqtrade_min_backtest", "freqtrade_parameter_matrix"},
        )
        freqai = latest_success(result_rows, node, {"freqai_capability_check"})
        workers[node] = {
            "topology_state": "ACTIVE" if node in active_nodes else "RETIRED",
            "worker_version": row.get("worker_version"),
            "heartbeat_package_hash": row.get("package_hash"),
            "package_identity_matches_current": package_identity_matches,
            "heartbeat_fresh_at": heartbeat_at,
            "heartbeat_age_seconds": heartbeat_age_seconds,
            "heartbeat_fresh": heartbeat_fresh,
            "reported_capability_count": len(capabilities),
            "manifest_capability_count": len(manifest_capabilities),
            "dispatchable_capability_count": len(dispatchable_capabilities),
            "reported_capabilities": sorted(capabilities),
            "dispatchable_capabilities": dispatchable_capabilities,
            "missing_manifest_capabilities": sorted(
                manifest_capabilities - capabilities
            ),
            "unexpected_reported_capabilities": sorted(
                capabilities - manifest_capabilities
            ),
            "protocol": {
                "structured_backtest": "freqtrade_structured_backtest" in capabilities,
                "parameter_matrix": "freqtrade_parameter_matrix" in capabilities,
                "freqai_capability_check": "freqai_capability_check" in capabilities,
                "futures_public_data": "binance_vision_public_data" in capabilities,
                "entry_signal_effectiveness": "entry_signal_parameter_effectiveness_v1123_19" in capabilities,
            },
            "release_features": {
                "regime_adx_mtf_entry_filter": package_identity_matches
                and "regime_adx_mtf_entry_filter_v1123_20" in manifest_capabilities,
                "parameter_matrix_partial_truth": package_identity_matches
                and "parameter_matrix_partial_truth_v1123_21" in manifest_capabilities,
                "python_none_strategy_codegen": package_identity_matches
                and "python_none_strategy_codegen_v1123_22" in manifest_capabilities,
                "event_triggered_regime_entry": package_identity_matches
                and "event_triggered_regime_entry_v1123_23" in manifest_capabilities,
                "ema_cross_regime_entry": package_identity_matches
                and "ema_cross_regime_entry_v1123_23" in manifest_capabilities,
                "ema8_reclaim_regime_entry": package_identity_matches
                and "ema8_reclaim_regime_entry_v1123_23" in manifest_capabilities,
                "adx_rising_entry_guard": package_identity_matches
                and "adx_rising_entry_guard_v1123_23" in manifest_capabilities,
                "bnb_strategy_family_radar": package_identity_matches
                and "bnb_strategy_family_radar_v1123_24" in manifest_capabilities,
                "donchian_breakout_family": package_identity_matches
                and "donchian_breakout_family_v1123_24" in manifest_capabilities,
                "bollinger_mean_reversion_family": package_identity_matches
                and "bollinger_mean_reversion_family_v1123_24" in manifest_capabilities,
                "radar_cost_adjusted_gate": package_identity_matches
                and "radar_cost_adjusted_gate_v1123_24" in manifest_capabilities,
                "radar_sample_expansion": package_identity_matches
                and "radar_sample_expansion_v1123_25"
                in manifest_capabilities,
                "historical_timerange_backfill": package_identity_matches
                and "historical_timerange_backfill_v1123_26"
                in manifest_capabilities,
                "multi_timeframe_historical_backfill": package_identity_matches
                and "multi_timeframe_historical_backfill_v1123_26"
                in manifest_capabilities,
            },
            "environment_evidence": {
                "structured_or_matrix": {
                    "status": "PROVEN" if structured else "AWAITING_EVIDENCE",
                    "task_id": structured.get("task_id"),
                },
                "freqai": {
                    "status": "PROVEN" if freqai else "UNROUTED_OR_AWAITING_EVIDENCE",
                    "task_id": freqai.get("task_id"),
                },
                "hyperopt": {
                    "status": "LOCAL_REPORTED_UNROUTED",
                    "note": "CLI availability is not a Hub handler capability; add only after research-only task evidence",
                },
            },
        }

    contract = {
        "event": "worker_capability_contract",
        "schema_version": "v2",
        "timestamp": generated_at.isoformat(),
        "status": (
            "CURRENT"
            if all(
                row["package_identity_matches_current"]
                and row["heartbeat_fresh"]
                for node, row in workers.items()
                if node in active_nodes
            )
            else "DEGRADED"
        ),
        "active_topology": configured_topology,
        "active_worker_nodes": active_nodes,
        "retired_worker_nodes": retired_nodes,
        "worker_version": manifest["worker_version"],
        "package_hash": package_hash,
        "source_hash": source_hash,
        "manifest_sha256": digest(MANIFEST),
        "latest_node_state_sha256": digest(STATE),
        "source_owners": {
            "protocol_contract": str(MANIFEST),
            "runtime_worker_state": str(STATE),
            "environment_proof": str(LEDGERS / "results.jsonl"),
        },
        "manifest_updated": manifest_updated,
        "hash_semantics": hash_semantics,
        "package_endpoints": package_endpoints,
        "capability_layers": capability_layers,
        "release_manifest_immutable": True,
        "workers": workers,
        "routing_rule": "Heartbeat protocol capabilities are dispatchable. Release features are trusted only when the heartbeat ZIP hash matches the current manifest. Installed CLI features remain unrouted until evidence exists.",
        "live_or_authorization_changed": False,
        "status_semantics": "Status is evaluated only over active worker nodes from the active root pointer; retired nodes remain visible for audit and do not block current operation.",
    }
    atomic_json(OUT, contract)
    atomic_json(REPORTS / "worker_capability_contract_latest.json", contract)
    print(json.dumps(contract, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
