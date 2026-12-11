"""Small FreqAI 2026.10 adapter. Forecast scores are not portfolio/backtest PnL."""
from datetime import datetime, timezone
import base64
import copy
import re
import hashlib
import json
import math
import os
from pathlib import Path

HORIZONS = (5, 15, 60, 240)
VERSION = "QF_MINUTE_MULTI_RIDGE_V1"


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _commission_need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _commission_time(value):
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)


def _commission_number(value, *, _need=None):
    _need = _need or _commission_need
    _need(not isinstance(value, bool), "boolean_amount")
    value = float(value)
    _need(math.isfinite(value), "nonfinite_amount")
    return value


def _commission_json(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("feedback_source_duplicate_key")
            out[key] = value
        return out
    def invalid(value):
        raise ValueError("feedback_source_nonfinite")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (UnicodeError, RecursionError):
        raise ValueError("feedback_source_json") from None


def _commission_document(raw, *, _need=None):
    """Original Core current-commission wire subset; stdlib only, no signing."""
    _need = _need or _commission_need
    _need(type(raw) is bytes and len(raw) <= 50000 and not raw.startswith(b"\xef\xbb\xbf"),
          "prepare_current_commission_json")
    doc = _commission_json(raw.decode("utf-8"))
    def subset(value, depth=0):
        _need(depth <= 16 and value is not None, "prepare_current_commission_json_subset")
        if type(value) is str:
            _need(not any(0xD800 <= ord(c) <= 0xDFFF or 0xFDD0 <= ord(c) <= 0xFDEF
                or ord(c) & 0xFFFF in (0xFFFE, 0xFFFF) for c in value), "prepare_current_commission_unicode")
        elif type(value) in (dict, list):
            for child in (value.values() if type(value) is dict else value):
                subset(child, depth+1)
    subset(doc)
    # Equivalent canonical subset, without importing Core's signing contract.
    def canonical_subset(value):
        if type(value) is dict:
            for key, child in value.items():
                key.encode("ascii")
                canonical_subset(child)
        elif type(value) is list:
            for child in value:
                canonical_subset(child)
        elif type(value) is int and abs(value) > 2**53-1:
            raise ValueError("integer outside safe range")
        elif type(value) is float:
            raise ValueError("float not allowed in signed payload")
    canonical_subset(doc)
    return doc


def _commission_utc(value, *, _need=None):
    (_need or _commission_need)(type(value) is str and re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value), "prepare_current_commission_utc")
    return _commission_time(value)


def _commission_rates(raw, *, _need=None):
    _need = _need or _commission_need
    rates={};observed={}
    for ref in json.loads(raw)['original_sources']:
        body=base64.b64decode(ref['body_base64'],validate=True)
        _need(ref['endpoint']=='/fapi/v1/commissionRate'and ref.get('http_status',200)==200
            and len(body)==ref['bytes']and digest(body)==ref['sha256'],'prepare_execution_commission_original')
        row=json.loads(body);pair=row['symbol'].removesuffix('USDT')+'/USDT:USDT'
        _need(row['symbol'].endswith('USDT')and pair not in rates,'prepare_execution_commission_symbol')
        rates[pair]=max(_commission_number(row[k], _need=_need)for k in('makerCommissionRate','takerCommissionRate'))
        observed[pair]=_commission_time(ref['received_at'])
    return rates,observed


def _commission_tariff_roles(raw, pair):
    """Read the per-role rates from a packet already checked by the projection."""
    from decimal import Decimal

    symbol = pair.split('/')[0]+'USDT'
    for ref in json.loads(raw)['original_sources']:
        row = json.loads(base64.b64decode(ref['body_base64'],validate=True))
        if row['symbol'] != symbol:
            continue
        roles = {key:Decimal(row[key+'CommissionRate']) for key in ('maker','taker')}
        _commission_need(all(v.is_finite() and 0 <= v < Decimal('.02') and Decimal(str(float(v))) == v
                             for v in roles.values()), 'paper_commission_role_rate')
        return roles
    raise ValueError('paper_commission_role_pair')


def commission_packet(raw, *, producer, account_scope, reader_source_commit, at, _need=None):
    """Validate the protected CURRENT envelope shared by fee projections."""
    _need = _need or _commission_need
    doc=_commission_document(raw, _need=_need)
    _need(set(doc)=={'schema_version','producer_id','account_scope','reader_source_commit',
        'valid_until','original_sources'} and type(doc['schema_version'])is int and doc['schema_version']==1
        and doc['producer_id']==producer and doc['account_scope']==account_scope
        and doc['reader_source_commit']==reader_source_commit,'prepare_current_commission_scope')
    rates,observed=_commission_rates(raw, _need=_need);end=_commission_utc(doc['valid_until'], _need=_need);now=_commission_time(at)
    for ref in doc['original_sources']:_commission_utc(ref['received_at'], _need=_need)
    return doc, rates, observed, end, now


def execution_commission_projection(raw, template, *, producer, account_scope, reader_source_commit, at, _need=None):
    """Project a supplied current original and its declared expiry, never invent a TTL.

    Historical comparison files and non-commission cost fields are untouched.
    The provider's expiry is an acceptance policy, not an exchange guarantee.
    """
    _need = _need or _commission_need
    doc, rates, observed, end, now = commission_packet(raw, producer=producer, account_scope=account_scope,
        reader_source_commit=reader_source_commit, at=at, _need=_need)
    _need(type(template)is dict and template and set(template)<=set(rates),'prepare_current_commission_pairs')
    costs=copy.deepcopy(template)
    for pair in costs:
        _need(observed[pair]<=now<end,'prepare_current_commission_expired')
        row=costs[pair]['60'];_need(row.get('complete')is True,'prepare_current_commission_template')
        row.update(observed_at=observed[pair].isoformat().replace('+00:00','Z'),
            valid_until=doc['valid_until'],source_ref='CURRENT_ACCOUNT_COMMISSION#'+digest(raw))
        for side in('long','short'):
            row[side].update(entry_fee_rate=rates[pair],exit_fee_rate=rates[pair])
    return costs


def paper_commission_costs(config, *, at, pairs=None):
    """Read the protected SideWork CURRENT packet via a read-only directory mount.

    Hashes bind local bytes, not signatures. The frozen mount/scope remains the
    trust boundary. This quote is for a current entry, never historical fills.
    """
    setting = config.get("qf_freqai", {})
    if "execution_commission_read" not in setting:
        return dict(state="LEGACY_STATIC", costs=setting.get("signal_costs", {}))
    try:
        scope = setting["execution_commission_read"]
        _commission_need(config.get("dry_run") is True and config.get("timeframe") == "1m"
            and setting.get("trade_horizon", 60) == 60, "paper_current_commission_dryrun_1m_60m")
        _commission_need(type(scope) is dict and set(scope) ==
            {"root", "producer", "account_scope", "reader_source_commit"}, "paper_current_commission_scope")
        _commission_need(type(scope["producer"]) is str and bool(scope["producer"])
            and type(scope["account_scope"]) is list and len(scope["account_scope"]) == 3
            and scope["account_scope"][:2] == ["LIVE", "binance"]
            and all(type(x) is str and x for x in scope["account_scope"])
            and type(scope["reader_source_commit"]) is str
            and re.fullmatch("[0-9a-f]{40}", scope["reader_source_commit"]), "paper_current_commission_scope")
        root = Path(scope["root"])
        _commission_need(root.is_absolute() and root.resolve() == root, "paper_current_commission_root")
        def read(path, limit):
            _commission_need(path.resolve() == path and path.is_file(), "paper_current_commission_path")
            with path.open("rb") as stream:
                raw = stream.read(limit+1)
            _commission_need(len(raw) <= limit, "paper_current_commission_size")
            return raw
        raw = read(root/"CURRENT.json", 50000)
        template = setting["signal_costs"]
        if pairs is not None:
            template = {pair: template[pair] for pair in pairs}
        costs = execution_commission_projection(raw, template, at=at,
            **{key: scope[key] for key in ("producer", "account_scope", "reader_source_commit")})
        return dict(state="RECEIVED", costs=costs, original_ref=dict(bytes=len(raw), sha256=digest(raw)),
            source_ref="CURRENT_ACCOUNT_COMMISSION#"+digest(raw), as_of=at,
            scope="CURRENT_ENTRY_QUOTE_NOT_HISTORICAL_FEE_BASIS")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as error:
        return dict(state="WAIT", as_of=at, scope="CURRENT_ENTRY_QUOTE_NOT_HISTORICAL_FEE_BASIS", reason=str(error) if isinstance(error, ValueError) else type(error).__name__)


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
        if "execution_commission_read" in config.get("qf_freqai", {}):
            signal_fee = paper_commission_costs(config, at=now.isoformat(), pairs=[pair])
            report["signal_fee_source"] = {k: v for k, v in signal_fee.items() if k != "costs"}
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


def _core_supply(root=None):
    """Use the loop's installed Core module, including its snapshot lock scope."""
    try:
        import supply_core as core
    except ModuleNotFoundError as error:
        if error.name!='supply_core':raise
        from core.producer import supply_core as core
    parent=Path(__file__).resolve().parent
    allowed=(parent/'supply_core.py',parent.parent/'core/producer/supply_core.py')
    if Path(core.__file__).resolve()not in allowed:
        raise ValueError('freqai_original_core_module_required')
    if root is not None:
        import sys
        key=str(Path(root).resolve())
        for name in ('supply_core','core.producer.supply_core'):
            candidate=sys.modules.get(name)
            if (candidate is not None and Path(candidate.__file__).resolve()in allowed
                    and key in getattr(getattr(candidate,'_snapshot_scopes',None),'active',set())):
                return candidate
    return core


def append_trial(root, experiment_id, value, *, correction_of=None, stamp_decided_at=False):
    """One experiment row; changed conclusions require an explicit append correction."""
    core=_core_supply(root)
    path = Path(root) / "records/qfthin_research.jsonl"
    (Path(root) / "state").mkdir(exist_ok=True)
    with core.snapshot_writes(root), core.lock(Path(root) / "state/.core-write.lock"):
        path.parent.mkdir(parents=True, exist_ok=True)
        first = latest = None
        registration_key = None
        if (type(value) is dict and value.get("kind") == OFFLINE_BATCH_KIND
                and (correction_of is None or value.get("state") == "READY")):
            if (correction_of is not None or stamp_decided_at or value.get("state") != "READY"
                    or set(value) != {"kind", "state", "spec"}):
                raise ValueError("offline_registration_state")
            registration_key = _offline_spec_key(value["spec"])
        body = dict(classification="FREQAI_EXPERIMENT", experiment_id=experiment_id, result=value)
        if correction_of is not None:
            body.update(classification="FREQAI_EXPERIMENT_CORRECTION", correction_of=correction_of)
        # Stamped decisions take the timestamp after the existing journal read
        # while holding the same lock as the daily window seal.
        record_id = None if stamp_decided_at else digest(body)
        signature = None if stamp_decided_at else core.journal_signature(path)
        collision = False
        identity_present = False
        if path.exists():
            for row in core.journal_rows(path):
                if record_id is not None and row.get("record_id") == record_id:
                    identity_present = True
                if row.get("experiment_id") == experiment_id:
                    if first is None:
                        first = row
                    latest = row
                elif registration_key is not None and not collision:
                    try:
                        collision = _offline_record_matches_recipe(row, value["spec"], registration_key)
                    except (KeyError, TypeError, ValueError, AttributeError, OSError):
                        # A damaged historical recipe stays a reader inspection item.
                        continue
        if correction_of is not None:
            if latest is None or latest["record_id"] != correction_of:
                raise ValueError("freqai_correction_parent")
        elif first is not None:
            if first["result"] == value:
                return first
            raise ValueError("freqai_changed_result_requires_correction")
        elif collision:
            raise ValueError("offline_recipe_already_registered")
        if stamp_decided_at:
            body["result"] = dict(value, decided_at=core.now())
            record_id = digest(body)
        body["record_id"] = record_id
        core.append_once(path, body, "record_id", record_id,
                         prescan=None if stamp_decided_at else (signature, identity_present))
        return body


