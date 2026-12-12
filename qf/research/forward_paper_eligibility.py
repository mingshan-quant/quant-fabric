"""Readonly prospective paper analysis from original rows, paper SQLite and captures.
Frozen snapshots can supply TEST validation; active WAL reads remain mutable
analysis. No signer/writer/CLI or retrospective funding/DD fabrication.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import base64, copy, gzip, hashlib, io, json, math, os, re
from pathlib import Path
import sqlite3
from producer.paper_forward_comparison import ARMS, compare, _equity, FORWARD_CAPTURE_WRITER_KEY, forward_capture_writer

EXPERIMENT="FREQAI_R160_RIDGE_FORWARD_20261112"
ORIGIN="8f36a12b78cc095dcc8d00add209075ff5f05a443915d4030e9cfdee03c57b03"
BASELINE="BASELINE_b659b8cb8c02ffb0a775"
# Exact end of the original R160 COMPARISON_PREREGISTER. A successor may not
# relabel any part of that already observed comparison.
R160_COMPARISON_END = datetime(2026, 11, 25, 17, 9, 57, 722688, tzinfo=timezone.utc)
UNKNOWN="UNKNOWN"
PROBE_KIND="OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC"
# Owner-authorized execution/cost validation is not the preregistered promotion.
# Enumerate the three evaluation checks; no future check is silently waived.
COMPARISON_CHECKS=frozenset(('sample_sufficient','net_positive','beats_baseline'))
ORIGINAL_CHECKS=frozenset(('original_ledger','raw_costs_and_risk_budget','drawdown_within_original_limit'))
FROZEN_PRICE_FILE="price_path.json"
SUCCESSOR_PRICE_BASIS="COMPLETE_POSITIVE_VOLUME_1M_EXTREMA"
MAX_PRICE_SOURCE_BYTES=64*1024*1024


def _registration(value):
    legacy = (EXPERIMENT, ORIGIN, BASELINE)
    if value is None:
        return legacy
    keys = ("experiment_id", "origin_trial_record_id", "baseline_experiment_id")
    _need(type(value) is dict and set(value) == set(keys), "registration_identity")
    experiment, origin, baseline = (value[key] for key in keys)
    _need(all(type(item) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", item)
              for item in (experiment, baseline))
          and type(origin) is str and re.fullmatch(r"[0-9a-f]{64}", origin)
          and experiment != baseline and not set(legacy).intersection((experiment, origin, baseline)),
          "registration_identity")
    return experiment, origin, baseline


def probe_scope(value, *, registration_identity=None):
    """Deployment records Owner's authorization; this locator does not grant it."""
    if value is None:return None
    experiment, origin, _ = _registration(registration_identity)
    return trial_probe_scope(value, experiment, origin)


def trial_probe_scope(value, experiment, origin):
    _need(type(value)is dict and set(value)=={'purpose','experiment_id','origin_trial_record_id','source'},'execution_probe_scope')
    _need(value['purpose']==PROBE_KIND and value['experiment_id']==experiment
        and value['origin_trial_record_id']==origin,'execution_probe_identity')
    _need(type(value['source'])is str and 0<len(value['source'])<=2000
        and value['source']==value['source'].strip(),'execution_probe_source')
    return copy.deepcopy(value)


class MissingOriginal(ValueError):pass


def _need(ok, reason):
    if not ok:raise MissingOriginal(reason)


def _number(value):
    _need(not isinstance(value,bool),"boolean_amount")
    value=float(value);_need(math.isfinite(value),"nonfinite_amount");return value


def _time(value):
    at=datetime.fromisoformat(value.replace("Z","+00:00"))
    return at.replace(tzinfo=timezone.utc)if at.tzinfo is None else at.astimezone(timezone.utc)


def price_original(path):
    """Return storage bytes and the original bytes that signed references bind."""
    p=Path(path).absolute()
    _need(p.name==FROZEN_PRICE_FILE and p.resolve()==p,"original_path_required")
    if os.path.lexists(p):
        _need(p.is_file(),"original_path_required")
        raw=p.read_bytes()
        return p,raw,raw
    stored=p.with_name(p.name+".gz")
    _need(stored.resolve()==stored and stored.is_file(),"original_path_required")
    with stored.open("rb")as source:
        encoded=source.read(MAX_PRICE_SOURCE_BYTES+1)
    _need(0<len(encoded)<=MAX_PRICE_SOURCE_BYTES,"price_storage_bound")
    with gzip.GzipFile(fileobj=io.BytesIO(encoded))as source:
        raw=source.read(MAX_PRICE_SOURCE_BYTES+1)
    _need(0<len(raw)<=MAX_PRICE_SOURCE_BYTES,"price_original_bound")
    _need(b"PRIVATE KEY-----" not in raw,"price_original_scope")
    return stored,encoded,raw


