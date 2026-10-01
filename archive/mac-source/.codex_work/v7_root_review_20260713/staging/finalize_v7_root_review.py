#!/usr/bin/env python3
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/v7_root_bilingual_review_20260713T161406Z"
OUT = BACKUP / "natural_cycle_proof.json"
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
APPLIED_AT = dt.datetime.fromisoformat("2026-07-13T16:20:29+00:00")
EXPECTED_ROOT_SHA = "a3a61237789e4b986e4fea010811ad4fae6d86f3508d0bdefd08ecc0b70d3197"
EXPECTED_MIRROR_SHA = "5944521741c05ae3fea2810d18010eb9abb1f5ec8865e2de613dec4d3a2ab3ff"
EXPECTED_PACKAGE_HASH = "9aea46fb6f75c7ade148fee6dbb16f0bdc7dcc1f206a581502e354f04bd537f2"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def run(*args):
    return subprocess.run(args, text=True, capture_output=True, check=False)


def parse_utc(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def tail_bytes(path, limit=4 * 1024 * 1024):
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(max(0, size - limit))
        data = handle.read()
    if size > limit:
        data = data.split(b"\n", 1)[-1]
    return data.decode("utf-8", errors="replace")


def latest_heartbeats(path):
    records = {}
    for line in reversed(tail_bytes(path, 8 * 1024 * 1024).splitlines()):
        try:
            row = json.loads(line)
        except Exception:
            continue
        node = row.get("node_id")
        if node in {"local-01", "local-02"} and node not in records:
            records[node] = {
                "status": row.get("status"),
                "worker_version": row.get("worker_version"),
                "package_hash": row.get("package_hash"),
                "current_task": row.get("current_task"),
                "last_seen": row.get("last_seen"),
                "timestamp": row.get("timestamp"),
                "capability_count": len(row.get("capabilities") or []),
                "supported_task_type_count": len(row.get("supported_task_types") or []),
            }
        if len(records) == 2:
            break
    return records


now = dt.datetime.now(dt.timezone.utc)
root_path = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
mirror_path = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
pointer_path = ROOT / "00_root_seed/current_root_package.json"
factory_path = ROOT / "14_ledgers/multi_asset_factory_state_v7.json"
level_path = ROOT / "14_ledgers/level_gate_v2.json"
bnb_factory_path = ROOT / "14_ledgers/bnb_factory_state.json"
gateway_path = ROOT / "09_configs/hermes/gateway_state.json"
observer_log_path = ROOT / "05_logs/cron/hub_cognitive_observer.log"
heartbeats_path = ROOT / "14_ledgers/heartbeats.jsonl"

pointer = load_json(pointer_path)
factory = load_json(factory_path)
level = load_json(level_path)
bnb_factory = load_json(bnb_factory_path)
gateway = load_json(gateway_path)
heartbeats = latest_heartbeats(heartbeats_path)

log_tail = tail_bytes(observer_log_path, 2 * 1024 * 1024)
observations = list(re.finditer(r"OBSERVATION WRITTEN: (obs-auto-(\d{8}T\d{6}Z))", log_tail))
latest_observation = observations[-1].group(1) if observations else None
latest_observation_time = None
cycle_chunk = ""
if observations:
    latest_observation_time = dt.datetime.strptime(
        observations[-1].group(2), "%Y%m%dT%H%M%SZ"
    ).replace(tzinfo=dt.timezone.utc)
    start = observations[-2].end() if len(observations) > 1 else 0
    cycle_chunk = log_tail[start : observations[-1].end()]

services = {}
for service in (
    "cloud-hub-api.service",
    "quant-fabric-self-operating-daemon.service",
    "hermes-gateway-cloud-hub.service",
    "hermes-dashboard-cloud-hub.service",
    "crond.service",
):
    services[service] = run("systemctl", "is-active", service).stdout.strip()

try:
    with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=5) as response:
        api_health = json.loads(response.read().decode("utf-8"))
except Exception as exc:
    api_health = {"status": "error", "error": type(exc).__name__}

sync = run(
    PYTHON,
    str(ROOT / "10_scripts/v7_root_bilingual_sync.py"),
    "--check",
)

asset_roles = factory.get("asset_roles") or {}
if isinstance(asset_roles, dict):
    role_map = {
        asset: row.get("role")
        for asset, row in asset_roles.items()
        if isinstance(row, dict)
    }
else:
    role_map = {
        item.get("asset"): item.get("role")
        for item in asset_roles
        if isinstance(item, dict)
    }
worker_checks = {}
for node in ("local-01", "local-02"):
    row = heartbeats.get(node) or {}
    stamp = parse_utc(row["timestamp"]) if row.get("timestamp") else None
    worker_checks[node] = {
        **row,
        "age_seconds": round((now - stamp).total_seconds(), 3) if stamp else None,
        "fresh": bool(stamp and (now - stamp).total_seconds() < 300),
        "version_ok": row.get("worker_version") == "1.1.23.33",
        "package_hash_ok": row.get("package_hash") == EXPECTED_PACKAGE_HASH,
        "idle": row.get("current_task") in (None, ""),
    }

