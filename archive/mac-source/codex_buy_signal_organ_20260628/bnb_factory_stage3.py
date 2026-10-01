#!/usr/bin/env python3
"""BNB factory Stage3 organ.

Cloud-hub only.  No live order, no API key, no authorization change.

Stage3 turns the BNB factory from static reporting into low-cost, machine
readable gates:
  - L5 futures risk source refresh for BNB/USDT:USDT using public Binance
    USDT-M endpoints when reachable.
  - L6 duplicate/cooldown/affected-slice state from scheduler and EQ facts.
  - L7 continuous evidence gates and stderr/model/risk guard surface.

The script is intentionally idempotent and cheap.  Market refresh is rate
limited to one attempt per two hours by default.
"""
import argparse
import json
import os
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
LOGS = ROOT / "05_logs" / "cron"

PAIR_FUTURES = "BNB/USDT:USDT"
PAIR_SPOT = "BNB/USDT"
SYMBOL = "BNBUSDT"
SOURCE = "bnb_factory_stage3"
MARKET_REFRESH_SECONDS = 2 * 60 * 60


def now_dt():
    return datetime.now(timezone.utc)


def now_iso():
    return now_dt().isoformat()


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def safe_float(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except Exception:
        return default


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        with open(str(path), encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return default


def iter_jsonl(path, tail=None):
    path = Path(path)
    if not path.exists():
        return []
    try:
        if tail:
            with path.open("rb") as handle:
                handle.seek(0, 2)
                size = handle.tell()
                start = max(0, size - 16 * 1024 * 1024)
                handle.seek(start)
                raw = handle.read()
            if start:
                raw = raw.split(b"\n", 1)[-1]
            lines = [
                line.decode("utf-8", "replace")
                for line in raw.splitlines()[-tail:]
            ]
        else:
            with path.open(encoding="utf-8", errors="ignore") as handle:
                lines = list(handle)
    except Exception:
        return []
    out = []
    for line_no, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            rec["_line_no_tail"] = line_no
            out.append(rec)
        except Exception:
            continue
    return out


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def append_jsonl(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def append_rate_limited(path, payload, key_fields, min_seconds=7200, tail=300):
    key = {k: payload.get(k) for k in key_fields}
    newest = None
    for row in reversed(iter_jsonl(path, tail=tail)):
        if all(row.get(k) == v for k, v in key.items()):
            newest = parse_ts(row.get("timestamp") or row.get("generated_at"))
            break
    if newest and (now_dt() - newest).total_seconds() < min_seconds:
        return False
    append_jsonl(path, payload)
    return True


def newest_by_ts(rows):
    best = None
    best_ts = None
    for row in rows:
        ts = parse_ts(row.get("timestamp") or row.get("generated_at") or row.get("updated_at"))
        if best is None or (ts and (best_ts is None or ts > best_ts)):
            best = row
            best_ts = ts
    return best or {}


def fetch_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "quant-fabric-stage3/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def orderbook_slippage_scenario(depth, notional_usdt):
    bids = depth.get("bids") or []
    asks = depth.get("asks") or []
    if not bids or not asks:
        return {}
    best_bid = safe_float(bids[0][0])
    best_ask = safe_float(asks[0][0])
    if not best_bid or not best_ask:
        return {}
    midpoint = (best_bid + best_ask) / 2.0
    target_qty = float(notional_usdt) / midpoint

    def consume(levels):
        remaining = target_qty
        quote = 0.0
        base = 0.0
        for level in levels:
            price = safe_float(level[0])
            available = safe_float(level[1])
            if not price or not available:
                continue
            quantity = min(remaining, available)
            quote += quantity * price
            base += quantity
            remaining -= quantity
            if remaining <= 1e-12:
                break
        return (quote / base if base else None), remaining

    buy_vwap, buy_unfilled = consume(asks)
    sell_vwap, sell_unfilled = consume(bids)
    buy_bps = (
        (buy_vwap - best_ask) / best_ask * 10000.0
        if buy_vwap is not None
        else None
    )
    sell_bps = (
        (best_bid - sell_vwap) / best_bid * 10000.0
        if sell_vwap is not None
        else None
    )
    return {
        "notional_usdt": float(notional_usdt),
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread_bps": round((best_ask - best_bid) / midpoint * 10000.0, 8),
        "buy_vwap": round(buy_vwap, 8) if buy_vwap is not None else None,
        "sell_vwap": round(sell_vwap, 8) if sell_vwap is not None else None,
        "buy_book_impact_bps": round(buy_bps, 8) if buy_bps is not None else None,
        "sell_book_impact_bps": round(sell_bps, 8) if sell_bps is not None else None,
        "fully_fillable": buy_unfilled <= 1e-12 and sell_unfilled <= 1e-12,
    }


def latest_market_snapshot():
    rows = [
        row for row in iter_jsonl(LEDGERS / "futures_risk_ledger.jsonl", tail=1000)
        if row.get("event") == "futures_risk_market_snapshot_v2"
        and row.get("pair") == PAIR_FUTURES
    ]
    return newest_by_ts(rows)


def refresh_market_snapshot(no_network=False, force=False):
    last = latest_market_snapshot()
    last_ts = parse_ts(last.get("timestamp"))
    if last and last_ts and not force and (now_dt() - last_ts).total_seconds() < MARKET_REFRESH_SECONDS:
        snapshot = dict(last)
        snapshot["refresh_skipped"] = True
        snapshot["skip_reason"] = "recent_snapshot_within_2h"
        return snapshot

    base = {
        "event": "futures_risk_market_snapshot_v2",
        "timestamp": now_iso(),
        "source": SOURCE,
        "pair": PAIR_FUTURES,
        "symbol": SYMBOL,
        "exchange": "binance_usdt_m_futures_public",
        "live_forbidden": True,
        "authorization_scope_changed": False,
    }
    if no_network:
        snapshot = dict(base, status="SKIPPED_NO_NETWORK_MODE", risk_source_status="RISK_SOURCE_UNAVAILABLE",
                        failure_reason="no_network flag set by validation or report dry run")
        append_jsonl(LEDGERS / "futures_risk_ledger.jsonl", snapshot)
        return snapshot

    try:
        mark = fetch_json("https://fapi.binance.com/fapi/v1/premiumIndex?symbol=%s" % SYMBOL)
        oi = fetch_json("https://fapi.binance.com/fapi/v1/openInterest?symbol=%s" % SYMBOL)
        depth_status = "RISK_SOURCE_UNAVAILABLE"
        depth_failure = ""
        slippage_scenarios = []
        try:
            depth = fetch_json(
                "https://fapi.binance.com/fapi/v1/depth?symbol=%s&limit=100"
                % SYMBOL
            )
            slippage_scenarios = [
                orderbook_slippage_scenario(depth, amount)
                for amount in (100, 1000, 5000)
            ]
            slippage_scenarios = [row for row in slippage_scenarios if row]
            depth_status = (
                "BINANCE_USDT_M_PUBLIC_ORDERBOOK_SNAPSHOT"
                if slippage_scenarios
                else "RISK_SOURCE_UNAVAILABLE"
            )
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            socket.timeout,
            TimeoutError,
            ValueError,
            OSError,
        ) as exc:
            depth_failure = "%s: %s" % (exc.__class__.__name__, str(exc)[:240])
        reference = next(
            (
                row
                for row in slippage_scenarios
                if row.get("notional_usdt") == 1000.0
            ),
            {},
        )
        reference_impact = max(
            [
                value
                for value in (
                    reference.get("buy_book_impact_bps"),
                    reference.get("sell_book_impact_bps"),
                )
                if isinstance(value, (int, float))
            ]
            or [0.0]
        )
        snapshot = dict(base, status="OK", risk_source_status="BINANCE_USDT_M_PUBLIC_SNAPSHOT",
                        mark_price=safe_float(mark.get("markPrice")),
                        index_price=safe_float(mark.get("indexPrice")),
                        estimated_settle_price=safe_float(mark.get("estimatedSettlePrice")),
                        funding_rate=safe_float(mark.get("lastFundingRate")),
                        interest_rate=safe_float(mark.get("interestRate")),
                        next_funding_time=mark.get("nextFundingTime"),
                        open_interest=safe_float(oi.get("openInterest")),
                        mark_source_time=mark.get("time"),
                        open_interest_source_time=oi.get("time"),
                        slippage_source_status=depth_status,
                        slippage_measurement="public_orderbook_snapshot_estimate_not_realized_fill",
                        slippage_reference_notional_usdt=1000.0,
                        slippage_estimate_bps=round(reference_impact, 8),
                        slippage_scenarios=slippage_scenarios,
                        orderbook_source_time=(depth.get("E") if depth_status != "RISK_SOURCE_UNAVAILABLE" else None),
                        orderbook_failure_reason=depth_failure,
                        position_source_status="NO_LIVE_POSITION_RESEARCH_ONLY",
                        liquidation_source_status="RISK_SOURCE_UNAVAILABLE_NO_POSITION_ENTRY_LEVERAGE",
                        liquidation_distance_pct="RISK_SOURCE_UNAVAILABLE",
                        failure_reason="")
        if snapshot.get("mark_price") is None or snapshot.get("open_interest") is None:
            snapshot["status"] = "PARTIAL"
            snapshot["risk_source_status"] = "PARTIAL_PUBLIC_SNAPSHOT"
            snapshot["failure_reason"] = "mark_price_or_open_interest_missing"
    except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout, TimeoutError, ValueError, OSError) as exc:
        snapshot = dict(base, status="FAILED", risk_source_status="RISK_SOURCE_UNAVAILABLE",
                        mark_price="RISK_SOURCE_UNAVAILABLE",
                        open_interest="RISK_SOURCE_UNAVAILABLE",
                        failure_reason="%s: %s" % (exc.__class__.__name__, str(exc)[:240]))
    append_jsonl(LEDGERS / "futures_risk_ledger.jsonl", snapshot)
    if snapshot.get("status") in ("FAILED", "PARTIAL"):
        append_rate_limited(
            LEDGERS / "failure_patterns.jsonl",
            {
                "event": "failure_pattern",
                "timestamp": now_iso(),
                "source": SOURCE,
                "pattern": "bnb_stage3_market_risk_source_unavailable",
                "status": "active" if snapshot.get("status") == "FAILED" else "partial",
                "summary": snapshot.get("failure_reason"),
                "pair": PAIR_FUTURES,
            },
            ["event", "pattern", "pair"],
            min_seconds=MARKET_REFRESH_SECONDS,
        )
    return snapshot


def scheduler_state():
    scheduler = read_json(LEDGERS / "strategy_scheduler.json", {})
    return scheduler.get("bnb_complete_status", {}) if isinstance(scheduler.get("bnb_complete_status"), dict) else {}


def build_dedup_cooldown_state(factory_state):
    sched = scheduler_state()
    duplicate_summary = sched.get("parameter_matrix_duplicate_summary", {}) or {}
    negative = int(sched.get("parameter_matrix_negative_results") or 0)
    verified = int(sched.get("verified_positive") or 0)
    seen = int(sched.get("parameter_matrix_seen_results") or 0)
    duplicate_classes = {}
    for task_id, meta in duplicate_summary.items():
        cls = str(meta.get("duplicate_class") or "UNKNOWN")
        duplicate_classes[cls] = duplicate_classes.get(cls, 0) + 1
    all_negative = negative >= 3 and verified == 0
    cooldown_active = all_negative and (negative >= 8 or any("NEGATIVE" in k.upper() for k in duplicate_classes))
    tasks_tail = iter_jsonl(LEDGERS / "tasks.jsonl", tail=2000)
    pending_old_triplet = [
        row.get("task_id") for row in tasks_tail
        if row.get("status") == "pending"
        and row.get("target_node") == "local-02"
        and "BNB" in json.dumps(row, ensure_ascii=False)
        and ("triplet" in json.dumps(row, ensure_ascii=False).lower() or "parameter" in str(row.get("task_type", "")).lower())
    ][-20:]
    blocked_reason = (
        "all_negative_duplicate_class_cooldown" if cooldown_active else
        "waiting_for_more_unique_evidence_or_new_window"
    )
    state = {
        "event": "bnb_dedup_cooldown_state",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "status": "L6_PARTIAL" if (duplicate_summary or seen) else "L6_CANDIDATE",
        "observer_consumption": "MUST_CONSUME_BEFORE_HEAVY_SWEEP",
        "cooldown_active": cooldown_active,
        "blocked_duplicate_reason": blocked_reason,
        "seen_results": seen,
        "negative_results": negative,
        "verified_positive": verified,
        "duplicate_class_counts": duplicate_classes,
        "duplicate_rate_estimate": round(float(negative) / float(seen), 4) if seen else 0.0,
        "pending_old_triplet_sample": pending_old_triplet,
        "affected_slice_policy": {
            "state": "AFFECTED_SLICE_PARTIAL_RULE",
            "new_kline": "rescan_only_affected_window",
            "new_window_or_regime": "allow_heavy_sweep",
            "near_positive": "allow_deeper_slice",
            "all_negative_repeat": "cooldown_and_skip",
        },
        "factory_state_ref": str(LEDGERS / "bnb_factory_state.json"),
    }
    write_json(LEDGERS / "bnb_dedup_cooldown_state.json", state)
    if cooldown_active:
        append_rate_limited(
            LEDGERS / "self_audit_actions.jsonl",
            {
                "event": "self_audit_action",
                "timestamp": now_iso(),
                "source": SOURCE,
                "action": "bnb_duplicate_cooldown_active",
                "status": "completed",
                "asset": PAIR_FUTURES,
                "blocked_duplicate_reason": blocked_reason,
                "state_path": str(LEDGERS / "bnb_dedup_cooldown_state.json"),
                "silent": True,
            },
            ["event", "action", "asset"],
            min_seconds=MARKET_REFRESH_SECONDS,
        )
    return state


def latest_bnb_evidence_ts():
    rows = []
    for path in (LEDGERS / "evidence_index.jsonl", LEDGERS / "execution_quality_ledger.jsonl", LEDGERS / "results.jsonl"):
        for row in iter_jsonl(path, tail=2500):
            text = json.dumps(row, ensure_ascii=False)
            if "BNB/USDT:USDT" in text or "BNB/USDT" in text or "BNBUSDT" in text:
                ts = parse_ts(row.get("timestamp") or row.get("created_at") or row.get("completed_at") or row.get("absorbed_at"))
                if ts:
                    rows.append((ts, str(path), row))
    if not rows:
        return None, None
    rows.sort(key=lambda item: item[0])
    return rows[-1][0], rows[-1][1]


def build_continuous_gates(market_snapshot, dedup_state):
    latest_evidence_ts, latest_evidence_path = latest_bnb_evidence_ts()
    factory = read_json(LEDGERS / "bnb_factory_state.json", {})
    report_path = REPORTS / "bnb_factory_state_latest.md"
    report_ts = None
    try:
        report_ts = datetime.fromtimestamp(report_path.stat().st_mtime, timezone.utc)
    except Exception:
        pass
    risk_ts = parse_ts(market_snapshot.get("timestamp"))
    now = now_dt()
    checks = [
        ("6h", timedelta(hours=6), latest_evidence_ts or report_ts, "L01/L02 BNB evidence or factory refresh"),
        ("24h", timedelta(hours=24), latest_evidence_ts or report_ts, "last 24h evidence window"),
        ("72h", timedelta(hours=72), risk_ts or latest_evidence_ts, "risk/fee/exit/affected-slice progress"),
        ("7d", timedelta(days=7), risk_ts or latest_evidence_ts, "cooldown/cold archive/near-positive review"),
        ("30d", timedelta(days=30), parse_ts(factory.get("timestamp")) or report_ts, "BNB HOT/rotate decision evidence base"),
    ]
    gates = []
    for name, interval, ts, desc in checks:
        passed = bool(ts and (now - ts) <= interval)
        gates.append({
            "gate": name,
            "description": desc,
            "last_check_at": now.isoformat(),
            "last_evidence_at": ts.isoformat() if ts else "MISSING",
            "passed": passed,
            "evidence_path": latest_evidence_path or str(report_path),
            "gap": "" if passed else "missing_or_stale_%s_evidence" % name,
            "auto_action": (
                "continue_hot_lane_observation" if passed else
                "request_hub_to_generate_research_only_evidence_task"
            ),
            "owner": "Hub" if name in ("6h", "24h") else "Hub/Codex/L01/L02",
            "ming_shan_required": False,
        })
    doc = {
        "event": "bnb_continuous_evidence_gates",
        "timestamp": now.isoformat(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "dedup_state_ref": str(LEDGERS / "bnb_dedup_cooldown_state.json"),
        "gates": gates,
    }
    write_json(LEDGERS / "bnb_continuous_evidence_gates.json", doc)
    return doc


def cron_state():
    return read_json(REPORTS / "cron_stderr_audit_latest.json", {})


def model_state():
    report = read_json(REPORTS / "model_routing_value_audit_latest.json", {})
    values = iter_jsonl(LEDGERS / "model_value_ledger.jsonl", tail=500)
    qfmatrix_pro = [
        row for row in values
        if row.get("model") == "DeepSeek V4 Pro"
        and "QFMatrix" in json.dumps(row, ensure_ascii=False)
    ]
    downgrade = [row for row in values if row.get("downgrade_candidate")]
    return {
        "latest_report": str(REPORTS / "model_routing_value_audit_latest.json"),
        "records_written_latest": report.get("records_written"),
        "pro_downgrade_candidates_tail": len(downgrade),
        "qfmatrix_pro_tail": len(qfmatrix_pro),
        "qfmatrix_pro_waste_status": "DOWNGRADE_CANDIDATE_REGISTERED" if qfmatrix_pro else "NO_RECENT_QFMATRIX_PRO_IN_TAIL",
        "route_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent/deterministic_route"],
    }


def update_level_gate(market_snapshot, dedup_state, gates_doc):
    doc = read_json(LEDGERS / "level_gate_v2.json", {})
    levels = doc.get("levels", [])
    risk_ok = market_snapshot.get("status") == "OK"
    l6_ok = dedup_state.get("status") == "L6_PARTIAL"
    cron = cron_state()
    high_risk = int(cron.get("high_risk") or 0)
    for item in levels:
        if item.get("level") == "L5":
            item["passed"] = bool(risk_ok)
            item["completion"] = 0.62 if risk_ok else max(float(item.get("completion") or 0), 0.35)
            item["required_evidence"] = "Binance USDT-M public mark/open interest snapshot or explicit unavailable reason"
            item["gap"] = "" if risk_ok else market_snapshot.get("failure_reason", "mark_or_open_interest_unavailable")
            item["evidence_path"] = str(LEDGERS / "futures_risk_ledger.jsonl")
        elif item.get("level") == "L6":
            item["passed"] = bool(l6_ok)
            item["completion"] = 0.55 if l6_ok else float(item.get("completion") or 0)
            item["required_evidence"] = "dedup cooldown and affected-slice policy machine state"
            item["gap"] = "" if l6_ok else "dedup_state_not_materialized"
            item["evidence_path"] = str(LEDGERS / "bnb_dedup_cooldown_state.json")
        elif item.get("level") == "L7":
            item["passed"] = high_risk < 499
            item["completion"] = 0.42 if high_risk < 499 else float(item.get("completion") or 0)
            item["required_evidence"] = "cron stderr high-risk count shrinking and HOT blockers surfaced"
            item["gap"] = "" if high_risk < 499 else "cron_stderr_high_risk_not_reduced"
            item["evidence_path"] = str(REPORTS / "cron_stderr_audit_latest.json")
    current = doc.get("current_level", "L4_TO_L5_PARTIAL")
    if risk_ok and l6_ok and high_risk < 499:
        current = "L5_STABLE_L6_PARTIAL_L7_PARTIAL"
    elif risk_ok and l6_ok:
        current = "L5_STABLE_L6_PARTIAL"
    elif risk_ok:
        current = "L5_STABLE_PARTIAL"
    doc.update({
        "event": "level_gate_stage3_projection",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "current_level": current,
        "levels": levels,
        "continuous_gates_ref": str(LEDGERS / "bnb_continuous_evidence_gates.json"),
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "canonical_writer": "/opt/quant-fabric/10_scripts/bnb_factory_state_v2.py",
        "write_policy": "projection_only_do_not_overwrite_level_gate_v2",
    })
    return doc


def build_scores(factory, market_snapshot, dedup_state, gates_doc, level_doc):
    base = factory.get("five_dimension", {}).get("scores_0_10", {}) if isinstance(factory, dict) else {}
    model = model_state()
    cron = cron_state()
    high_risk = int(cron.get("high_risk") or 0)
    gates_passed = sum(1 for gate in gates_doc.get("gates", []) if gate.get("passed"))
    risk_ok = market_snapshot.get("status") == "OK"
    duplicate_rate = float(dedup_state.get("duplicate_rate_estimate") or 0)
    scores = {
        "profit": min(float(base.get("profit", 3.5)), 3.5),
        "efficiency": round(min(10.0, max(0.0, float(base.get("efficiency", 5.5)) + (0.4 if dedup_state.get("cooldown_active") else 0.2) - (0.2 if duplicate_rate > 0.8 else 0))), 1),
        "stability": round(min(10.0, max(0.0, float(base.get("stability", 4.2)) + (0.4 if risk_ok else 0) + (0.2 if high_risk < 499 else 0))), 1),
        "evidence": round(min(10.0, max(0.0, float(base.get("evidence", 7.8)) + (0.5 if risk_ok else 0.1) + min(0.5, gates_passed * 0.1))), 1),
        "evolution": round(min(10.0, max(0.0, float(base.get("evolution", 6.2)) + 0.4)), 1),
    }
    subdimensions = {
        "profit": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
            "reason": "no fee-verified positive BNB futures evidence yet",
            "evidence_path": str(LEDGERS / "bnb_factory_state.json"),
        },
        "efficiency": {
            "duplicate_rate_estimate": duplicate_rate,
            "cooldown_active": dedup_state.get("cooldown_active"),
            "model_route": model.get("qfmatrix_pro_waste_status"),
            "evidence_path": str(LEDGERS / "bnb_dedup_cooldown_state.json"),
        },
        "stability": {
            "cron_high_risk": high_risk,
            "risk_source_status": market_snapshot.get("risk_source_status"),
            "evidence_path": str(REPORTS / "cron_stderr_audit_latest.json"),
        },
        "evidence": {
            "continuous_gates_passed": gates_passed,
            "mark_price_status": "OK" if market_snapshot.get("mark_price") not in (None, "RISK_SOURCE_UNAVAILABLE") else "RISK_SOURCE_UNAVAILABLE",
            "open_interest_status": "OK" if market_snapshot.get("open_interest") not in (None, "RISK_SOURCE_UNAVAILABLE") else "RISK_SOURCE_UNAVAILABLE",
            "evidence_path": str(LEDGERS / "bnb_continuous_evidence_gates.json"),
        },
        "evolution": {
            "new_stage3_organs": ["futures_risk_market_snapshot_v2", "bnb_dedup_cooldown_state", "bnb_continuous_evidence_gates"],
            "level": level_doc.get("current_level"),
            "evidence_path": str(LEDGERS / "level_gate_v2.json"),
        },
    }
    entry = {
        "event": "five_dimension_metrics_v2_stage3",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "scores_0_10": scores,
        "subdimensions": subdimensions,
        "dedupe_key": json.dumps({
            "scores": scores,
            "risk": market_snapshot.get("risk_source_status"),
            "cooldown": dedup_state.get("cooldown_active"),
            "gates": gates_passed,
            "level": level_doc.get("current_level"),
        }, sort_keys=True, ensure_ascii=False),
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }
    last = None
    for row in reversed(iter_jsonl(LEDGERS / "five_dimension_metrics_v2.jsonl", tail=200)):
        if row.get("event") == entry["event"]:
            last = row
            break
    if not last or last.get("dedupe_key") != entry["dedupe_key"]:
        append_jsonl(LEDGERS / "five_dimension_metrics_v2.jsonl", entry)
        entry["append_status"] = "appended"
    else:
        entry["append_status"] = "dedupe_skipped_same_snapshot"
    return entry


