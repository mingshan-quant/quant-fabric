#!/usr/bin/env python3
"""Offline causal 1-minute proxy for quarter-hour flow; no trading capability.

This is a precommitted development falsification probe, not a reproduction of the
paper's 10-second model, a Freqtrade replay, or a live qualification evaluator.
"""
from __future__ import annotations
import argparse
import base64
import gzip
import hashlib
import json
import math
from decimal import Decimal as D
from pathlib import Path

M = 60_000

def original_bytes(path):
    path = Path(path)
    if path.is_file():
        return path.read_bytes()
    transport = path.with_name(path.name + '.gz.b64')
    return gzip.decompress(base64.b64decode(transport.read_text().strip(), validate=True))

def read(path):
    value = json.loads(original_bytes(path))
    return value["result"]

def finite(x):
    v = D(str(x))
    if not v.is_finite():
        raise ValueError("nonfinite")
    return v

def validate_rows(rows):
    rows = sorted(rows, key=lambda r: r[0])
    if not rows:
        raise ValueError("empty_klines")
    times = [int(r[0]) for r in rows]
    if len(times) != len(set(times)):
        raise ValueError("duplicate_minute")
    if any(b-a != M for a, b in zip(times, times[1:])):
        raise ValueError("missing_minute")
    for r in rows:
        if len(r) != 12 or int(r[6]) != int(r[0]) + M - 1:
            raise ValueError("bad_closed_minute")
        if min(finite(r[n]) for n in (1,2,3,4)) <= 0:
            raise ValueError("nonpositive_price")
        q, b = finite(r[7]), finite(r[10])
        if q <= 0 or b < 0 or b > q:
            raise ValueError("bad_quote_volume")
    return rows

def simulate(rows, funding, phase, fee):
    rows = validate_rows(rows)
    by_time = {int(r[0]): r for r in rows}
    events = []
    for e in funding:
        ft = int(e["fundingTime"])
        rate, mark = finite(e["fundingRate"]), finite(e["markPrice"])
        if mark <= 0:
            raise ValueError("nonpositive_funding_mark")
        events.append((ft, rate, mark))
    if len({e[0] for e in events}) != len(events):
        raise ValueError("duplicate_funding_event")
    available_at = -1
    trades, skipped_busy, censored = [], 0, 0
    for row in rows:
        t = int(row[0])
        if (t//M) % 15 != phase:
            continue
        if t < available_at:
            skipped_busy += 1
            continue
        imbalance = 2*finite(row[10])/finite(row[7]) - 1
        if imbalance == 0:
            continue
        entry_at = t + 2*M
        exit_at = entry_at + 240*M
        if entry_at not in by_time or exit_at not in by_time:
            censored += 1
            continue
        direction = 1 if imbalance > 0 else -1
        entry = finite(by_time[entry_at][1])
        exit_price = finite(by_time[exit_at][1])
        quantity = D(1)/entry
        gross = D(direction)*quantity*(exit_price-entry)
        commission = fee*quantity*(entry+exit_price)
        matched = [e for e in events if entry_at < e[0] <= exit_at]
        funding_cashflow = sum((-D(direction)*quantity*mark*rate
                                for _,rate,mark in matched), D(0))
        trades.append({
            "signal_open_ms":t, "signal_close_ms":int(row[6]),
            "entry_ms":entry_at, "exit_ms":exit_at,
            "direction":direction, "imbalance":str(imbalance),
            "entry_reference":str(entry), "exit_reference":str(exit_price),
            "unit_notional": "1", "quantity":str(quantity),
            "gross":str(gross), "commission":str(commission),
            "funding_cashflow":str(funding_cashflow),
            "funding_event_ms":[e[0] for e in matched],
            "net_before_spread_impact":str(gross-commission+funding_cashflow)
        })
        available_at = exit_at
    total = lambda name: sum((D(x[name]) for x in trades),D(0))
    return {"phase":phase, "fee_per_side":str(fee),
        "trades":len(trades),"busy_signals_retained_count":skipped_busy,
        "right_censored_signals":censored,
        "trades_by_utc_day":{str(day):sum(x["entry_ms"]//86400000==day for x in trades)
                            for day in sorted({x["entry_ms"]//86400000 for x in trades})},
        "gross":str(total("gross")),"commission":str(total("commission")),
        "funding_cashflow":str(total("funding_cashflow")),
        "net_before_spread_impact":str(total("net_before_spread_impact")),
        "complete_cost_net":None,"rows":trades}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data-dir",type=Path,default=Path(__file__).parent)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    plan=json.loads((a.data_dir/"precommit.json").read_text())
    manifest=json.loads((a.data_dir/"source_manifest.json").read_text())
    if plan["hold_minutes"]!=240 or plan["entry_delay_minutes_from_bar_open"]!=2:
        raise ValueError("precommit_changed")
    out={"schema":"quarter_hour_proxy_results/v1",
         "purpose":"DEVELOPMENT_FALSIFICATION_ONLY",
         "source_hashes":{},
         "fees":"5bp/side is a scenario from three aggregate original fills, not each-symbol fee proof",
         "complete_cost_missing":["historical executable bid/ask","impact","actual fills","historical venue filters"],
         "qualification":"NOT_ASSESSED","arms":[]}
    for symbol in plan["symbols"]:
        names=[f"{symbol}_{day}.json" for day in ("2025-10-01","2025-10-02")]
        rows=[]
        for name in names:
            path=a.data_dir/name
            out["source_hashes"][name]=hashlib.sha256(original_bytes(path)).hexdigest()
            if out["source_hashes"][name] != manifest["raw_files"][name]["sha256"]:
                raise ValueError("original_kline_hash_mismatch")
            rows.extend(read(path))
        if len(rows) != 2880 or rows[0][0] != 1759276800000 or rows[-1][0] != 1759449540000:
            raise ValueError("frozen_window_coverage_mismatch")
        path=a.data_dir/f"{symbol}_funding.json"
        out["source_hashes"][path.name]=hashlib.sha256(original_bytes(path)).hexdigest()
        if out["source_hashes"][path.name] != manifest["raw_files"][path.name]["sha256"]:
            raise ValueError("original_funding_hash_mismatch")
        funding=read(path)
        for phase in (0,7):
            for multiplier in (1,2):
                result=simulate(rows,funding,phase,D("0.0005")*multiplier)
                result.update(symbol=symbol,multiplier=multiplier)
                out["arms"].append(result)
    out["summary"]=[]
    for phase in (0,7):
        arms=[r for r in out["arms"] if r["phase"]==phase and r["multiplier"]==2]
        out["summary"].append({"phase":phase,"total_rounds":sum(r["trades"] for r in arms),
            "positive_symbol_count_before_spread_impact":sum(D(r["net_before_spread_impact"])>0 for r in arms),
            "symbol_denominator":len(arms),
            "combined_net_per_three_units_before_spread_impact":str(sum((D(r["net_before_spread_impact"]) for r in arms),D(0))),
            "complete_cost_net":None})
    payload=json.dumps(out,ensure_ascii=False,indent=2)+"\n"
    if a.output: a.output.write_text(payload)
    print(json.dumps({"summary":out["summary"],"arms":[{k:v for k,v in x.items() if k!="rows"} for x in out["arms"]]},ensure_ascii=False,indent=2))
if __name__=="__main__": main()