checks = {
    "root_hash": sha256(root_path) == EXPECTED_ROOT_SHA,
    "mirror_hash": sha256(mirror_path) == EXPECTED_MIRROR_SHA,
    "pointer_path": pointer.get("path") == str(root_path),
    "pointer_hash": pointer.get("sha256") == EXPECTED_ROOT_SHA,
    "one_active_root": pointer.get("status") == "active_root_package",
    "mirror_noncanonical": pointer.get("human_review_mirror_authority") == "NON_CANONICAL_HUMAN_REVIEW_MIRROR",
    "sync_check": sync.returncode == 0,
    "natural_observer_after_apply": bool(latest_observation_time and latest_observation_time > APPLIED_AT),
    "natural_observer_all_filtered": '"status": "all_filtered"' in cycle_chunk,
    "natural_observer_zero_tasks": '"tasks": 0' in cycle_chunk,
    "natural_factory_refresh": "V7 FACTORY REFRESH: canonical multi-asset state consumed" in cycle_chunk,
    "factory_refreshed_after_apply": parse_utc(factory["timestamp"]) > APPLIED_AT,
    "bnb_factory_refreshed_after_apply": parse_utc(bnb_factory["timestamp"]) > APPLIED_AT,
    "level_refreshed_after_apply": parse_utc(level["timestamp"]) > APPLIED_AT,
    "asset_roles": role_map == {
        "BNB/USDT:USDT": "HOT_ALPHA",
        "BTC/USDT:USDT": "WARM_CHALLENGER",
        "ETH/USDT:USDT": "WARM_CHALLENGER",
    },
    "hard_gates": (
        level.get("verified_positive") == 0
        and level.get("forward_candidate") == 0
        and level.get("live_small_readiness") == "NOT_READY"
    ),
    "services_active": all(value == "active" for value in services.values()),
    "api_health": api_health.get("status") == "ok",
    "gateway_running": gateway.get("gateway_state") == "running",
    "qqbot_connected": (gateway.get("platforms") or {}).get("qqbot", {}).get("state") == "connected",
    "workers_fresh": all(row.get("fresh") for row in worker_checks.values()),
    "worker_versions": all(row.get("version_ok") for row in worker_checks.values()),
    "worker_package_hashes": all(row.get("package_hash_ok") for row in worker_checks.values()),
}

proof = {
    "event": "v7_root_bilingual_review_natural_cycle_proof",
    "status": "PASS" if all(checks.values()) else "FAIL",
    "timestamp": now.isoformat(),
    "applied_at": APPLIED_AT.isoformat(),
    "latest_natural_observation": latest_observation,
    "latest_natural_observation_time": latest_observation_time.isoformat() if latest_observation_time else None,
    "observer_cycle_excerpt": cycle_chunk[-12000:],
    "checks": checks,
    "root": {
        "path": str(root_path),
        "sha256": sha256(root_path),
        "review_revision": pointer.get("review_revision"),
        "single_active_root": True,
    },
    "mirror": {
        "path": str(mirror_path),
        "sha256": sha256(mirror_path),
        "authority": pointer.get("human_review_mirror_authority"),
        "sync_stdout": sync.stdout.strip(),
        "sync_stderr": sync.stderr.strip(),
    },
    "factory": {
        "timestamp": factory.get("timestamp"),
        "hot_asset": factory.get("hot_asset"),
        "roles": role_map,
        "candidate_count": factory.get("candidate_count"),
    },
    "level_gate": {
        "timestamp": level.get("timestamp"),
        "current_level": level.get("current_level"),
        "factory_autonomy_maturity": level.get("factory_autonomy_maturity"),
        "verified_positive": level.get("verified_positive"),
        "forward_candidate": level.get("forward_candidate"),
        "live_small_readiness": level.get("live_small_readiness"),
    },
    "services": services,
    "api_health": api_health,
    "gateway": {
        "gateway_state": gateway.get("gateway_state"),
        "qqbot_state": (gateway.get("platforms") or {}).get("qqbot", {}).get("state"),
        "updated_at": gateway.get("updated_at"),
    },
    "workers": worker_checks,
    "services_restarted": [],
    "worker_package_changed": False,
    "trading_authorization_changed": False,
}

OUT.write_text(json.dumps(proof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "status": proof["status"],
    "path": str(OUT),
    "latest_natural_observation": latest_observation,
    "failed_checks": [key for key, value in checks.items() if not value],
}, ensure_ascii=False, indent=2))
raise SystemExit(0 if proof["status"] == "PASS" else 1)