def _joint_main_proof(root, entry, plan):
    """Read the R386 seven-stage contract; an alias is never execution proof."""
    import continuing_plan as C
    import research_item as Core
    import supply_core as S
    from producer import node_runtime_v1 as Node, runtime_context_v1 as R
    origin, latest, result = entry['origin'], entry['latest'], entry['result']
    folder = C._safe(root, 'records/'+origin['experiment_id'])
    def pinned(path, expected):
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= S.MAX_STATE:
            raise ValueError('main_joint_original_missing_or_bound')
        raw = path.read_bytes()
        if {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()} != expected:
            raise ValueError('main_joint_original_changed')
        return raw
    protocol = json.loads(pinned(folder/'frozen/PREREGISTER.json',origin['result']['preregister']))
    identity = plan['identity']
    economic = {k:identity[k] for k in ('execution_config','timerange','data_sha256','engine',
        'engine_manifest_digest','public_market_metadata_sha256') if k in identity}
    cfg, expected = protocol['research_configuration'], plan['research_configuration']['value']
    # Use the catalogue's existing mechanism identity, not display aliases.
    evaluation = lambda value:{k:v for k,v in value.items() if k not in (
        'coordinates','family_priority','omit_unused_breakout_atr')}
    if protocol['economic'] != economic or evaluation(cfg) != evaluation(expected):
        return None
    source = pinned(folder/'frozen/STRATEGY.py',protocol['recipe_files']['STRATEGY.py'])
    row = cfg['coordinates'][0]
    coordinate = dict(param_id=row[1],ema_fast=row[2],ema_slow=row[3],minimal_roi=row[4],stoploss=row[5])
    rendered = C.research_strategy(coordinate,protocol['strategy_class'][len('QFThin'):],cfg)
    mechanism = C.H.mechanism_semantic_hash(C.research_strategy(coordinate,'FrozenIdentity',
        dict(cfg,omit_unused_breakout_atr=False)) if cfg.get('omit_unused_breakout_atr') else rendered)
    if (source != rendered.encode() or mechanism != identity['mechanism_semantic_sha256']
            or mechanism != protocol['mechanism_semantic_sha256']
            or S.digest(dict(economic,pair=identity['pair'],mechanism_semantic_sha256=mechanism))
                != plan['research_question_sha256']):
        raise ValueError('main_joint_strategy_or_question_changed')
    pinned(folder/'frozen/recipe.py',protocol['recipe_files']['recipe.py'])
    readback = json.loads(pinned(folder/'frozen/INPUT_READBACK.json',protocol['input_readback']))
    config_raw = S.canonical(readback['config'])+b'\n'
    if (protocol['base_config_pin'] != dict(bytes=len(config_raw),sha256=hashlib.sha256(config_raw).hexdigest())
            or readback['candidate_configuration'] != cfg
            or origin['result']['input_version'] != readback['input_version']
            or origin['result']['data_sha256'] != economic['data_sha256']):
        raise ValueError('main_joint_frozen_input_changed')
    folds = C.research_folds(cfg)
    if folds != identity['rule']['folds'] or readback['research_folds'] != folds:
        return None
    if latest['result'].get('state') != 'DECIDED' or result is None:
        return dict(state='INSPECT',experiment_id=origin['experiment_id'],reason='main_joint_not_completed')
    body = result['result']
    if latest['result'].get('parent_result') != result['record_id'] or body.get('backtests') != 7:
        raise ValueError('main_joint_result_decision_binding')
    saved = S.load(folder/'RESULT.json')
    if (saved.pop('record_id',None) != result['record_id'] or saved != {
            k:v for k,v in body.items() if k not in ('attempt_id','registration_id')}
            or S.load(folder/'DECISION.json') != latest):
        raise ValueError('main_joint_result_original_changed')
    if body.get('engine') != protocol['engine'] or protocol['engine']['freqtrade'] != economic['engine']:
        raise ValueError('main_joint_engine_changed')
    stages = [('main',economic['timerange']),('cost2x',economic['timerange'])]+[
        ('wf'+str(i),f['validation_interval']) for i,f in enumerate(folds,1)]
    if len(body['runs']) != len(stages):raise ValueError('main_joint_incomplete_stages')
    for run,(tag,interval) in zip(body['runs'],stages):
        stage = folder/'stages'/tag
        summary = json.loads(pinned(stage/'SUMMARY.json',run['summary']))
        request, receipt = S.load(stage/'REQUEST.json'), S.load(stage/(tag+'.execution.json'))
        binding, args = request['binding'], request['argv']
        if bool(protocol.get('observe_backtest')) != ('backtest_observation' in binding):
            raise ValueError('main_joint_observer_contract_changed')
        if protocol.get('observe_backtest'):
            name = 'producer/backtest_observation.py'
            expected_observer = dict(path=str(folder/'frozen/backtest_observation.py'),**protocol['source_files'][name])
            if 'observation_codec' in protocol:
                expected_observer['codec'] = protocol['observation_codec']
            pinned(folder/'frozen/backtest_observation.py',protocol['source_files'][name])
            if (binding['backtest_observation'] != expected_observer
                    or summary['runner'].get('execution_argv') != [protocol['engine']['executable']]+
                        Core.observation_command(args,str(stage),binding)):
                raise ValueError('main_joint_observer_invocation_changed')
        if (run['tag'] != tag or run['interval'] != interval or summary['engine_success'] is not True
                or {k:v for k,v in run.items() if k not in ('tag','interval','summary')} != summary
                or request['stage'] != str(stage) or request['tag'] != tag
                or request['strategy_class'] != protocol['strategy_class']
                or binding['registration_record_id'] != origin['record_id']
                or binding['attempt_id'] != body['attempt_id'] or binding['stage_tag'] != tag
                or binding['input_version'] != readback['input_version']
                or binding['data_sha256'] != economic['data_sha256']
                or binding['strategy_sha256'] != protocol['recipe_files']['STRATEGY.py']['sha256']
                or binding['config_sha256'] != request['execution_config_sha256']
                or binding['recipe_sha256'] != protocol['recipe_files']['recipe.py']['sha256']
                or binding['source_commit'] != protocol['source_commit']
                or binding['evaluation_sha256'] != S.digest(dict(configuration=cfg,folds=folds))):
            raise ValueError('main_joint_stage_binding')
        for option,value in (('--config',str(stage/'config.json')),('--datadir',readback['data_root']),
                ('--backtest-directory',str(stage/'user_data/backtest_results'))):
            if args.count(option)!=1 or args[args.index(option)+1]!=value:
                raise ValueError('main_joint_stage_location_changed')
        invocation = dict(argv=args,python=protocol['engine']['executable'],input_binding=binding)
        if (receipt.get('status') != 'EXITED' or receipt.get('binding') != S.digest(invocation)
                or receipt.get('result') != summary['runner'] or summary['runner']['exit_code'] != 0
                or summary['runner']['argv'] != ' '.join(args)
                or summary['runner']['timed_out'] or summary['runner']['resource_stop']):
            raise ValueError('main_joint_stage_exit_original')
        actual_config = S.load(stage/'config.json')
        expected_config = dict(economic['execution_config'],fee=economic['execution_config']['fee']*(2 if tag=='cost2x' else 1))
        if R.execution_config(actual_config) != expected_config:
            raise ValueError('main_joint_stage_economics_changed')
        parsed, evidence = Node.exact_backtest_metrics(summary['runner']['artifacts'],dict(
            argv=args,input_binding=binding,execution_config_sha256=request['execution_config_sha256']))
        if (parsed != summary['metrics'] or evidence != summary['evidence']
                or evidence['timerange'] != interval):
            raise ValueError('main_joint_exact_zip_changed')
    return dict(state='COMPLETED',experiment_id=origin['experiment_id'],
        registration_id=origin['record_id'],result_id=result['record_id'],decision_id=latest['record_id'])


def _joint_main_chain(journal, name, S):
    """Keep one selected chain's origin/latest/result, not its full history."""
    import re
    entry = dict(origin=None,latest=None,result=None)
    with journal.open('rb') as stream:
        while raw := stream.readline(S.MAX_STATE+1):
            if len(raw)>S.MAX_STATE or not raw.endswith(b'\n'):
                raise ValueError('main_joint_journal_bound_or_tail')
            identity = re.search(br'"experiment_id"\s*:\s*"([^"\\]*)"',raw)
            if not identity or identity.group(1) != name.encode():continue
            row = json.loads(raw);previous = entry['latest']
            if (row.get('experiment_id') != name
                    or digest({k:v for k,v in row.items() if k!='record_id'}) != row.get('record_id')
                    or row.get('correction_of') != (previous['record_id'] if previous else None)
                    or row.get('classification') != ('FREQAI_EXPERIMENT_CORRECTION' if previous else 'FREQAI_EXPERIMENT')):
                raise ValueError('main_joint_journal_chain')
            if previous is None:entry['origin']=row
            entry['latest']=row
            if row['result'].get('state')=='RESULT':entry['result']=row
    return entry


def completed_joint_main_trial(root, plan):
    """Read-only joint seven-stage lookup under caller's existing Core lock.

    Stream exact question metadata, then one matching chain at a time. Pending
    or bad originals affect only this candidate and never become a retest.
    """
    import re
    import zipfile
    import supply_core as S
    cfg = plan.get('research_configuration',{}).get('value',{})
    if (not cfg.get('execution_pairs') or len(cfg.get('coordinates',[]))!=1
            or len(plan['identity']['rule']['folds'])!=5):
        return None
    question = plan['research_question_sha256']
    select = re.compile(br'"question_key"\s*:\s*"'+question.encode()+br'"')
    journal = Path(root)/'records/qfthin_research.jsonl'
    inspect = None
    try:
        with journal.open('rb') as stream:
            while raw := stream.readline(S.MAX_STATE+1):
                if len(raw)>S.MAX_STATE or not raw.endswith(b'\n'):
                    raise ValueError('main_joint_journal_bound_or_tail')
                if not select.search(raw):continue
                origin = json.loads(raw);body = origin.get('result',{})
                if (origin.get('classification')!='FREQAI_EXPERIMENT' or body.get('state')!='READY'
                        or body.get('question_key')!=question or 'preregister' not in body):continue
                name = origin['experiment_id']
                try:
                    if not re.fullmatch(r'[A-Za-z0-9_-]{1,160}',name):raise ValueError('main_joint_identity')
                    proof = _joint_main_proof(Path(root),_joint_main_chain(journal,name,S),plan)
                except (ValueError,OSError,KeyError,IndexError,TypeError,AttributeError,zipfile.BadZipFile) as error:
                    proof = dict(state='INSPECT',experiment_id=name,reason=str(error)[:256])
                if proof and proof['state']=='COMPLETED':return proof
                if proof:inspect=proof
    except (ValueError,OSError,KeyError,TypeError,AttributeError) as error:
        return dict(state='INSPECT',reason=str(error)[:256])
    return inspect


