"""Compare native paper-account boundaries and observe the existing FreqAI callback.

Each snapshot supplies as_of, price_at, price_timeframe='1m', prices (pair->rate),
price_source_ref, and arms. Each arm supplies initial_wallet, closed_profit_abs,
open_positions[{trade_id,pair,rate,native_total_profit_abs}], source_ref, and
cost_source{complete,as_of,fee_source_ref,funding_source_ref}. Open native total
is calculate_profit(rate).total_profit, including partial exits; closed_profit_abs
sums fully closed trades only. The pure comparison never reconstructs an earlier
account; the opt-in runtime observer captures the current readonly native ledgers.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import math
import json
from pathlib import Path

ARMS = ("FreqAI_R160_rolling", "PAST_5M_RETURN_SIGN_V1")
UNKNOWN = "UNKNOWN"
PAPER_ARCHIVE_BYTES = 8_200_000
PAPER_SHARED_STATE = Path('/papers/native_frozen_rounds')
PAPER_EXPERIMENT_STATE = Path('/paper-trials/native_frozen_rounds')


def paper_fee_amount_matches(order, persisted):
    """Compare an authenticated TEST order's charge with its settled representation."""
    try:
        charge = Decimal(str(persisted))
        recorded = Decimal(str(order['fee']['cost']))
        components = [Decimal(str(value)) for value in
                      (order['average'], order['filled'], order['fee']['rate'])]
    except (InvalidOperation, TypeError, ValueError):
        return False
    if not all(value.is_finite() and value >= 0 for value in (charge, recorded, *components)):
        return False
    # The SDK fee receipt multiplies its order cost in binary. For a native
    # single-fill entry at 1x, trade recalculation instead converts the exact
    # notional to float before multiplying the fee rate.
    with localcontext() as context:
        context.prec = sum(len(value.as_tuple().digits) for value in components)
        average, amount, rate = components
        notional = average * amount
        recalculated = Decimal(str(float(notional) * float(rate)))
        return charge in (recorded, notional * rate, recalculated)


def _number(value):
    if isinstance(value, bool):
        raise ValueError("boolean_not_amount")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite_amount")
    return result