def markdown(stage3):
    risk = stage3["market_snapshot"]
    dedup = stage3["dedup_cooldown"]
    gates = stage3["continuous_gates"].get("gates", [])
    scores = stage3["five_dimension"]["scores_0_10"]
    lines = []
    lines.append("## BNB Factory Stage3")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps({
        "asset": PAIR_FUTURES,
        "current_level": stage3["level_gate"].get("current_level"),
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }, ensure_ascii=False, sort_keys=True))
    lines.append("```")
    lines.append("")
    lines.append("### L5 Risk Transparency")
    lines.append("- Source: `%s`; status=`%s`; mark=`%s`; open_interest=`%s`; funding=`%s`." % (
        risk.get("risk_source_status"), risk.get("status"), risk.get("mark_price", "RISK_SOURCE_UNAVAILABLE"),
        risk.get("open_interest", "RISK_SOURCE_UNAVAILABLE"), risk.get("funding_rate", "RISK_SOURCE_UNAVAILABLE")))
    if risk.get("failure_reason"):
        lines.append("- Failure reason: `%s`." % risk.get("failure_reason"))
    lines.append("")
    lines.append("### L6 Dedup / Affected Slice")
    lines.append("- Status: `%s`; cooldown=%s; duplicate_rate=%s; reason=`%s`." % (
        dedup.get("status"), dedup.get("cooldown_active"), dedup.get("duplicate_rate_estimate"), dedup.get("blocked_duplicate_reason")))
    lines.append("- Affected slice: `%s`." % dedup.get("affected_slice_policy", {}).get("state"))
    lines.append("")
    lines.append("### Continuous Evidence Gates")
    lines.append("| Gate | Passed | Last Evidence | Gap | Auto Action |")
    lines.append("|------|--------|---------------|-----|-------------|")
    for gate in gates:
        lines.append("| %s | %s | %s | %s | %s |" % (
            gate.get("gate"), gate.get("passed"), gate.get("last_evidence_at"), gate.get("gap") or "OK", gate.get("auto_action")))
    lines.append("")
    lines.append("### Five Dimension v2 Stage3")
    lines.append("| Dimension | Score | Key support |")
    lines.append("|-----------|-------|-------------|")
    for key in ["profit", "efficiency", "stability", "evidence", "evolution"]:
        lines.append("| %s | %.1f | `%s` |" % (key, scores.get(key, 0), stage3["five_dimension"]["subdimensions"].get(key, {}).get("evidence_path", "")))
    lines.append("")
    lines.append("### Hard Gates")
    lines.append("- verified_positive=`0`; forward_candidate=`0`; live_small=`NOT_READY`; forward/live_small not allowed.")
    return "\n".join(lines) + "\n"


