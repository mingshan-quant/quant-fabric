#!/usr/bin/env python3
"""Affected-slice rescan planner for V5 single-coin transparency.

This is a planner/ledger organ, not a trading executor.  It records which
slice should be revalidated when a handler, parser, config, data, strategy, or
risk component changes.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
BASELINE = LEDGERS / "bnb_usdt_usdt_historical_baseline.json"
SCHEDULER = LEDGERS / "incremental_update_scheduler.json"
REGISTRY = LEDGERS / "affected_slice_rescan_registry.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def sha_file(path: Path) -> str:
    if not path.exists():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def slices_for(change_type: str) -> list:
    ct = (change_type or "").lower().strip()
    if ct in {"leverage", "leverage_handler", "margin_mode", "futures_risk"}:
        return ["leverage_1x", "leverage_2x", "leverage_3x", "leverage_5x"]
    if ct in {"exit_reason", "exit_reason_parser", "parser"}:
        return ["artifact_reparse", "exit_reason_validation"]
    if ct in {"funding", "slippage", "liquidation", "risk_ledger"}:
        return ["risk_recompute", "futures_risk_validation"]
    if ct in {"data", "new_candle", "candle_update"}:
        return ["incremental_candle_update", "active_candidate_only"]
    if ct in {"strategy", "strategy_change", "freqai_model", "model"}:
        return ["active_family_freqai", "parameter_sensitive_slice"]
    if ct in {"config", "config_change"}:
        return ["config_preflight", "active_candidate_revalidation"]
    return ["classification_required"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", default="BNB/USDT:USDT")
    parser.add_argument("--change-type", required=True)
    parser.add_argument("--source", default="manual")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    baseline = load_json(BASELINE, {})
    scheduler = load_json(SCHEDULER, {})
    affected = slices_for(args.change_type)
    rec = {
        "event": "affected_slice_rescan",
        "timestamp": now_iso(),
        "root_version": "V5.0",
        "asset": args.asset,
        "change_type": args.change_type,
        "affected_slices": affected,
        "baseline_status": baseline.get("baseline_id") and "frozen_v1_dynamic_open",
        "baseline_path": str(BASELINE),
        "baseline_hash": sha_file(BASELINE),
        "scheduler_path": str(SCHEDULER),
        "scheduler_hash": sha_file(SCHEDULER),
        "no_full_rescan_guard": True,
        "source": args.source,
        "live_forbidden": True,
        "deploy_forbidden": True,
    }
    if args.write:
        append_jsonl(REGISTRY, rec)
        REPORTS.mkdir(parents=True, exist_ok=True)
        INBOX.mkdir(parents=True, exist_ok=True)
        latest = REPORTS / "affected_slice_rescan_latest.json"
        evidence = INBOX / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            + "_cloud-hub-01_affected_slice_rescan.json"
        )
        text = json.dumps(rec, ensure_ascii=False, indent=2, sort_keys=True)
        latest.write_text(text + "\n", encoding="utf-8")
        evidence.write_text(text + "\n", encoding="utf-8")
        rec["registry_path"] = str(REGISTRY)
        rec["report_path"] = str(latest)
        rec["evidence_path"] = str(evidence)
    print(json.dumps(rec, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