def _time(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result.astimezone(timezone.utc)


def paper_slot_directory(archive_dir, pair, signal_at):
    import re
    from producer.freqai_research import _core_supply
    slot = _time(signal_at)
    if (type(pair) is not str or not re.fullmatch(r'[A-Z0-9]+/USDT:USDT', pair)
            or slot.second or slot.microsecond):
        raise ValueError('nr_paper_slot_identity')
    key = _core_supply().digest([pair, slot.isoformat()])
    directory = archive_dir/'slots'/key
    if directory != directory.resolve():
        raise ValueError('nr_paper_slot_path')
    return directory


def _protected_paper_bytes(path, owner, limit):
    import os
    import stat
    if path.parent != path.parent.resolve():
        raise ValueError('nr_paper_slot_path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_nlink != 1
                or info.st_mode & 0o022 or not 0 < info.st_size <= limit):
            raise ValueError('nr_paper_protected_file')
        raw = stream.read(limit+1)
        if len(raw) != info.st_size:
            raise ValueError('nr_paper_original_size')
    return raw


def read_retained_paper_slot(state_root, *, run_id, package_sha256, public_config_sha256, pair, signal_at,
                             owner, engine_version='2026.10'):
    """Read the closed TEST archive without opening either worker's order database."""
    import re
    from stat import S_ISDIR
    from producer.freqai_research import _core_supply
    core = _core_supply()
    root = Path(state_root)
    if (not root.is_absolute() or root != root.resolve()
            or not re.fullmatch(r'[0-9a-f]{64}', package_sha256)):
        raise ValueError('nr_paper_slot_root')
    archive_dir = root/package_sha256/'paper_closed_rounds'
    slot = paper_slot_directory(archive_dir, pair, signal_at)
    try:
        directory = slot.stat()
    except FileNotFoundError:
        return None
    if not S_ISDIR(directory.st_mode):
        raise ValueError('nr_paper_slot_not_directory')
    for path in (root, archive_dir.parent, archive_dir, slot.parent, slot):
        info = path.stat()
        if info.st_uid != owner or info.st_mode & 0o022:
            raise ValueError('nr_paper_slot_owner')

    def unique_locator():
        selected = None
        for path in slot.iterdir():
            if path.name.startswith('.core-freeze-'):
                continue
            if selected is not None or not re.fullmatch(r'[0-9a-f]{64}\.json', path.name):
                raise ValueError('nr_paper_slot_ambiguous')
            selected = path
        return selected

    path = unique_locator()
    if path is None:
        return None
    versioned = engine_version != '2026.10'
    fields = {'run_id','package_sha256','plan_sha256','source_sha256','archive_sha256'}
    if versioned:
        fields.add('engine_version')
    raw = _protected_paper_bytes(path, owner, 4096)
    locator = json.loads(raw)
    if (set(locator)-{'coverage'} != fields
            or versioned and locator['engine_version'] != engine_version
            or (locator['run_id'], locator['package_sha256'], locator['plan_sha256']) != (run_id, package_sha256, path.stem)
            or raw != core.canonical(locator)):
        raise ValueError('nr_paper_slot_locator')
    raw = _protected_paper_bytes(archive_dir/path.name, owner, PAPER_ARCHIVE_BYTES)
    archive = json.loads(raw)
    result = archive['outcome']
    original = result['source']
    event = result['event']
    record = original['record']
    scope = record['account_gate_scope']
    if (archive['schema'] != 'qf.mini-paper-closed-round/1' or core.digest(raw) != locator['archive_sha256']
            or raw != core.canonical(archive) or core.digest(result) != archive['outcome_sha256']
            or result['state'] != 'CLOSED' or result['settlement']['reconciled'] is not True
            or scope['environment'] != 'TEST' or scope['live_enabled'] is not False
            or record['mode'] != 'DRYRUN' or event['mode'] != 'DRYRUN' or event['reconcile'] != 'PASS'
            or any((r['run_id'],r['package_sha256']) != (run_id,package_sha256) for r in (record,event,result))
            or result['plan_sha256'] != path.stem or result['public_config_sha256'] != public_config_sha256
            or core.digest(original) != locator['source_sha256'] or result['source_ref']['sha256'] != locator['source_sha256']):
        raise ValueError('nr_paper_slot_binding')
    if versioned:
        from executor.account_native_client import native_paper_engine
        if native_paper_engine(record)['freqtrade_version'] != engine_version:
            raise ValueError('nr_paper_slot_engine')
    signal = _time(signal_at)
    cutoff = signal + timedelta(seconds=scope['signal_ttl_seconds'])
    coverage = locator.get('coverage')
    if coverage is None:
        snapshot = original['snapshot']
        complete = (_time(original['control']['observed_at']) >= cutoff
                    and snapshot['entry_request_evidence_status'] == 'AVAILABLE')
        matches = [row['order_id'] for row in snapshot['entry_request_originals']
                   if row['pair'] == pair and _time(json.loads(row['body'])['signal_at']) == signal]
    else:
        request, = result['round_execution']['entry_request_evidence']['requests']
        body = json.loads(request['body'])
        complete = (set(coverage) == {'observed_at','control_sha256','request_sha256','order_id'}
                    and re.fullmatch(r'[0-9a-f]{64}', coverage['control_sha256'])
                    and _time(coverage['observed_at']) >= cutoff
                    and request['body_sha256'] == coverage['request_sha256']
                    and request['order_id'] == coverage['order_id'] and body['pair'] == pair
                    and _time(body['signal_at']) == signal)
        matches = [coverage['order_id']]
    if not complete:
        raise ValueError('nr_paper_slot_coverage')
    if event['pair'] != pair or matches != event['entry_order_ids'] or unique_locator() != path:
        raise ValueError('nr_paper_slot_ambiguous')
    return result


def _source(value):
    if type(value) is not str or not value.strip() or value == UNKNOWN:
        raise ValueError("source_required")
    return value


def _boundary(snapshot):
    at, price_at = _time(snapshot["as_of"]), _time(snapshot["price_at"])
    if snapshot["price_timeframe"] != "1m" or price_at > at or not snapshot["prices"]:
        raise ValueError("observed_common_1m_prices_required")
    if any(_number(rate) <= 0 for rate in snapshot["prices"].values()):
        raise ValueError("positive_mark_price_required")
    return dict(as_of=at.isoformat(), price_at=price_at.isoformat(),
        mark_lag_seconds=(at-price_at).total_seconds(), price_source_ref=_source(snapshot["price_source_ref"]))


def _equity(snapshot, arm):
    account = snapshot["arms"][arm]
    cost = account["cost_source"]
    if cost["complete"] is not True or _time(cost["as_of"]) != _time(snapshot["as_of"]):
        raise ValueError("independent_asof_cost_required")
    _source(cost["fee_source_ref"]); _source(cost["funding_source_ref"])
    wallet, closed = _number(account["initial_wallet"]), _number(account["closed_profit_abs"])
    if wallet <= 0 or type(account["open_positions"]) is not list:
        raise ValueError("wallet_or_positions_required")
    positions, seen, totals = [], set(), []
    for position in account["open_positions"]:
        trade_id = position["trade_id"]
        if type(trade_id) is not int or trade_id <= 0 or trade_id in seen:
            raise ValueError("native_trade_identity")
        seen.add(trade_id)
        if _number(position["rate"]) != _number(snapshot["prices"][position["pair"]]):
            raise ValueError("common_mark_price_mismatch")
        totals.append(_number(position["native_total_profit_abs"]))
        positions.append(dict(position))  # Retain supplied native partial-realized/current components.
    open_total = math.fsum(totals)
    return dict(net_equity=math.fsum((wallet, closed, open_total)), initial_wallet=wallet,
        closed_profit_abs=closed, open_native_total_profit_abs=open_total, open_positions=positions,
        source_ref=_source(account["source_ref"]), cost_source=dict(cost))


def compare(start, end, *, registered_start=None):
    """Normalize each arm by its actual start equity; never promote or add coin returns."""
    report = dict(status=UNKNOWN, scope="SIMULATION_1M_MARK_TO_MARKET_NOT_ACTUAL_CASH",
        model_scope="ROLLING_MODEL_COHORT_NOT_FROZEN_SINGLE_MODEL", promotion="NOT_EVALUATED", return_unit="FRACTION",
        relative_return_difference=UNKNOWN, arms={})
    try:
        report["boundaries"] = dict(start=_boundary(start), end=_boundary(end))
        if _time(end["as_of"]) <= _time(start["as_of"]):
            raise ValueError("ordered_independent_boundaries_required")
        report["registered_start"] = registered_start or UNKNOWN
        report["start_capture_delay_seconds"] = (_time(start["as_of"])-_time(registered_start)).total_seconds() if registered_start else UNKNOWN
        if registered_start and report["start_capture_delay_seconds"] < 0:
            raise ValueError("boundary_before_registered_window")
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        report["reason"] = str(error)
        return report
    for arm in ARMS:
        try:
            first, last = _equity(start, arm), _equity(end, arm)
            if first["initial_wallet"] != last["initial_wallet"] or first["net_equity"] <= 0:
                raise ValueError("wallet_changed_or_nonpositive_start_equity")
            change = _number(last["net_equity"] - first["net_equity"])
            report["arms"][arm] = dict(status="KNOWN", start=first, end=last, net_change=change,
                prior_equity_drift=first["net_equity"]-first["initial_wallet"], relative_return=_number(change/first["net_equity"]))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
            report["arms"][arm] = dict(status=UNKNOWN, reason=str(error))
    if all(report["arms"][arm]["status"] == "KNOWN" for arm in ARMS):
        difference = report["arms"][ARMS[0]]["relative_return"]-report["arms"][ARMS[1]]["relative_return"]
        if math.isfinite(difference): report.update(status="KNOWN", relative_return_difference=difference)
    return report


def _write_analysis_json(path, value, *, once=False):
    """Existing scorecard output; an initial account boundary is never overwritten."""
    import os
    import tempfile
    temporary = None
    created = True
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=path.name+".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, sort_keys=True, allow_nan=False)
            stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        if once:
            try: os.link(temporary, path)
            except FileExistsError:
                with path.open("rb") as existing: os.fsync(existing.fileno())
                created = False
        else: os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
        return created
    finally:
        if temporary is not None: temporary.unlink(missing_ok=True)


def _funding_projection(pages, symbol, left):
    """Verify each actual short response; the union is explicitly a projection."""
    import base64, hashlib
    from urllib.parse import urlencode
    cursor=left;events=[]
    for page in pages:
        q=page["query"];raw=base64.b64decode(page["body_base64"],validate=True)
        if (page["status"]!=200 or len(raw)!=page["bytes"] or hashlib.sha256(raw).hexdigest()!=page["sha256"]
                or q!={"symbol":symbol,"startTime":cursor,"endTime":q["endTime"],"limit":1000}
                or q["endTime"]<cursor or page["url"]!="https://fapi.binance.com/fapi/v1/fundingRate?"+urlencode(sorted(q.items()))):
            raise ValueError("dd_funding_original_or_coverage_changed")
        rows=json.loads(raw)
        if type(rows)is not list or len(rows)>=1000:raise ValueError("dd_funding_full_or_invalid_page")
        previous=cursor-1
        for row in rows:
            if (row["symbol"]!=symbol or type(row["fundingTime"])is not int
                    or not previous<row["fundingTime"]<=q["endTime"]):
                raise ValueError("dd_funding_event_identity")
            _number(row["fundingRate"]);previous=row["fundingTime"]
        events.extend(rows);cursor=q["endTime"]+1
    return dict(query=dict(symbol=symbol,startTime=left,endTime=cursor-1,limit=1000),result=events,
        projection="VERIFIED_CONTIGUOUS_SHORT_RESPONSE_UNION_NOT_SINGLE_RESPONSE",pages=pages)


def _dd_analysis_sources(drawer, config, settings, result, current, target):
    """Use closed native history with any canonical prefix; one public page/pair."""
    import base64, hashlib, io
    import pandas as pd
    import urllib.request, urllib.error
    from urllib.parse import urlencode
    ledger=Path(settings["ledger_path"])
    rows=([json.loads(line)for line in ledger.read_text().splitlines()]if ledger.suffix==".jsonl"else json.loads(ledger.read_bytes())["rows"])
    original=next(r["result"]for r in rows if r["record_id"]==result["origin_trial_record_id"])
    start = pd.Timestamp(result.get("comparison_start", original["at"]))
    capture=json.loads(current.read_bytes());first=start.floor("min");end=pd.Timestamp(capture["price_at"])
    left=int(start.timestamp()*1000);right=int(end.timestamp()*1000)
    old=json.loads(target.read_bytes())if target.is_file()else{}
    output=dict(old,pairs={},price_sources={},status="WAIT",not_frozen=True,capture_asof=capture["as_of"],
                registration_record_id=capture.get("registration_record_id"))
    output.setdefault("attempts",{})
    try:
        datadir=Path(config.get("datadir")or Path(config["user_data_dir"])/"data/binance")/"futures"
        for pair in original["pairs"]:
            path=datadir/(pair.replace("/","_").replace(":","_")+"-1m-futures.feather")
            try:
                raw=path.read_bytes()
            except FileNotFoundError:
                raw=None
            frame=None
            if raw is not None:
                frame=pd.read_feather(io.BytesIO(raw))
                if frame.empty:raise ValueError("dd_canonical_empty")
                frame["date"]=pd.to_datetime(frame["date"],utc=True)
            native_tail=None
            if frame is None or frame["date"].max()+pd.Timedelta(minutes=1)<end:
                with drawer.history_lock:tail=drawer.historic_data[pair]["1m"].copy()
                tail["date"]=pd.to_datetime(tail["date"],utc=True)
                frame=tail if frame is None else pd.concat([frame,tail.loc[tail["date"]>frame["date"].max()]],ignore_index=True)
                native_tail="drawer.historic_data[PAIR][1m]"
            frame=frame.loc[(frame["date"]>=first)&(frame["date"]+pd.Timedelta(minutes=1)<=end)]
            if list(frame["date"])!=list(pd.date_range(first,end-pd.Timedelta(minutes=1),freq="min")):
                raise ValueError("dd_price_gap_duplicate_or_unclosed")
            bars=[]
            for row in frame.itertuples():
                # Freqtrade fills missing OHLC with the prior close and zero volume.
                volume=_number(getattr(row,"volume",0))
                if volume<=0:raise ValueError("dd_price_unverified_zero_or_missing_volume")
                low,high=_number(row.low),_number(row.high)
                if not 0<low<=high:raise ValueError("dd_placeholder_or_invalid_extrema")
                bars.append(dict(date=row.date.isoformat(),low=low,high=high,volume=volume))
            output["pairs"][pair]=bars
            output["price_sources"][pair]=dict(path=str(path),bytes=len(raw) if raw is not None else None,
                sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None,
                native_tail=native_tail,closed_before=end.isoformat())
            symbol=pair.split("/")[0]+"USDT";prior=old.get(pair)
            verified=_funding_projection(prior["pages"]if prior else[],symbol,left)
            if prior and any(prior.get(k)!=verified[k]for k in("query","result","projection")):
                raise ValueError("dd_funding_cached_projection_changed")
            covered=verified["query"]["endTime"]
            if covered>right:raise ValueError("dd_capture_before_cached_coverage")
            if covered<right:
                if old.get("attempts",{}).get(pair,{}).get("full_page"):
                    raise ValueError("dd_funding_full_page_requires_external_coverage")
                query=dict(symbol=symbol,startTime=covered+1,endTime=right,limit=1000)
                previous=old.get("attempts",{}).get(pair,{})
                if previous.get("query")==query and previous.get("status")!=200:
                    raise ValueError("dd_funding_same_failed_query_wait_next_candle")
                url="https://fapi.binance.com/fapi/v1/fundingRate?"+urlencode(sorted(query.items()))
                attempt=dict(query=query,url=url,at=datetime.now(timezone.utc).isoformat(),status="UNKNOWN")
                output["attempts"][pair]=attempt
                try:response=urllib.request.urlopen(url,timeout=3)
                except urllib.error.HTTPError as error:response=error
                with response:body=response.read(1_000_001);status=response.status
                attempt.update(status=status,bytes=len(body),sha256=hashlib.sha256(body).hexdigest(),body_base64=base64.b64encode(body).decode(),at=datetime.now(timezone.utc).isoformat())
                if status!=200 or len(body)>1_000_000:raise ValueError("dd_funding_http_or_body_bound")
                document=json.loads(body);attempt["full_page"]=type(document)is list and len(document)>=1000
                verified=_funding_projection(verified["pages"]+[dict(attempt)],symbol,left)
            if len(verified["result"])>=1000:raise ValueError("dd_funding_union_exceeds_existing_bound")
            output[pair]=verified
        output.update(status="COMPLETE",missing=[])
    except Exception as error:
        output["missing"]=[str(error)if isinstance(error,ValueError)else type(error).__name__]
        _write_analysis_json(target,output)
        raise
    _write_analysis_json(target,output)
    return target


def _observe_qualification(profile, registration, start, current, target, as_of, *, drawer=None, config=None):
    """Mutable read-only analysis; never a frozen validation or signing input."""
    try:
        from producer.forward_paper_eligibility import read_plan, configured_drawdown_policy_digest
        settings = json.loads(profile.read_bytes())
        kwargs = {k: settings[k] for k in ("ledger_path", "record_digest_algorithms", "commission_path")}
        kwargs.update({k: settings[k] for k in ("risk_path", "equity_history_path", "price_path", "funding_history_path",
            "registration_identity") if k in settings})
        expected_risk = configured_drawdown_policy_digest(settings)
        if expected_risk is not None:
            kwargs["risk_original_sha256"] = expected_risk
        def evaluate():
            return read_plan(**kwargs, registration_path=registration, start_path=start,
                end_path=current, public_sources_path=current)
        result = evaluate()
        if (drawer is not None and result.get("checks",{}).get("sample_sufficient")is True
                and not kwargs.get("equity_history_path") and not (kwargs.get("price_path")and kwargs.get("funding_history_path"))):
            source=target.with_name(target.name.replace("qualification_","dd_sources_"))
            try:
                _dd_analysis_sources(drawer,config,settings,result,current,source)
                kwargs.update(price_path=source,funding_history_path=source)
                result=evaluate()
            except Exception as error:
                result["state"]="WAIT"
                result.setdefault("missing",[]).append("dd_sources:"+(str(error)if isinstance(error,ValueError)else type(error).__name__))
            result["dd_source_path"]=str(source)
    except Exception as error:
        result = dict(state="WAIT", metrics={}, checks={}, validation=None,
            missing=["qualification_profile_or_reader:"+type(error).__name__])
    result.update(as_of=as_of, mutable=True, not_frozen=True, requires_fresh_freeze_before_signing=True,
        signing_authorization="NOT_GRANTED", validation=None,
        artifact_kind="READ_ONLY_ANALYSIS_NOT_FROZEN_SIGNING_EVIDENCE")
    _write_analysis_json(target, result)
    return target


def signal_fee_source(account, *, at, pairs=None):
    """Current entry quote only; never the native ledger's historical fee evidence."""
    from producer.freqai_research import paper_commission_costs
    if "execution_commission_read" not in account.get("qf_freqai", {}):
        quote = paper_commission_costs(account, at=at)
        return dict(state="LEGACY_STATIC", source_refs=sorted({row["source_ref"]
            for pair in (pairs if pairs is not None else quote["costs"])
            for row in (quote["costs"][pair]["60"],)}))
    sources = {}
    for pair in (pairs if pairs is not None else account["qf_freqai"]["signal_costs"]):
        quote = paper_commission_costs(account, at=at, pairs=[pair])
        sources[pair] = {key: value for key, value in quote.items() if key != "costs"}
    return sources


FORWARD_CAPTURE_WRITER_KEY = "qf_forward_capture_writer"


def forward_capture_writer(registration, arm):
    from executor.account_native_client import MINI_TEST_FT11_ENGINE
    return json.dumps(dict(registration_record_id=registration, arm=arm,
        version=MINI_TEST_FT11_ENGINE["freqtrade_version"],
        registered_image=MINI_TEST_FT11_ENGINE["image"].split("@", 1)[1]),
        sort_keys=True, separators=(",", ":"))


def bind_forward_capture_writer(config):
    """Bind each fresh 2026.11 paper book at the strategy's actual startup."""
    if config.get("qf_freqai", {}).get("forward_capture_engine") != "2026.11":
        return
    path = Path(config["user_data_dir"]).parent / "COMPARISON_PREREGISTER.json"
    original = json.loads(path.read_bytes())
    if original["method"].get("native_engine") != "2026.11":
        raise ValueError("forward_capture_writer_registration")

    import hashlib
    import platform
    import sys
    import freqtrade
    from executor.account_native_client import MINI_TEST_FT11_ENGINE
    from freqtrade.enums import RunMode
    from freqtrade.persistence import Order, Trade
    from freqtrade.persistence.key_value_store import KeyValueStore

    engine = MINI_TEST_FT11_ENGINE
    session = Trade.session()
    url = session.get_bind().url
    if (config.get("dry_run") is not True or config.get("runmode") is not RunMode.DRY_RUN
            or platform.machine() not in ("arm64", "aarch64")
            or freqtrade.__version__ != engine["freqtrade_version"]
            or sys.executable != engine["python_entry"]
            or url.drivername != "sqlite" or config.get("db_url") != "sqlite:///" + str(url.database)):
        raise ValueError("forward_capture_writer_runtime")
    root = Path(freqtrade.__file__).resolve().parent
    if (hashlib.sha256(Path("/proc/self/exe").read_bytes()).hexdigest() != engine["python_entry_sha256"]
            or any(hashlib.sha256((root/name).read_bytes()).hexdigest() != pin
                   for name, pin in engine["sdk_sha256"].items())):
        raise ValueError("forward_capture_writer_sdk")
    arm = ARMS[int(config.get("qf_freqai", {}).get("rule_baseline") is True)]
    expected = forward_capture_writer(original["record_id"], arm)
    actual = KeyValueStore.get_string_value(FORWARD_CAPTURE_WRITER_KEY)
    if actual == expected:
        return
    if (actual is not None or session.query(Trade.id).first() is not None
            or session.query(Order.id).first() is not None):
        raise ValueError("forward_capture_writer_already_bound_or_nonempty")
    KeyValueStore.store_value(FORWARD_CAPTURE_WRITER_KEY, expected)


def observe(drawer, config, now):
    """Read-only native account marks on the existing new-candle callback, no promotion."""
    import pandas as pd
    user_data = config.get("user_data_dir")
    if not user_data: return []
    registration_file = Path(user_data).parent / "COMPARISON_PREREGISTER.json"
    if not registration_file.is_file(): return []
    registration = json.loads(registration_file.read_bytes()); method = registration["method"]
    now = pd.Timestamp(now).tz_convert("UTC")
    if not (pd.Timestamp(method["start"]) <= now < pd.Timestamp(method["end"])): return []
    from producer.paper_account_snapshot import capture, native_profit
    from freqtrade import __version__ as native_version
    series = {}
    for pair in registration["pairs"]:
        frame = drawer.historic_predictions[pair]
        dates = pd.to_datetime(frame["date_pred"], utc=True) + pd.Timedelta(minutes=1)
        prices = pd.Series(frame["close_price"].to_numpy(), index=dates).dropna()
        series[pair] = prices[prices.index <= now].groupby(level=0).last()
    common = set.intersection(*(set(values.index) for values in series.values()))
    if not common: return []
    price_at = max(common); prices = {pair:float(values.loc[price_at]) for pair,values in series.items()}
    accounts = {}; public_accounts = {}; signal_fees = {}
    qualification_profile = registration_file.with_name("QUALIFICATION_INPUTS.json")
    qualification_enabled = qualification_profile.is_file()
    for name, filename in registration["account_configs"].items():
        path = Path(filename); account = json.loads(path.read_bytes())
        if (account["dry_run"] is not True or account["exchange"].get("key") or account["exchange"].get("secret")
                or not account["db_url"].startswith("sqlite:///")):
            raise ValueError("paper_comparison_keyless_native_config_required")
        current_read = "execution_commission_read" in account.get("qf_freqai", {})
        signal_fees[name] = signal_fee_source(account, at=now.isoformat(), pairs=registration["pairs"])
        refs = sorted({account["qf_freqai"]["signal_costs"][pair]["60"]["source_ref"] for pair in registration["pairs"]})
        accounts[name] = dict(db_path=account["db_url"].removeprefix("sqlite:///"), initial_wallet=account["dry_run_wallet"],
            source_ref=account["db_url"]+"#native_trades",
            fee_source_ref=(account["db_url"]+"#trades.fee_open_cost,fee_close_cost_NATIVE_SIMULATION_ASOF"
                +"; HISTORICAL_CONFIGURED_COMMISSION="+str(path)+"#qf_freqai.signal_costs; "+",".join(refs)
                if current_read else str(path)+"#qf_freqai.signal_costs; "+",".join(refs)),
            funding_source_ref=account["db_url"]+"#trades.funding_fees_NATIVE_SIMULATION_ASOF")
        if qualification_enabled:
            public_config = {k: account[k] for k in ("dry_run", "timeframe", "dry_run_wallet", "stake_amount", "max_open_trades", "tradable_balance_ratio") if k in account}
            public_config["qf_freqai"] = {k: account["qf_freqai"][k] for k in ("trade_horizon", "rule_baseline", "horizons") if k in account["qf_freqai"]}
            public_accounts[name] = dict(source_kind="ACTIVE_NATIVE_SQLITE", active_db_path=accounts[name]["db_path"],
                pairs=registration["pairs"], public_config=public_config)
    snapshot = capture(accounts, prices=prices, price_at=price_at.isoformat(), as_of=now.isoformat(),
        price_source_ref=str(drawer.historic_predictions_path)+"#date_pred_PLUS_1m_close_price", profit_for=native_profit)
    snapshot.update(signal_fee_source=signal_fees, registration_record_id=registration["record_id"], native_engine=native_version,
        scope="NATIVE_PAPER_SIMULATION_CURRENT_EXIT_FEE_ESTIMATE_NOT_CASH")
    if qualification_enabled:
        snapshot.update(at=snapshot["as_of"], accounts=public_accounts)
    folder = Path(drawer.historic_predictions_path).parent
    suffix = registration["record_id"][:16]+".json"
    start, current, report = (folder/("qf_forward_"+name+"_"+suffix) for name in ("start","current","comparison"))
    if not start.exists() and (current.exists() or report.exists()):
        raise ValueError("paper_comparison_initial_boundary_missing_no_reset")
    _write_analysis_json(start, snapshot, once=True)
    initial = json.loads(start.read_bytes())
    if initial.get("registration_record_id") != registration["record_id"]:
        raise ValueError("paper_comparison_original_boundary_conflict")
    _write_analysis_json(current, snapshot)
    result = compare(initial, snapshot, registered_start=method["start"])
    result.update(registration_record_id=registration["record_id"], original_experiment_end=method["end"],
        initial_source=str(start), current_source=str(current), missing_before_first_capture="NOT_BACKFILLED")
    _write_analysis_json(report, result)
    written = [start, current, report]
    if qualification_enabled:
        try:
            target = folder/("qf_forward_qualification_"+suffix)
            written.append(_observe_qualification(qualification_profile, registration_file, start, current, target, snapshot["as_of"], drawer=drawer, config=config))
        except Exception as error:
            import logging
            logging.getLogger(__name__).warning("Paper qualification unavailable: %s", type(error).__name__)
    return written


def install_observer():
    """Compose analysis with the existing callback; inference files remain byte-identical."""
    import logging
    from producer import freqai_research as research
    original = research.write_scorecards
    if getattr(original, "_qf_paper_observer", False): return
    def observed(drawer, candles, pair, config, now, *, costs=None):
        written = original(drawer, candles, pair, config, now, costs=costs)
        try: written.extend(observe(drawer, config, now))
        except Exception as error:
            logging.getLogger(__name__).warning("Paper comparison unavailable: %s", type(error).__name__)
        return written
    observed._qf_paper_observer = True
    research.write_scorecards = observed


def main():
    import runpy
    install_observer()
    runpy.run_module("freqtrade", run_name="__main__")


if __name__ == "__main__": main()
