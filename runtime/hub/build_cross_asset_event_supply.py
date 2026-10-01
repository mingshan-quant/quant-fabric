#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Cross-asset basis-spike event extractor (offline, no Binance egress needed).

Reads the 62-day 1h microstructure ledger and extracts independent "basis-spike"
events (basis_rate >= threshold) across BNB/BTC/ETH, computing subsequent returns
so DeepSeek can test the basis-spike mean-reversion mechanism on a real sample
(rather than the n=1 event that caused honest abstain).

Pure stdlib. Read-only on the ledger; writes one event-table artifact to 04_reports/.
"""
import json, hashlib, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
JSONL = ROOT / "14_ledgers" / "usdm_microstructure_1h.jsonl"
OUT = ROOT / "04_reports"
BASIS_RATE_THRESHOLD = 0.001  # DeepSeek hypothesis: basis_rate >= 0.001 spike
RETURN_HORIZONS = [1, 4, 12, 24]  # hours


def fnum(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def rnd(v, nd=6):
    if v is None:
        return None
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def read_all():
    """Return {symbol: {metric: {ts: values}}} for all three assets."""
    assets = {}
    if not JSONL.exists():
        return assets
    with JSONL.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("event") != "usdm_microstructure_observation_v1":
                continue
            metric = rec.get("metric")
            if metric not in ("basis", "open_interest", "taker_buy_sell"):
                continue
            sym = rec.get("symbol")
            ts = rec.get("timestamp_ms")
            if not sym or ts is None:
                continue
            a = assets.setdefault(sym, {"basis": {}, "open_interest": {}, "taker_buy_sell": {}})
            a[metric][ts] = rec.get("values") or {}
    return assets


def build_price_series(basis_map):
    """{ts: futures_price} sorted ascending."""
    out = {}
    for ts, v in basis_map.items():
        p = fnum(v.get("futuresPrice"))
        if p is not None:
            out[ts] = p
    return dict(sorted(out.items()))


def extract_events(assets):
    """Return list of events with subsequent returns."""
    events = []
    for sym, a in assets.items():
        basis = a["basis"]
        oi = a["open_interest"]
        taker = a["taker_buy_sell"]
        prices = build_price_series(basis)
        ts_list = sorted(prices.keys())
        price_idx = {ts: i for i, ts in enumerate(ts_list)}
        oi_ts = sorted(oi.keys())
        oi_idx = {ts: i for i, ts in enumerate(oi_ts)}
        for ts, v in basis.items():
            br = fnum(v.get("basisRate"))
            if br is None or br < BASIS_RATE_THRESHOLD:
                continue
            # oi_delta at this event (vs previous oi hour)
            oi_delta = None
            i = oi_idx.get(ts)
            if i is not None and i > 0:
                cur = fnum(oi.get(oi_ts[i], {}).get("sumOpenInterest"))
                prev = fnum(oi.get(oi_ts[i - 1], {}).get("sumOpenInterest"))
                if cur is not None and prev is not None:
                    oi_delta = rnd(cur - prev)
            tr = fnum(taker.get(ts, {}).get("buySellRatio"))
            # subsequent returns at horizons
            rets = {}
            pi = price_idx.get(ts)
            if pi is not None:
                base = prices[ts_list[pi]]
                for h in RETURN_HORIZONS:
                    if pi + h < len(ts_list):
                        fut = prices[ts_list[pi + h]]
                        if base:
                            rets[f"ret_{h}h"] = rnd((fut - base) / base, 6)
            events.append({
                "asset": sym,
                "ts": ts,
                "basis": rnd(fnum(v.get("basis"))),
                "basis_rate": br,
                "oi_delta": oi_delta,
                "taker_ratio": rnd(tr),
                **rets,
            })
    return events


def summarize(events):
    def stat(key):
        vals = [e[key] for e in events if e.get(key) is not None]
        if not vals:
            return None
        vals = sorted(vals)
        pos = sum(1 for x in vals if x > 0)
        return {"n": len(vals), "min": vals[0], "max": vals[-1], "mean": rnd(sum(vals) / len(vals)), "n_positive": pos}
    return {
        "ret_1h": stat("ret_1h"),
        "ret_4h": stat("ret_4h"),
        "ret_12h": stat("ret_12h"),
        "ret_24h": stat("ret_24h"),
    }


def main():
    assets = read_all()
    events = extract_events(assets)
    events.sort(key=lambda e: e["ts"])
    src_sha = hashlib.sha256(JSONL.read_bytes()).hexdigest()
    observed_at = datetime.now(timezone.utc).isoformat()
    print(json.dumps({
        "basis_threshold": BASIS_RATE_THRESHOLD,
        "assets": list(assets.keys()),
        "event_count": len(events),
        "events": events,
        "summary": summarize(events),
    }, ensure_ascii=False, indent=2))

    # write artifact (always), and payload only if sample is thick enough
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifact = {
        "asset": "BNB/BTC/ETH USDT-M perpetual (cross-asset)",
        "market_type": "Binance USDT-M Futures perpetual",
        "observed_at_utc": observed_at,
        "schema_version": "deepseek_nonfixture_research_input_v4_event_table",
        "source": "hub_cross_asset_basis_spike_event_extractor_v1",
        "source_artifact_path": str(JSONL),
        "source_artifact_sha256": src_sha,
        "event_definition": f"basis_rate >= {BASIS_RATE_THRESHOLD} (hourly), independent events across BNB/BTC/ETH, 62-day history",
        "fields": "asset; ts=open_time_ms; basis=abs_basis; basis_rate; oi_delta=open_interest_change; taker_ratio=buy/sell_volume; ret_Nh=subsequent_Nh_futures_return",
        "n_events": len(events),
        "observations": events,
        "summary": summarize(events),
        "research_semantics": "historical_input_not_trading_evidence",
        "status": "RESEARCH_INPUT_NOT_EVIDENCE",
    }
    ap = OUT / f"research_supply_event_table_cross_asset_{ts}.json"
    ap.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n")

    if len(events) >= 8:
        task_id = f"hub-cross-asset-basis-spike-events-{ts}"
        challenge_nonce = f"hub-basis-spike-events-{ts}"
        payload = [{
            "task_id": task_id,
            "task_type": "deepseek_harness_real_research",
            "target_node": "local-01",
            "priority": 40,
            "params": {
                "task_type": "deepseek_harness_real_research",
                "research_only": True,
                "trading_forbidden": True,
                "no_trade_guard": True,
                "no_exchange_data": True,
                "live_forbidden": True,
                "deploy_forbidden": True,
                "expected_release_tag": "dsh-v0.1.0-rc.8",
                "challenge_nonce": challenge_nonce,
                "research_request": (
                    "You are given {} independent 'basis-spike' events (basis_rate>=0.001) across BNB/BTC/ETH "
                    "USDT-M perpetual, 62-day 1h history. Each row has: asset, ts, basis, basis_rate, oi_delta, "
                    "taker_ratio, and subsequent returns ret_1h/4h/12h/24h (fractional futures-price change). "
                    "Test the mechanism 'basis-spike identifies momentum exhaustion -> forward returns below drift'. "
                    "Report whether the aggregate subsequent-return distribution supports or rejects it; state the "
                    "falsifier. If the sample is still too thin or confounded, abstain=true and say exactly why."
                ).format(len(events)),
                "freqtrade_reference": {
                    "candidate_followup": "freqtrade_structured_backtest_with_fee_slippage_funding_stress",
                    "purpose": "record the required deterministic follow-up without claiming a comparison",
                    "status": "NOT_RUN",
                },
                "input_artifact": artifact,
            },
        }]
        pp = OUT / f"research_supply_task_payload_event_table_{ts}.json"
        pp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        compact = json.dumps({"asset": artifact["asset"], "market_type": artifact["market_type"], "observed_at_utc": artifact["observed_at_utc"], "source_artifact_sha256": artifact["source_artifact_sha256"], "observations": artifact["observations"], "freqtrade_reference": {}}, ensure_ascii=False, separators=(",", ":"))
        print(json.dumps({"payload_written": True, "task_id": task_id, "estimated_prompt_chars": len(compact) + 1000, "payload_path": str(pp)}))
    else:
        print(json.dumps({"payload_written": False, "reason": "insufficient_independent_events", "n_events": len(events)}))


if __name__ == "__main__":
    main()
