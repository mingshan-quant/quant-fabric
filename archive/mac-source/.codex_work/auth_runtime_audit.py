#!/usr/bin/env python3
"""Read-only credential and transport divergence audit.

This script intentionally emits only SHA-256 prefixes and HTTP status codes.
It never writes ledgers, rotates credentials, or prints a credential value.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
CONFIG = ROOT / "09_configs/cloud-hub-api/.env"
CREDENTIALS = ROOT / "09_configs/cloud-hub-api/credentials"
REGISTRY = ROOT / "09_configs/cloud-hub-api/worker_node_credentials.json"
PIDS = (1302950, 657899)
ENDPOINTS = (
    "http://127.0.0.1:18081",
    "http://127.0.0.1:18080",
    "https://127.0.0.1:18443",
    "https://127.0.0.1:18080",
)
CONTEXT = "quant-fabric/node-bound-worker-token/v1"


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16] if value else "MISSING"


def load_env(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip('"')
    return result


def process_env(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", errors="replace")
    return dict(item.split("=", 1) for item in raw.split("\0") if "=" in item)


def safe_get(endpoint: str, token: str) -> int:
    request = urllib.request.Request(
        f"{endpoint}/api/admin/summary",
        headers={"Authorization": f"Bearer {token}"},
    )
    context = ssl._create_unverified_context() if endpoint.startswith("https:") else None
    try:
        with urllib.request.urlopen(request, timeout=5, context=context) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)
    except Exception:
        return 0


def main() -> None:
    config = load_env(CONFIG)
    master = config.get("WORKER_API_TOKEN", "")
    print(f"CONFIG_MASTER_FP={fingerprint(master)}")
    for pid in PIDS:
        try:
            value = process_env(pid).get("WORKER_API_TOKEN", "")
            print(
                f"PID={pid} MASTER_FP={fingerprint(value)} "
                f"MATCH_CONFIG={hmac.compare_digest(value, master)}"
            )
        except OSError:
            print(f"PID={pid} STATE=NOT_PRESENT")

    registry: dict[str, dict[str, str]] = {}
    if REGISTRY.exists():
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        registry = payload.get("nodes", {}) if isinstance(payload, dict) else {}
    for node, record in sorted(registry.items()):
        if not isinstance(record, dict):
            continue
        print(
            "REGISTRY "
            f"node={node} status={record.get('status', '')} generation={record.get('generation', '')} "
            f"credential_id={str(record.get('credential_id', ''))[:16]} "
            f"token_sha_fp={str(record.get('token_sha256', ''))[:16]}"
        )

    tokens: dict[str, str] = {"config_master": master}
    if master:
        message = f"{CONTEXT}\0local-01".encode("utf-8")
        tokens["derived_local01"] = hmac.new(master.encode("utf-8"), message, hashlib.sha256).hexdigest()
    for path in sorted(CREDENTIALS.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        value = str(data.get("token") or data.get("bootstrap_token") or data.get("node_token") or "")
        value_sha = hashlib.sha256(value.encode("utf-8")).hexdigest() if value else str(data.get("token_sha256") or "")
        print(
            "CREDENTIAL_FILE "
            f"name={path.name} node={data.get('node_id', '')} generation={data.get('generation', '')} "
            f"status={data.get('status', '')} token_sha_fp={value_sha[:16]} "
            f"matches_registry={any(hmac.compare_digest(value_sha, str(item.get('token_sha256', ''))) for item in registry.values() if isinstance(item, dict))}"
        )
        if value:
            tokens[f"file:{path.name}"] = value

    for label, value in tokens.items():
        statuses = ",".join(f"{endpoint}={safe_get(endpoint, value)}" for endpoint in ENDPOINTS)
        print(f"AUTH_MATRIX credential={label} fp={fingerprint(value)} {statuses}")


if __name__ == "__main__":
    main()