def _joint_once_inputs(root, study, source):
    """R386 frozen contract, parameterized without consulting native mutable state."""
    import re
    import sys
    import continuing_plan as C
    import historical_research_v1 as H
    import input_versions as I
    import research_item as Core
    import supply_core as S
    import throughput as T
    from producer import node_runtime_v1 as Node, runtime_context_v1 as R, public_market_proxy_v1 as Public

    def pinned(base, name, expected):
        path = base / name
        if (Path(name).is_absolute() or '..' in Path(name).parts or path.resolve() != path
                or not path.is_file() or path.stat().st_size != expected['bytes']
                or S.file_hash(path) != expected['sha256']):
            raise ValueError('joint_once_pin_changed:'+name)
        return path

    raw = (study/'PREREGISTER.json').read_bytes()
    if len(raw) > S.MAX_STATE:raise ValueError('joint_once_protocol_bound')
    plan = json.loads(raw)
    if (not re.fullmatch(r'[A-Za-z0-9_-]{1,160}',plan['experiment_id'])
            or plan['state'] != 'PREREGISTERED_NOT_EXECUTED'
            or not re.fullmatch('[0-9a-f]{40}',plan['source_commit']) or not sys.dont_write_bytecode
            or set(plan['recipe_files']) != {'recipe.py','STRATEGY.py'}):
        raise ValueError('joint_once_frozen_protocol')
    for base, entries in ((study,plan['recipe_files']),(source,plan['source_files'])):
        for name, expected in entries.items():pinned(base,name,expected)
    for module in (sys.modules[__name__],C,H,I,Core,S,T,Node,R,Public):
        name = Path(module.__file__).resolve().relative_to(source).as_posix()
        pinned(source,name,plan['source_files'][name])
    if 'observe_backtest' in plan:
        if plan['observe_backtest'] is not True:raise ValueError('joint_once_observer_contract')
        name = 'producer/backtest_observation.py'
        pinned(source,name,plan['source_files'][name])
    if 'observation_codec' in plan and (plan.get('observe_backtest') is not True or plan['observation_codec'] != 'gzip'):
        raise ValueError('joint_once_observation_codec')
    readback = json.loads(pinned(study,'INPUT_READBACK.json',plan['input_readback']).read_bytes())
    cfg = C.research_configuration(plan['research_configuration'])
    if (cfg != readback['candidate_configuration'] or len(cfg['coordinates']) != 1
            or not cfg.get('execution_pairs') or cfg['criteria']['walk_forward_folds'] != 5):
        raise ValueError('joint_once_single_joint_seven_stages')
    folds = C.research_folds(cfg)
    config, version, economic = readback['config'], readback['input_version'], plan['economic']
    data = root/'state/native_input_versions'/version
    if (not re.fullmatch('[0-9a-f]{64}',version) or readback['native_published'] is not False
            or readback['data_root'] != str(data) or config['datadir'] != str(data)
            or folds != readback['research_folds']
            or plan['base_config_pin'] != dict(bytes=len(S.canonical(config)+b'\n'),
                sha256=S.digest(S.canonical(config)+b'\n'))):
        raise ValueError('joint_once_input_binding')
    names = {p.replace('/','_').replace(':','_')+'-1h-'+kind+'.json'
             for p in cfg['pairs'] for kind in ('futures','mark','funding_rate')}
    if len(readback['files']) != len(names) or {Path(p['path']).name for p in readback['files']} != names:
        raise ValueError('joint_once_input_coverage')
    data_pins = {}
    for entry in readback['files']:
        name = Path(entry['path']).name
        if entry['path'] != str(data/'futures'/name):raise ValueError('joint_once_data_path')
        pinned(data/'futures',name,{k:entry[k] for k in ('bytes','sha256')})
        data_pins[name] = entry['sha256']
    context = I.resolve(root,{'input_version':version})
    I.validate_data_batch(data/'futures',context['manifest'])
    execution_config = R.execution_config(config)
    expected_capital = dict(dry_run_wallet=500,available_capital=500,stake_amount=20)
    if 'evaluation_capital' in plan:
        if (plan['evaluation_capital'] != 'ALL_COMMITTED_BACKTEST_CONFIG'
                or plan.get('observe_backtest') is not True):
            raise ValueError('joint_once_evaluation_capital_scope')
        # R.execution_config checks finite positive numeric values. The
        # frozen configuration and existing economic identity carry the amounts.
        expected_capital = {k:config[k] for k in expected_capital}
        if (config['dry_run_wallet'] != config['available_capital']
                or config['stake_amount'] > config['dry_run_wallet']):
            raise ValueError('joint_once_evaluation_capital_binding')
    if (context['manifest']['identity']['timerange'] != cfg['training_interval']
            or context['manifest']['identity']['preheat_days']*24 != cfg['preheat_hours']
            or context['data_sha256'] != data_pins or economic['data_sha256'] != data_pins
            or execution_config != economic['execution_config']
            or config['exchange']['pair_whitelist'] != cfg['execution_pairs']
            or config['fee'] != cfg['fee_per_side'] or config['dry_run'] is not True
            or any(config[k] != v for k,v in dict(expected_capital,
                max_open_trades=-1,trading_mode='futures',margin_mode='isolated').items())
            or economic['timerange'] != cfg['training_interval'] or economic['engine'] != '2026.10'
            or economic['engine_manifest_digest'] != Node.LOCAL_EXECUTION_ID):
        raise ValueError('joint_once_economic_input')
    row = cfg['coordinates'][0]
    if not re.fullmatch(r'QFThin[A-Za-z0-9_]{1,40}',plan['strategy_class']):raise ValueError('joint_once_class')
    spec = dict(param_id=row[1],ema_fast=row[2],ema_slow=row[3],minimal_roi=row[4],stoploss=row[5])
    rendered = C.research_strategy(spec,plan['strategy_class'][len('QFThin'):],cfg)
    mechanism = H.mechanism_semantic_hash(C.research_strategy(spec,'FrozenIdentity',
        dict(cfg,omit_unused_breakout_atr=False)) if cfg.get('omit_unused_breakout_atr') else rendered)
    if ((study/'STRATEGY.py').read_bytes() != rendered.encode()
            or mechanism != plan['mechanism_semantic_sha256']
            or S.digest(dict(economic,pair=cfg['execution_pairs'][0],mechanism_semantic_sha256=mechanism))
                != plan['research_question_sha256'] or R.engine_metadata() != plan['engine']):
        raise ValueError('joint_once_mechanism_or_engine')
    refs = readback['public_source']
    cache_dir = Path(readback.get('public_cache_dir','/qf-source/runtime/public-cache')).resolve()
    for base,name,key in ((root,'freeze/public_egress.json','/qf/runtime/freeze/public_egress.json'),
            (cache_dir,'ledger.json','/qf/runtime/public-cache/ledger.json'),
            (cache_dir,'exchangeInfo.json','/qf/runtime/public-cache/exchangeInfo.json')):
        pinned(base,name,refs[key])
    cache = Public.FrozenPublicCache(cache_dir,root/'freeze/public_egress.json',
        ledger_sha256=refs['/qf/runtime/public-cache/ledger.json']['sha256'],
        freeze_sha256=refs['/qf/runtime/freeze/public_egress.json']['sha256'])
    if cache.sha256 != economic['public_market_metadata_sha256']:raise ValueError('joint_once_public_cache')
    payload = {name:(study/name).read_bytes() for name in ('INPUT_READBACK.json','STRATEGY.py','recipe.py')}
    for name, data_raw in payload.items():
        if dict(bytes=len(data_raw),sha256=S.digest(data_raw)) != (plan['input_readback'] if name=='INPUT_READBACK.json'
                else plan['recipe_files'][name]):raise ValueError('joint_once_frozen_payload_changed')
    return plan, raw, readback, cache, dict(payload,**{'PREREGISTER.json':raw})


def _joint_once_loopback():
    import socket
    if (sorted(p.name for p in Path('/sys/class/net').iterdir()) != ['lo']
            or {r[4][0] for r in socket.getaddrinfo('qf-public-egress',8080,type=socket.SOCK_STREAM)} != {'127.0.0.1'}):
        raise ValueError('joint_once_loopback_only')


