"""Small FreqAI 2026.10 adapter. Forecast scores are not portfolio/backtest PnL."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

HORIZONS = (5, 15, 60, 240)
VERSION = "QF_MINUTE_MULTI_RIDGE_V1"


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
        model_training_parameters=dict(alpha=1.0, fit_intercept=True, solver="lsqr", tol=.0001),
        extra_returns_per_train=dict(qf_model_version="UNTRAINED", qf_trained_timestamp=0, qf_recorded_at=0,
            qf_algorithm="sklearn.Ridge"))
    sources = {p.name: digest(p.read_bytes()) for p in (
        Path(__file__), root / "freqai_multi_target_strategy.py", root / "freqai/QFMultiTargetRegressor.py")}
    freqai["identifier"] = "qf_1m_" + digest(dict(version=VERSION, horizons=selected, freqai=freqai, sources=sources))[:16]
    return dict(strategy="QFMinuteMultiTarget", strategy_path=str(root), timeframe="1m",
        freqaimodel="QFMultiTargetRegressor", freqaimodel_path=str(root / "freqai"),
        freqai=freqai, qf_freqai=dict(horizons=selected, algorithm="sklearn.Ridge", baseline="PAST_5M_RETURN_SIGN",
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


def record_prediction_metadata(model, dk, recorded_at):
    """Bind this inference to the native loaded pair model, never an empty fit-time DK."""
    version, trained = model.dd.get_pair_dict_info(dk.pair)
    dk.data["extra_returns_per_train"].update(qf_model_version=version or "UNKNOWN",
        qf_trained_timestamp=int(trained or 0), qf_recorded_at=recorded_at)


def evaluate(predictions, candles, pair, now, *, mode="live", selected=HORIZONS, costs=None):
    """Read FreqAI standard predictions; answer only at the exact maturity time."""
    import pandas as pd
    now = pd.Timestamp(now)
    if now.tzinfo is None or mode not in ("live", "backtest"):
        raise ValueError("freqai_score_clock_or_mode")
    prices = indexed(candles); close = prices["close"].astype(float)
    past = close.reindex(close.index - pd.Timedelta(minutes=5)).to_numpy()
    baseline_returns = close / past - 1; costs = costs or {}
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
                trained_epoch = int(row["qf_trained_timestamp"]) if "qf_trained_timestamp" in row else int(version.rsplit("_", 1)[-1])
                if version in ("", "UNKNOWN", "UNTRAINED") or trained_epoch <= 0:
                    raise ValueError("unbound_model")
                trained = pd.Timestamp(trained_epoch, unit="s", tz="UTC")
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
            entry, exit_ = close.loc[origin], close.loc[target_time]
            baseline = baseline_returns.loc[origin]
            if not all(math.isfinite(v) for v in (entry, exit_, baseline)) or min(entry, exit_) <= 0:
                counters["missing_price"] += 1
                continue
            realized = exit_ / entry - 1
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
        result["score_status"] = "KNOWN" if data["model"]["calls"] else "UNKNOWN"
        report["targets"][str(minutes)] = result
    return report


def paper_account(config, pair, start, end, now):
    """Read the configured existing dryrun DB; native net already includes fees/funding."""
    from contextlib import closing
    import pandas as pd
    import sqlite3
    result = dict(scope="FREQTRADE_DRYRUN_SIMULATION_NOT_ACTUAL_CASH",
        status="UNKNOWN", actual_cash_net="UNKNOWN", simulated_net_usdt="UNKNOWN")
    try:
        url = config.get("db_url", "")
        if config.get("dry_run") is not True or not url.startswith("sqlite:///"):
            raise ValueError("freqai_existing_paper_sqlite_required")
        path = Path(url[len("sqlite:///"):]).resolve()
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.05)) as db:
            db.execute("PRAGMA query_only=ON")
            rows = db.execute("SELECT is_open,close_date,close_profit_abs,fee_open_cost,fee_close_cost,funding_fees "
                "FROM trades WHERE pair=? AND (is_open=1 OR (julianday(close_date)>=julianday(?) "
                "AND julianday(close_date)<julianday(?)))", (pair, start.isoformat(), end.isoformat())).fetchall()
        closed = [r for r in rows if not r[0] and pd.to_datetime(r[1], utc=True) <= now]
        def total(column):
            try:
                values = [float(r[column]) for r in closed]
                return sum(values) if all(math.isfinite(v) for v in values) else "UNKNOWN"
            except (TypeError, ValueError):
                return "UNKNOWN"
        result.update(status="READ", closed_trades=len(closed), open_trades_now=sum(bool(r[0]) for r in rows),
            simulated_net_usdt=total(2), simulated_entry_fees_usdt=total(3),
            simulated_exit_fees_usdt=total(4), simulated_funding_cash_usdt=total(5),
            net_source="NATIVE_close_profit_abs_ALREADY_NET_NO_SECOND_FEE_SUBTRACTION")
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        result["error"] = str(error)
    return result


def write_scorecards(drawer, candles, pair, config, now, *, costs=None):
    """Called after native pickle persistence on an existing new-candle callback only."""
    import os
    import tempfile
    import pandas as pd
    now = pd.Timestamp(now).tz_convert("UTC")
    history = drawer.historic_predictions.get(pair)
    if history is None or history.empty:
        return []
    native_prices = history[["date_pred", "close_price"]].rename(columns={"date_pred":"date", "close_price":"close"})
    prices = pd.concat([native_prices, candles[["date", "close"]]], ignore_index=True)
    prices["date"] = pd.to_datetime(prices["date"], utc=True)
    prices = prices.drop_duplicates("date", keep="last").sort_values("date")
    prices = prices.loc[prices["date"] + pd.Timedelta(minutes=1) <= now]
    dates = pd.to_datetime(history["date_pred"], utc=True) + pd.Timedelta(minutes=1)
    folder = Path(drawer.historic_predictions_path).parent
    safe_pair = "".join(c if c.isalnum() else "_" for c in pair)
    written = []
    # Yesterday remains live for the last day's 4h forecasts crossing midnight.
    for start in (now.normalize()-pd.Timedelta(days=1), now.normalize()):
        end = start + pd.Timedelta(days=1)
        predictions = history.loc[(dates >= start) & (dates < end)]
        report = dict(identifier=config["freqai"]["identifier"], pair=pair, utc_day=start.date().isoformat(),
            generated_at=now.isoformat(), native_predictions=str(drawer.historic_predictions_path),
            forecast=evaluate(predictions, prices, pair, now, selected=horizons(config), costs=costs),
            paper_account=paper_account(config, pair, start, end, now))
        target = folder / f"qf_scorecard_{safe_pair}_{start.date().isoformat()}.json"
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=folder, prefix=target.name+".", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(report, stream, sort_keys=True, allow_nan=False)
                stream.write("\n")
            os.replace(temporary, target)
            written.append(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return written


def append_trial(root, experiment_id, value, *, correction_of=None):
    """One experiment row; changed conclusions require an explicit append correction."""
    from core.producer.supply_core import append_once, journal_rows, lock, snapshot_writes
    path = Path(root) / "records/qfthin_research.jsonl"
    (Path(root) / "state").mkdir(exist_ok=True)
    with snapshot_writes(root), lock(Path(root) / "state/.core-write.lock"):
        path.parent.mkdir(parents=True, exist_ok=True)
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


# A frozen numerical checkpoint, not a new trial or a portable pickle contract.
AFFINE_FEATURES = tuple(f"%-return_{m}m" for m in (1, 5, 15, 60)) + (
    "%-range", "%-body", "%-relative_volume")
AFFINE_LABELS = tuple(f"&-return_{m}m" for m in HORIZONS)


def affine_predict(export, feature_matrix):
    """Finite float64 features only; native candle filtering/do_predict stays external."""
    import numpy as np
    body = {k: v for k, v in export.items() if k != "export_sha256"}
    if export.get("export_sha256") != digest(body) or export.get("schema") != "QF_RIDGE_AFFINE_V1":
        raise ValueError("affine_export_digest")
    if hasattr(feature_matrix, "columns") and list(feature_matrix.columns) != export["features"]:
        raise ValueError("affine_feature_order")
    x = np.asarray(feature_matrix)
    if (x.dtype != np.dtype(export["input_dtype"]) or x.ndim != 2
            or x.shape[1] != len(export["features"]) or not np.isfinite(x).all()):
        raise ValueError("affine_finite_float64_features_required")
    # Match MinMax.transform, Ridge.predict and MinMax.inverse_transform order.
    x = x.copy()
    fs, ls = export["feature_scaler"], export["label_scaler"]
    x *= np.asarray(fs["scale"], dtype="float64")
    x += np.asarray(fs["min"], dtype="float64")
    if fs["clip"]:
        np.clip(x, *fs["feature_range"], out=x)
    y = x @ np.asarray(export["coefficients"], dtype="float64").T
    y += np.asarray(export["intercept"], dtype="float64")
    # MinMax inverse_transform does not clip, including when its clip flag is True.
    y -= np.asarray(ls["min"], dtype="float64")
    y /= np.asarray(ls["scale"], dtype="float64")
    return y


def _affine_parameters(model, dk):
    import numpy as np
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import MinMaxScaler
    from datasieve.pipeline import Pipeline
    from datasieve.transforms import VarianceThreshold, SKLearnWrapper
    if type(model.model) is not Ridge or model.model.fit_intercept is not True:
        raise ValueError("affine_ridge_with_intercept_only")
    fp, lp = dk.feature_pipeline, dk.label_pipeline
    if (type(fp) is not Pipeline or type(lp) is not Pipeline
            or [n for n, _ in fp.steps] != ["const", "scaler"]
            or [n for n, _ in lp.steps] != ["scaler"]
            or any(fp.fitparams.values()) or any(lp.fitparams.values())):
        raise ValueError("affine_pipeline_unsupported")
    const, fw, lw = fp.steps[0][1], fp.steps[1][1], lp.steps[0][1]
    if (type(const) is not VarianceThreshold or type(fw) is not SKLearnWrapper
            or type(lw) is not SKLearnWrapper or const._skl.threshold != 0):
        raise ValueError("affine_pipeline_transform_unsupported")
    features_, labels = list(dk.training_features_list), list(dk.label_list)
    support = np.asarray(const.mask)
    if (features_ != list(AFFINE_FEATURES) or labels != list(AFFINE_LABELS)
            or list(fp.feature_list) != features_ or list(lp.feature_list) != labels
            or support.dtype != np.dtype(bool) or support.shape != (len(features_),)
            or not support.all() or not np.array_equal(support, const._skl.get_support())):
        raise ValueError("affine_feature_label_or_dropped_columns")

    def values(value, shape):
        a = np.asarray(value)
        if a.dtype != np.dtype("float64") or a.shape != shape or not np.isfinite(a).all():
            raise ValueError("affine_shape_or_float64_unsupported")
        return a.tolist()

    def scaler(wrapper, count):
        s = wrapper._skl
        if type(s) is not MinMaxScaler or s.n_features_in_ != count or s.copy is not True:
            raise ValueError("affine_minmax_unsupported")
        scale = values(s.scale_, (count,))
        if min(scale) <= 0 or len(s.feature_range) != 2 or not all(math.isfinite(v) for v in s.feature_range):
            raise ValueError("affine_minmax_scale_or_range")
        return dict(scale=scale, min=values(s.min_, (count,)), clip=bool(s.clip),
            feature_range=list(s.feature_range), inverse_clips=False)

    if (model.model.n_features_in_ != len(features_)
            or np.asarray(dk.data_dictionary["prediction_features"]).dtype != np.dtype("float64")):
        raise ValueError("affine_prediction_dtype_or_features")
    return dict(features=features_, targets=labels, input_dtype="float64", output_dtype="float64",
        support=support.tolist(), coefficients=values(model.model.coef_, (len(labels), len(features_))),
        intercept=values(model.model.intercept_, (len(labels),)),
        feature_scaler=scaler(fw, len(features_)), label_scaler=scaler(lw, len(labels)),
        parity_tolerance=dict(rtol=1e-12, atol=1e-12),
        input_scope="FINITE_RAW_FEATURE_MATRIX_NATIVE_FILTER_AND_DO_PREDICT_NOT_REPLACED")


def _publish_affine(folder, version, body, unchanged):
    """Never replace a conflicting same-version checkpoint; publish complete JSON only."""
    import os
    import tempfile
    target = folder / f"{version}_qf_affine_export.json"
    export = dict(body, export_sha256=digest(body))
    if target.exists():
        if json.loads(target.read_bytes()) != export:
            raise ValueError("affine_existing_version_changed")
        if not unchanged():
            raise ValueError("affine_native_or_source_changed")
        return dict(status="UNCHANGED", path=str(target), export_sha256=export["export_sha256"])
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, prefix=target.name+".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(export, stream, sort_keys=True, allow_nan=False)
            stream.write("\n")
        if not unchanged():
            raise ValueError("affine_native_or_source_changed")
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return dict(status="WRITTEN", path=str(target), export_sha256=export["export_sha256"])


def export_loaded_affine(model, dk):
    """Side effect only: bind the actual live loaded model; never call append_trial/render."""
    try:
        pipelines = {name: getattr(dk, name) for name in ("feature_pipeline", "label_pipeline")}
        parameters = _affine_parameters(model, dk)
        version = dk.model_filename
        folder = Path(dk.data_path).resolve()
        trained = int(version.rsplit("_", 1)[-1])
        if Path(version).name != version or trained <= 0 or not model.live:
            raise ValueError("affine_live_native_version_required")

        def binding():
            current, timestamp = model.dd.get_pair_dict_info(dk.pair)
            # Native cold load fills DK but leaves the metadata cache absent.
            cached = model.dd.meta_data_dictionary.get(dk.pair, pipelines)
            if (current != version or int(timestamp) != trained
                    or Path(model.dd.pair_dict[dk.pair]["data_path"]).resolve() != folder
                    or dk.data["model_filename"] != version or Path(dk.data["data_path"]).resolve() != folder
                    or model.dd.model_dictionary[dk.pair] is not model.model
                    or any(getattr(dk, name) is not pipe for name, pipe in pipelines.items())
                    or cached["feature_pipeline"] is not dk.feature_pipeline
                    or cached["label_pipeline"] is not dk.label_pipeline):
                raise ValueError("affine_loaded_binding_changed")
            root = Path(__file__).parent
            sources = {str(p.relative_to(root)): digest(p.read_bytes()) for p in (
                Path(__file__), root / "freqai/QFMultiTargetRegressor.py", root / "freqai_multi_target_strategy.py")}
            native = {}
            for role, suffix in (("model", "model.joblib"), ("features", "feature_pipeline.pkl"),
                    ("labels", "label_pipeline.pkl"), ("metadata", "metadata.json")):
                path = folder / f"{version}_{suffix}"
                raw = path.read_bytes()
                native[role] = dict(filename=path.name, bytes=len(raw), sha256=digest(raw))
            # Public, relevant config only. Never traverse exchange/account credentials.
            from copy import deepcopy
            config = {k: deepcopy(model.config[k]) for k in
                ("freqai", "qf_freqai", "strategy", "timeframe", "freqaimodel") if k in model.config}
            # Native DK aliases these inference outputs into config and updates
            # recorded_at every candle; they are not model configuration.
            config.get("freqai", {}).pop("extra_returns_per_train", None)
            if not config.get("freqai", {}).get("identifier") or config.get("timeframe") != "1m":
                raise ValueError("affine_configuration_binding_required")
            return dict(native_files=native, sources=sources, configuration_sha256=digest(config),
                identifier=config["freqai"]["identifier"])

        bound = binding()
        # Trusted own native artifacts only. Compare loaded numeric state to their bytes;
        # a stale in-memory model must not acquire the hash of a different on-disk model.
        import cloudpickle
        from types import SimpleNamespace
        loaded = {}
        for role in ("model", "features", "labels"):
            raw = (folder / bound["native_files"][role]["filename"]).read_bytes()
            if digest(raw) != bound["native_files"][role]["sha256"]:
                raise ValueError("affine_native_or_source_changed")
            loaded[role] = cloudpickle.loads(raw)
        disk_dk = SimpleNamespace(training_features_list=dk.training_features_list, label_list=dk.label_list,
            feature_pipeline=loaded["features"], label_pipeline=loaded["labels"], data_dictionary=dk.data_dictionary)
        if _affine_parameters(SimpleNamespace(model=loaded["model"]), disk_dk) != parameters:
            raise ValueError("affine_loaded_numeric_state_mismatch")
        metadata = json.loads((folder / f"{version}_metadata.json").read_bytes())
        if (metadata["model_filename"] != version or Path(metadata["data_path"]).resolve() != folder
                or metadata["training_features_list"] != parameters["features"]
                or metadata["label_list"] != parameters["targets"]):
            raise ValueError("affine_native_metadata_mismatch")
        body = dict(schema="QF_RIDGE_AFFINE_V1", scope="FROZEN_NATIVE_FREQAI_NOT_HUB_RETRAINING_NOT_QUALIFICATION",
            algorithm="sklearn.Ridge", pair=dk.pair, model_version=version, trained_timestamp=trained,
            source_binding_scope="CURRENT_INFERENCE_SOURCE_AND_CONFIG_ORIGINAL_TRAINING_SOURCE_NOT_RECORDED",
            **bound, **parameters)
        return _publish_affine(folder, version, body, lambda: binding() == bound)
    except Exception as error:
        # Unsupported export must not suppress a successful native prediction/persistence.
        return dict(status="UNSUPPORTED", model_version=str(getattr(dk, "model_filename", "")),
            reason=f"{type(error).__name__}:{error}")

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
