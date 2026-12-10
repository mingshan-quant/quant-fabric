"""Opt-in raw-settlement model for a frozen, unsigned research child only.

Keep the input's original SDK files. This model uses the separately retained
public funding pages before any backtest order or wallet update. A settlement
at the same instant as a fill is ordered FUNDING, EXIT, ENTRY: (open, close].
This is the declared research model, not a claim about venue sub-ms ordering.
"""
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import sys
import zipfile

CONTRACT = "RAW_MS_FUNDING_EXIT_ENTRY_V1"
EVENT_IDENTITY = "SYMBOL_TIME_RATE_TYPE_V1"
PAGE_LIMIT = 1000


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _read_pin(root, pin):
    relative = Path(pin["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("research_funding_source_path")
    path = root / relative
    if path.resolve() != path or type(pin['bytes']) is not int or pin['bytes'] <= 0:
        raise ValueError("research_funding_source_changed")
    from producer.node_runtime_v1 import _metrics_regular_file
    try:
        size, digest, raw = _metrics_regular_file(path, keep_bytes=True, max_bytes=pin['bytes'])
    except (OSError, ValueError) as error:
        raise ValueError("research_funding_source_changed") from error
    if size != pin['bytes'] or digest != pin['sha256']:
        raise ValueError("research_funding_source_changed")
    return raw


def _number(value, label, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("research_funding_" + label)
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("research_funding_" + label) from error
    result = float(number)
    if not number.is_finite() or not math.isfinite(result) or positive and number <= 0:
        raise ValueError("research_funding_" + label)
    return result


def official_archive_events(root, pair, source):
    """Independently read the frozen Binance monthly settlement ZIPs."""
    start, end = source['start_ms'], source['end_ms']
    symbol = pair.split('/')[0] + 'USDT'
    month = datetime.fromtimestamp(start / 1000, timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    pins = source.get('official_settlement_archives')
    if type(pins) is not list or not pins:
        raise ValueError('research_funding_archive_scope')

    events = []
    for pin in pins:
        first = int(month.timestamp()) * 1000
        if first >= end or type(pin) is not dict or set(pin) != {'path', 'bytes', 'sha256'}:
            raise ValueError('research_funding_archive_scope')
        name = f'{symbol}-fundingRate-{month:%Y-%m}'
        month = month.replace(year=month.year + 1, month=1) if month.month == 12 else month.replace(month=month.month + 1)
        stop = int(month.timestamp()) * 1000
        if (pin['path'] != f'public-funding/{symbol}/{name}.zip'
                or type(pin['bytes']) is not int or not 0 < pin['bytes'] <= 512_000):
            raise ValueError('research_funding_archive_pin')
        with zipfile.ZipFile(io.BytesIO(_read_pin(root, pin))) as archive:
            member = name + '.csv'
            if archive.namelist() != [member] or archive.getinfo(member).file_size > 512_000:
                raise ValueError('research_funding_archive_members')
            rows = csv.reader(io.StringIO(archive.read(member).decode('utf-8-sig')))
        if next(rows, None) != ['calc_time', 'funding_interval_hours', 'last_funding_rate']:
            raise ValueError('research_funding_archive_header')
        previous = first - 1
        for raw_time, _, raw_rate in rows:
            stamp = int(raw_time)
            if not previous < stamp < stop:
                raise ValueError('research_funding_archive_clock')
            previous = stamp
            rate = _number(raw_rate, 'archive_rate')
            if start <= stamp < end:
                events.append((stamp, rate))
    if stop < end or not events:
        raise ValueError('research_funding_archive_scope')
    return events


def make_binding(data_root, manifest, pairs, *, manifest_bytes=None):
    """Bind already captured original pages; no network, download or new ledger."""
    root = Path(data_root).resolve(strict=True)
    path = root / "MANIFEST.json"
    raw = manifest_bytes
    if raw is None:
        from producer.node_runtime_v1 import _metrics_regular_file
        _, _, raw = _metrics_regular_file(path, keep_bytes=True, max_bytes=16_000_000)
    if json.loads(raw) != manifest:
        raise ValueError("research_funding_manifest_changed")
    if (not isinstance(pairs, list) or not pairs or len(set(pairs)) != len(pairs)
            or any(not isinstance(p, str) or re.fullmatch(r"[A-Z0-9]{1,30}/USDT:USDT", p) is None
                   for p in pairs)):
        raise ValueError("research_funding_pairs")
    sources = manifest["download_receipt"].get("funding_completion", {})
    selected = {}
    for pair in pairs:
        name = pair.replace("/", "_").replace(":", "_") + "-1h-funding_rate.json"
        source = sources.get(name, {})
        if (source.get("verified_original_events") is not True or not source.get("pages")
                or type(source.get("rows")) is not int or source["rows"] <= 0):
            raise ValueError("research_funding_originals_missing:" + pair)
        selected[pair] = {"source_name": name, "rows": source["rows"], "pages": [
            {key: page[key] for key in ("path", "bytes", "sha256", "rows")}
            for page in source["pages"]]}
        if source.get("event_identity") is not None:
            if source["event_identity"] != EVENT_IDENTITY:
                raise ValueError("research_funding_event_identity")
            selected[pair].update({key: source[key] for key in (
                "event_identity", "event_count", "start_ms", "end_ms", "rate_types", "raw_replay_required")})
            if 'time_resolution_contract' in source:
                if source['time_resolution_contract'] != 'EXACT_MS_V1':
                    raise ValueError('research_funding_time_contract')
                selected[pair]['time_resolution_contract'] = source['time_resolution_contract']
            selected[pair]["rate_type_coverage"] = "EXPLICIT_REGULAR_SPECIAL"
        else:
            # Old pages stay legal/readable, but their time-only pagination
            # and missing type never establish a stock-dividend contract.
            selected[pair]["rate_type_coverage"] = "LEGACY_NOT_STOCK_VERIFIED"
        if 'archive_parent' in source:
            selected[pair]['archive_parent'] = source['archive_parent']
    binding = {"method": CONTRACT, "data_root": str(root), "pairs": selected,
               "manifest": {"path": "MANIFEST.json", "bytes": len(raw),
                            "sha256": sha256(raw).hexdigest()}}
    # Refuse a missing settlement mark before starting a potentially long study.
    load_events(binding, manifest_bytes=raw)
    return binding


def load_events(binding, *, manifest_bytes=None):
    """Return exact exchange event times and settlement prices, with source pins."""
    if binding.get("method") != CONTRACT:
        raise ValueError("research_funding_contract")
    root = Path(binding["data_root"])
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError("research_funding_data_root")
    manifest_pin = binding["manifest"]
    if manifest_bytes is None:
        manifest_bytes = _read_pin(root, manifest_pin)
    elif len(manifest_bytes) != manifest_pin['bytes'] or sha256(manifest_bytes).hexdigest() != manifest_pin['sha256']:
        raise ValueError("research_funding_source_changed")
    manifest = json.loads(manifest_bytes)
    sources = manifest["download_receipt"].get("funding_completion", {})
    result = {}
    for pair, selected in binding["pairs"].items():
        if re.fullmatch(r"[A-Z0-9]{1,30}/USDT:USDT", pair) is None:
            raise ValueError("research_funding_pair")
        name = pair.replace("/", "_").replace(":", "_") + "-1h-funding_rate.json"
        source = sources.get(name, {})
        expected = [{key: page[key] for key in ("path", "bytes", "sha256", "rows")}
                    for page in source.get("pages", [])]
        if (selected.get("source_name") != name or not expected
                or source.get("verified_original_events") is not True
                or selected["pages"] != expected or selected["rows"] != source["rows"]):
            raise ValueError("research_funding_original_binding")
        symbol = pair.split("/")[0] + "USDT"
        typed = source.get("event_identity") == EVENT_IDENTITY
        if source.get("event_identity") not in (None, EVENT_IDENTITY):
            raise ValueError("research_funding_event_identity")
        if typed and any(selected.get(key) != source.get(key) for key in (
                "event_identity", "event_count", "start_ms", "end_ms", "rate_types", "raw_replay_required")):
            raise ValueError("research_funding_original_binding")
        if selected.get('archive_parent') != source.get('archive_parent'):
            raise ValueError('research_funding_original_binding')
        if 'archive_parent' in source:
            if len(selected['pages'])!=1:
                raise ValueError('research_funding_parent_pages')
            from producer import funding_source_lineage_v1 as Parent
            parent=source['archive_parent']
            if (type(parent) is not dict or type(parent.get('index')) is not dict
                    or parent['index'].get('sha256')!=manifest.get('identity',{}).get('funding_archive_index_sha256')
                    or typed and (parent.get('start_ms')!=source.get('start_ms') or parent.get('end_ms')!=source.get('end_ms'))):
                raise ValueError('research_funding_parent_identity')
            Parent.verify(root,parent,symbol,parent['start_ms'],parent['end_ms'],_read_pin(root,selected['pages'][0]))
        time_contract=source.get('time_resolution_contract')
        if time_contract not in (None,'EXACT_MS_V1') or selected.get('time_resolution_contract')!=time_contract:
            raise ValueError('research_funding_time_contract')
        expected_coverage = "EXPLICIT_REGULAR_SPECIAL" if typed else "LEGACY_NOT_STOCK_VERIFIED"
        if selected.get("rate_type_coverage", expected_coverage) != expected_coverage:
            raise ValueError("research_funding_rate_type_coverage")
        events = []; unique = {}; types = set()
        previous = -1
        cursor = source.get("start_ms") if typed else None
        if typed and (type(cursor) is not int or type(source.get("end_ms")) is not int
                      or cursor >= source["end_ms"]):
            raise ValueError("research_funding_page_interval")
        complete = False
        for pin in selected["pages"]:
            if not re.fullmatch(r"public-funding/" + symbol + r"/[0-9]+\.json", pin["path"]):
                raise ValueError("research_funding_page_path")
            page = json.loads(_read_pin(root, pin))
            if type(page) is not list or len(page) != pin["rows"]:
                raise ValueError("research_funding_page_rows")
            if typed:
                if (complete or pin["path"] != f"public-funding/{symbol}/{cursor}.json"
                        or len(page) > PAGE_LIMIT):
                    raise ValueError("research_funding_page_cursor")
                previous = cursor
            for event in page:
                if (event.get("symbol") != symbol or type(event.get("fundingTime")) is not int
                        or (event["fundingTime"] < previous if typed else event["fundingTime"] <= previous)
                        or typed and event["fundingTime"] >= source["end_ms"]):
                    raise ValueError("research_funding_event_order")
                previous = event["fundingTime"]
                kind = event.get("rateType", "LEGACY_UNTYPED")
                if (kind not in ("Regular", "Special", "LEGACY_UNTYPED")
                        or "rateType" in event and kind == "LEGACY_UNTYPED"):
                    raise ValueError("research_funding_rate_type_unknown")
                if typed and kind == "LEGACY_UNTYPED":
                    raise ValueError("research_funding_rate_type_missing")
                if not typed and kind == "Special":
                    raise ValueError("research_funding_typed_contract_required")
                rate = _number(event.get("fundingRate"), "rate")
                mark = _number(event.get("markPrice"), "settlement_mark", positive=True)
                key = (previous, kind)
                if key in unique and unique[key][0] != event:
                    raise ValueError("research_funding_conflicting_event")
                unique[key] = (event, (previous, rate, mark))
                types.add(kind)
            if typed:
                complete = len(page) < PAGE_LIMIT
                if not complete and previous <= cursor:
                    raise ValueError("research_funding_boundary_not_complete")
                cursor = previous
        events = [unique[key][1] for key in sorted(unique)]
        if typed and (not complete or source["rate_types"] != sorted(types)
                or source["raw_replay_required"] != (
                    "Special" in types or len(events) != len({row[0]//3600000 for row in events})
                    or (time_contract=='EXACT_MS_V1' and any(row[0]%3600000 for row in events)))):
            raise ValueError("research_funding_type_or_coverage")
        if len(events) != (selected["event_count"] if typed else selected["rows"]):
            raise ValueError("research_funding_event_rows")
        result[pair] = events
    if not result:
        raise ValueError("research_funding_no_pairs")
    return result


def install(binding):
    """Replace only this research subprocess's funding data/model, before trades."""
    import pandas as pd
    from freqtrade.exchange import Exchange
    from freqtrade.optimize.backtesting import Backtesting

    events = load_events(binding)
    digest = sha256(_canonical(binding)).hexdigest()
    frames = {}
    for pair, rows in events.items():
        frame = pd.DataFrame(rows, columns=["timestamp", "open_fund", "open_mark"])
        frame["date"] = pd.to_datetime(frame.pop("timestamp"), unit="ms", utc=True)
        frame = Exchange._add_funding_columns(frame)
        frame.attrs["research_funding_contract"] = digest
        frames[pair] = frame
    original_load = Backtesting._load_bt_data_detail
    original_fee = Exchange.calculate_funding_fees
    installed = []

    def load_detail(engine):
        original_load(engine)
        if Path(engine.config["datadir"]).resolve() != Path(binding["data_root"]):
            raise ValueError("research_funding_backtest_input_changed")
        selected = list(engine.pairlists.whitelist)
        if not selected or not set(selected) <= set(frames):
            raise ValueError("research_funding_backtest_pairs_changed")
        # These frames feed the SDK's trade/funding/wallet path, not a later PnL edit.
        engine.futures_data = {pair: frames[pair].copy() for pair in selected}
        installed.append(tuple(selected))

    def calculate(exchange, df, amount, is_short, open_date, close_date):
        if df.attrs.get("research_funding_contract") != digest:
            raise ValueError("research_funding_unbound_frame")
        first = pd.Timestamp(open_date).value
        last = pd.Timestamp(close_date).value
        if last < first or not math.isfinite(float(amount)) or amount < 0:
            raise ValueError("research_funding_position_interval")
        dates = df["_ff_date_ns"].to_numpy()
        left, right = dates.searchsorted(first, "right"), dates.searchsorted(last, "right")
        fees = sum((df["_ff_fee_per_unit"].to_numpy()[left:right] * amount).tolist())
        return fees if is_short else -fees

    Backtesting._load_bt_data_detail = load_detail
    Exchange.calculate_funding_fees = calculate

    def restore():
        Backtesting._load_bt_data_detail = original_load
        Exchange.calculate_funding_fees = original_fee

    return {"restore": restore, "installed": installed, "binding_sha256": digest,
            "event_counts": {pair: len(rows) for pair, rows in events.items()}}


def run(binding):
    state = install(binding)
    print("QF_RAW_FUNDING_CLOCK " + json.dumps({"method": CONTRACT,
          "binding_sha256": state["binding_sha256"], "event_counts": state["event_counts"]},
          sort_keys=True), file=sys.stderr)
    try:
        from freqtrade.main import main
        main(sys.argv[1:])
    finally:
        state["restore"]()
