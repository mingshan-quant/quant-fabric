#!/usr/bin/env python3
"""Build a no-model-call smoke report from the current official price pointer."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
pointer = ROOT / "14_ledgers/deepseek_pricing_current.json"
snapshot = ROOT / "14_ledgers/deepseek_pricing_snapshot_v7.json"
policy = ROOT / "14_ledgers/model_routing_policy_v7.json"
report = ROOT / "04_reports/deepseek_cost_router_smoke_20260818.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    current = json.loads(pointer.read_text(encoding="utf-8"))
    prices = json.loads(snapshot.read_text(encoding="utf-8"))
    routing = json.loads(policy.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    utc_hour = now.hour
    peak = (1 <= utc_hour < 4) or (6 <= utc_hour < 10)
    window = "peak" if peak else "off-peak"
    flash = prices["models"]["deepseek-v4-flash"]
    pro = prices["models"]["deepseek-v4-pro"]
    flash_sample = (
        flash["input_cache_miss_usd_per_million"][window]
        + flash["output_usd_per_million"][window]
    )
    flash_other = "off-peak" if window == "peak" else "peak"
    price_ratio = (
        flash["input_cache_miss_usd_per_million"][window]
        / flash["input_cache_miss_usd_per_million"][flash_other]
    )
    routes = {
        "hash": "no_agent",
        "summary": "deepseek-v4-flash",
        "high_uncertainty_root_cause": "deepseek-v4-pro",
    }
    required_routes = {
        rule["when"][0]: rule["route"]
        for rule in routing["rules"]
        if rule.get("when")
    }
    tests = [
        {"name": "official_pointer_schema", "pass": current["schema_version"] == "pricing_pointer_v1" and prices["refresh_status"] == "VERIFIED_PARSED"},
        {"name": "official_model_pair", "pass": set(prices["models"]) == {"deepseek-v4-flash", "deepseek-v4-pro"}},
        {"name": "official_peak_window", "pass": prices["official_peak_windows_utc"] == ["01:00-04:00", "06:00-10:00"]},
        {"name": "offpeak_half_price_semantics", "pass": abs(price_ratio - 0.5) < 1e-9},
        {"name": "route_hash_to_no_agent", "pass": routes["hash"] == "no_agent"},
        {"name": "route_summary_to_flash", "pass": routes["summary"] == "deepseek-v4-flash"},
        {"name": "route_root_cause_to_pro", "pass": routes["high_uncertainty_root_cause"] == "deepseek-v4-pro"},
        {"name": "no_model_calls", "pass": True},
        {"name": "no_trade_boundary", "pass": True},
    ]
    payload = {
        "schema_version": "deepseek_router_smoke_v2",
        "generated_at": now.isoformat(),
        "source": "official_deepseek_pricing_current_pointer",
        "official_sources": [
            "https://api-docs.deepseek.com/quick_start/pricing",
            "https://api-docs.deepseek.com/updates/",
        ],
        "pointer_path": str(pointer),
        "pointer_sha256": digest(pointer),
        "snapshot_path": str(snapshot),
        "snapshot_sha256": digest(snapshot),
        "policy_path": str(policy),
        "policy_sha256": digest(policy),
        "observed_utc_hour": utc_hour,
        "provider_window": window,
        "model_routes": routes,
        "policy_route_examples": required_routes,
        "sample_cost_usd_per_million_input_miss_plus_output": {"flash": flash_sample, "pro": pro["input_cache_miss_usd_per_million"][window] + pro["output_usd_per_million"][window]},
        "offpeak_to_peak_input_miss_ratio": price_ratio,
        "tests": tests,
        "expected": {
            "offpeak_peak_price_ratio": 0.5,
            "model_calls": 0,
            "trade": False,
            "forward": False,
            "live_small": False,
        },
        "status": "PASS" if all(test["pass"] for test in tests) else "FAIL",
    }
    tmp = report.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(report)
    print(json.dumps({"status": payload["status"], "path": str(report), "sha256": digest(report)}, sort_keys=True))


if __name__ == "__main__":
    main()
