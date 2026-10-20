"""Fail-closed offline market metadata bootstrap for deterministic Freqtrade replay.

This module is deliberately process-scoped.  The Worker invokes its explicit
launcher only for a task which carries a hash-pinned metadata contract.  It
never changes a normal Freqtrade invocation, and it refuses network access for
the configured exchange after loading the exact bundle.
"""

import copy
import hashlib
import importlib.util
import json
import os
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path


BUNDLE_ENV = "QF_FREQTRADE_OFFLINE_METADATA_BUNDLE"
BUNDLE_SHA_ENV = "QF_FREQTRADE_OFFLINE_METADATA_BUNDLE_SHA256"
CONTRACT_SHA_ENV = "QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_SHA256"
CONTRACT_HASH_ALGORITHM_ENV = "QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_HASH_ALGORITHM"
AUDIT_ENV = "QF_FREQTRADE_OFFLINE_METADATA_AUDIT_PATH"
EXPECTED_SYMBOLS_ENV = "QF_FREQTRADE_OFFLINE_METADATA_REQUIRED_SYMBOLS"
SCHEMA_VERSION = "deterministic_validator_metadata_bundle_v1"
NETWORK_MODE = "offline_replay_fail_closed"


class OfflineMetadataError(RuntimeError):
    """The replay cannot safely use the supplied metadata bundle."""


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _sha256_path(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _valid_sha256(value):
    value = str(value or "").lower()
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _expected_symbols():
    raw = os.environ.get(EXPECTED_SYMBOLS_ENV, "")
    try:
        values = json.loads(raw)
    except Exception as exc:
        raise OfflineMetadataError("offline_metadata_required_symbols_invalid") from exc
    if not isinstance(values, list) or not values or not all(isinstance(x, str) and x for x in values):
        raise OfflineMetadataError("offline_metadata_required_symbols_missing")
    return sorted(set(values))


def _exchange_symbol_id(symbol):
    """Map the declared CCXT futures symbol to the raw exchangeInfo id."""
    return str(symbol or "").split(":", 1)[0].replace("/", "")


def _read_bundle():
    path = Path(str(os.environ.get(BUNDLE_ENV) or ""))
    expected_sha = str(os.environ.get(BUNDLE_SHA_ENV) or "").lower()
    if not path.is_file() or not _valid_sha256(expected_sha):
        raise OfflineMetadataError("offline_metadata_bundle_or_hash_missing")
    actual_sha = _sha256_path(path)
    if actual_sha != expected_sha:
        raise OfflineMetadataError("offline_metadata_bundle_hash_mismatch")
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise OfflineMetadataError("offline_metadata_bundle_unreadable") from exc
    if not isinstance(bundle, dict):
        raise OfflineMetadataError("offline_metadata_bundle_not_object")
    if bundle.get("schema_version") != SCHEMA_VERSION:
        raise OfflineMetadataError("offline_metadata_bundle_schema_invalid")
    if bundle.get("semantic_class") != "AS_OF_AUTHORITATIVE_SNAPSHOT":
        raise OfflineMetadataError("offline_metadata_semantic_class_invalid")
    if bundle.get("historical_truth") is not False:
        raise OfflineMetadataError("offline_metadata_must_not_claim_historical_truth")
    if bundle.get("network_mode") != NETWORK_MODE:
        raise OfflineMetadataError("offline_metadata_network_mode_invalid")
    source = bundle.get("source") if isinstance(bundle.get("source"), dict) else {}
    if not _valid_sha256(source.get("raw_exchange_info_sha256")):
        raise OfflineMetadataError("offline_metadata_raw_source_hash_missing")
    exchange = bundle.get("exchange") if isinstance(bundle.get("exchange"), dict) else {}
    if str(exchange.get("ccxt_id") or "").lower() != "binanceusdm":
        raise OfflineMetadataError("offline_metadata_exchange_invalid")
    symbols = exchange.get("symbols")
    if not isinstance(symbols, list) or not symbols or not all(isinstance(x, dict) for x in symbols):
        raise OfflineMetadataError("offline_metadata_symbols_invalid")
    bundle_symbols = sorted(str(x.get("symbol") or "") for x in symbols)
    required = _expected_symbols()
    if any(_exchange_symbol_id(symbol) not in bundle_symbols for symbol in required):
        raise OfflineMetadataError("offline_metadata_required_symbol_missing")
    assumptions = bundle.get("execution_assumptions")
    if not isinstance(assumptions, dict):
        raise OfflineMetadataError("offline_metadata_execution_assumptions_missing")
    if assumptions.get("semantic_class") != "PRE_REGISTERED_EXECUTION_ASSUMPTION":
        raise OfflineMetadataError("offline_metadata_execution_semantics_invalid")
    if assumptions.get("fee_source") != "task_explicit_only":
        raise OfflineMetadataError("offline_metadata_fee_semantics_invalid")
    return path, actual_sha, bundle, required


_MEMORY_AUDIT = None

def _audit(payload):
    global _MEMORY_AUDIT
    if _MEMORY_AUDIT is not None:
        raise OfflineMetadataError("offline_metadata_memory_audit_repeated")
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if not 0 < len(raw) <= 256 * 1024:
        raise OfflineMetadataError("offline_metadata_memory_audit_bound")
    _MEMORY_AUDIT = json.loads(raw)

def captured_audit():
    if type(_MEMORY_AUDIT) is not dict:
        raise OfflineMetadataError("offline_metadata_memory_audit_missing")
    return copy.deepcopy(_MEMORY_AUDIT)



def _freqtrade_static_leverage_hash():
    spec = importlib.util.find_spec("freqtrade.exchange.binance")
    if spec is None or not spec.origin:
        return ""
    candidate = Path(spec.origin).with_name("binance_leverage_tiers.json")
    return _sha256_path(candidate) if candidate.is_file() else ""


def _verify_runtime_forward(module, forward, bundle_sha, contract_sha, expected_ccxt):
    # Source-owned finite control, not a replacement AS_OF metadata bundle.
    import qf_ft9_exact_r4_adapter_r2 as exact_r4
    if type(forward) is not dict or forward != exact_r4.RUNTIME_CCXT_FORWARD:
        raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_control")
    if (expected_ccxt != forward['frozen_as_of_ccxt_version'] or
            bundle_sha != forward['original_bundle_sha256'] or
            contract_sha != forward['original_execution_contract_sha256'] or
            getattr(module, '__version__', None) != forward['loaded_ccxt_version']):
        raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_binding")
    path = Path(module.__file__).absolute()
    expected = Path(sys.prefix).absolute()/'Lib/site-packages/ccxt/__init__.py'
    if path != expected or getattr(getattr(module, '__spec__', None), 'origin', None) != str(path):
        raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_origin")
    shape = lambda v: (v.st_dev, v.st_ino, v.st_mode, v.st_nlink, v.st_size, v.st_mtime_ns, v.st_ctime_ns)
    for parent in (path, *path.parents):
        if parent.is_symlink() or getattr(parent.lstat(), 'st_file_attributes', 0) & 0x400:
            raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_alias")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != forward['ccxt_init_bytes'] or before.st_size > 131072:
        raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_source")
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as stream:
        if shape(os.fstat(stream.fileno())) != shape(before):
            raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_source")
        raw = stream.read(131073)
        if shape(os.fstat(stream.fileno())) != shape(before):
            raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_source")
    if len(raw) != before.st_size or shape(path.lstat()) != shape(before) or hashlib.sha256(raw).hexdigest() != forward['ccxt_init_sha256']:
        raise OfflineMetadataError("offline_metadata_ccxt_runtime_forward_source")
    return copy.deepcopy(forward)


def install_from_env(*, runtime_forward=None):
    """Install an exact offline market loader and exchange-network kill switch."""
    path, bundle_sha, bundle, required_symbols = _read_bundle()
    expected_contract_sha = str(os.environ.get(CONTRACT_SHA_ENV) or "").lower()
    if not _valid_sha256(expected_contract_sha):
        raise OfflineMetadataError("offline_metadata_contract_hash_missing")

    try:
        import ccxt
        import freqtrade
        from ccxt.base.exchange import Exchange as SyncExchange
        from ccxt.async_support.base.exchange import Exchange as AsyncExchange
    except Exception as exc:
        raise OfflineMetadataError("offline_metadata_ccxt_unavailable") from exc

    exchange_id = "binanceusdm"
    expected_ccxt = str(bundle.get("exchange", {}).get("ccxt_version_expected") or "")
    expected_freqtrade = str(bundle.get("exchange", {}).get("freqtrade_version_expected") or "")
    if runtime_forward is None:
        if expected_ccxt and str(getattr(ccxt, "__version__", "")) != expected_ccxt:
            raise OfflineMetadataError("offline_metadata_ccxt_version_mismatch")
    else:
        runtime_forward = _verify_runtime_forward(ccxt, runtime_forward, bundle_sha, expected_contract_sha, expected_ccxt)
    if expected_freqtrade and str(getattr(freqtrade, "__version__", "")) != expected_freqtrade:
        raise OfflineMetadataError("offline_metadata_freqtrade_version_mismatch")
    raw_symbols = copy.deepcopy(bundle["exchange"]["symbols"])

    def applies(exchange):
        return str(getattr(exchange, "id", "") or "").lower() == exchange_id

    def install_markets(exchange):
        # Parse on the actual local CCXT version.  The bundle retains the raw
        # exchange snapshot, so a Hub CCXT serialization cannot masquerade as
        # a local runtime fact.
        parsed = exchange.parse_markets(copy.deepcopy(raw_symbols))
        symbols = sorted(str(row.get("symbol") or "") for row in parsed)
        if any(symbol not in symbols for symbol in required_symbols):
            raise OfflineMetadataError("offline_metadata_ccxt_parse_symbol_missing")
        exchange.set_markets(parsed)
        exchange.options["qf_offline_metadata_bundle_sha256"] = bundle_sha
        exchange.options["qf_offline_metadata_contract_sha256"] = expected_contract_sha
        return exchange.markets

    original_sync_load = SyncExchange.load_markets
    original_async_load = AsyncExchange.load_markets
    original_sync_fetch = SyncExchange.fetch
    original_async_fetch = AsyncExchange.fetch

    def offline_sync_load_markets(self, reload=False, params=None):
        if applies(self):
            return install_markets(self)
        return original_sync_load(self, reload=reload, params=params or {})

    async def offline_async_load_markets(self, reload=False, params=None):
        if applies(self):
            return install_markets(self)
        return await original_async_load(self, reload=reload, params=params or {})

    def offline_sync_fetch(self, url, method="GET", headers=None, body=None):
        if applies(self):
            raise ccxt.ExchangeError("qf_offline_metadata_network_forbidden:" + str(url))
        return original_sync_fetch(self, url, method, headers, body)

    async def offline_async_fetch(self, url, method="GET", headers=None, body=None):
        if applies(self):
            raise ccxt.ExchangeError("qf_offline_metadata_network_forbidden:" + str(url))
        return await original_async_fetch(self, url, method, headers, body)

    SyncExchange.load_markets = offline_sync_load_markets
    AsyncExchange.load_markets = offline_async_load_markets
    SyncExchange.fetch = offline_sync_fetch
    AsyncExchange.fetch = offline_async_fetch

    audit_payload = {
        "schema_version": "freqtrade_offline_metadata_runtime_audit_v1",
        "status": "installed",
        "installed_at": _utc_now(),
        "bundle_path": str(path),
        "bundle_sha256": bundle_sha,
        "contract_sha256": expected_contract_sha,
        "contract_hash_algorithm": str(
            os.environ.get(CONTRACT_HASH_ALGORITHM_ENV) or ""
        ),
        "semantic_class": bundle.get("semantic_class"),
        "historical_truth": False,
        "network_mode": NETWORK_MODE,
        "exchange_id": exchange_id,
        "required_symbols": required_symbols,
        "raw_exchange_info_sha256": bundle.get("source", {}).get("raw_exchange_info_sha256"),
        "ccxt_version": getattr(ccxt, "__version__", ""),
        "freqtrade_version": getattr(freqtrade, "__version__", ""),
        "freqtrade_static_leverage_tiers_sha256": _freqtrade_static_leverage_hash(),
        "execution_assumption_sha256": _sha256_text(_canonical_json(bundle.get("execution_assumptions") or {})),
        "network_block": "ccxt_sync_and_async_fetch_for_binanceusdm",
    }
    if runtime_forward is not None:
        audit_payload['runtime_control_forward'] = runtime_forward
    _audit(audit_payload)


if __name__ == "__main__":
    install_from_env()