def run_registered_joint_once(root, study, source):
    """One records-only R386-shaped study; no native selection or implicit retry.

    Call in the existing isolated no-key, loopback-only finite process with -B.
    Main supplies four frozen files and the existing source/input pins. The
    only persistent writes are records/EID, the F journal and original locks.
    """
    import os
    import re
    import sys
    import threading
    import zipfile
    import research_item as Core
    import supply_core as S
    import throughput as T
    from producer import node_runtime_v1 as Node, runtime_context_v1 as R, public_market_proxy_v1 as Public
    root, study, source = (Path(p).resolve() for p in (root,study,source))
    raw = (study/'PREREGISTER.json').read_bytes()
    if len(raw)>S.MAX_STATE:raise ValueError('joint_once_protocol_bound')
    plan = json.loads(raw)
    eid, question = plan['experiment_id'], plan['research_question_sha256']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,160}',eid) or not re.fullmatch('[0-9a-f]{64}',question):
        raise ValueError('joint_once_identity')
    folder = R.C._safe(root,'records/'+eid)
    with S.lock(root/'state/.core-research.lock',wait=False):
        journal = root/'records/qfthin_research.jsonl'
        with S.lock(root/'state/.core-write.lock',wait=False):
            entry = _joint_main_chain(journal,eid,S) if journal.exists() else dict(origin=None,latest=None)
            if entry['origin']:
                if (entry['latest']['result'].get('state')=='DECIDED' and entry['result']
                        and entry['origin']['result'].get('preregister')==dict(bytes=len(raw),sha256=S.digest(raw))):
                    cfg = plan['research_configuration']
                    frozen = dict(identity=dict(plan['economic'],pair=cfg['execution_pairs'][0],
                        mechanism_semantic_sha256=plan['mechanism_semantic_sha256'],rule={'folds':R.C.research_folds(cfg)}),
                        research_configuration={'value':cfg},research_question_sha256=question)
                    try:proof = _joint_main_proof(root,entry,frozen)
                    except (ValueError,OSError,KeyError,TypeError,IndexError,zipfile.BadZipFile):proof = None
                    if proof and proof['state']=='COMPLETED':
                        return dict(proof,state='COMPLETED_REUSED_NO_EXECUTION',new_backtests=0)
                return dict(state='INSPECT_EXISTING_NO_EXECUTION',experiment_id=eid,new_backtests=0)
            if folder.exists():
                return dict(state='INSPECT_EXISTING_NO_EXECUTION',experiment_id=eid,new_backtests=0)
            if journal.exists():
                with journal.open('rb') as stream:
                    while line := stream.readline(S.MAX_STATE+1):
                        if len(line)>S.MAX_STATE or not line.endswith(b'\n'):raise ValueError('joint_once_journal_tail')
                        if re.search(br'"(?:question_key|research_question_sha256)"\s*:\s*"'+question.encode()+br'"',line):
                            return dict(state='INSPECT_SAME_QUESTION_NO_EXECUTION',new_backtests=0)
        plan, raw, readback, cache, payload = _joint_once_inputs(root,study,source)
        _joint_once_loopback()
        guard = R.execution_guard(root)
        if not guard['ok']:return dict(state='WAIT_RESOURCE_NO_EXECUTION',guard=guard,new_backtests=0)
        def store(path, value, binary=False):
            with S.snapshot_writes(root):S.exclusive(path,value if binary else S.canonical(value)+b'\n')
        for name in ('PREREGISTER.json','INPUT_READBACK.json','STRATEGY.py','recipe.py'):
            store(folder/'frozen'/name,payload[name],True)
        if plan.get('observe_backtest'):
            store(folder/'frozen/backtest_observation.py',(source/'producer/backtest_observation.py').read_bytes(),True)
        latest = append_trial(root,eid,dict(state='READY',question=plan['question'],question_key=question,
            preregister=dict(bytes=len(raw),sha256=S.digest(raw)),input_version=readback['input_version'],
            data_sha256=plan['economic']['data_sha256'],planned_backtests=7,fits=0,
            scientific_questions=1,prescreen=plan['prescreen'],registeredUTC=S.now(),production_adoption=False))
        registration = latest['record_id']
        attempt = S.digest(dict(experiment_id=eid,registration_id=registration,preregister=latest['result']['preregister']))
        def append(value):
            nonlocal latest
            latest = append_trial(root,eid,dict(value,attempt_id=attempt,registration_id=registration),
                                  correction_of=latest['record_id'])
            return latest
        def finish(value, failed=False):
            row = append(dict(value,state='FAILED' if failed else 'RESULT',completedUTC=S.now()))
            store(folder/('FAILURE.json' if failed else 'RESULT.json'),dict(value,state=row['result']['state'],
                completedUTC=row['result']['completedUTC'],record_id=row['record_id']))
            decision = append(dict(state='DECIDED',atUTC=S.now(),parent_result=row['record_id'],
                decision='NO_CHANGE_RECORDED_FAILURE' if failed else 'NO_CHANGE_SEVEN_STAGE_DEVELOPMENT',
                production_adoption=False,independent_successes=0,no_automatic_next_trial=True))
            store(folder/'DECISION.json',decision)
            return dict(state='FAILED_AND_DECIDED' if failed else 'RESULT_AND_DECISION_PERSISTED',
                        result_id=row['record_id'],decision_id=decision['record_id'])
        append(dict(state='RUNNING',phase='BEFORE_FIRST_STAGE',startedUTC=S.now()))
        server = Public.Server(('127.0.0.1',8080),cache)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        runs = []
        cfg = plan['research_configuration']
        folds = R.C.research_folds(cfg)
        stages = [('main',cfg['training_interval']),('cost2x',cfg['training_interval'])]+[
            ('wf'+str(i),f['validation_interval']) for i,f in enumerate(folds,1)]
        try:
            for tag, interval in stages:
                guard = R.execution_guard(root)
                if not guard['ok']:
                    append(dict(state='RUNNING',phase='WAIT_RESOURCE',stage=tag,guard=guard))
                    return dict(state='WAIT_RESOURCE_NO_NEW_CHILD',new_backtests=len(runs))
                stage = folder/'stages'/tag
                threads = T.child_environment(root,admission=guard)
                config = Node.local_backtest_config(dict(config=readback['config']),cost2x=tag=='cost2x')
                config.update(strategy_path=str(stage/'strategies'),user_data_dir=str(stage/'user_data'),
                              db_url='sqlite:///'+str(stage/'research.sqlite'))
                with S.snapshot_writes(root):
                    (stage/'user_data/backtest_results').mkdir(parents=True,exist_ok=False)
                    S.exclusive(stage/'strategies/STRATEGY.py',payload['STRATEGY.py'])
                    S.exclusive(stage/'config.json',S.canonical(config)+b'\n')
                binding = dict(experiment_id=eid,registration_record_id=registration,attempt_id=attempt,stage_tag=tag,
                    input_version=readback['input_version'],data_sha256=plan['economic']['data_sha256'],
                    strategy_sha256=plan['recipe_files']['STRATEGY.py']['sha256'],config_sha256=S.file_hash(stage/'config.json'),
                    recipe_sha256=plan['recipe_files']['recipe.py']['sha256'],source_commit=plan['source_commit'],
                    evaluation_sha256=S.digest(dict(configuration=cfg,folds=folds)))
                if plan.get('observe_backtest'):
                    name = 'producer/backtest_observation.py'
                    binding['backtest_observation'] = dict(path=str(folder/'frozen/backtest_observation.py'),**plan['source_files'][name])
                    if 'observation_codec' in plan:
                        binding['backtest_observation']['codec'] = plan['observation_codec']
                args = ['-m','freqtrade','backtesting','--config',str(stage/'config.json'),'--datadir',readback['data_root'],
                    '--data-format-ohlcv','json','--userdir',str(stage/'user_data'),'--strategy-path',str(stage/'strategies'),
                    '--strategy',plan['strategy_class'],'--timeframe','1h','--timerange',interval,'--cache','none',
                    '--export','trades','--backtest-directory',str(stage/'user_data/backtest_results')]
                request = dict(root=str(root),stage=str(stage),tag=tag,argv=args,binding=binding,
                    strategy_class=plan['strategy_class'],execution_config_sha256=binding['config_sha256'])
                store(stage/'REQUEST.json',request)
                append(dict(state='RUNNING',phase='STAGE_START_INTENT',stage=tag,guard=guard,threads=threads))
                prior = {k:(hasattr(Core,k),getattr(Core,k,None)) for k in ('ROOT','PY','INPUT_BINDING')}
                environment = {k:os.environ.get(k) for k in threads}
                try:
                    if Core.HISTORICAL_JOB is not None:raise ValueError('joint_once_not_historical_job')
                    Core.ROOT,Core.PY,Core.INPUT_BINDING = str(stage),sys.executable,binding
                    os.environ.update(threads)
                    with S.snapshot_writes(root):runner = Core.run_freqtrade(args,tag,str(stage))
                except Exception as error:
                    append(dict(state='RUNNING',phase='INSPECT_UNKNOWN',stage=tag,error=str(error)[:256]))
                    return dict(state='INSPECT_UNKNOWN_NO_REPLAY',new_backtests=len(runs))
                finally:
                    for key,(existed,value) in prior.items():
                        if existed:setattr(Core,key,value)
                        else:delattr(Core,key)
                    for key,value in environment.items():
                        if value is None:os.environ.pop(key,None)
                        else:os.environ[key]=value
                receipt = S.load(stage/(tag+'.execution.json'),{})
                if (plan.get('observe_backtest') and runner.get('execution_argv') !=
                        [sys.executable]+Core.observation_command(args,str(stage),binding)):
                    return finish(dict(stage=tag,reason='OBSERVED_INVOCATION_MISMATCH',backtests=len(runs)+1,fits=0),True)
                if (receipt.get('status')!='EXITED' or receipt.get('binding')!=S.digest(dict(argv=args,
                        python=sys.executable,input_binding=binding)) or receipt.get('result')!=runner
                        or runner['argv']!=' '.join(args)):
                    append(dict(state='RUNNING',phase='INSPECT_CHECKPOINT',stage=tag))
                    return dict(state='INSPECT_UNKNOWN_NO_REPLAY',new_backtests=len(runs))
                if runner['exit_code'] or runner['timed_out'] or runner['resource_stop']:
                    return finish(dict(stage=tag,reason='FAILED_BACKTEST',runner=runner,backtests=len(runs)+1,fits=0),True)
                try:
                    metrics,evidence = Node.exact_backtest_metrics(runner['artifacts'],dict(argv=args,
                        input_binding=binding,execution_config_sha256=binding['config_sha256']))
                except (ValueError,OSError,KeyError,zipfile.BadZipFile) as error:
                    return finish(dict(stage=tag,reason='INVALID_EXACT_ZIP',error=str(error)[:256],
                                       backtests=len(runs)+1,fits=0),True)
                summary = dict(runner=runner,engine_success=True,metrics=metrics,evidence=evidence)
                store(stage/'SUMMARY.json',summary)
                runs.append(dict(tag=tag,interval=interval,summary=dict(bytes=len(S.canonical(summary)+b'\n'),
                    sha256=S.file_hash(stage/'SUMMARY.json')),**summary))
                append(dict(state='RUNNING',phase='STAGE_EXITED',stage=tag,completed_backtests=len(runs)))
            return finish(dict(engine=plan['engine'],runs=runs,backtests=7,fits=0,scientific_questions=1,
                independent_successes=0,data_use='SEEN_DEVELOPMENT_JOINT_BUDGET_DIAGNOSTIC',
                candidate_sample_adequate=all(r['metrics']['trades']>=cfg['criteria']['minimum_trades'] for r in runs),
                candidate_cost2x_positive=runs[1]['metrics']['Absolute profit']>0,
                candidate_positive_folds=sum(r['metrics']['Absolute profit']>0 for r in runs[2:]),
                lookahead='NOT_EXECUTED',recursive='NOT_EXECUTED',actual_cash='NOT_MEASURED',
                economic_qualification='NOT_EVALUATED',production_adoption=False,new_native_autonomy=False))
        finally:
            server.shutdown();server.server_close();thread.join(timeout=3)


OFFLINE_BATCH_KIND = "OFFLINE_EVALUATE_BATCH_V1"
NR_ROUND_DIAGNOSTIC = 'NR_ROUND_COST_DIAGNOSTIC_V1'
NR_SIGNAL_RECHECK = 'NR_SIGNAL_RECHECK_V1'
NR_RECHECK_ACTION = 'RECHECK_ORIGINAL_SIGNAL'


