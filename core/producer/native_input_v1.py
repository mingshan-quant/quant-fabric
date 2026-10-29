"""Explicit Mini input bootstrap and bounded public-data child, not a scheduler.

Original E bytes are retained as parent evidence. Native configuration and every
download/conversion are a different input version. No key, order or Hub operation.
"""
from datetime import datetime, timedelta, timezone
import inspect
import json
import os
from pathlib import Path
import platform
import re
import sys

import supply_core as S

SCOPE = "R53-native-closed-input-v1"
ENDPOINT = "http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"
POLICY = "freeze/native_input_bootstrap.json"
PARENT = "original_input/current_E"
ORIGINAL_DOWNLOAD_SHA = "a9b59e5e7bb93b1485ec51b76858db9c52a743b8054937fb550a3cdfe54bdf13"


def active(root):
    return os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1" and (Path(root) / POLICY).exists()


def _read(root, name, expected=None):
    import input_versions as I
    path = I.safe(root, name)
    if not path.is_file() or not 0 < path.stat().st_size <= S.MAX_STATE:
        raise ValueError("native_input_missing_or_bound:" + name)
    raw = path.read_bytes()
    if expected is not None and S.digest(raw) != expected:
        raise ValueError("native_input_source_changed:" + name)
    return json.loads(raw), S.digest(raw)


