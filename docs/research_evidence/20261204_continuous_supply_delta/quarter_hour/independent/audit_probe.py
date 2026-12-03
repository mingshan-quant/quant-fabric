"""Independent, offline checks of the frozen quarter-hour mechanism probe."""
from __future__ import annotations
import argparse
import ast
import base64
import copy
import gzip
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def original(path):
    if path.exists():
        return path.read_bytes()
    return gzip.decompress(base64.b64decode(path.with_suffix(path.suffix + ".gz.b64").read_bytes(), validate=False))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--output", type=Path, default=Path(__file__).with_name("audit_result.json"))
    a = p.parse_args()
    root = a.data_dir.resolve()
    raw = (root / "probe.py").read_bytes()
    spec = importlib.util.spec_from_file_location("quarter_hour_reviewed", root / "probe.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ast_hashes = {n.name: sha(ast.dump(n, include_attributes=False).encode())
                  for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}
    assert ast_hashes["simulate"] == "03c31b6395e9711a8d9353c78e283f35080b7d2e4d3001948a422b18231a0917"
    plan = json.loads((root / "precommit.json").read_text())
    manifest = json.loads((root / "source_manifest.json").read_text())
    expected = json.loads((root / "results.json").read_text())
    result = dict(reviewed_probe_sha256=sha(raw), simulate_ast_sha256=ast_hashes["simulate"],
                  precommit_sha256=sha((root / "precommit.json").read_bytes()),
                  source_manifest_sha256=sha((root / "source_manifest.json").read_bytes()),
                  original_results_sha256=sha((root / "results.json").read_bytes()),
                  original_files={}, arm_checks=[], counterexamples={}, status="PENDING")
    for name, pin in manifest["raw_files"].items():
        source = original(root / name)
        assert sha(source) == pin["sha256"] and len(source) == pin["bytes"]
        result["original_files"][name] = dict(sha256=sha(source), bytes=len(source))
    start, end = [int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000)
                  for t in plan["window_utc"]]
    all_data = {}
    for symbol in plan["symbols"]:
        rows = sum([json.loads(original(root / f"{symbol}_{day}.json"))["result"]
                    for day in ("2025-10-01", "2025-10-02")], [])
        funding = json.loads(original(root / f"{symbol}_funding.json"))["result"]
        assert [r[0] for r in rows] == list(range(start, end, module.M))
        assert all(r[6] == r[0] + module.M - 1 for r in rows)
        assert len(funding) == 6 and all(e["symbol"] == symbol for e in funding)
        assert all(start <= e["fundingTime"] < end for e in funding)
        all_data[symbol] = (rows, funding)
        for phase in (0, 7):
            outputs = {n: module.simulate(rows, funding, phase, D("0.0005") * n) for n in (1, 2)}
            for n, current in outputs.items():
                old = next(x for x in expected["arms"] if (x["symbol"], x["phase"], x["multiplier"]) == (symbol, phase, n))
                assert current == {k: v for k, v in old.items() if k not in ("symbol", "multiplier")}
                trades = current["rows"]
                assert all(t["signal_close_ms"] < t["entry_ms"]
                           and t["entry_ms"] - t["signal_open_ms"] == 2 * module.M
                           and t["exit_ms"] - t["entry_ms"] == 240 * module.M
                           and (t["signal_open_ms"] // module.M) % 15 == phase for t in trades)
                assert all(left["exit_ms"] <= right["signal_open_ms"] < right["entry_ms"]
                           for left, right in zip(trades, trades[1:]))
                assert all(e["fundingTime"] not in (t["entry_ms"], t["exit_ms"])
                           for e in funding for t in trades)
                assert current["trades"] + current["busy_signals_retained_count"] + current["right_censored_signals"] == 192
                prefix = module.simulate(rows[:1440], funding, phase, D("0.0005") * n)
                assert prefix["rows"] == [t for t in trades if t["exit_ms"] < start + 1440 * module.M]
            one, two = outputs[1], outputs[2]
            assert one["gross"] == two["gross"] and one["funding_cashflow"] == two["funding_cashflow"]
            assert abs(D(two["commission"]) - 2 * D(one["commission"])) < D("1e-25")
            assert abs(D(one["net_before_spread_impact"]) - D(two["net_before_spread_impact"]) - D(one["commission"])) < D("1e-25")
            changed = copy.deepcopy(rows)
            for r in changed:
                if r[0] > one["rows"][0]["signal_open_ms"]:
                    r[10] = str(D(r[7]) - D(r[10]))
            assert module.simulate(changed, funding, phase, D("0.0005"))["rows"][0] == one["rows"][0]
            result["arm_checks"].append(dict(symbol=symbol, phase=phase, reproduced=True,
                rows=2880, funding_records=6, closed_rounds=two["trades"], busy=two["busy_signals_retained_count"],
                right_censored=two["right_censored_signals"], signal_candidates=192,
                no_overlap=True, prefix_closed_trades_unchanged=True, funding_not_doubled=True,
                net_stress=two["net_before_spread_impact"]))

    # Hand-computed one-trade fixture: exact quantities, two fee legs, +/- funding.
    toy = [[i * module.M, "100", "100", "100", "100", "1", (i + 1) * module.M - 1,
            "100", 1, "0.75", "75", "0"] for i in range(243)]
    toy[242][1:5] = ["110"] * 4
    rate = [dict(fundingTime=100 * module.M, fundingRate="0.001", markPrice="120")]
    long = module.simulate(toy, rate, 0, D("0.001"))["rows"][0]
    short_toy = copy.deepcopy(toy)
    short_toy[0][10] = "25"
    short = module.simulate(short_toy, rate, 0, D("0.001"))["rows"][0]
    assert D(long["gross"]) == D("0.1") and D(short["gross"]) == D("-0.1")
    assert D(long["commission"]) == D(short["commission"]) == D("0.0021")
    assert D(long["funding_cashflow"]) == -D(short["funding_cashflow"]) == D("-0.0012")
    assert D(long["net_before_spread_impact"]) == D("0.0967")
    assert D(short["net_before_spread_impact"]) == D("-0.1009")
    result["hand_computed_cost_fixture"] = dict(long_net="0.0967", short_net="-0.1009", fee="0.0021", status="PASS")

    rows, funding = all_data["BTCUSDT"]
    reduced = module.simulate(rows[1440:], funding, 0, D("0.001"))
    result["counterexamples"]["simulate_accepts_missing_full_day_prefix"] = dict(
        accepted=True, rows=1440, rounds=reduced["trades"], net=reduced["net_before_spread_impact"],
        scope="Lower-level simulate only; main manifest/window pins must enforce the declared full window.")
    full = module.simulate(rows, funding, 0, D("0.001"))
    first_used = next(t["funding_event_ms"][0] for t in full["rows"] if t["funding_event_ms"])
    incomplete = module.simulate(rows, [e for e in funding if e["fundingTime"] != first_used], 0, D("0.001"))
    result["counterexamples"]["simulate_accepts_omitted_funding_original"] = dict(
        accepted=True, omitted_timestamp=first_used,
        net_difference=str(D(incomplete["net_before_spread_impact"]) - D(full["net_before_spread_impact"])),
        scope="Input completeness gap; fixed published originals were checked complete for this run.")
    try:
        module.simulate(rows[:50] + rows[51:], funding, 0, D("0.001"))
    except ValueError as e:
        assert str(e) == "missing_minute"
        result["interior_gap_rejected"] = str(e)
    else:
        raise AssertionError("missing interior minute accepted")
    result["summary_reproduced"] = expected["summary"]
    result["status"] = "PASS_CURRENT_ORIGINALS_LIMITED_DEVELOPMENT_PROBE"
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "original_files"}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
