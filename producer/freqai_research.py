"""Small FreqAI 2026.10 adapter. Forecast scores are not portfolio/backtest PnL."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

HORIZONS = (5, 15, 60, 240)
VERSION = "QF_MINUTE_MULTI_V1"


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def horizons(config):
    values = config.get("qf_freqai", {}).get("horizons", list(HORIZONS))
    if not values or len(set(values)) != len(values) or any(type(h) is not int or h not in HORIZONS for h in values):
        raise ValueError("freqai_horizons")
    return values


def indexed(frame):
    import pandas as pd
    dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], utc=True)).as_unit("ns")
    if dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("freqai_candle_time_order")
    return frame.set_axis(dates)


def features(frame):
    """Only completed current/past 1m OHLCV; no target columns enter features."""
    import pandas as pd
    f = indexed(frame); close = f["close"].astype(float)
    for minutes in (1, 5, 15, 60):
        past = close.reindex(f.index - pd.Timedelta(minutes=minutes)).to_numpy()
        frame[f"%-return_{minutes}m"] = close.to_numpy() / past - 1
    frame["%-range"] = ((f["high"] - f["low"]) / close).to_numpy()
    frame["%-body"] = ((close - f["open"]) / f["open"]).to_numpy()
    mean = f["volume"].rolling("60min", min_periods=30).mean()
    frame["%-relative_volume"] = (f["volume"] / mean.replace(0, float("nan"))).to_numpy()
    return frame


def targets(frame, selected=HORIZONS):
    """Exact elapsed minutes, not a row-count shift across missing candles."""
    import pandas as pd
    f = indexed(frame); close = f["close"].astype(float)
    for minutes in selected:
        future = close.reindex(f.index + pd.Timedelta(minutes=minutes)).to_numpy()
        frame[f"&-return_{minutes}m"] = future / close.to_numpy() - 1
    return frame


def render(selected=HORIZONS, train_days=14, retrain_hours=1):
    selected = horizons({"qf_freqai": {"horizons": list(selected)}})
    if train_days <= 0 or retrain_hours <= 0:
        raise ValueError("freqai_training_window")
    root = Path(__file__).parent
    freqai = dict(enabled=True, train_period_days=train_days, backtest_period_days=1,
        live_retrain_hours=retrain_hours, expiration_hours=max(2, retrain_hours * 2),
        save_backtest_models=True, purge_old_models=2, activate_tensorboard=False,
        feature_parameters=dict(include_timeframes=["1m"], include_corr_pairlist=[],
            include_shifted_candles=0, indicator_periods_candles=[5],
            label_period_candles=max(selected), buffer_train_data_candles=0),
        data_split_parameters=dict(test_size=0, shuffle=False),
        model_training_parameters=dict(n_estimators=64, max_depth=3, learning_rate=.1,
            n_jobs=1, tree_method="hist", device="cpu", random_state=17,
            multi_strategy="one_output_per_tree"),
        extra_returns_per_train=dict(qf_model_version="UNTRAINED", qf_recorded_at=0))
    sources = {p.name: digest(p.read_bytes()) for p in (
        Path(__file__), root / "freqai_multi_target_strategy.py", root / "freqai/QFMultiTargetRegressor.py")}
    freqai["identifier"] = "qf_1m_" + digest(dict(version=VERSION, horizons=selected, freqai=freqai, sources=sources))[:16]
    return dict(strategy="QFMinuteMultiTarget", strategy_path=str(root), timeframe="1m",
        freqaimodel="QFMultiTargetRegressor", freqaimodel_path=str(root / "freqai"),
        freqai=freqai, qf_freqai=dict(horizons=selected, baseline="PAST_5M_RETURN_SIGN",
            score_scope="UNIT_NOTIONAL_FORECASTS_NOT_PORTFOLIO_PNL"))


def actual_net(receipt, side, now):
    """Only matched actual fill/cash evidence; never substitute configured fees."""
    import pandas as pd
    if not receipt or side == 0:
        return None
    try:
        source = receipt["source"]
        if (source["kind"] != "EXCHANGE_FILLS_AND_FUNDING" or source["complete"] is not True
                or len(source["sha256"]) != 64 or not source["ref"] or receipt["side"] != side
                or pd.Timestamp(receipt["closed_at"]) > now):
            return None
        entry, exit_, notional, fee1, fee2, funding = (
            float(receipt[k]) for k in ("entry_price", "exit_price", "entry_notional",
                "entry_fee_usdt", "exit_fee_usdt", "funding_cash_usdt"))
        if not all(math.isfinite(x) for x in (entry, exit_, notional, fee1, fee2, funding)):
            return None
        if min(entry, exit_, notional) <= 0 or min(fee1, fee2) < 0:
            return None
        return side * (exit_ / entry - 1) - (fee1 + fee2 - funding) / notional
    except (KeyError, TypeError, ValueError):
        return None


def evaluate(predictions, candles, pair, now, *, mode="live", selected=HORIZONS, costs=None):
    """Read FreqAI standard predictions; answer only at the exact maturity time."""
    import pandas as pd
    now = pd.Timestamp(now)
    if now.tzinfo is None or mode not in ("live", "backtest"):
        raise ValueError("freqai_score_clock_or_mode")
    prices = indexed(candles); close = prices["close"].astype(float)
    causal = indexed(features(candles.copy())); costs = costs or {}
    sign = lambda x: int(x > 0) - int(x < 0)
    report = dict(pair=pair, as_of=now.isoformat(), mode=mode,
        scope="DIRECTION_AND_MATCHED_ACTUAL_ROUNDS_NOT_ADDITIVE_PORTFOLIO_PNL", targets={})
    for minutes in selected:
        counters = dict(seen=0, eligible=0, pending=0, missing_price=0, unrecorded_or_invalid=0)
        data = {name: dict(calls=0, hits=0, gross=[], net=[]) for name in ("model", "baseline")}
        advantages = []
        for _, row in predictions.iterrows():
            counters["seen"] += 1
            try:
                origin = pd.Timestamp(row["date_pred"]).tz_convert("UTC")
                at = origin + pd.Timedelta(minutes=1)  # Freqtrade date is candle OPEN.
                due = at + pd.Timedelta(minutes=minutes)
                version = str(row["qf_model_version"])
                trained = pd.Timestamp(int(version.rsplit("_", 1)[1]), unit="s", tz="UTC")
                recorded = float(row["qf_recorded_at"])
                forecast = float(row[f"&-return_{minutes}m"])
                if (int(row["do_predict"]) != 1 or trained > at or not math.isfinite(forecast)
                        or not math.isfinite(recorded)
                        or mode == "live" and (recorded < at.timestamp() or recorded > now.timestamp()
                            or recorded >= due.timestamp())):
                    raise ValueError("unrecorded")
            except (KeyError, TypeError, ValueError):
                counters["unrecorded_or_invalid"] += 1
                continue
            counters["eligible"] += 1
            if now < due:
                counters["pending"] += 1
                continue
            target_time = origin + pd.Timedelta(minutes=minutes)
            if origin not in close.index or target_time not in close.index:
                counters["missing_price"] += 1
                continue
            realized = close.loc[target_time] / close.loc[origin] - 1
            baseline = causal.loc[origin, "%-return_5m"]
            if not math.isfinite(baseline):
                counters["missing_price"] += 1
                continue
            key = digest([pair, at.isoformat(), version, minutes])
            nets = {}
            for name, direction in (("model", sign(forecast)), ("baseline", sign(baseline))):
                d = data[name]
                if direction:
                    d["calls"] += 1; d["hits"] += int(direction == sign(realized))
                    d["gross"].append(direction * realized)
                receipt = costs.get(key, {}).get(name)
                nets[name] = actual_net(receipt, direction, now)
                if nets[name] is not None:
                    d["net"].append(nets[name])
            if all(v is not None for v in nets.values()):
                advantages.append(nets["model"] - nets["baseline"])
        result = dict(counters)
        for name, d in data.items():
            result[name] = dict(calls=d["calls"], hits=d["hits"],
                hit_rate=d["hits"] / d["calls"] if d["calls"] else None,
                hypothetical_price_return_mean=sum(d["gross"]) / len(d["gross"]) if d["gross"] else None,
                actual_cost_rounds=len(d["net"]),
                actual_round_net_mean=sum(d["net"]) / len(d["net"]) if d["net"] else "UNKNOWN")
        result["paired_net_advantage"] = sum(advantages) / len(advantages) if advantages else "UNKNOWN"
        result["paired_actual_rounds"] = len(advantages)
        result["net_gain_decision"] = "UNKNOWN" if not advantages else "GAIN" if sum(advantages) > 0 else "NO_GAIN_RETIRE_CANDIDATE"
        report["targets"][str(minutes)] = result
    return report


def append_trial(root, experiment_id, value, *, correction_of=None):
    """One experiment row; changed conclusions require an explicit append correction."""
    from core.producer.supply_core import append_once, journal_rows, lock
    path = Path(root) / "records/qfthin_research.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    (Path(root) / "state").mkdir(exist_ok=True)
    with lock(Path(root) / "state/.core-write.lock"):
        prior = [r for r in journal_rows(path) if r.get("experiment_id") == experiment_id] if path.exists() else []
        body = dict(classification="FREQAI_EXPERIMENT", experiment_id=experiment_id, result=value)
        if correction_of is not None:
            if not prior or prior[-1]["record_id"] != correction_of:
                raise ValueError("freqai_correction_parent")
            body.update(classification="FREQAI_EXPERIMENT_CORRECTION", correction_of=correction_of)
        elif prior:
            if prior[0]["result"] == value:
                return prior[0]
            raise ValueError("freqai_changed_result_requires_correction")
        body["record_id"] = digest(body)
        append_once(path, body, "record_id", body["record_id"])
        return body


def signal_direction(forecast, do_predict, costs, predicted_at):
    """A supplied, time-valid venue cost observation; UNKNOWN never becomes zero."""
    import pandas as pd
    try:
        at = pd.Timestamp(predicted_at)
        if (do_predict != 1 or not costs or costs["complete"] is not True or not costs["source_ref"]
                or not pd.Timestamp(costs["observed_at"]) <= at <= pd.Timestamp(costs["valid_until"])):
            return 0
        value = float(forecast)
        side = "long" if value > 0 else "short"
        fee1, fee2, funding = (float(costs[side][k]) for k in
            ("entry_fee_rate", "exit_fee_rate", "funding_cost_rate"))
        if (not all(math.isfinite(x) for x in (value, fee1, fee2, funding))
                or min(fee1, fee2) < 0 or value == 0):
            return 0
        return (1 if value > 0 else -1) if abs(value) > fee1 + fee2 + funding else 0
    except (KeyError, TypeError, ValueError):
        return 0


def main():
    import argparse
    import pandas as pd
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("render"); r.add_argument("--horizons", default="5,15,60,240")
    r.add_argument("--train-days", type=int, default=14); r.add_argument("--retrain-hours", type=float, default=1)
    r.add_argument("--base"); r.add_argument("--trade-horizon", type=int); r.add_argument("--signal-costs")
    e = sub.add_parser("evaluate")
    for name in ("predictions", "candles", "pair", "as-of"):
        e.add_argument("--" + name, required=True)
    e.add_argument("--mode", choices=("live", "backtest"), default="live")
    e.add_argument("--costs"); e.add_argument("--root"); e.add_argument("--correction-of")
    a = p.parse_args()
    if a.command == "render":
        value = render([int(h) for h in a.horizons.split(",")], a.train_days, a.retrain_hours)
        if a.trade_horizon is not None:
            if a.trade_horizon not in value["qf_freqai"]["horizons"]:
                raise ValueError("freqai_trade_horizon_not_predicted")
            value["qf_freqai"]["trade_horizon"] = a.trade_horizon
        if a.signal_costs:
            value["qf_freqai"]["signal_costs"] = json.loads(Path(a.signal_costs).read_bytes())
        if a.base:
            base = json.loads(Path(a.base).read_bytes()); base.update(value); value = base
    else:
        source = Path(a.predictions)
        # Only the operator's own FreqAI file: pickle is not an untrusted import format.
        native_files = sorted(source.glob(f"cb_{a.pair.split('/')[0].lower()}_*_prediction.feather")) if source.is_dir() else [source]
        obj = pd.concat([pd.read_feather(f) for f in native_files], ignore_index=True) if source.is_dir() else (
            pd.read_pickle(source) if source.suffix == ".pkl" else pd.read_feather(source))
        predictions = obj[a.pair] if isinstance(obj, dict) else obj
        if predictions["date_pred"].duplicated().any():
            raise ValueError("freqai_native_prediction_overlap")
        if Path(a.candles).suffix == ".feather":
            candles = pd.read_feather(a.candles)
        else:
            bars = json.loads(Path(a.candles).read_bytes())
            candles = pd.DataFrame(bars, columns=["date", "open", "high", "low", "close", "volume"])
            candles["date"] = pd.to_datetime(candles["date"], unit="ms", utc=True)
        costs = json.loads(Path(a.costs).read_bytes()) if a.costs else None
        selected = [h for h in HORIZONS if f"&-return_{h}m" in predictions]
        value = evaluate(predictions, candles, a.pair, a.as_of, mode=a.mode, selected=selected, costs=costs)
        value["sources"] = {str(f): digest(Path(f).read_bytes()) for f in
            (*native_files, a.candles, *([a.costs] if a.costs else []))}
        if a.root:
            experiment_id = source.parent.name if source.is_dir() or source.suffix == ".pkl" else source.parent.parent.name
            value = append_trial(a.root, experiment_id, value, correction_of=a.correction_of)
    print(json.dumps(value, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
