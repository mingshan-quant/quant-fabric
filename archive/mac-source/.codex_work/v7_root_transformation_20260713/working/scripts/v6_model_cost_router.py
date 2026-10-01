#!/usr/bin/env python3
"""Maintain the V6 DeepSeek pricing snapshot and deterministic routing policy."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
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


class PricingTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.row: list[str] = []
        self.cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"}:
            self.cell = []

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row:
            self.rows.append(self.row)


def parse_cny_pricing(body: bytes) -> dict[str, Any]:
    parser = PricingTableParser()
    parser.feed(body.decode("utf-8", errors="ignore").replace("\x00", ""))
    values: dict[str, list[float]] = {}
    concurrency: list[int] = []
    models: list[str] = []
    for row in parser.rows:
        label = " ".join(row[:-2]) if len(row) >= 3 else (row[0] if row else "")
        if row and row[0] == "模型" and len(row) >= 3:
            models = [re.sub(r"\(\d+\)$", "", value) for value in row[-2:]]
        elif "缓存未命中" in label and len(row) >= 3:
            values["input_cache_miss"] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif "缓存命中" in label and len(row) >= 3:
            values["input_cache_hit"] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif "百万tokens输出" in label and len(row) >= 3:
            values["output"] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif row and row[0].startswith("并发限制") and len(row) >= 3:
            concurrency = [int(re.sub(r"[^0-9]", "", value)) for value in row[-2:]]
    expected = ["deepseek-v4-flash", "deepseek-v4-pro"]
    if models != expected or set(values) != {"input_cache_hit", "input_cache_miss", "output"} or len(concurrency) != 2:
        raise ValueError(f"official pricing schema mismatch: models={models}, fields={sorted(values)}, concurrency={concurrency}")
    parsed: dict[str, Any] = {}
    for index, model in enumerate(expected):
        parsed[model] = {
            "input_cache_hit": values["input_cache_hit"][index],
            "input_cache_miss": values["input_cache_miss"][index],
            "output": values["output"][index],
            "concurrency": concurrency[index],
        }
    return parsed


def official_probe() -> tuple[dict[str, Any], dict[str, Any] | None, str]:
    results: dict[str, Any] = {}
    parsed: dict[str, Any] | None = None
    parse_error = ""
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
            if name == "pricing_zh":
                try:
                    parsed = parse_cny_pricing(body)
                    results[name]["pricing_parse_status"] = "VERIFIED_PARSED"
                except Exception as exc:
                    parse_error = f"{type(exc).__name__}:{exc}"[:500]
                    results[name]["pricing_parse_status"] = "INVALID"
                    results[name]["pricing_parse_error"] = parse_error
        except Exception as exc:
            results[name] = {
                "url": url,
                "status": "UNREACHABLE",
                "reason": f"{type(exc).__name__}: {exc}",
            }
    return results, parsed, parse_error


def build_pricing(probe: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
    models = {}
    for model, display in (
        ("deepseek-v4-flash", "DeepSeek V4 Flash"),
        ("deepseek-v4-pro", "DeepSeek V4 Pro"),
    ):
        models[model] = {"display_name": display, **parsed[model]}
    return {
        "schema_version": "v7.0-1",
        "verified_at": now_iso(),
        "refresh_status": "VERIFIED_PARSED",
        "price_origin": "deterministically parsed from official CNY pricing table",
        "currency": "CNY",
        "unit": "per_million_tokens",
        "pricing_mode": "FLAT_TOKEN_PRICING",
        "official_peak_windows": [],
        "official_offpeak_windows": [],
        "official_time_discount_status": "NO_OFFICIAL_TIME_WINDOW_CONFIRMED",
        "models": models,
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
        "refresh_policy": "daily deterministic parse; invalid or unreachable pages retain last-known-good prices and do not advance verified_at",
    }


def build_policy() -> dict[str, Any]:
    return {
        "schema_version": "v7.0-1",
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

    probe, parsed, parse_error = ({}, None, "network_skipped") if args.skip_network else official_probe()
    if args.strict_network and any(row.get("status") != "REACHABLE" for row in probe.values()):
        raise SystemExit("one or more official DeepSeek documentation endpoints are unreachable")
    if args.strict_network and parsed is None:
        raise SystemExit(f"official DeepSeek CNY price table could not be parsed: {parse_error}")

    previous = {}
    try:
        previous = json.loads(PRICING.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    if parsed is not None:
        pricing = build_pricing(probe, parsed)
    elif previous.get("models"):
        pricing = dict(previous)
        pricing["refresh_status"] = "STALE_LAST_KNOWN_GOOD"
        pricing["last_refresh_attempt_at"] = now_iso()
        pricing["last_refresh_error"] = parse_error or "official pricing endpoint unavailable"
        pricing["source_probe"] = probe
    else:
        raise SystemExit("no verified official price parse and no last-known-good snapshot")
    policy = build_policy()
    atomic_write_json(PRICING, pricing)
    atomic_write_json(POLICY, policy)
    state = {
        "event": "v7_model_cost_routing_state",
        "generated_at": now_iso(),
        "status": "ACTIVE_POLICY_NO_MODEL_CALL",
        "policy_path": str(POLICY),
        "pricing_snapshot_path": str(PRICING),
        "official_time_discount_status": pricing["official_time_discount_status"],
        "pricing_refresh_status": pricing.get("refresh_status"),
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
