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
POLICY = LEDGERS / "model_routing_policy_v7.json"
PRICING = LEDGERS / "deepseek_pricing_snapshot_v7.json"
CURRENT_POINTER = LEDGERS / "deepseek_pricing_current.json"
CORRECTIONS = LEDGERS / "model_pricing_corrections.jsonl"
STATE = REPORTS / "v6_model_cost_routing_state.json"
LEGACY_PRICING = LEDGERS / "deepseek_pricing_snapshot_v6.json"

SOURCES = {
    "pricing_zh": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing",
    "pricing_en": "https://api-docs.deepseek.com/quick_start/pricing",
    "updates": "https://api-docs.deepseek.com/updates/",
    "v4_release": "https://api-docs.deepseek.com/news/news260424",
    "rate_limit": "https://api-docs.deepseek.com/quick_start/rate_limit/",
}

FX_SOURCE = "https://api.frankfurter.app/latest?from=USD&to=CNY"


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


def parse_usd_pricing(body: bytes) -> dict[str, Any]:
    parser = PricingTableParser()
    parser.feed(body.decode("utf-8", errors="ignore").replace("\x00", ""))
    values: dict[str, dict[str, list[float]]] = {}
    concurrency: list[int] = []
    models: list[str] = []
    current_field = ""
    for row in parser.rows:
        label = " ".join(row[:-2]) if len(row) >= 3 else (row[0] if row else "")
        if row and row[0] == "MODEL" and len(row) >= 3:
            models = [re.sub(r"\(\d+\)$", "", value) for value in row[-2:]]
        elif "CACHE MISS" in label and len(row) >= 3:
            current_field = "input_cache_miss"
            values.setdefault(current_field, {})[row[-3].lower()] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif "CACHE HIT" in label and len(row) >= 3:
            current_field = "input_cache_hit"
            values.setdefault(current_field, {})[row[-3].lower()] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif "1M OUTPUT TOKENS" in label and len(row) >= 3:
            current_field = "output"
            values.setdefault(current_field, {})[row[-3].lower()] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif row and row[0].lower() == "peak" and current_field and len(row) >= 3:
            values.setdefault(current_field, {})["peak"] = [float(re.sub(r"[^0-9.]", "", value)) for value in row[-2:]]
        elif row and row[0].startswith("Concurrency Limit") and len(row) >= 3:
            concurrency = [int(re.sub(r"[^0-9]", "", value)) for value in row[-2:]]
    expected = ["deepseek-v4-flash", "deepseek-v4-pro"]
    if models != expected or set(values) != {"input_cache_hit", "input_cache_miss", "output"} or len(concurrency) != 2:
        raise ValueError(f"official USD pricing schema mismatch: models={models}, fields={sorted(values)}, concurrency={concurrency}")
    for field in ("input_cache_hit", "input_cache_miss", "output"):
        if set(values[field]) != {"off-peak", "peak"}:
            raise ValueError(f"official USD pricing missing peak/off-peak field={field} values={values[field]}")
    parsed: dict[str, Any] = {}
    for index, model in enumerate(expected):
        parsed[model] = {
            "input_cache_hit_usd_per_million": values["input_cache_hit"],
            "input_cache_miss_usd_per_million": values["input_cache_miss"],
            "output_usd_per_million": values["output"],
            "concurrency": concurrency[index],
        }
    return parsed