def write_stage3_state(args):
    factory = read_json(LEDGERS / "bnb_factory_state.json", {})
    market_snapshot = refresh_market_snapshot(no_network=args.no_network, force=args.force_market)
    dedup_state = build_dedup_cooldown_state(factory)
    gates_doc = build_continuous_gates(market_snapshot, dedup_state)
    level_doc = update_level_gate(market_snapshot, dedup_state, gates_doc)
    scores = build_scores(factory, market_snapshot, dedup_state, gates_doc, level_doc)
    model = model_state()
    cron = cron_state()
    stage3 = {
        "event": "bnb_factory_stage3_state",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "stage3_mode": "patch_package" if "remote_patch" in os.getcwd() else "cloud_hub_runtime",
        "market_snapshot": market_snapshot,
        "dedup_cooldown": dedup_state,
        "continuous_gates": gates_doc,
        "level_gate": level_doc,
        "five_dimension": scores,
        "model": model,
        "cron": cron,
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "live_forbidden": True,
        "authorization_scope_changed": False,
        "old_assets_hot_pollution": "COLD_APPENDIX_ONLY_BY_REPORT_POLICY",
    }
    write_json(LEDGERS / "bnb_factory_stage3_state.json", stage3)
    (REPORTS / "bnb_factory_stage3_latest.md").write_text(markdown(stage3), encoding="utf-8")
    append_rate_limited(
        LEDGERS / "self_audit_actions.jsonl",
        {
            "event": "self_audit_action",
            "timestamp": now_iso(),
            "source": SOURCE,
            "action": "bnb_factory_stage3_generated",
            "status": "completed",
            "asset": PAIR_FUTURES,
            "state_path": str(LEDGERS / "bnb_factory_stage3_state.json"),
            "report_path": str(REPORTS / "bnb_factory_stage3_latest.md"),
            "silent": True,
        },
        ["event", "action", "asset"],
        min_seconds=MARKET_REFRESH_SECONDS,
    )
    for rule in [
        "BNB_STAGE3_MARK_OI_SOURCE_STATUS_REQUIRED",
        "BNB_STAGE3_DEDUP_COOLDOWN_CONSUMED_BEFORE_HEAVY_SWEEP",
        "BNB_CONTINUOUS_EVIDENCE_GATES_MACHINE_READABLE",
        "BNB_REPORT_24H_AND_SINCE_LAST_REQUIRED",
        "NO_FORWARD_OR_LIVE_SMALL_WHILE_VERIFIED_POSITIVE_ZERO",
    ]:
        append_rate_limited(
            LEDGERS / "rule_self_audit.jsonl",
            {
                "event": "rule_self_audit",
                "timestamp": now_iso(),
                "source": SOURCE,
                "rule": rule,
                "asset": PAIR_FUTURES,
                "status": "active",
                "state_path": str(LEDGERS / "bnb_factory_stage3_state.json"),
            },
            ["event", "rule", "asset"],
            min_seconds=24 * 3600,
        )
    return stage3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-network", action="store_true", help="skip public Binance endpoint fetch")
    parser.add_argument("--force-market", action="store_true", help="ignore two-hour market refresh gate")
    args = parser.parse_args()
    stage3 = write_stage3_state(args)
    print(json.dumps({
        "ok": True,
        "state_path": str(LEDGERS / "bnb_factory_stage3_state.json"),
        "report_path": str(REPORTS / "bnb_factory_stage3_latest.md"),
        "level": stage3["level_gate"].get("current_level"),
        "risk_status": stage3["market_snapshot"].get("risk_source_status"),
        "five_dimension_append": stage3["five_dimension"].get("append_status"),
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
