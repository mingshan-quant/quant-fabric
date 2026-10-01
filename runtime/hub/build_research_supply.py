#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Build a compact time-series research supply artifact for DeepSeek Harness real_research.

Root cause chain (fixed here):
  1. Previous input carried n=3 single-point observations -> model could only abstain.
  2. First fix (72-window panel) embedded ~28KB into the dsh command line -> Windows
     "命令太长" (command line too long), 0 tokens, real_research_contract_failed.
  3. This version emits a COMPACT panel (24 windows x 7 concise fields) so the prompt
     stays well under the Windows command-line limit while still carrying real time
     structure: basis, basis_rate, price, oi_delta, taker ratio, subsequent 1h return.

Read-only: only writes new artifact files under 04_reports/.
No trading, no live, no exchange write. Pure stdlib.
"""
import json, hashlib, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
JSONL = ROOT / "14_ledgers" / "usdm_microstructure_1h.jsonl"
OUT = ROOT / "04_reports"
ASSET = "BNB/USDT:USDT"
SYMBOL = "BNBUSDT"
N_WINDOWS = 24
WINDOW = "1h"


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


def read_time_series():
    series = {"basis": {}, "open_interest": {}, "taker_buy_sell": {}}
    if not JSONL.exists():
        return series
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
            if rec.get("symbol") != SYMBOL and rec.get("pair") != ASSET:
                continue
            metric = rec.get("metric")
            if metric not in series:
                continue
            ts = rec.get("timestamp_ms")
            if ts is None:
                continue
            series[metric][ts] = rec.get("values") or {}
    return series


def build_panel(series, n=N_WINDOWS):
    common = set(series["basis"]) & set(series["open_interest"]) & set(series["taker_buy_sell"])
    ts_sorted = sorted(common)
    if len(ts_sorted) < 2:
        return [], ts_sorted
    ts_use = ts_sorted[-n:]
    panel = []
    prev_oi = None
    for ts in ts_use:
        b = series["basis"].get(ts, {})
        o = series["open_interest"].get(ts, {})
        t = series["taker_buy_sell"].get(ts, {})
        fp = fnum(b.get("futuresPrice"))
        oi = fnum(o.get("sumOpenInterest"))
        oi_delta = None
        if prev_oi is not None and oi is not None:
            oi_delta = rnd(oi - prev_oi)
        panel.append({
            "ts": ts,
            "basis": rnd(fnum(b.get("basis"))),
            "basis_rate": rnd(fnum(b.get("basisRate"))),
            "px": fp,
            "oi_delta": oi_delta,
            "taker_ratio": rnd(fnum(t.get("buySellRatio"))),
            "ret_1h": None,
        })
        if oi is not None:
            prev_oi = oi
    for i, row in enumerate(panel):
        fp = row.get("px")
        if fp is None or i + 1 >= len(panel):
            continue
        nxt = panel[i + 1].get("px")
        if nxt and fp:
            row["ret_1h"] = rnd((nxt - fp) / fp, 8)
    return panel, ts_use


def summarize(panel):
    def stat(key):
        vals = [r[key] for r in panel if r.get(key) is not None]
        if not vals:
            return None
        vals = sorted(vals)
        return {"n": len(vals), "min": rnd(vals[0]), "max": rnd(vals[-1]), "mean": rnd(sum(vals) / len(vals))}
    return {
        "basis": stat("basis"),
        "oi_delta": stat("oi_delta"),
        "taker_ratio": stat("taker_ratio"),
        "ret_1h": stat("ret_1h"),
    }


KNOWN_SPACE_COMPACT = ('Known space (already registered and their one-shot trials already observed; do NOT propose these): basis_dislocation, taker_flow_imbalance, taker_flow_variance_compression, open_interest_impulse, positioning_flow_confirmation, flow_oi_deleveraging, taker_flow_oi_divergence, funding_oi_price_divergence. Asset replication, parameter variants, cost sensitivity and data repairs are NOT independent mechanisms. Propose ONLY a mechanism outside that set. If the supplied evidence can support only something inside it, set abstain=true and put COVERED_BY_KNOWN_SPACE in uncertainty.')


def main():
    KNOWN_SPACE_TEXT = " " + KNOWN_SPACE_COMPACT + " "
    series = read_time_series()
    panel, ts_use = build_panel(series, N_WINDOWS)
    if len(panel) < 2:
        print(json.dumps({"error": "insufficient_aligned_windows", "basis": len(series["basis"]), "oi": len(series["open_interest"]), "taker": len(series["taker_buy_sell"]), "panel": len(panel)}))
        sys.exit(3)

    src_sha = hashlib.sha256(JSONL.read_bytes()).hexdigest()
    observed_at = datetime.now(timezone.utc).isoformat()

    try:
        known_space = json.loads((ROOT / "04_reports/qf_known_space_20260916.json").read_text())
    except Exception:
        known_space = {}
    artifact = {
        "known_space": known_space,
        "asset": ASSET,
        "market_type": "Binance USDT-M Futures perpetual",
        "observed_at_utc": observed_at,
        "schema_version": "deepseek_nonfixture_research_input_v3_compact",
        "source": "hub_time_series_supply_v3",
        "source_artifact_path": str(JSONL),
        "source_artifact_sha256": src_sha,
        "window": WINDOW,
        "n_windows": len(panel),
        "fields": "ts=open_time_ms; basis=basis_abs; basis_rate; px=futures_price; oi_delta=open_interest_change; taker_ratio=buy/sell_volume; ret_1h=subsequent_1h_futures_return",
        "observations": panel,
        "summary": summarize(panel),
        "research_semantics": "historical_input_not_trading_evidence",
        "status": "RESEARCH_INPUT_NOT_EVIDENCE",
    }

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifact_path = OUT / f"research_supply_input_artifact_bnb_compact_{ts}.json"
    artifact_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n")

    task_id = f"hub-research-supply-bnb-compact-{ts}"
    challenge_nonce = f"hub-bnb-compact-{ts}"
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
                "You are given {} hourly observations for BNB/USDT USDT-M perpetual (newest last). "
                "Fields per window: ts=open_time_ms, basis (abs), basis_rate, px=futures_price, "
                "oi_delta=open-interest change, taker_ratio=taker buy/sell volume ratio (>1 buy-dominant), "
                "ret_1h=subsequent 1h futures return. Propose ONE falsifiable economic mechanism linking "
                "these microstructure features to subsequent returns; state the falsifier and the OOS/testable "
                "condition. If still insufficient, abstain=true and say exactly what is missing. "
                "Return EXACTLY ONE JSON object (no prose, no code fences) with these keys: "
                "mechanism_class, hypothesis, directional_bias, abstain, evidence_used, uncertainty, "
                "falsifiers, data_limitations, challenge_nonce. falsifiers and data_limitations must be "
                "arrays of strings; abstain a boolean; challenge_nonce must be exactly \"{nonce}\"."
                "Keep it terse: the ENTIRE JSON must be under 3500 characters - at most 3 falsifiers and 3 data_limitations, each under 220 characters, no other keys. "
                "KNOWN_SPACE_TEXT: "+KNOWN_SPACE_TEXT
            ).format(len(panel), nonce=challenge_nonce),
            "freqtrade_reference": {
                "candidate_followup": "freqtrade_structured_backtest_with_fee_slippage_funding_stress",
                "purpose": "record the required deterministic follow-up without claiming a comparison",
                "status": "NOT_RUN",
            },
            "input_artifact": artifact,
        },
    }]
    payload_path = OUT / f"research_supply_task_payload_bnb_compact_{ts}.json"
    payload_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    # estimate prompt size for safety
    compact = json.dumps({"asset": artifact.get("asset"), "market_type": artifact.get("market_type"), "observed_at_utc": artifact.get("observed_at_utc"), "source_artifact_sha256": artifact.get("source_artifact_sha256"), "observations": artifact.get("observations"), "freqtrade_reference": {}}, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({
        "ok": True,
        "panel_windows": len(panel),
        "first_ms": ts_use[0],
        "last_ms": ts_use[-1],
        "estimated_prompt_chars": len(compact) + 1000,
        "artifact_path": str(artifact_path),
        "payload_path": str(payload_path),
        "task_id": task_id,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
