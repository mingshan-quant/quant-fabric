#!/usr/bin/env python3
"""Maintain the V6 DeepSeek pricing snapshot and deterministic routing policy."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
POLICY = LEDGERS / "model_routing_policy_v6.json"
PRICING = LEDGERS / "deepseek_pricing_snapshot_v6.json"
STATE = REPORTS / "v6_model_cost_routing_state.json"

SOURCES = {
    "pricing_zh": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing",
    "pricing_en": "https://api-docs.deepseek.com/quick_start/pricing",
    "updates": "https://api-docs.deepseek.com/updates/",
    "v4_release": "https://api-docs.deepseek.com/news/news260424",
    "rate_limit": "https://api-docs.deepseek.com/quick_start/rate_limit/",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def official_probe() -> dict[str, Any]:
    results: dict[str, Any] = {}
    for name, url in SOURCES.items():
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "quant-fabric-v6-pricing-audit/1.0"})
            with urllib.request.urlopen(request, timeout=15) as response:
                body = response.read(2_000_000)
            results[name] = {
                "url": url,
                "status": "REACHABLE",
                "http_status": response.status,
                "sha256": hashlib.sha256(body).hexdigest(),
                "bytes": len(body),
            }
        except Exception as exc:
            results[name] = {
                "url": url,
                "status": "UNREACHABLE",
                "reason": f"{type(exc).__name__}: {exc}",
            }
    return results


def build_pricing(probe: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "v6.0-1",
        "verified_at": now_iso(),
        "currency": "CNY",
        "unit": "per_million_tokens",
        "pricing_mode": "FLAT_TOKEN_PRICING",
        "official_peak_windows": [],
        "official_offpeak_windows": [],
        "official_time_discount_status": "NO_OFFICIAL_TIME_WINDOW_CONFIRMED",
        "models": {
            "deepseek-v4-flash": {
                "display_name": "DeepSeek V4 Flash",
                "input_cache_hit": 0.02,
                "input_cache_miss": 1.0,
                "output": 2.0,
                "concurrency": 2500,
            },
            "deepseek-v4-pro": {
                "display_name": "DeepSeek V4 Pro",
                "input_cache_hit": 0.025,
                "input_cache_miss": 3.0,
                "output": 6.0,
                "concurrency": 500,
            },
        },
        "legacy_models": {
            "deepseek-chat": {
                "status": "DEPRECATED",
                "retirement_at_utc": "2026-07-24T15:59:00+00:00",
                "retirement_at_bjt": "2026-07-24T23:59:00+08:00",
            },
            "deepseek-reasoner": {
                "status": "DEPRECATED",
                "retirement_at_utc": "2026-07-24T15:59:00+00:00",
                "retirement_at_bjt": "2026-07-24T23:59:00+08:00",
            },
        },
        "sources": SOURCES,
        "source_probe": probe,
        "refresh_policy": "daily hash probe; human/Codex review required when official page hash changes",
    }


def build_policy() -> dict[str, Any]:
    return {
        "schema_version": "v6.0-1",
        "updated_at": now_iso(),
        "canonical_names": {
            "pro": {"display": "DeepSeek V4 Pro", "api_model": "deepseek-v4-pro"},
            "flash": {"display": "DeepSeek V4 Flash", "api_model": "deepseek-v4-flash"},
            "none": {"display": "no_agent", "api_model": None},
        },
        "default_route": "no_agent",
        "rules": [
            {
                "route": "no_agent",
                "when": ["heartbeat", "status", "arithmetic", "threshold", "hash", "version", "static_mapping"],
            },
            {
                "route": "deepseek-v4-flash",
                "when": ["summary", "classification", "candidate_compression", "low_risk_explanation"],
            },
            {
                "route": "deepseek-v4-pro",
                "when": ["high_uncertainty_root_cause", "cross_organ_design", "authorization_pre_review"],
                "required_fields": ["reason", "expected_value", "five_dimension_effect"],
            },
        ],
        "cold_archive_rule": "no repeated Pro calls without new evidence fingerprint",
        "cache_rule": "same input_hash within 6h reuses the recorded decision",
        "cost_binding": {
            "pricing_snapshot": str(PRICING),
            "required_usage_fields": [
                "model",
                "reason",
                "input_hash",
                "input_tokens",
                "output_tokens",
                "estimated_cost_cny",
                "value_trace",
                "five_dimension_effect",
            ],
        },
        "internal_load_windows_bjt": {
            "batch_preferred": "00:00-05:30",
            "hot_path": "05:30-23:59",
            "note": "Hub load scheduling only; not a provider price discount window",
        },
        "live_forbidden": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-network", action="store_true")
    parser.add_argument("--strict-network", action="store_true")
    args = parser.parse_args()

    probe = {} if args.skip_network else official_probe()
    if args.strict_network and any(row.get("status") != "REACHABLE" for row in probe.values()):
        raise SystemExit("one or more official DeepSeek documentation endpoints are unreachable")

    pricing = build_pricing(probe)
    policy = build_policy()
    atomic_write_json(PRICING, pricing)
    atomic_write_json(POLICY, policy)
    state = {
        "event": "v6_model_cost_routing_state",
        "generated_at": now_iso(),
        "status": "ACTIVE_POLICY_NO_MODEL_CALL",
        "policy_path": str(POLICY),
        "pricing_snapshot_path": str(PRICING),
        "official_time_discount_status": pricing["official_time_discount_status"],
        "batching_semantics": "internal Hub load shaping, not provider off-peak pricing",
        "canonical_models": policy["canonical_names"],
        "legacy_retirement_at_bjt": "2026-07-24T23:59:00+08:00",
        "live_forbidden": True,
    }
    atomic_write_json(STATE, state)
    print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