def fetch_fx_usd_cny() -> dict[str, Any]:
    request = urllib.request.Request(FX_SOURCE, headers={"User-Agent": "quant-fabric-model-cost-router/7.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read(100_000)
    payload = json.loads(body.decode("utf-8"))
    rate = float((payload.get("rates") or {}).get("CNY"))
    if rate <= 0:
        raise ValueError("USD/CNY FX rate is non-positive")
    return {
        "source": FX_SOURCE,
        "source_sha256": hashlib.sha256(body).hexdigest(),
        "http_status": int(response.status),
        "observed_at": now_iso(),
        "rate_usd_to_cny": rate,
        "rate_date": payload.get("date"),
        "semantics": "derived_display_only; provider bills in USD; no FX used for provider settlement",
    }


def official_probe() -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None, str]:
    results: dict[str, Any] = {}
    parsed: dict[str, Any] | None = None
    fx: dict[str, Any] | None = None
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
            if name == "pricing_en":
                try:
                    parsed = parse_usd_pricing(body)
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
    try:
        fx = fetch_fx_usd_cny()
        results["fx_usd_cny"] = {**fx, "status": "REACHABLE"}
    except Exception as exc:
        results["fx_usd_cny"] = {"source": FX_SOURCE, "status": "UNREACHABLE", "reason": f"{type(exc).__name__}: {exc}"}
    return results, parsed, fx, parse_error


def build_pricing(probe: dict[str, Any], parsed: dict[str, Any], fx: dict[str, Any]) -> dict[str, Any]:
    models = {}
    for index, (model, display) in enumerate((
        ("deepseek-v4-flash", "DeepSeek V4 Flash"),
        ("deepseek-v4-pro", "DeepSeek V4 Pro"),
    )):
        row = parsed[model]
        models[model] = {
            "display_name": display,
            "model_version": "DeepSeek-V4-Flash-0731" if model.endswith("flash") else "DeepSeek-V4-Pro-0813",
            "input_cache_hit_usd_per_million": {
                window: row["input_cache_hit_usd_per_million"][window][index]
                for window in ("off-peak", "peak")
            },
            "input_cache_miss_usd_per_million": {
                window: row["input_cache_miss_usd_per_million"][window][index]
                for window in ("off-peak", "peak")
            },
            "output_usd_per_million": {
                window: row["output_usd_per_million"][window][index]
                for window in ("off-peak", "peak")
            },
            "concurrency": row["concurrency"],
        }
    return {
        "schema_version": "v7.0-2",
        "verified_at": now_iso(),
        "refresh_status": "VERIFIED_PARSED",
        "supersedes": str(LEGACY_PRICING),
        "supersedes_semantics": "legacy snapshot retained for audit; its CNY/flat-window interpretation is not current truth",
        "price_origin": "deterministically parsed from the official English USD pricing table",
        "currency": "USD",
        "unit": "per_million_tokens",
        "unit_semantics": "USD per 1M input/output tokens; provider settlement currency is USD",
        "pricing_mode": "TIME_WINDOW_TOKEN_PRICING",
        "official_peak_windows_utc": ["01:00-04:00", "06:00-10:00"],
        "official_peak_windows_bjt": ["09:00-12:00", "14:00-18:00"],
        "official_offpeak_definition": "all other UTC hours",
        "official_offpeak_discount": "50% of peak price",
        "official_time_discount_status": "VERIFIED_OFFICIAL",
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
        "fx_usd_cny": fx,
        "derived_cny_semantics": "display and internal budgeting only; derived as official USD price multiplied by observed USD/CNY rate; never presented as provider price",
        "refresh_policy": "daily deterministic parse; invalid or unreachable official sources retain last-known-good current pointer and do not advance verified_at",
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
            "pricing_snapshot": str(CURRENT_POINTER),
            "required_usage_fields": [
                "model",
                "reason",
                "input_hash",
                "input_tokens",
                "output_tokens",
                "estimated_cost_usd",
                "estimated_cost_cny_derived",
                "provider_pricing_window",
                "cache_hit_or_miss",
                "pricing_snapshot_sha256",
                "value_trace",
                "five_dimension_effect",
            ],
        },
        "provider_peak_windows_bjt": ["09:00-12:00", "14:00-18:00"],
        "provider_peak_windows_utc": ["01:00-04:00", "06:00-10:00"],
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

    probe, parsed, fx, parse_error = ({}, None, None, "network_skipped") if args.skip_network else official_probe()
    if args.strict_network and any(row.get("status") != "REACHABLE" for row in probe.values()):
        raise SystemExit("one or more official DeepSeek documentation endpoints are unreachable")
    if args.strict_network and parsed is None:
        raise SystemExit(f"official DeepSeek USD price table could not be parsed: {parse_error}")
    if args.strict_network and fx is None:
        raise SystemExit("USD/CNY derivation source is unreachable")

    previous = {}
    try:
        previous = json.loads(PRICING.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    if parsed is not None:
        pricing = build_pricing(probe, parsed, fx or {})
    elif previous.get("models"):
        pricing = dict(previous)
        pricing["refresh_status"] = "STALE_LAST_KNOWN_GOOD"
        pricing["last_refresh_attempt_at"] = now_iso()
        pricing["last_refresh_error"] = parse_error or "official pricing endpoint unavailable"
        pricing["source_probe"] = probe
    else:
        raise SystemExit("no verified official price parse and no last-known-good snapshot")
    policy = build_policy()
    pricing["snapshot_sha256"] = hashlib.sha256(json.dumps(pricing, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    atomic_write_json(PRICING, pricing)
    atomic_write_json(POLICY, policy)
    pointer = {
        "schema_version": "pricing_pointer_v1",
        "updated_at": pricing["verified_at"],
        "current_snapshot": str(PRICING),
        "current_snapshot_sha256": pricing["snapshot_sha256"],
        "supersedes": str(LEGACY_PRICING),
        "semantics": "single active DeepSeek pricing snapshot pointer; historical snapshots remain append-only audit assets",
    }
    atomic_write_json(CURRENT_POINTER, pointer)
    with CORRECTIONS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "event": "pricing_correction_supersede",
            "timestamp": pricing["verified_at"],
            "old_snapshot": str(LEGACY_PRICING),
            "new_snapshot": str(PRICING),
            "new_snapshot_sha256": pricing["snapshot_sha256"],
            "reason": "official USD time-window pricing was previously represented as CNY flat pricing",
        }, ensure_ascii=False, sort_keys=True) + "\n")
    state = {
        "event": "v7_model_cost_routing_state",
        "generated_at": now_iso(),
        "status": "ACTIVE_POLICY_NO_MODEL_CALL",
        "policy_path": str(POLICY),
        "pricing_snapshot_path": str(CURRENT_POINTER),
        "pricing_snapshot_sha256": pricing["snapshot_sha256"],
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