def _offline_spec_key(spec):
    """One cached evaluation identity, independent of its name or file location."""
    if type(spec)is dict and spec.get('backend')==NR_ROUND_DIAGNOSTIC:
        import re
        import consume_feedback as feedback
        required={'backend','hypothesis','data_use','source_sha256','as_of','ready_at','parent_feedback'}
        recheck = {}
        if 'recheck_of' in spec:
            required.add('recheck_of')
            if type(spec['recheck_of']) is not str or not re.fullmatch('[0-9a-f]{64}', spec['recheck_of']):
                raise ValueError('nr_recheck_parent_id')
            recheck['recheck_of'] = spec['recheck_of']
        parent=spec.get('parent_feedback')
        if (set(spec)!=required or spec['data_use']!='OBSERVED_EXECUTION_DIAGNOSTIC'
                or type(spec['hypothesis'])is not str or not 0<len(spec['hypothesis'])<=4096
                or not re.fullmatch('[0-9a-f]{64}',str(spec['source_sha256']))
                or type(parent)is not dict or parent.get('kind') not in ('NR_CONDITIONAL_DIAGNOSTIC_V1',feedback.NR_JOINT_DIAGNOSTIC)
                or (recheck and parent['kind']==feedback.NR_JOINT_DIAGNOSTIC)
                or any(not re.fullmatch('[0-9a-f]{64}',str(parent.get(k)))
                    for k in ('round_identity','decision_sha256','payload_sha256','replay_rule_sha256'))):
            raise ValueError('nr_diagnostic_spec')
        clocks=[datetime.fromisoformat(spec[k].replace('Z','+00:00'))for k in ('as_of','ready_at')]
        if any(t.tzinfo is None for t in clocks)or clocks[0]>clocks[1]:
            raise ValueError('nr_diagnostic_clock')
        return digest(dict(kind=NR_ROUND_DIAGNOSTIC,parent_feedback=parent,**recheck))
    if type(spec) is dict and spec.get('backend') == 'PAIRED_COST_BACKTEST':
        from producer.paired_backtest import recipe_key
        return recipe_key(spec)
    if type(spec) is dict and spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST'):
        from producer.freqai_historical_run import recipe_key
        return recipe_key(spec)
    import re
    required = {"hypothesis", "data_use", "source_sha256", "pair", "selected", "as_of", "ready_at", "inputs"}
    if (type(spec) is not dict or set(spec) != required or spec["data_use"] != "SEEN_DEVELOPMENT"
            or type(spec["hypothesis"]) is not str or not 0 < len(spec["hypothesis"]) <= 4096
            or not re.fullmatch(r"[A-Z0-9]{1,30}/USDT:USDT", str(spec["pair"]))
            or not re.fullmatch(r"[0-9a-f]{64}", str(spec["source_sha256"]))):
        raise ValueError("offline_evaluation_spec")
    selected = horizons({"qf_freqai": {"horizons": spec["selected"]}})
    clocks = [datetime.fromisoformat(spec[k].replace("Z", "+00:00")) for k in ("as_of", "ready_at")]
    if any(t.tzinfo is None for t in clocks) or clocks[0] > clocks[1]:
        raise ValueError("offline_evaluation_clock")
    inputs = spec["inputs"]
    if type(inputs) is not dict or not {"predictions", "candles"} <= set(inputs) <= {"predictions", "candles", "costs"}:
        raise ValueError("offline_evaluation_inputs")
    for role, pin in inputs.items():
        if (type(pin) is not dict or set(pin) != {"path", "bytes", "sha256"}
                or type(pin["path"]) is not str or not Path(pin["path"]).is_absolute()
                or Path(pin["path"]).suffix not in ((".json",) if role == "costs" else (".json", ".feather"))
                or type(pin["bytes"]) is not int or not 0 < pin["bytes"] <= 64 * 1024 * 1024
                or not re.fullmatch(r"[0-9a-f]{64}", str(pin["sha256"]))):
            raise ValueError("offline_input_pin")
    return digest(dict(kind=OFFLINE_BATCH_KIND, source_sha256=spec["source_sha256"], pair=spec["pair"], selected=sorted(selected),
        as_of=clocks[0].astimezone(timezone.utc).isoformat(),
        inputs={k:{n:v for n,v in p.items() if n != "path"} for k,p in inputs.items()}))


def _offline_record_digest_valid(row):
    return row.get("record_id") == digest({k: v for k, v in row.items() if k != "record_id"})


def _offline_claimed_recipe(row, keys):
    body = row.get("result")
    if (row.get("classification") != "FREQAI_EXPERIMENT_CORRECTION"
            or type(body) is not dict or body.get("kind") != OFFLINE_BATCH_KIND):
        return None
    key = body.get("recipe_key")
    if type(key) is str and key in keys and _offline_record_digest_valid(row):
        return key
    return None


def _offline_record_matches_recipe(row, spec, key):
    # A previously claimed recipe remains known after its plan is no longer readable.
    if _offline_claimed_recipe(row, (key,)) is not None:
        return True
    body = row.get("result")
    previous = body.get("spec") if type(body) is dict else None
    if type(previous) is not dict or previous.get("backend") != spec.get("backend"):
        return False
    return _offline_registration_key(row, replacement_plan=spec.get("inputs", {}).get("plan")) == key


def _offline_registration_key(row, *, replacement_plan=None):
    body = row.get("result")
    if (row.get("classification") != "FREQAI_EXPERIMENT"
            or type(body) is not dict or body.get("kind") != OFFLINE_BATCH_KIND):
        return None
    if not _offline_record_digest_valid(row):
        raise ValueError("offline_registration_digest")
    if body.get("state") != "READY" or set(body) != {"kind", "state", "spec"}:
        raise ValueError("offline_registration_state")
    spec = body["spec"]
    if replacement_plan is not None:
        original = spec.get("inputs", {}).get("plan")
        if (type(original) is dict and set(original) == {"path", "bytes", "sha256"}
                and all(original[k] == replacement_plan[k] for k in ("bytes", "sha256"))):
            # Validate the old specification using the same frozen plan bytes.
            # The original pin and missing path remain unchanged in the journal.
            spec = dict(spec, inputs=dict(spec["inputs"], plan=replacement_plan))
    return _offline_spec_key(spec)


def _offline_records(root, experiment_ids, *, journal_rows=None, duplicate_rows=None, selection_only=False):
    if journal_rows is None:
        journal_rows = _core_supply(root).journal_rows
    path = Path(root) / "records/qfthin_research.jsonl"
    records = {}
    recorded_recipes = {}
    if not path.exists():
        raise ValueError("offline_experiment_not_registered")
    transitions = {"READY": {"RUNNING"}, "RUNNING": {"RESULT", "FAILED"}, "RESULT": {"DECIDED"}}
    for row in journal_rows(path):
        name = row.get("experiment_id")
        if name not in experiment_ids:
            continue
        previous = records.get(name)
        body = row["result"]
        if (digest({k:v for k,v in row.items() if k != "record_id"}) != row["record_id"]
                or type(body) is not dict or body.get("kind") != OFFLINE_BATCH_KIND
                or row.get("correction_of") != (previous["latest"]["record_id"] if previous else None)
                or row["classification"] != ("FREQAI_EXPERIMENT_CORRECTION" if previous else "FREQAI_EXPERIMENT")):
            raise ValueError("offline_journal_chain")
        if previous is None:
            if body.get("state") != "READY" or set(body) != {"kind", "state", "spec"}:
                raise ValueError("offline_registration_state")
            records[name] = dict(origin=row, latest=row, result=None)
        else:
            recorded = recorded_recipes.setdefault(name, body.get("recipe_key"))
            if (body.get("state") not in transitions.get(previous["latest"]["result"]["state"], set())
                    or body.get("registration_record_id") != previous["origin"]["record_id"]
                    or body.get("recipe_key") != recorded):
                raise ValueError("offline_journal_transition")
            previous["latest"] = row
            if body["state"] == "RESULT":
                previous["result"] = row
            if body["state"] == "DECIDED" and body.get("result_record_id") != previous["result"]["record_id"]:
                raise ValueError("offline_decision_result")
    if set(records) != set(experiment_ids):
        raise ValueError("offline_experiment_not_registered")
    # Read the pinned recipe once for each requested chain, after all its
    # transitions have agreed on the recorded identity.
    keys = {}
    for name, record in records.items():
        key = _offline_spec_key(record["origin"]["result"]["spec"])
        if name in recorded_recipes and key != recorded_recipes[name]:
            raise ValueError("offline_journal_transition")
        keys[key] = name
    isolated = dict(count=0, examples=[])
    if selection_only and all(v["latest"]["result"]["state"] in ("DECIDED", "FAILED") for v in records.values()):
        # The verified terminal chains offer no work to select. Active pages
        # and parent-decision checks still compare against the whole journal.
        return records, isolated
    # Scan all registrations, retaining only the at-most-eight requested keys.
    if len(keys) != len(records):
        raise ValueError("offline_duplicate_recipe")
    seen_keys = set()

    def note(name, error):
        isolated["count"] += 1
        if len(isolated["examples"]) < 3:
            isolated["examples"].append(dict(experiment_id=name, error=str(error)[:256]))

    for row in (duplicate_rows or journal_rows)(path):
        name = row.get("experiment_id")
        claimed = _offline_claimed_recipe(row, keys)
        if claimed is not None and name != keys[claimed]:
            raise ValueError("offline_recipe_already_registered")
        try:
            key = _offline_registration_key(row)
        except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
            note(name, error)
            continue
        if key not in keys:
            continue
        owner = keys[key]
        if name == owner:
            seen_keys.add(key)
            continue
        # Only recover the first registration's terminal read. A later row
        # of any shape on the alias means the claim outcome still needs inspection.
        if (key not in seen_keys or records[owner]["latest"]["result"]["state"] not in ("FAILED", "DECIDED")
                or sum(item.get("experiment_id") == name for item in journal_rows(path)) != 1):
            raise ValueError("offline_recipe_already_registered")
        note(name, "offline_unclaimed_recipe_alias")
    return records, isolated


def _offline_evaluate(spec, *, root=None, experiment_id=None):
    """The existing evaluator, with hash-bound JSON/Feather only; never pickle/code."""
    if spec.get('backend')==NR_ROUND_DIAGNOSTIC:
        return _nr_round_diagnostic(root,spec)
    if spec.get('backend') == 'PAIRED_COST_BACKTEST':
        from producer.paired_backtest import execute
        return execute(root, experiment_id, spec)
    if spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST'):
        from producer.freqai_historical_run import execute
        return execute(root, experiment_id, spec)
    import io
    import pandas as pd
    loaded = {}
    for role, pin in spec["inputs"].items():
        path = Path(pin["path"])
        if path.is_symlink() or not path.is_file() or path.stat().st_size != pin["bytes"]:
            raise ValueError("offline_input_changed")
        with path.open("rb") as stream:
            raw = stream.read(pin["bytes"] + 1)
        if len(raw) != pin["bytes"] or digest(raw) != pin["sha256"]:
            raise ValueError("offline_input_changed")
        if role == "costs":
            loaded[role] = json.loads(raw)
        elif path.suffix == ".feather":
            loaded[role] = pd.read_feather(io.BytesIO(raw))
        elif role == "predictions":
            loaded[role] = pd.DataFrame(json.loads(raw))
        else:
            loaded[role] = pd.DataFrame(json.loads(raw), columns=["date", "open", "high", "low", "close", "volume"])
            loaded[role]["date"] = pd.to_datetime(loaded[role]["date"], unit="ms", utc=True)
    predictions = loaded["predictions"]
    required = {"date_pred", "qf_model_version", "qf_trained_timestamp", "qf_recorded_at", "do_predict"}
    required.update(f"&-return_{h}m" for h in spec["selected"])
    if not required <= set(predictions):
        raise ValueError("offline_prediction_columns")
    predictions["date_pred"] = pd.to_datetime(predictions["date_pred"], utc=True)
    if predictions["date_pred"].duplicated().any():
        raise ValueError("freqai_native_prediction_overlap")
    return evaluate(predictions, loaded["candles"], spec["pair"], spec["as_of"],
        mode="backtest", selected=spec["selected"], costs=loaded.get("costs"))