def _read(path, refs):
    p=Path(path).absolute()
    if p.name==FROZEN_PRICE_FILE:
        _,_,raw=price_original(p)
    else:
        _need(p.resolve()==p and p.is_file(),"original_path_required")
        raw=p.read_bytes()
    refs.append(dict(path=str(p),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    return json.loads(raw)


def _drawdown_policy_digest(value):
    _need(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value),
          "original_drawdown_policy_digest")
    return value


def configured_drawdown_policy_digest(settings):
    return _drawdown_policy_digest(settings["risk_original_sha256"]) if "risk_original_sha256" in settings else None


def verify_drawdown_policy_digest(expected, actual):
    _need(actual == _drawdown_policy_digest(expected), "original_drawdown_policy_changed")


def registered_drawdown_policy_digest(promotion, configured):
    if "drawdown_policy_sha256" not in promotion:
        return configured
    registered = _drawdown_policy_digest(promotion["drawdown_policy_sha256"])
    _need(configured in (None, registered), "original_drawdown_policy_changed")
    return registered


def _drawdown_limit(path, refs, expected):
    risk = _read(path, refs)
    if expected is not None:
        verify_drawdown_policy_digest(expected, refs[-1]["sha256"])
    limit = _number(risk.get("policy", risk)["drawdown_fraction"])
    _need(0 < limit < 1, "original_drawdown_limit_missing")
    return limit


def _rows(path, refs, scope):
    experiment, _, baseline = scope
    if Path(path).suffix!=".jsonl":return _read(path,refs)
    p=Path(path).absolute();_need(p.resolve()==p and p.is_file(),"original_path_required");rows=[]
    with p.open("rb")as stream:
        for line,raw in enumerate(stream,1):
            row=json.loads(raw)
            if row.get("experiment_id")in(experiment,baseline):
                rows.append(row);refs.append(dict(path=str(p),line=line,record_id=row["record_id"],bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    return {"rows":rows}


def verify_original_record(row, algorithms):
    algorithm=algorithms.get(row["record_id"]);body={k:v for k,v in row.items()if k!="record_id"}
    if algorithm=="CORE_CANONICAL_V1":raw=json.dumps(body,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    elif algorithm=="FREQAI_DEFAULT_JSON_V1":raw=json.dumps(body,sort_keys=True,allow_nan=False).encode()
    else:raise MissingOriginal("record_digest_algorithm_required")
    _need(hashlib.sha256(raw).hexdigest()==row["record_id"],"original_record_changed")


def _ledger(value, algorithms, scope):
    experiment, origin, baseline = scope
    rows=value["rows"];chains={experiment:[],baseline:[]}
    for row in rows:
        if row.get("experiment_id")not in chains:continue
        verify_original_record(row, algorithms)
        chain=chains[row["experiment_id"]]
        _need(row.get("correction_of")== (chain[-1]["record_id"]if chain else None),"correction_parent_missing")
        _need(row["classification"]==("FREQAI_EXPERIMENT_CORRECTION"if chain else"FREQAI_EXPERIMENT"),"original_record_class")
        chain.append(row)
    _need(chains[experiment]and chains[experiment][0]["record_id"]==origin and chains[baseline],"original_origin_missing")
    return chains


def _table_rows(db):
    return ([dict(r)for r in db.execute("SELECT * FROM trades ORDER BY rowid")],
            [dict(r)for r in db.execute("SELECT * FROM orders ORDER BY rowid")])


def _logical(rows, orders, writer=None):
    originals = [rows, orders]
    if writer is not None:
        originals.append(writer)
    return hashlib.sha256(json.dumps(originals,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()


def _verified_capture_writer(db, expected):
    if expected is None:
        return None
    try:
        rows = db.execute('SELECT string_value FROM "KeyValueStore" WHERE key=? LIMIT 2',
                          (FORWARD_CAPTURE_WRITER_KEY,)).fetchall()
    except sqlite3.OperationalError:
        raise MissingOriginal("forward_capture_writer_missing") from None
    _need(rows, "forward_capture_writer_missing")
    _need(len(rows) == 1 and rows[0][0] == expected, "forward_capture_writer_changed")
    return rows[0][0]


def _active_unchanged(record):
    ref=record["source_ref"]
    if ref.get("source_kind")!="ACTIVE_NATIVE_SQLITE":return
    with closing(sqlite3.connect(Path(ref["path"]).as_uri()+"?mode=ro",uri=True))as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON")
        version=db.execute("PRAGMA data_version").fetchone()[0];db.execute("BEGIN")
        writer = _verified_capture_writer(db, ref.get("forward_capture_writer"))
        _need(_logical(*_table_rows(db), writer)==ref["logical_sha256"],"native_active_changed")
        db.execute("ROLLBACK");_need(db.execute("PRAGMA data_version").fetchone()[0]==version,"native_active_changed")


def _trades(account, pairs, since, observed, rates, refs, *, capture_writer=None):
    active=account.get("source_kind")=="ACTIVE_NATIVE_SQLITE"
    _need(active or account.get("source_kind")in(None,"FROZEN_NATIVE_SQLITE"),"native_source_kind")
    p=Path(account["active_db_path"]if active else account["snapshot_path"]).absolute()
    _need(p.resolve()==p and p.is_file(),"native_snapshot_missing")
    if active:
        ref=dict(path=str(p),source_kind="ACTIVE_NATIVE_SQLITE",mutable=True,
            representation="SQLITE_RO_BEGIN_LOGICAL_ROWS",as_of=observed.isoformat())
    else:
        # Strict original frozen-copy branch; never use this for a live WAL DB.
        raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
        _need(digest==account["snapshot_sha256"]and len(raw)==account["snapshot_bytes"],"native_snapshot_changed")
        ref=dict(path=str(p),bytes=len(raw),sha256=digest)
    refs.append(ref);closed=[];net=0.;opened={};total=0
    with closing(sqlite3.connect(p.as_uri()+("?mode=ro"if active else"?mode=ro&immutable=1"),uri=True))as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON")
        version=db.execute("PRAGMA data_version").fetchone()[0];db.execute("BEGIN")
        writer = _verified_capture_writer(db, capture_writer)
        rows,orders=_table_rows(db)
        for record in rows:
            row=dict(record);total+=1;pair=row["pair"]
            _need(row["is_open"]in(0,1)and row["is_short"]in(0,1),"native_trade_state_unknown")
            _need(pair in pairs and row["timeframe"]==1 and row["strategy"]=="QFMinuteMultiTarget","native_experiment_binding")
            _need(since<=_time(row["open_date"])<=observed,"native_trial_time")
            _number(row["funding_fees"]);_number(row["fee_open_cost"])
            _need(_number(row["fee_open"])in rates[pair]and _number(row["fee_close"])in rates[pair],"commission_original_mismatch")
            if row["is_open"]:opened[row["id"]]=row;continue
            _need(_time(row["open_date"])<=_time(row["close_date"])<=observed,"native_close_time")
            _number(row["fee_close_cost"]);entry=exit_=0.;entry_side="sell"if row["is_short"]else"buy"
            for order in db.execute("SELECT * FROM orders WHERE ft_trade_id=?",(row["id"],)):
                _need(order["ft_pair"]==pair and str(order["order_id"]).startswith("dry_run_"),"native_paper_order_binding")
                _need(order["ft_is_open"]in(0,1),"native_order_state_unknown")
                filled=_number(order["filled"]);_need(filled>=0,"native_fill")
                if not filled:continue
                _need(not order["ft_is_open"]and order["status"]=="closed"and _number(order["average"])>0,"native_closed_fill")
                if order["ft_order_side"]==entry_side:entry+=filled
                else:exit_+=filled
            _need(entry>0 and abs(entry-exit_)<=max(1e-8,entry*1e-6),"native_round_not_closed")
            closed.append(str(row["id"]));net=math.fsum((net,_number(row["close_profit_abs"])))
        if active:
            db.execute("ROLLBACK")
            _need(db.execute("PRAGMA data_version").fetchone()[0]==version,"native_active_changed")
            ref.update(logical_sha256=_logical(rows,orders,writer),read_at=datetime.now(timezone.utc).isoformat(),
                trade_rows=len(rows),order_rows=len(orders))
            if writer is not None:
                ref["forward_capture_writer"] = writer
    if not active:_need(hashlib.sha256(p.read_bytes()).hexdigest()==digest,"native_snapshot_changed")
    return dict(closed_ids=closed,closed_net=net,open=opened,total=total,
                trades=rows,orders=orders,source_ref=ref)


def _boundary(value):
    if "snapshot"in value:return value["snapshot"]
    if "files"in value:return next(v["content"]for k,v in value["files"].items()if k.startswith("qf_forward_current_"))
    return value


def _costs(snapshot, commission_sha, pairs):
    snapshot=copy.deepcopy(snapshot)
    for arm in ARMS:
        a=snapshot["arms"][arm];c=a["cost_source"]
        _need(commission_sha in c["fee_source_ref"]and c["funding_source_ref"]not in("",UNKNOWN)and _time(c["as_of"])==_time(snapshot["as_of"]),"boundary_cost_original_missing")
        for p in a["open_positions"]:
            _need(p["pair"]in pairs,"boundary_pair")
            for key in("native_fee_open_cost","native_fee_close_rate","native_funding_fees"):_number(p[key])
        c["complete"]=True  # Derived from originals, not an input PASS/complete flag.
    return snapshot


LEGACY_CAPTURE_ENGINE = "2026.10"


def _bound_native_paper_funding(start, end, public, funding, registration, *, capture_engine=LEGACY_CAPTURE_ENGINE):
    if (registration is None or funding.get("status") != "COMPLETE"
            or funding.get("registration_record_id") != registration
            or funding.get("capture_asof") != end["as_of"]
            or not all(capture.get("native_engine") == capture_engine for capture in (start, end, public))):
        return False
    try:
        from freqtrade import __version__
    except ImportError:
        return False
    # The capture stays bound to its original engine. The verified 2026.11
    # reader also reproduces the original Binance settlement and profit math.
    if capture_engine == LEGACY_CAPTURE_ENGINE:
        return __version__ in (LEGACY_CAPTURE_ENGINE, "2026.11")
    return capture_engine == __version__ == "2026.11"


def _new_engine_capture(start, end, public, method, registration):
    versions = tuple(row.get("native_engine") for row in (start, end, public))
    if "2026.11" not in (*versions, method.get("native_engine")):
        return None
    _need(registration is not None and method.get("native_engine") == "2026.11"
          and versions == ("2026.11",) * 3, "forward_capture_engine_binding")
    try:
        from freqtrade import __version__
    except ImportError:
        __version__ = None
    _need(__version__ == "2026.11", "forward_capture_reader_engine")
    return {"capture": "2026.11", "reader_sdk": __version__}


def read_plan(*, ledger_path, record_digest_algorithms, registration_path, start_path,
              end_path, public_sources_path, commission_path, risk_path=None, equity_history_path=None,
              price_path=None, funding_history_path=None, profit_for=None, execution_probe=None,
              registration_identity=None, risk_original_sha256=None):
    """Read named public artifacts; absent/invalid evidence yields no validation.

    equity_history_path, when available, contains observations: ORIGINAL native
    capture snapshots covering the original experiment at 1m marks, including open
    PnL/partial realized/costs. Alternatively original complete high/low bars plus
    untruncated funding history can establish a conservative bound for supported
    full-fill rounds. No endpoint-only DD or producer-supplied PASS is accepted.
    Supplying price/funding selects that conservative route; for a separately
    frozen complete observed trajectory, omit those two paths. Bounds above the
    limit do not assert an actual drawdown breach and do not change any gate.
    """
    report=dict(state="WAIT",experiment_id=EXPERIMENT,origin_trial_record_id=ORIGIN,
        scope="TEST_VALIDATION_ONLY_NOT_ECONOMIC_NOT_CASH",validation=None,metrics={},checks={},missing=[],source_refs=[])
    refs=report["source_refs"];checks=report["checks"];metrics=report["metrics"]
    from producer.paper_account_snapshot import native_profit, drawdown_bound
    profit_for=profit_for or native_profit
    bounded=price_path is not None and funding_history_path is not None
    if risk_path is None or (equity_history_path is None and not bounded):
        report["missing"].append("original_drawdown_policy_and_full_equity_observations")
    try:
        scope = _registration(registration_identity)
        experiment, origin, baseline = scope
        report.update(experiment_id=experiment, origin_trial_record_id=origin)
        if registration_identity is not None:
            report["registration_identity"] = copy.deepcopy(registration_identity)
        execution_probe=probe_scope(execution_probe, registration_identity=registration_identity)
        chains=_ledger(_rows(ledger_path,refs,scope),record_digest_algorithms,scope);original=chains[experiment][0]["result"]
        _need(original.get("classification") == "FORWARD_PREREGISTRATION"
              and original.get("experiment_id") == experiment, "original_experiment_binding")
        if execution_probe is not None and registration_identity is not None:
            from producer.cost_quote_window_v2 import QuoteError, cost_probe_window
            try:
                cost_probe_window(original, execution_probe['source'])
            except QuoteError as error:
                raise MissingOriginal(str(error)) from error
            report['probe_end'] = original['execution_cost_sampling']['end']
        policy=original["promotion"];pairs=original["pairs"];checks["original_ledger"]=True
        risk_original_sha256 = registered_drawdown_policy_digest(policy, risk_original_sha256)
        registration=_read(registration_path,refs);row=registration["original_ledger_record"]
        _need(row in chains[baseline]and row==chains[baseline][-1],"registered_correction_missing")
        method=row["result"]["prospective_comparison"];_need(method==registration["method"],"registered_method_changed")
        _need(chains[baseline][0]["result"]["parent_experiment"]==experiment,"baseline_parent_changed")
        _need(_time(method["registered_at"])<=_time(method["start"])and _time(method["end"])==_time(original["at"])+timedelta(days=14),"registered_window_changed")
        first_trade_at = _time(original["at"])
        comparison_record = None
        if registration_identity is not None:
            registered_at, registered_start = (_time(method[key]) for key in ("registered_at", "start"))
            _need(R160_COMPARISON_END <= first_trade_at <= registered_at, "successor_registration_window")
            _need(policy["kind"] == "TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION", "registration_policy")
            comparison_record = row["record_id"]
            _need(registration.get("record_id") == comparison_record, "registration_capture_identity")
            first_trade_at = registered_start
        commission=_read(commission_path,refs);commission_sha=refs[-1]["sha256"];rates={}
        for source in commission["original_sources"]:
            raw=base64.b64decode(source["body_base64"],validate=True)
            _need(len(raw)==source["bytes"]and hashlib.sha256(raw).hexdigest()==source["sha256"],"commission_raw_missing")
            c=json.loads(raw);rates[c["symbol"].replace("USDT","/USDT:USDT")]=set(_number(c[k])for k in("makerCommissionRate","takerCommissionRate"))
        public=_read(public_sources_path,refs);observed=_time(public["at"]);records={}
        start = None
        if comparison_record is not None:
            start=_costs(_boundary(_read(start_path,refs)),commission_sha,pairs)
            _need(start.get("registration_record_id") == public.get("registration_record_id") == comparison_record,
                  "registration_capture_identity")
            first_trade_at = max(first_trade_at, _time(start["as_of"]))
            report["comparison_start"] = first_trade_at.isoformat()
        budget=chains[baseline][0]["result"]["budget"];horizon=chains[baseline][0]["result"]["hold_minutes"]
        _need(horizon in original["targets_minutes"],"original_horizon_changed")
        for arm in ARMS:
            account=public["accounts"][arm];cfg=account["public_config"]
            _need(cfg["dry_run"]is True and cfg["timeframe"]=="1m"and account["pairs"]==pairs,"public_experiment_binding")
            _need(cfg["qf_freqai"]["trade_horizon"]==horizon and cfg["qf_freqai"].get("rule_baseline",False)==(arm==ARMS[1]),"original_rule_baseline_missing")
            _need(all(cfg[k]==v for k,v in budget.items())and _number(cfg["dry_run_wallet"])==_number(original["simulation_seed"]["equity"]),"comparable_risk_budget_missing")
            writer = forward_capture_writer(comparison_record, arm) if method.get("native_engine") == "2026.11" else None
            records[arm]=_trades(account,pairs,first_trade_at,observed,rates,refs,capture_writer=writer)
        checks["raw_costs_and_risk_budget"]=True;model=records[ARMS[0]]
        metrics.update(completed_paper_rounds=len(model["closed_ids"]),all_native_trades=model["total"],closed_native_net=model["closed_net"])
        checks["sample_sufficient"]=len(model["closed_ids"])>=policy["minimum_completed_paper_rounds"]
        active=any(r["source_ref"].get("mutable")for r in records.values())
        report.update(source_custody="ACTIVE_READ_ONLY_TRANSACTION_NOT_FROZEN"if active else"FROZEN_NATIVE_SNAPSHOTS",
            requires_fresh_freeze_before_signing=active)
        if active:report.update(mutable=True,not_frozen=True,signing_authorization="NOT_GRANTED")
        if start is None:
            start=_costs(_boundary(_read(start_path,refs)),commission_sha,pairs)
        end=_costs(_boundary(_read(end_path,refs)),commission_sha,pairs)
        if comparison_record is not None:
            _need(end.get("registration_record_id") == comparison_record, "registration_capture_identity")
        engine = _new_engine_capture(start, end, public, method, comparison_record)
        if engine is not None:
            report["paper_engine"] = engine
        if active:_need(_time(end["as_of"])==observed,"active_source_asof_mismatch")
        _need(_time(method["start"])<=_time(start["as_of"])<_time(end["as_of"])<=_time(method["end"]),"comparison_outside_original_window")
        if active and not checks["sample_sufficient"]and execution_probe is None:
            report["state"]="WAIT_SAMPLE";return report
        for arm in ARMS:
            r=records[arm];a=end["arms"][arm]
            _need(math.isclose(_number(a["closed_profit_abs"]),r["closed_net"],abs_tol=1e-8,rel_tol=0)and {p["trade_id"]for p in a["open_positions"]}==set(r["open"]),"endpoint_and_database_differ")
            for p in a["open_positions"]:_need(_number(p["native_funding_fees"])==_number(r["open"][p["trade_id"]]["funding_fees"]),"endpoint_funding_changed")
            for p in a["open_positions"]:
                row=r["open"][p["trade_id"]];native=profit_for(dict(row),_number(end["prices"][row["pair"]]))
                _need(_number(native.total_profit)==_number(p["native_total_profit_abs"]),"endpoint_native_profit_changed")
        comparison=compare(start,end,registered_start=method["start"]);_need(comparison["status"]=="KNOWN","comparison_unknown")
        full_net=comparison["arms"][ARMS[0]]["end"]["net_equity"]-end["arms"][ARMS[0]]["initial_wallet"]
        metrics.update(full_experiment_net=full_net,relative_return_difference=comparison["relative_return_difference"])
        checks.update(net_positive=full_net>0,beats_baseline=comparison["relative_return_difference"]>0)
        _need(policy["maximum_drawdown_source"]=="existing_account_drawdown_fraction","original_drawdown_source_changed")
        if risk_path is not None and bounded:
            limit=_drawdown_limit(risk_path,refs,risk_original_sha256)
            prices=_read(price_path,refs);funding=_read(funding_history_path,refs)
            if comparison_record is not None:
                _need(prices.get("status")=="COMPLETE" and prices.get("registration_record_id")==comparison_record
                      and _time(prices.get("capture_asof",""))==_time(end["as_of"])
                      and set(prices["pairs"])==set(pairs),"successor_drawdown_price_identity")
                first_minute=first_trade_at.replace(second=0,microsecond=0)
                last_minute=_time(end["price_at"])
                minutes=(last_minute-first_minute)//timedelta(minutes=1)
                _need(minutes>0 and first_minute+timedelta(minutes=minutes)==last_minute,
                      "successor_drawdown_price_coverage")
                for pair in pairs:
                    candles=prices["pairs"][pair]
                    _need(len(candles)==minutes and all(_time(candle["date"])==first_minute+timedelta(minutes=i)
                          for i,candle in enumerate(candles)),"successor_drawdown_price_coverage")
                    _need(all(_number(candle.get("volume",0))>0 for candle in candles),
                          "successor_drawdown_price_volume_required")
                metrics["drawdown_price_basis"]=SUCCESSOR_PRICE_BASIS
            bound=drawdown_bound(model["trades"],model["orders"],prices["pairs"],funding,
                wallet=_number(original["simulation_seed"]["equity"]),start=report.get("comparison_start",original["at"]),
                end=end["price_at"],profit_for=profit_for,
                binance_paper_2026_10=_bound_native_paper_funding(start,end,public,funding,comparison_record,
                    capture_engine=engine["capture"] if engine is not None else LEGACY_CAPTURE_ENGINE))
            _need(bound["status"]=="KNOWN","drawdown_bound_unknown:"+bound.get("reason","UNKNOWN"))
            metrics.update(drawdown_upper_bound=bound["drawdown_upper_bound"],drawdown_limit=limit,
                drawdown_mark_granularity="completed_1m_HIGH_LOW_ENVELOPE",drawdown_scope=bound["scope"])
            if bound["funded_rounds"]:
                metrics.update(drawdown_funding_scope=bound["funding_scope"],
                               drawdown_funded_rounds=bound["funded_rounds"])
            checks["drawdown_within_original_limit"]=bound["drawdown_upper_bound"]<limit
        elif risk_path is not None and equity_history_path is not None:
            limit=_drawdown_limit(risk_path,refs,risk_original_sha256)
            history=_read(equity_history_path,refs)["observations"];peak=maximum=0.;previous=None
            first_mark = "as_of" if comparison_record is None else "price_at"
            _need(_time(history[0][first_mark]) <= first_trade_at and history[-1] == end, "full_equity_coverage_missing")
            for raw in history:
                if comparison_record is not None:
                    _need(raw.get("registration_record_id") == comparison_record, "registration_capture_identity")
                if engine is not None:
                    _need(raw.get("native_engine") == engine["capture"], "forward_capture_engine_binding")
                snapshot=_costs(raw,commission_sha,pairs);mark=_time(snapshot["price_at"])
                _need(previous is None or(mark-previous).total_seconds()==60,"equity_minute_missing")
                equity=_equity(snapshot,ARMS[0])["net_equity"];_need(equity>0,"nonpositive_equity")
                peak=max(peak,equity);maximum=max(maximum,(peak-equity)/peak);previous=mark
            metrics.update(drawdown_fraction=maximum,drawdown_limit=limit,drawdown_mark_granularity="1m")
            checks["drawdown_within_original_limit"]=maximum<limit
        if risk_original_sha256 is not None and "drawdown_within_original_limit" in checks:
            report["risk_original_sha256"]=risk_original_sha256
        for record in records.values():_active_unchanged(record)
        if active:
            for ref in refs:
                if ref.get("path")in(str(Path(public_sources_path).absolute()),str(Path(end_path).absolute())):
                    _need(hashlib.sha256(Path(ref["path"]).read_bytes()).hexdigest()==ref["sha256"],"active_capture_changed")
        ready=all(checks.values())if execution_probe is None else (
            set(checks)==ORIGINAL_CHECKS|COMPARISON_CHECKS and all(checks[k]is True for k in ORIGINAL_CHECKS))
        if not report["missing"]and ready:
            if active:
                report["state"]="READONLY_ANALYSIS_READY"if execution_probe is None else"READONLY_PROBE_ANALYSIS_READY";return report
            report["state"]="READY_TEST_VALIDATION"if execution_probe is None else"READY_EXECUTION_PROBE"
            report["validation"]=dict(kind=policy["kind"]if execution_probe is None else PROBE_KIND,decision="TEST",experiment_id=experiment,
                origin_trial_record_id=origin,completed_paper_round_ids=model["closed_ids"],
                net_after_cost_positive=checks['net_positive'],beats_same_input_rule_baseline=checks['beats_baseline'],cost_complete=True,
                maximum_drawdown_source=policy["maximum_drawdown_source"],drawdown_within_frozen_limit=True,
                same_input_window_verified=True,source_bytes_verified=True,frozen_at=end["as_of"],
                economic_qualification="NOT_GRANTED",counts_as_trial=False,source_refs=copy.deepcopy(refs),
                record_digest_algorithms=dict(record_digest_algorithms),**metrics)
            if engine is not None:
                report["validation"]["paper_engine"] = engine
            if execution_probe is not None:
                report['validation'].update(execution_probe=execution_probe,comparison_checks=copy.deepcopy(checks))
    except Exception as error:
        report["missing"].append(str(error)if isinstance(error,MissingOriginal)else type(error).__name__)
    return report