def policy(root, *, catalogue=True):
    """The explicit frozen input policy cannot confer signing/upload authority."""
    if not active(root):
        raise ValueError("native_input_not_enabled")
    value, _ = _read(root, POLICY)
    if (type(value) is not dict or set(value) != {"schema_version", "purpose", "parent_manifest_sha256", "parent_batch_sha256", "historical_dedup"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["purpose"] != "LOCAL_RESEARCH_RETEST"
            or value["historical_dedup"] != "UNKNOWN"
            or any(type(value[k]) is not str or not re.fullmatch("[0-9a-f]{64}", value[k])
                   for k in ("parent_manifest_sha256", "parent_batch_sha256"))):
        raise ValueError("native_input_policy_schema")
    manifest, mh = _read(root, PARENT + "/MANIFEST.json", value["parent_manifest_sha256"])
    if S.digest(manifest["identity"]) != manifest["version"]:
        raise ValueError("native_input_parent_identity")
    config, ch = _read(root, PARENT + "/config.json", manifest["config_sha256"])
    rules, rh = _read(root, PARENT + "/rules.json", manifest["rules_file_sha256"])
    batch, bh = _read(root, "original_input/batch1851.json", value["parent_batch_sha256"])
    if (batch["baseline_sources"]["new_input_manifest"] != mh
            or manifest["identity"]["timerange"] != rules["ranges"]["in_sample"]
            or rules["ranges"]["out_of_sample_reserved"] != "20260301-20260731"):
        raise ValueError("native_input_parent_scope")
    refs = {PARENT + "/MANIFEST.json": mh, PARENT + "/config.json": ch,
            PARENT + "/rules.json": rh, "original_input/batch1851.json": bh, POLICY: S.file_hash(Path(root) / POLICY)}
    if catalogue:
        for original, expected in batch["baseline_sources"].items():
            name = original.replace("\\", "/")
            if name == "freeze/freeze_manifest.json" or re.fullmatch(r"freeze/batch[2-9]\.json", name):
                _, refs[name] = _read(root, name, expected)
        required = {"freeze/freeze_manifest.json", *("freeze/batch%d.json" % n for n in range(2, 10))}
        if not required <= refs.keys():
            raise ValueError("native_input_catalogue_incomplete")
        if (Path(root) / "original_input/qfthin_dl.json").exists():
            _, refs["original_input/qfthin_dl.json"] = _read(root, "original_input/qfthin_dl.json", ORIGINAL_DOWNLOAD_SHA)
    retired = {"legacy_relative_path": "config/qfthin_dl.json", "sha256": ORIGINAL_DOWNLOAD_SHA,
               "used_for_native_execution": False, "replaced_by": "native_input_v1 fixed public CCXT configuration",
               "retained_in_parent_manifest": True}
    if manifest["identity"].get("sources", {}).get("config/qfthin_dl.json") != ORIGINAL_DOWNLOAD_SHA:
        raise ValueError("native_retired_download_parent_ref")
    return {"policy": value, "manifest": manifest, "config": config, "rules": rules, "refs": refs,
            "retired_download_config": retired}


def make_plan(root, at=None, attempt=1):
    import input_versions as I
    root = Path(root)
    parent = policy(root)
    at = at or datetime.now(timezone.utc)
    if at.tzinfo is None or type(attempt) is not int or not 1 <= attempt <= 9999:
        raise ValueError("native_input_plan_arguments")
    end = at.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    old = I.current(root)
    if old is None:
        interval = parent["manifest"]["identity"]["timerange"]
        left, right = map(I.day, interval.split("-"))
        if right > end:
            raise ValueError("native_input_parent_not_closed")
    else:
        left = I.day(old["manifest"]["identity"]["timerange"].split("-")[1])
        if end - left < timedelta(days=2):
            return {"ready": False, "reason": "WAIT_TWO_UNUSED_CLOSED_UTC_DAYS",
                    "next_check_utc": (left + timedelta(days=2)).isoformat().replace("+00:00", "Z")}
        # A finite frozen plan is closed before switching its data basis.
        state = S.load(root / "state/continuation.json", {})
        pointer = state.get("continuing_research", {})
        if pointer:
            plan, _ = _read(root, "freeze/continuing/" + pointer["plan_id"] + ".json", pointer["manifest_sha256"])
            expected = {c["mechanism_semantic_sha256"] for c in plan["identity"]["candidates"]}
            done = {j.get("mechanism_semantic_sha256") for j in S.jobs(root)
                    if j.get("continuing_plan_id") == pointer["plan_id"] and j["status"] in {"LOCAL_RESULT_READY", "FAILED"}}
            if not expected <= done:
                return {"ready": False, "reason": "WAIT_CURRENT_NATIVE_PLAN_TERMINAL", "next_check_seconds": 30}
        right = min(end, left + timedelta(days=2))
        interval = left.strftime("%Y%m%d") + "-" + right.strftime("%Y%m%d")
    if left < I.day("20260731") or not timedelta(0) < right - left <= timedelta(days=29):
        raise ValueError("native_input_closed_window_scope")
    cfg, _ = _read(root, "config/qfthin_bt.json")
    def credentials(value):
        if type(value) is dict:
            for key, item in value.items():
                if key.lower() in {"key", "secret", "password", "token", "apikey", "api_key", "api_secret"} and item:
                    raise ValueError("native_input_credentials_forbidden")
                credentials(item)
        elif type(value) is list:
            for item in value:
                credentials(item)
    credentials(cfg)
    ccxt = cfg.get("exchange", {}).get("ccxt_config", {})
    if (cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures" or cfg.get("dry_run") is not True
            or cfg.get("exchange", {}).get("pair_whitelist") != ["BTC/USDT:USDT"]
            or ccxt.get("urls", {}).get("api", {}).get("fapiPublic") != ENDPOINT
            or ccxt.get("options", {}).get("fetchMarkets", {}).get("types") != ["linear"]
            or any(ccxt.get(k) for k in ("proxyUrl", "httpProxy", "httpsProxy", "socksProxy", "proxies"))
            or cfg["exchange"].get("ccxt_sync_config") or cfg["exchange"].get("ccxt_async_config")):
        raise ValueError("native_input_config_scope")
    sources = dict(parent["refs"])
    for name in ("producer/native_input_v1.py", "producer/input_versions.py", "producer/public_market_proxy_v1.py", "producer/supply_core.py", "producer/semantic_ast_v1.py",
                 "config/qfthin_bt.json", "freeze/public_egress.json", "freeze/mini_data_manifest.json"):
        sources[name] = S.file_hash(I.safe(root, name))
    identity = {"scope": SCOPE, "timerange": interval, "preheat_days": 2, "sources": sources,
                "previous_input_version": old["input_version"] if old else None,
                "parent_original": {"version": parent["manifest"]["version"], "refs": parent["refs"]},
                "retired_download_config": parent["retired_download_config"],
                "semantic_protocol": {"kind": "LEGACY_SEMANTIC_AST_V1", "python": platform.python_version(),
                                      "supply_source_sha256": sources["producer/supply_core.py"],
                                      "adapter_source_sha256": sources["producer/semantic_ast_v1.py"],
                                      "legacy_equivalence": "SUPPORTED_LEGACY_SUBSET_ONLY; HISTORY_UNKNOWN"},
                "historical_dedup": "UNKNOWN", "research_purpose": "MIGRATION_RETEST", "first_discovery_countable": False,
                "selected_files": list(S.DATA_NAMES), "selected_pair": "BTC/USDT:USDT"}
    pid = S.digest(identity)
    return {"ready": True, "identity": identity, "plan_id": pid, "execution_id": pid + "-%04d" % attempt,
            "attempt": attempt, "download_timerange": (left - timedelta(days=2)).strftime("%Y%m%d") + "-" + right.strftime("%Y%m%d")}


def seed_source(root, plan):
    import input_versions as I
    previous = plan["identity"]["previous_input_version"]
    if previous:
        context = I.resolve(root, {"input_version": previous})
        return context["config_path"].parent / "futures", context["manifest"]["identity"]["files"]
    directory = Path(os.environ.get("QF_THIN_DATA_DIR", ""))
    if not directory.is_absolute():
        raise ValueError("native_input_seed_directory")
    manifest = S.load(Path(root) / "freeze/mini_data_manifest.json")
    if (type(manifest) is not dict or set(manifest) != {"schema_version", "files"}
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1):
        raise ValueError("native_input_seed_manifest")
    pins = {n: manifest["files"]["futures/" + n] for n in I.NAMES if "futures/" + n in manifest["files"]}
    return directory / "futures", pins


def download(root, plan):
    """Called only by I.child's watched subprocess; <=3 finite GET data requests.

    Only the explicit BTC three-file execution closure is consumed. An exact
    complete local file needs no GET. Partial windows are fetched once
    as a whole, bounded to <=31 days including preheat. No loop retries or fills.
    """
    import ccxt
    from freqtrade.data.converter import ohlcv_to_dataframe
    from freqtrade.data.history.datahandlers.jsondatahandler import JsonDataHandler
    from freqtrade.enums import CandleType
    import input_versions as I
    root = Path(root)
    if not active(root) or plan["identity"].get("scope") != SCOPE or S.digest(plan["identity"]) != plan["plan_id"]:
        raise ValueError("native_input_download_plan")
    for name, expected in plan["identity"]["sources"].items():
        if S.file_hash(I.safe(root, name)) != expected:
            raise ValueError("native_input_download_source_changed")
    left, right = map(I.day, plan["download_timerange"].split("-"))
    if not timedelta(0) < right - left <= timedelta(days=31) or right > datetime.now(timezone.utc):
        raise ValueError("native_input_download_window")
    stage = I.safe(root, "data/input_staging/" + plan["execution_id"])
    source, pins = seed_source(root, plan)
    metadata = S.load(root / "freeze/public_egress.json")["metadata_sha256"]
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        os.environ.pop(k, None)
    exchange = ccxt.binance({"urls": {"api": {"fapiPublic": ENDPOINT}}, "options": {"fetchMarkets": {"types": ["linear"]}},
                             "enableRateLimit": True, "timeout": 70000, "maxRetriesOnFailure": 0})
    if exchange.apiKey or exchange.secret:
        raise ValueError("native_input_credentials_forbidden")
    exchange.load_markets()
    if S.digest(exchange.last_http_response.encode("utf-8")) != metadata:
        raise ValueError("native_input_metadata_changed")
    records = {}
    converter_source = inspect.getsource(ohlcv_to_dataframe).encode()
    for name in I.required_names(plan):
        target = stage / "futures" / name
        cached = source / name
        if name in pins:
            if not cached.is_file() or cached.is_symlink() or S.file_hash(cached) != pins[name]["sha256"]:
                raise ValueError("native_input_seed_changed")
            try:
                I.validate_data(cached, name, plan)
            except ValueError:
                pass
            else:
                S.exclusive(target, cached.read_bytes())
                records[name] = {"source": "VERIFIED_LOCAL_CACHE", "sha256": S.file_hash(cached),
                                 "source_pin": pins[name], "http_gets": 0}
                continue
        base, kind = name.split("_", 1)[0], name.removesuffix(".json").split("-1h-")[1]
        pair = base + "/USDT:USDT"
        params = {"until": int(right.timestamp() * 1000) - 1}
        count = int((right - left).total_seconds() / (28800 if kind == "funding_rate" else 3600))
        if kind == "funding_rate":
            got = exchange.fetch_funding_rate_history(pair, int(left.timestamp() * 1000), count, params)
            rows = [[r["timestamp"], r["fundingRate"]] for r in got]
            candle = CandleType.FUNDING_RATE
        else:
            if kind == "mark":
                params["price"] = "mark"
            rows = exchange.fetch_ohlcv(pair, "1h", int(left.timestamp() * 1000), count, params)
            candle = CandleType.MARK if kind == "mark" else CandleType.FUTURES
        raw = exchange.last_http_response.encode("utf-8")
        if len(raw) > 8_000_000 or I.managed_bytes(root) + len(raw) > I.DOWNLOAD_LIMIT:
            raise ValueError("download_new_data_limit")
        http_name = "raw_http/" + name
        S.exclusive(stage / http_name, raw)
        if len(rows) != count:
            raise ValueError("input_missing_duplicate_or_unordered_candle")
        dataframe = ohlcv_to_dataframe(rows, "1h", pair, fill_missing=False, drop_incomplete=False, candle_type=candle)
        JsonDataHandler(stage).ohlcv_store(pair, "1h", dataframe, candle)
        I.validate_data(target, name, plan)
        records[name] = {"source": "OFFICIAL_CCXT_AND_FT_CONVERTER", "http_gets": 1,
                         "http_ref": http_name, "http_bytes": len(raw), "http_sha256": S.digest(raw),
                         "selected_sha256": S.file_hash(target), "converter_source_sha256": S.digest(converter_source)}
    result = {"schema_version": 1, "plan_id": plan["plan_id"], "execution_id": plan["execution_id"],
              "metadata_sha256": metadata, "files": records, "converter_source_sha256": S.digest(converter_source),
              "ccxt_version": ccxt.__version__, "funding_rates_manually_changed": False, "fills": False}
    S.exclusive(stage / "NATIVE_PUBLIC_DATA_RECEIPT.json", S.canonical(result) + b"\n")
    return result


if __name__ == "__main__":
    import input_versions as I
    if len(sys.argv) != 4 or sys.argv[1] != "--download":
        raise SystemExit("native_input_arguments")
    root, plan_path = Path(sys.argv[2]), Path(sys.argv[3])
    plan = S.load(plan_path)
    if plan_path.resolve() != I.safe(root, "state/input_download/" + plan["execution_id"] + ".plan.json").resolve():
        raise SystemExit("native_input_plan_path")
    download(root, plan)