def _offline_decision(output):
    if output.get('scope')==NR_ROUND_DIAGNOSTIC:
        if output.get('joint_state')=='COMPARED':
            return dict(observation='JOINT_MISMATCH_COST_ATTRIBUTION',action='NO_CHANGE',joint_state='COMPARED',
                differences=output['joint_comparison']['differences'],economic_qualification='NOT_GRANTED',
                independent_successes=0,new_alpha=0,actual_costs='ORIGINAL_ROUND_ONLY',gaps=output['gaps'])
        action = NR_RECHECK_ACTION if output.get('signal_comparison') == 'INCONSISTENT' else 'NO_CHANGE'
        return dict(observation='OBSERVED_ROUND_COST_ATTRIBUTION',action=action,
            economic_qualification='NOT_GRANTED',independent_successes=0,new_alpha=0,
            joint_state='UNKNOWN',actual_costs='ORIGINAL_ROUND_ONLY',gaps=output['gaps'])
    if output.get('scope') == NR_SIGNAL_RECHECK:
        return dict(observation=output['verification'], action='NO_CHANGE',
                    economic_qualification='NOT_GRANTED', independent_successes=0,
                    new_alpha=0, joint_state='UNKNOWN', gaps=output['gaps'],
                    signal_comparison=output['signal_comparison'], signal_checks_sha256=output['signal_checks_sha256'])
    if output.get('scope') in ('NATIVE_FREQAI_COST_SCENARIO','NATIVE_RULE_COST_SCENARIO','PAIRED_SUPPLIED_PRICE_COST_SCENARIO'):
        return dict(observation=('SUPPLIED_PAIRED_SCENARIO_NOT_QUALIFICATION'
                if output['scope']=='PAIRED_SUPPLIED_PRICE_COST_SCENARIO'
                else 'HISTORICAL_ENGINE_RESULT_NOT_QUALIFICATION'),
            action='CONTINUE_NEXT_READY', economic_qualification='NOT_GRANTED',
            independent_successes=0, ranking_eligible=False,
            gaps=['FULL_EXECUTION_COSTS', 'PIT_UNIVERSE', 'QUANTITY_REEXECUTION', 'UNSEEN_CONFIRMATION'])
    targets = output["targets"].values()
    observation = ("NEEDS_EVIDENCE" if any(t["pending"] or t["missing_price"] for t in targets) else
        "DIRECTION_DIAGNOSTIC_ONLY" if any(t["model"]["calls"] for t in targets) else "NO_INFORMATION")
    return dict(observation=observation, action="CONTINUE_NEXT_READY", economic_qualification="NOT_GRANTED",
        independent_successes=0, actual_costs="ONLY_MATCHED_RECEIPTS_OTHERWISE_UNKNOWN")


def _nr_recheck_parent(root, parent):
    name = 'nr_feedback_' + digest([NR_ROUND_DIAGNOSTIC, parent['round_identity']])
    records, _ = _offline_records(root, [name])
    row = records[name]
    record = row['latest']
    value = record['result']
    if (row['origin']['result']['spec']['parent_feedback'] == parent
            and value['state'] == 'DECIDED' and value['decision']['action'] == NR_RECHECK_ACTION):
        return record
    return None


def _nr_match_template(root,parent):
    import continuing_plan as paths
    from producer import freqai_historical_run as history
    pin=parent['template']
    path=history.pinned(dict(pin,path=str(paths._safe(root,pin['path']))),limit=32000)
    return json.loads(path.read_bytes())


def _nr_match_claim_gap(root,name,spec):
    import consume_feedback as feedback
    parent=spec['parent_feedback']
    try:
        if (name=='nr_match_'+digest(parent['round_identity'])
                and parent in feedback._replay_followup_requests(root,nr_neighbor=True)
                and {k:v for k,v in spec.items() if k!='parent_feedback'}==_nr_match_template(root,parent)
                and not feedback.replay_sample_counts(root,parent['package_sha256'])['paused']):
            return None
        return 'nr_match_parent_no_longer_eligible'
    except (ValueError,OSError,KeyError,TypeError) as error:
        return str(error)[:256]


def _register_nr_match(root,parent):
    """The caller owns the original research lock for the one predeclared variation."""
    import consume_feedback as feedback
    from producer import freqai_historical_run as history
    core=_core_supply(root)
    name='nr_match_'+digest(parent['round_identity'])
    journal=root/'records/qfthin_research.jsonl'
    if journal.is_file() and any(r.get('experiment_id')==name for r in core.journal_rows(journal)):
        return None
    if feedback.replay_sample_counts(root,parent['package_sha256'])['paused']:
        return None
    spec=_nr_match_template(root,parent)
    if ('parent_feedback' in spec or spec.get('backend')!='NATIVE_FREQAI_BACKTEST'
            or spec.get('source_sha256')!=digest(Path(__file__).read_bytes())):
        raise ValueError('nr_match_frozen_spec')
    spec['parent_feedback']=parent
    key=history.recipe_key(spec)
    plan=json.loads(history.pinned(spec['inputs']['plan'],limit=500000).read_bytes())
    identity=plan['recipe_identity']
    if (identity['pair']!=parent['pair'] or identity['strategy']!='QFMinuteHistorical'
            or identity['timeframe']!='1m' or identity['timerange']!='20250101-20260101'
            or 'verification' in plan):
        raise ValueError('nr_match_single_market_plan')
    duplicate=False
    for row in core.journal_rows(journal) if journal.is_file() else ():
        outcome=row.get('result',{})
        if (row.get('classification')!='FREQAI_EXPERIMENT' or outcome.get('kind')!=OFFLINE_BATCH_KIND
                or outcome.get('state')!='READY'):continue
        try:existing=_offline_spec_key(outcome['spec'])
        except (ValueError,KeyError,OSError,TypeError):continue
        if existing==key:duplicate=True;break
    if duplicate:return None
    prior,_=_offline_records(root,[plan['prediction_cache']['experiment_id']])
    previous=next(iter(prior.values()))
    plan_pin=previous['origin']['result']['spec']['inputs']['plan']
    baseline=json.loads(history.pinned(plan_pin,limit=500000).read_bytes())['recipe_identity']
    changed={field for field in set(baseline)|set(identity) if baseline.get(field)!=identity.get(field)}
    if changed not in ({'threshold_multiple'},{'holding_mode'}):
        raise ValueError('nr_match_requires_one_historical_change')
    # Same parent RESULT, data, source, cache bytes, costs and holding
    # are checked by the existing per-market backend. This is a separate
    # seen-history question, never a replacement model for the live round.
    history._prediction_cache(root,plan,match_neighbor=True)
    history._validate_fee(plan,backend=spec['backend'])
    return append_trial(root,name,dict(kind=OFFLINE_BATCH_KIND,state='READY',spec=spec))


def register_nr_feedback_diagnostic(root, *, observations=None):
    """A cost attribution and, on proven signal disagreement, one bound recheck."""
    import consume_feedback as feedback
    core=_core_supply(root);root=Path(root)
    try:
        with core.lock(root/'state/.core-research.lock',wait=False):
            for parent in feedback._replay_followup_requests(root,nr_diagnostic=True,nr_neighbor=True):
                if parent['kind']=='NR_MATCH_RESEARCH_NEIGHBOR_V1':
                    try:
                        row=_register_nr_match(root,parent)
                        if row is not None:return row
                    except (ValueError,OSError,KeyError,TypeError,AttributeError) as error:
                        if observations is not None and len(observations)<3:
                            observations.append(dict(state='INSPECT_NR_PARENT',event_id=parent['event_id'],reason=str(error)[:256]))
                    continue
                mismatch=parent['kind']==feedback.NR_JOINT_DIAGNOSTIC
                if mismatch and feedback.replay_sample_counts(root,parent['package_sha256'])['paused']:
                    continue
                name='nr_feedback_'+digest([feedback.NR_JOINT_DIAGNOSTIC if mismatch else NR_ROUND_DIAGNOSTIC,
                                            parent['round_identity']])
                journal=root/'records/qfthin_research.jsonl'
                predecessor = None
                if journal.exists() and any(r.get('experiment_id')==name for r in core.journal_rows(journal)):
                    if mismatch or parent['signal_comparison'] != 'INCONSISTENT':
                        continue
                    name = 'nr_feedback_' + digest([NR_SIGNAL_RECHECK, parent['round_identity']])
                    if any(r.get('experiment_id') == name for r in core.journal_rows(journal)):
                        continue
                    try:
                        predecessor = _nr_recheck_parent(root, parent)
                    except (ValueError, KeyError, TypeError, AttributeError) as error:
                        if observations is not None and len(observations) < 3:
                            observations.append(dict(experiment_id=name, state='INSPECT_PARENT', reason=str(error)[:256]))
                        continue
                    if predecessor is None:
                        continue
                payload,decision=feedback.nr_diagnostic_context(root,parent)
                spec=dict(backend=NR_ROUND_DIAGNOSTIC,data_use='OBSERVED_EXECUTION_DIAGNOSTIC',
                    hypothesis='Attribute this observed round to filled price movement, paid fees and funding; no model selection or joint-PNL claim',
                    source_sha256=digest(Path(__file__).read_bytes()),as_of=payload['event']['closed_at'],
                    ready_at=decision['completed_at'],parent_feedback=parent)
                if predecessor is not None:
                    spec.update(recheck_of=predecessor['record_id'], ready_at=predecessor['result']['decided_at'],
                                hypothesis='Recompute the recorded signal disagreement from its unchanged frozen inputs')
                _offline_spec_key(spec)
                return append_trial(root,name,dict(kind=OFFLINE_BATCH_KIND,state='READY',spec=spec))
    except BlockingIOError:return None
    return None


def _nr_round_diagnostic(root,spec):
    """Exact observed fill arithmetic; missing costs never become zero or a label."""
    from decimal import Decimal
    import consume_feedback as feedback
    payload,decision=feedback.nr_diagnostic_context(root,spec['parent_feedback'])
    if (spec['as_of']!=payload['event']['closed_at']
            or datetime.fromisoformat(spec['ready_at'].replace('Z','+00:00'))
                <datetime.fromisoformat(decision['completed_at'].replace('Z','+00:00'))):
        raise ValueError('nr_diagnostic_original_clock')
    if 'recheck_of' in spec:
        predecessor = _nr_recheck_parent(root, spec['parent_feedback'])
        if (predecessor is None or predecessor['record_id'] != spec['recheck_of']
                or predecessor['result']['decided_at'] != spec['ready_at']):
            raise ValueError('nr_recheck_parent_changed')
        rule = feedback._bar_replay_rule(root, payload['event']['package_sha256'])
        repeated = feedback._perform_nr_signal_replay(root, payload, rule)
        outcome = repeated['signal_comparison']
        checks = repeated.get('signal_checks', [])
        reproduced = outcome == 'INCONSISTENT' and checks == decision['signal_checks']
        return dict(scope=NR_SIGNAL_RECHECK, parent_feedback=spec['parent_feedback'],
                    recheck_of=spec['recheck_of'], signal_comparison=outcome,
                    verification='REPRODUCED' if reproduced else 'RECHECK_UNCONFIRMED',
                    signal_checks_sha256=digest(checks), gaps=[repeated['input_gap']] if 'input_gap' in repeated else [],
                    joint_state='UNKNOWN', counts_as_OOS=False, ranking_eligible=False, new_alpha=0, fits=0)
    execution=feedback._round_execution(payload)
    if execution is None:raise ValueError('nr_diagnostic_execution_missing')
    gaps=[]
    def number(value,label):
        if value=='UNKNOWN':
            gaps.append(label);return None
        return Decimal(value)
    amounts={leg:[]for leg in ('ENTRY','EXIT')}
    notionals={leg:[]for leg in amounts}
    for fill in execution['fills']:
        price=number(fill['price'],'FILL_PRICE');quantity=number(fill['quantity'],'FILL_QUANTITY')
        amounts[fill['leg']].append(quantity)
        notionals[fill['leg']].append(None if price is None or quantity is None else price*quantity)
    gross=None
    if all(v is not None for rows in notionals.values()for v in rows):
        if sum(amounts['ENTRY'])==sum(amounts['EXIT']):
            gross=(sum(notionals['EXIT'])-sum(notionals['ENTRY']))*(1 if execution['direction']=='LONG'else-1)
        else:gaps.append('FILL_QUANTITY_UNBALANCED')
    fees=[number(f['amount'],'PAID_FEE')if f['currency']=='USDT'else None for f in execution['fees'].values()]
    paid=sum(fees)if all(f is not None for f in fees)else None
    # Native paper fee_cost is recorded once per side, even after another order fills.
    if payload['event']['mode']=='DRYRUN' and any(len(leg)>1 for leg in amounts.values()):
        paid=None
        gaps.append('NATIVE_MULTI_ORDER_FEE_TOTAL_UNVERIFIED')
    if paid is None:gaps.append('USDT_PAID_FEES')
    funding=number(execution['funding_fees'],'FUNDING');net=number(execution['net_profit'],'NET_PROFIT')
    derived=None if gross is None or paid is None or funding is None else gross-paid+funding
    wire=lambda value:'UNKNOWN'if value is None else str(value)
    compared={}
    if spec['parent_feedback']['kind']==feedback.NR_JOINT_DIAGNOSTIC:
        compared['joint_comparison']=dict(differences=decision.get('comparison_differences','UNKNOWN'),
            observed_net_stake=decision['observed_net_stake'],shadow_net_stake=decision['replay_net_stake'],
            net_stake_difference=decision['net_stake_difference'],shadow_run_id=decision['shadow_run_id'],
            originals=decision['original_sha256'])
    return dict(scope=NR_ROUND_DIAGNOSTIC,parent_feedback=spec['parent_feedback'],**compared,
        signal_comparison=decision['signal_comparison'],joint_state='COMPARED' if compared else 'UNKNOWN',
        gross_fill_pnl=wire(gross),paid_fees=wire(paid),fee_basis=execution['fee_basis'],funding=wire(funding),
        derived_net=wire(derived),reported_net=wire(net),
        net_arithmetic_residual=wire(None if derived is None or net is None else derived-net),
        holding_seconds=execution['holding_seconds'],gaps=sorted(set(gaps)),
        counts_as_OOS=False,ranking_eligible=False,new_alpha=0,fits=0)


