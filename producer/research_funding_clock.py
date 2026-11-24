"""Opt-in raw-settlement model for a frozen, unsigned research child only.

Keep the input's original SDK files. This model uses the separately retained
public funding pages before any backtest order or wallet update. A settlement
at the same instant as a fill is ordered FUNDING, EXIT, ENTRY: (open, close].
This is the declared research model, not a claim about venue sub-ms ordering.
"""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

CONTRACT = "RAW_MS_FUNDING_EXIT_ENTRY_V1"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _read_pin(root, pin):
    relative = Path(pin["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("research_funding_source_path")
    path = root / relative
    if (path.resolve() != path or not path.is_file()
            or path.stat().st_size != pin["bytes"]):
        raise ValueError("research_funding_source_changed")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin["sha256"]:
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


def make_binding(data_root, manifest, pairs):
    """Bind already captured original pages; no network, download or new ledger."""
    root = Path(data_root).resolve(strict=True)
    path = root / "MANIFEST.json"
    raw = path.read_bytes()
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
    binding = {"method": CONTRACT, "data_root": str(root), "pairs": selected,
               "manifest": {"path": "MANIFEST.json", "bytes": len(raw),
                            "sha256": sha256(raw).hexdigest()}}
    # Refuse a missing settlement mark before starting a potentially long study.
    load_events(binding)
    return binding


def load_events(binding):
    """Return exact exchange event times and settlement prices, with source pins."""
    if binding.get("method") != CONTRACT:
        raise ValueError("research_funding_contract")
    root = Path(binding["data_root"])
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError("research_funding_data_root")
    manifest = json.loads(_read_pin(root, binding["manifest"]))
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
        events = []
        previous = -1
        for pin in selected["pages"]:
            if not re.fullmatch(r"public-funding/" + symbol + r"/[0-9]+\.json", pin["path"]):
                raise ValueError("research_funding_page_path")
            page = json.loads(_read_pin(root, pin))
            if type(page) is not list or len(page) != pin["rows"]:
                raise ValueError("research_funding_page_rows")
            for event in page:
                if (event.get("symbol") != symbol or type(event.get("fundingTime")) is not int
                        or event["fundingTime"] <= previous):
                    raise ValueError("research_funding_event_order")
                previous = event["fundingTime"]
                rate = _number(event.get("fundingRate"), "rate")
                mark = _number(event.get("markPrice"), "settlement_mark", positive=True)
                events.append((previous, rate, mark))
        if len(events) != selected["rows"]:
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