def run_registered_batch(root, experiment_ids, *, parent_decision_record_id=None):
    """All callers share the original research slot; never claim around a child."""
    import re
    from contextlib import ExitStack
    if (type(experiment_ids) not in (list, tuple) or not 1 <= len(experiment_ids) <= 8
            or any(type(n) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", n) for n in experiment_ids)
            or len(set(experiment_ids)) != len(experiment_ids)):
        raise ValueError('offline_batch_ids')
    core=_core_supply(root)
    with ExitStack()as stack:
        try:stack.enter_context(core.lock(Path(root)/'state/.core-research.lock',wait=False))
        except BlockingIOError:
            records,isolated=_offline_records(root,experiment_ids);out=[]
            for name,row in records.items():
                state=row['latest']['result']['state']
                out.append(dict(experiment_id=name,state='INSPECT_RUNNING_UNKNOWN'if state=='RUNNING'else'WAIT_RESEARCH_SLOT'))
                if state=='RUNNING':break
            return dict(scope='SEEN_DEVELOPMENT_OFFLINE_BATCH',experiments=out,
                isolated_registrations=isolated,fits=0,independent_successes=0,economic_qualification='NOT_GRANTED')
        if parent_decision_record_id is not None:
            parent=None
            for row in core.journal_rows(Path(root)/'records/qfthin_research.jsonl'):
                if row.get('record_id')==parent_decision_record_id:parent=row
            if parent is None:raise ValueError('offline_parent_decision_missing')
            prior,_=_offline_records(root,[parent['experiment_id']])
            latest=prior[parent['experiment_id']]['latest']
            if latest['record_id']!=parent_decision_record_id or latest['result']['state']!='DECIDED':
                raise ValueError('offline_parent_decision_changed')
        return _run_registered_batch(root,experiment_ids,parent_decision_record_id)


def next_registered_evaluation(root, *, at=None, observations=None, skip=(), skip_history_ready=False):
    """Read the same journal in pages of eight; no second task/state queue.

    Completed first pages cannot hide an older still-ready registration, and
    future labels or an incompatible source never make unrelated work wait.
    """
    core=_core_supply(root);path=Path(root)/'records/qfthin_research.jsonl'
    if not path.exists():return None

    # Pages revisit the same original rows. Reuse decoding only for identical
    # bytes in this call and continue reading new or uncached bytes normally.
    decoded = {}
    snapshot_limit = 24 * 1024 * 1024
    try:
        resident_memory = json.loads(os.environ.get("QF_RESEARCH_RESOURCES", "{}"))["memory_bytes"]
    except (ValueError, KeyError, TypeError):
        resident_memory = None
    # A 48 MiB budget retained the selection view for the measured 61 MiB journal.
    # Keep the smaller budget for unconfigured or smaller research containers.
    if type(resident_memory) is int and resident_memory >= 2 * 1024**3:
        snapshot_limit *= 2
    remaining = snapshot_limit
    snapshot_checked = False
    snapshot_key, snapshot, duplicate_snapshot = None, None, None

    def charge(raw):
        return len(raw) + 128

    def decode_line(raw):
        nonlocal remaining
        row = decoded.get(raw)
        if row is not None:
            return row
        row = json.loads(raw)
        cost = charge(raw)
        if cost <= remaining:
            decoded[raw] = row
            remaining -= cost
        return row

    class SnapshotBudgetExceeded(Exception):
        pass

    def journal_identity(journal):
        st = journal.stat()
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    def is_offline_record(row):
        body = row.get('result')
        return (row.get('classification') in ('FREQAI_EXPERIMENT', 'FREQAI_EXPERIMENT_CORRECTION')
                and type(body) is dict and body.get('kind') == OFFLINE_BATCH_KIND)

    def reserve_snapshot_space(cost):
        nonlocal remaining
        if cost > snapshot_limit:
            raise SnapshotBudgetExceeded
        while remaining < cost:
            discarded, _ = decoded.popitem()
            remaining += charge(discarded)

    def offline_snapshot_names(journal):
        names, reserved = set(), 0
        for row in core.journal_rows(journal):
            name = row.get('experiment_id')
            if type(name) is str and name not in names and is_offline_record(row):
                # Charge the set entry and a conservative bound on its text.
                reserved += len(name) * 4 + 128
                reserve_snapshot_space(reserved)
                names.add(name)
        return names, reserved

    def capture_snapshot(journal, names=None, names_cost=0):
        nonlocal remaining
        retained = 0
        rows, duplicate_rows = [], []

        def decode_snapshot(raw):
            nonlocal retained, remaining
            row = decoded.get(raw)
            if row is None:
                row = json.loads(raw)
            if type(row) is not dict:
                return row  # journal_rows rejects the same invalid line.
            cost = charge(raw)
            duplicate = is_offline_record(row)
            name = row.get('experiment_id')
            if duplicate or (type(name) is str and (names is None or name in names)):
                retained += cost
                reserve_snapshot_space(retained + names_cost)
                rows.append(row)
                if duplicate:
                    duplicate_rows.append(row)
            if raw not in decoded and cost <= remaining - retained - names_cost:
                decoded[raw] = row
                remaining -= cost
            return row

        for _ in core.journal_rows(journal, decode=decode_snapshot):
            pass
        return rows, duplicate_rows, retained

    def read_rows(journal):
        nonlocal remaining, snapshot_checked, snapshot_key, snapshot, duplicate_snapshot
        if not snapshot_checked:
            snapshot_checked = True
            before = journal_identity(journal)
            try:
                captured = capture_snapshot(journal)
            except SnapshotBudgetExceeded:
                captured = None
            # A mixed journal may be over budget because of names that can
            # never be looked up here. Keep every row for each offline name,
            # including earlier unrelated rows and later conflicts on aliases.
            if captured is None and journal_identity(journal) == before:
                try:
                    captured = capture_snapshot(journal, *offline_snapshot_names(journal))
                except SnapshotBudgetExceeded:
                    pass
            if captured is not None and journal_identity(journal) == before:
                snapshot, duplicate_snapshot, retained = captured
                remaining -= retained
                snapshot_key = before
        if snapshot is not None:
            if journal_identity(journal) == snapshot_key:
                return iter(snapshot)
            # Fall back for the rest of the call. An earlier reader can still
            # hold the old tuple, so do not allocate a replacement snapshot.
            snapshot = None
            duplicate_snapshot = None
        return core.journal_rows(journal, decode=decode_line)

    def read_duplicates(journal):
        # Only the duplicate check ignores unrelated row shapes. Requested
        # chains and alias counts still read the full journal, and recipe pins
        # are still verified separately for every duplicate check.
        if duplicate_snapshot is not None and journal_identity(journal) == snapshot_key:
            return iter(duplicate_snapshot)
        return read_rows(journal)

    now=datetime.now(timezone.utc)if at is None else datetime.fromisoformat(at.replace('Z','+00:00'))
    source=digest(Path(__file__).read_bytes());names=[];ready=None;previous=None
    observations=[]if observations is None else observations
    def note(value):
        if len(observations)<3:observations.append(value)
    def eligible(ids):
        try:records,_=_offline_records(root, ids, journal_rows=read_rows, duplicate_rows=read_duplicates,
            selection_only=True)
        except (ValueError,KeyError,TypeError,AttributeError)as error:
            if len(ids)==1:
                note(dict(experiment_id=ids[0],state='INSPECT',reason=str(error)[:256]))
                return None
            for name in ids:
                found=eligible([name])
                if found is not None:return found
            return None
        candidate=None
        for name,row in records.items():
            if name in skip:continue
            state=row['latest']['result']['state'];spec=row['origin']['result']['spec']
            if state=='RESULT':
                return dict(experiment_id=name,state=state,registration_record_id=row['origin']['record_id'])
            if state=='READY':
                if skip_history_ready and spec.get('backend') in ('NATIVE_RULE_BACKTEST','NATIVE_FREQAI_BACKTEST'):continue
                if spec['source_sha256']!=source:
                    note(dict(experiment_id=name,state='INSPECT_SOURCE_CHANGED',ready_at=spec['ready_at']))
                elif now<datetime.fromisoformat(spec['ready_at'].replace('Z','+00:00')):
                    note(dict(experiment_id=name,state='WAIT_MATURITY',ready_at=spec['ready_at']))
                elif (reason := _native_history_claim_wait(spec)) is not None:
                    note(dict(experiment_id=name,state=reason))
                elif candidate is None:
                    if spec.get('backend')=='PAIRED_COST_BACKTEST':
                        from producer import freqai_historical_run as history
                        if history.paired_conflicts(root,name):
                            note(dict(experiment_id=name,state='WAIT_PRIOR_NATIVE_RUNNING'));continue
                    if spec.get('backend')==NR_ROUND_DIAGNOSTIC:
                        import consume_feedback as feedback
                        try:
                            parent=spec['parent_feedback']
                            feedback.nr_diagnostic_context(root,parent)
                            if parent['kind']==feedback.NR_JOINT_DIAGNOSTIC and feedback.replay_sample_counts(root,parent['package_sha256'])['paused']:
                                note(dict(experiment_id=name,state='PAUSE_NR_CANDIDATE'));continue
                        except (ValueError,OSError,KeyError,TypeError)as error:
                            note(dict(experiment_id=name,state='INSPECT_PARENT',reason=str(error)[:256]));continue
                    if spec.get('backend')=='NATIVE_FREQAI_BACKTEST' and 'parent_feedback' in spec:
                        if (gap:=_nr_match_claim_gap(root,name,spec)) is not None:
                            note(dict(experiment_id=name,state='INSPECT_NR_PARENT',reason=gap));continue
                    candidate=dict(experiment_id=name,state=state,registration_record_id=row['origin']['record_id'])
                    if 'recheck_of' in spec:
                        candidate['parent_decision_record_id'] = spec['recheck_of']
            elif state=='RUNNING':
                # Only collect an original Host-confirmed exit. A missing or
                # unknown child remains RUNNING and is never re-executed.
                if spec.get('backend') in ('NATIVE_RULE_BACKTEST','NATIVE_FREQAI_BACKTEST'):
                    from producer import freqai_historical_run as history
                    try:
                        request=history.read_host_request(root,name=name)
                        if request is None and history.unpublished_slot(root,row['latest']):
                            return dict(experiment_id=name,state='RUNNING',registration_record_id=row['origin']['record_id'])
                        if (request is not None and request['phase']=='EXITED'
                                and request['experiment_id']==name
                                and request['registration_record_id']==row['origin']['record_id']
                                and request['running_record_id']==row['latest']['record_id']):
                            return dict(experiment_id=name,state='RUNNING',
                                registration_record_id=row['origin']['record_id'])
                    except (history.InspectRunning,ValueError,OSError,KeyError,TypeError)as error:
                        note(dict(experiment_id=name,state='INSPECT_RUNNING_UNKNOWN',reason=str(error)[:256]))
                        continue
                note(dict(experiment_id=name,state='INSPECT_RUNNING_UNKNOWN'))
        return candidate
    try:
        # Keep this enumeration streaming so new registrations can join the
        # current pass. Only the nested validation reads reuse a snapshot.
        for row in core.journal_rows(path, decode=decode_line):
            body=row.get('result',{})
            if (type(body)is dict and body.get('kind')==OFFLINE_BATCH_KIND and body.get('state')=='DECIDED'
                    and row.get('classification')=='FREQAI_EXPERIMENT_CORRECTION'):
                previous=row
            if (row.get('classification')!='FREQAI_EXPERIMENT'or type(body)is not dict
                    or body.get('kind')!=OFFLINE_BATCH_KIND):continue
            name=row.get('experiment_id')
            if type(name)is not str:continue
            names.append(name)
            if len(names)==8:
                found=eligible(names)
                if found is not None and found['state']in('RESULT','RUNNING'):return found
                if ready is None:ready=found
                names=[]
        found=eligible(names)if names else None
        selected=found if found is not None and found['state']in('RESULT','RUNNING')else ready or found
        if (selected is not None and selected['state']=='READY' and previous is not None
                and 'parent_decision_record_id' not in selected):
            previous_name = previous.get('experiment_id')
            if type(previous_name) is not str:
                previous_name = None
            try:
                if previous_name is None:
                    raise ValueError('offline_parent_decision_identity')
                records,_=_offline_records(root, [previous_name], journal_rows=read_rows, duplicate_rows=read_duplicates)
                latest=records[previous_name]['latest']
                if latest==previous:selected['parent_decision_record_id']=previous['record_id']
            except (ValueError,KeyError,TypeError,AttributeError) as error:
                note(dict(experiment_id=previous_name,state='INSPECT',reason=str(error)[:256]))
        return selected
    finally:
        snapshot = None
        duplicate_snapshot = None
        decoded.clear()


def _native_history_host_mode():
    from producer import freqai_historical_run as history
    return history._host_mode()


def _native_history_claim_wait(spec):
    from producer import freqai_historical_run as history
    return history.claim_wait_reason(spec)


def _run_registered_batch(root, experiment_ids, parent_decision_record_id):
    """One finite batch on the original journal; fits stay in the fixed backend.

    Register READY specs with append_trial first. RUNNING after interruption is
    inspect-only and ends this batch call. A durable RESULT can finish its decision without reevaluation.
    This is development evaluation, not a natural-forward or economic qualifier.
    """
    import os
    core=_core_supply(root)
    root = Path(root); outcomes = []; parent_decision = parent_decision_record_id; fits = 0
    _offline_records(root, experiment_ids)  # Fail changed/duplicate registrations before any work.
    for name in experiment_ids:
        records, isolated = _offline_records(root, experiment_ids)
        current = records[name]; origin = current["origin"]; latest = current["latest"]
        spec = origin["result"]["spec"]; state = latest["result"]["state"]
        binding = dict(kind=OFFLINE_BATCH_KIND, registration_record_id=origin["record_id"], recipe_key=_offline_spec_key(spec))
        if 'parent_feedback' in spec:binding['parent_feedback']=spec['parent_feedback']
        if state == "READY":
            if datetime.now(timezone.utc) < datetime.fromisoformat(spec["ready_at"].replace("Z", "+00:00")):
                outcomes.append(dict(experiment_id=name, state="WAIT_MATURITY")); continue
            if spec["source_sha256"] != digest(Path(__file__).read_bytes()):
                outcomes.append(dict(experiment_id=name, state="INSPECT_SOURCE_CHANGED")); continue
            if spec.get('backend')==NR_ROUND_DIAGNOSTIC:
                import consume_feedback as feedback
                parent=spec['parent_feedback']
                feedback.nr_diagnostic_context(root,parent)
                if parent['kind']==feedback.NR_JOINT_DIAGNOSTIC and feedback.replay_sample_counts(root,parent['package_sha256'])['paused']:
                    outcomes.append(dict(experiment_id=name,state='PAUSE_NR_CANDIDATE'));continue
            if spec.get('backend')=='NATIVE_FREQAI_BACKTEST' and 'parent_feedback' in spec:
                if (gap:=_nr_match_claim_gap(root,name,spec)) is not None:
                    outcomes.append(dict(experiment_id=name,state='INSPECT_NR_PARENT',reason=gap));continue
            reason = _native_history_claim_wait(spec)
            if reason is not None:
                outcomes.append(dict(experiment_id=name,state=reason));continue
            native_history = spec.get('backend') in ('NATIVE_RULE_BACKTEST','NATIVE_FREQAI_BACKTEST')
            hosted_history = native_history and _native_history_host_mode()
            admission=None
            if native_history or spec.get('backend') == 'PAIRED_COST_BACKTEST':
                from producer import runtime_context_v1 as R
                checked_admission=R.execution_guard(root)
                if not checked_admission['ok']:
                    outcomes.append(dict(experiment_id=name,state='WAIT_RESOURCE'));continue
                if native_history:
                    if hosted_history and checked_admission.get('safe_concurrency',1) == 0:
                        outcomes.append(dict(experiment_id=name,state='WAIT_HOST_CHILD_CAPACITY'));continue
                    admission=checked_admission
            if spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST'):
                from producer import freqai_historical_run as history
                pending = (history.paired_conflicts(root,name) if spec['backend']=='PAIRED_COST_BACKTEST'
                           else history.other_running(root,name))
                if pending and not history.can_share(root, pending, admission):
                    outcomes.append(dict(experiment_id=name, state='WAIT_PRIOR_NATIVE_RUNNING', prior=pending)); continue
            try:
                running=dict(binding,state="RUNNING",parent_decision_record_id=spec.get('recheck_of', parent_decision),
                    executor_pid=os.getpid(),started_at=core.now())
                if admission is not None:
                    running['resource_admission']=admission
                    import throughput
                    if hosted_history and throughput.history_limit()>1:
                        try:running['host_slot']=history.claim_slot(root, admission.get('safe_concurrency',1))
                        except history.InspectRunning as error:
                            outcomes.append(dict(experiment_id=name,state='WAIT_PRIOR_NATIVE_RUNNING',reason=str(error)))
                            continue
                latest = append_trial(root, name, running,
                    correction_of=latest["record_id"])
            except ValueError as error:
                if str(error) != "freqai_correction_parent":
                    raise
                outcomes.append(dict(experiment_id=name, state="INSPECT_CONCURRENT_CLAIM")); break
            try:
                output = (_offline_evaluate(spec, root=root, experiment_id=name)
                    if spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST',NR_ROUND_DIAGNOSTIC) else _offline_evaluate(spec))
            except Exception as error:
                if spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST'):
                    from producer import freqai_historical_run as history
                    if isinstance(error, history.HostDispatched):
                        outcomes.append(dict(experiment_id=name,state='HOST_REQUESTED',record_id=latest['record_id']))
                        continue
                    if isinstance(error, history.InspectRunning):
                        outcomes.append(dict(experiment_id=name, state='INSPECT_RUNNING_UNKNOWN',
                            record_id=latest['record_id'], error=str(error)[:512]))
                        break
                failure=dict(binding,state="FAILED",failure_observed_at=core.now(),
                    error_type=type(error).__name__,error=str(error)[:512])
                if (spec.get('backend') in ('NATIVE_FREQAI_BACKTEST','NATIVE_RULE_BACKTEST','PAIRED_COST_BACKTEST')
                        and isinstance(error,history.KnownExitedFailure)):
                    failure.update(error.journal_evidence())
                latest = append_trial(root,name,failure,correction_of=latest["record_id"])
                outcomes.append(dict(experiment_id=name, state="FAILED", record_id=latest["record_id"])); continue
            latest = append_trial(root, name, dict(binding, state="RESULT", output=output,
                completed_at=core.now(),executor_pid=os.getpid()), correction_of=latest["record_id"])
            fits += output.get('fits', 0)
            state = "RESULT"
        elif state == 'RUNNING' and spec.get('backend') in ('NATIVE_RULE_BACKTEST','NATIVE_FREQAI_BACKTEST'):
            from producer import freqai_historical_run as history
            try:
                request=history.read_host_request(root,name=name)
                if request is None and history.unpublished_slot(root,latest):
                    history.prepare(root,name,spec)
                    outcomes.append(dict(experiment_id=name,state='HOST_REQUESTED',record_id=latest['record_id']))
                    continue
                if (request is None or request['phase']!='EXITED'
                        or request['experiment_id']!=name
                        or request['registration_record_id']!=origin['record_id']
                        or request['running_record_id']!=latest['record_id']):
                    raise history.InspectRunning('historical_original_host_exit_not_observed')
                output=history.collect(root,request)
            except history.KnownExitedFailure as error:
                latest=append_trial(root,name,dict(binding,state='FAILED',failure_observed_at=core.now(),
                    error_type=type(error).__name__,error=str(error)[:512],
                    **error.journal_evidence()),correction_of=latest['record_id'])
                outcomes.append(dict(experiment_id=name,state='FAILED',record_id=latest['record_id']))
                continue
            except (history.InspectRunning,ValueError,OSError,KeyError,TypeError)as error:
                outcomes.append(dict(experiment_id=name,state='INSPECT_RUNNING_UNKNOWN',
                    record_id=latest['record_id'],error=str(error)[:512]))
                break
            latest=append_trial(root,name,dict(binding,state='RESULT',output=output,
                completed_at=core.now(),executor_pid=os.getpid()),correction_of=latest['record_id'])
            state='RESULT'
        if state == "RESULT":
            latest = append_trial(root, name, dict(binding, state="DECIDED", result_record_id=latest["record_id"],
                decision=_offline_decision(latest["result"]["output"]),
                executor_pid=os.getpid()), correction_of=latest["record_id"], stamp_decided_at=True)
            state = "DECIDED"
        if state == "DECIDED":
            parent_decision = latest["record_id"]
        outcomes.append(dict(experiment_id=name, state="INSPECT_RUNNING_UNKNOWN" if state == "RUNNING" else state,
            record_id=latest["record_id"]))
        if state == "RUNNING":
            break
    return dict(scope="SEEN_DEVELOPMENT_OFFLINE_BATCH", experiments=outcomes, isolated_registrations=isolated, fits=fits,
        independent_successes=0, economic_qualification="NOT_GRANTED")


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
