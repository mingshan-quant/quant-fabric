"""Fixed protected Root evidence for PRICE_ONLY; optional, read-only, no requests.

load_price_only_units() re-reads and hashes fixed local originals on Root.
validate_summary() is portable and performs NO I/O. Its attested subset is not
raw evidence or an independent signature: authenticity must come from the
existing protected Root publication / verified HTTPS status chain.
Neither function authorizes trading, quantity-scaled costs or profile use.
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import stat

EVIDENCE_FILE = "cost_quote_v2_unit_evidence.json"
MAX_EVIDENCE = 8192
MAX_METADATA = MAX_SOURCE = 2 * 1024 * 1024
MAX_SUMMARY = 8192
REPRESENTATION = "PROTECTED_ROOT_ATTESTED_SUBSET_NOT_RAW"
EVIDENCE_KIND = "MAIN_PROTECTED_PRICE_UNIT_EVIDENCE_V2"
SUMMARY_KIND = "PROTECTED_ROOT_PRICE_ONLY_UNITS_V2"
PRICE_ONLY = {"amount_unit": "UNKNOWN", "price_unit": "QUOTE_PER_BASE",
              "quote_currency": "USDT"}
HEX = re.compile(r"[0-9a-f]{64}\Z")
IDENT = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z\Z")
INSTALL = "/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.9-20261007-candidate"
SOURCE_PINS = (
    {"path": INSTALL + "/freqtrade/exchange/exchange.py", "bytes": 185300,
     "sha256": "d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb"},
    {"path": INSTALL + "/freqtrade/persistence/trade_model.py", "bytes": 87445,
     "sha256": "0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6"},
    {"path": INSTALL + "/freqtrade/__init__.py", "bytes": 972,
     "sha256": "95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817"},
)
METADATA_PIN = {
    "url": "https://fapi.binance.com/fapi/v1/exchangeInfo",
    "path": "/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/r41-203-binance-futures-exchangeInfo.raw.json",
    "bytes": 1157265,
    "sha256": "19fc48e0c4a564e267cc4a47f0703cf9433a92bd54ebe1254418d20c979f1d85",
    "observed_at": "2026-10-25T16:12:02.743873Z",
}
# Canonical provenance stays above. ProtectHome hides /root in the actual
# observer; only this exact protected, hash-identical replica is read there.
# Neither config nor the portable attestation can select a physical location.
METADATA_CUSTODY = "/opt/quant-fabric/14_ledgers/research_cost_source_v2/r41-203-binance-futures-exchangeInfo.raw.json"
PAIRS = {base + "/USDT:USDT": base for base in ("ETH", "BNB", "BTC")}


def _need(ok):
    if not ok:
        raise ValueError("cost_quote_unit_evidence_unverified")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _stamp(value):
    _need(type(value) is str and UTC.fullmatch(value))
    return datetime.fromisoformat(value[:-1] + "+00:00")


def _binding(run, window):
    _need(type(run) is dict and run.get("mode") == "DRYRUN")
    _need(type(window) is dict and set(window) == {"body", "policy_sha256"})
    body = window["body"]
    keys = {"schema_version", "contract_revision", "kind", "window_id", "run_id",
            "package_sha256", "strategy_class", "pair", "mode", "frozen_at",
            "starts_at", "ends_at", "clock", "max_pre_fill_age_ms",
            "max_http_elapsed_ms", "source", "fill_clock", "qualification"}
    _need(type(body) is dict and set(body) == keys)
    _need(type(body["schema_version"]) is int and body["schema_version"] == 2
          and type(body["contract_revision"]) is int and body["contract_revision"] == 2)
    _need(body["kind"] == "COST_QUOTE_WINDOW_V2" and body["mode"] == "DRYRUN"
          and body["clock"] == "PRE_FILL_RECEIVED_ASOF_EXCHANGE_TIME_V2"
          and body["source"] == "BINANCE_FUTURES_PUBLIC_BOOK_TICKER"
          and body["fill_clock"] == "NATIVE_ORDER_FILLED_DATE_UTC"
          and body["qualification"] == "ASOF_SIMULATED_FILL_REFERENCE_NOT_LIVE_SLIPPAGE")
    _need(all(type(body[k]) is str and IDENT.fullmatch(body[k])
              for k in ("window_id", "run_id", "strategy_class")))
    _need(type(body["package_sha256"]) is str and HEX.fullmatch(body["package_sha256"]))
    _need(body["pair"] in PAIRS and all(body[k] == run.get(k)
              for k in ("run_id", "package_sha256", "strategy_class")))
    _need(type(window["policy_sha256"]) is str
          and window["policy_sha256"] == _sha(_canonical(body)))
    start, end = _stamp(body["starts_at"]), _stamp(body["ends_at"])
    _need(_stamp(body["frozen_at"]) < start and 0 < (end-start).total_seconds() <= 3600)
    _need(type(body["max_pre_fill_age_ms"]) is int and 1 <= body["max_pre_fill_age_ms"] <= 5000
          and type(body["max_http_elapsed_ms"]) is int and 1 <= body["max_http_elapsed_ms"] <= 2000)
    return {k: body[k] for k in ("window_id", "run_id", "package_sha256", "strategy_class", "pair")} | {
        "policy_sha256": window["policy_sha256"]}


def _symbol(pair):
    base = PAIRS[pair]
    return {"symbol": base + "USDT", "pair": base + "USDT", "baseAsset": base,
            "quoteAsset": "USDT", "marginAsset": "USDT",
            "contractType": "PERPETUAL", "status": "TRADING"}


def _common(value, run, window):
    binding = _binding(run, window)
    _need(value["binding"] == binding)
    _need(_canonical(value["metadata"]) == _canonical(METADATA_PIN)
          and _canonical(value["sources"]) == _canonical(list(SOURCE_PINS)))
    frozen = _stamp(value["frozen_at"])
    _need(_stamp(METADATA_PIN["observed_at"]) <= frozen
          and _stamp(window["body"]["frozen_at"]) <= frozen < _stamp(window["body"]["starts_at"]))
    return binding


def validate_summary(summary, run, window):
    """Return PRICE_ONLY or None; structurally check an authenticated Root subset.

    No local file/hash re-read happens here. A matching subset is not proof of
    Root possession or a substitute for the existing authenticated transport.
    """
    try:
        _need(type(summary) is dict and len(_canonical(summary)) <= MAX_SUMMARY)
        _need(set(summary) == {"schema_version", "kind", "representation", "binding",
              "frozen_at", "evidence_source", "metadata", "sources", "symbol", "units"})
        _need(type(summary["schema_version"]) is int and summary["schema_version"] == 2
              and summary["kind"] == SUMMARY_KIND and summary["representation"] == REPRESENTATION)
        binding = _common(summary, run, window)
        source = summary["evidence_source"]
        _need(type(source) is dict and set(source) == {"ref", "bytes", "sha256"}
              and source["ref"] == "native:control/" + EVIDENCE_FILE
              and type(source["bytes"]) is int and 0 < source["bytes"] <= MAX_EVIDENCE
              and type(source["sha256"]) is str and HEX.fullmatch(source["sha256"]))
        _need(summary["symbol"] == _symbol(binding["pair"]) and summary["units"] == PRICE_ONLY)
        return dict(PRICE_ONLY)
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
        return None


# Private deterministic fixture seams only. No public API/config accepts paths,
# expected digests, owner identities, URLs or commands to replace fixed evidence.
def _physical_path(logical):
    if str(logical) == METADATA_PIN["path"]:
        return Path(METADATA_CUSTODY)
    return Path(logical)


def _trust_root():
    return Path("/")


def _owner_uid():
    return 0


def _fingerprint(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns,
            s.st_uid, s.st_nlink, s.st_mode)


def _read_protected(logical, limit, *, source=False):
    """Bounded dirfd walk: no symlink component, protected owner, stable inode."""
    path, anchor, owner = _physical_path(logical), _trust_root(), _owner_uid()
    _need(path.is_absolute() and anchor.is_absolute() and ".." not in path.parts)
    relative = path.relative_to(anchor)
    _need(0 < len(relative.parts) <= 32 and hasattr(os, "O_NOFOLLOW")
          and hasattr(os, "O_DIRECTORY") and os.geteuid() == owner)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    dirs = []
    fd = None
    try:
        directory = os.open(anchor, flags); dirs.append(directory)
        for part in relative.parts[:-1]:
            s = os.fstat(directory)
            _need(stat.S_ISDIR(s.st_mode) and s.st_uid == owner and not s.st_mode & 0o022)
            directory = os.open(part, flags, dir_fd=directory); dirs.append(directory)
        parent = os.fstat(directory)
        _need(stat.S_ISDIR(parent.st_mode) and parent.st_uid == owner and not parent.st_mode & 0o022)
        before = os.stat(relative.name, dir_fd=directory, follow_symlinks=False)
        modes = (0o444, 0o644) if source else (0o600,)
        _need(stat.S_ISREG(before.st_mode) and before.st_uid == owner and before.st_nlink == 1
              and stat.S_IMODE(before.st_mode) in modes and 0 < before.st_size <= limit)
        fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory)
        _need(_fingerprint(os.fstat(fd)) == _fingerprint(before))
        chunks, size = [], 0
        while size <= limit:
            chunk = os.read(fd, min(65536, limit + 1 - size))
            if not chunk:
                break
            chunks.append(chunk); size += len(chunk)
        raw = b"".join(chunks)
        _need(len(raw) == before.st_size and len(raw) <= limit
              and _fingerprint(os.fstat(fd)) == _fingerprint(before)
              and _fingerprint(os.stat(relative.name, dir_fd=directory, follow_symlinks=False)) == _fingerprint(before))
        return raw, before
    finally:
        if fd is not None:
            os.close(fd)
        for directory in reversed(dirs):
            os.close(directory)


def _json(raw, *, metadata=False):
    def pairs(items):
        result = {}
        for k, v in items:
            _need(k not in result); result[k] = v
        return result
    def bad(_):
        raise ValueError("cost_quote_unit_invalid_json_number")
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_float=Decimal if metadata else bad, parse_constant=bad)


def _ns(stamp):
    delta = stamp - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000000000 + delta.microseconds * 1000


def load_price_only_units(base, run, window):
    """Read fixed Root originals; return {units, provenance} or None, no writes.

    The control evidence must be installed/frozen BEFORE the new window starts.
    Missing/late/corrupt/unbound evidence only disables optional cost units.
    """
    try:
        binding = _binding(run, window)
        _need(type(run.get("pairs")) is list and binding["pair"] in run["pairs"])
        base = Path(base)
        _need(base.is_absolute() and base.name == binding["package_sha256"])
        raw, witness = _read_protected(base / "control" / EVIDENCE_FILE, MAX_EVIDENCE)
        evidence = _json(raw)
        _need(type(evidence) is dict and set(evidence) == {"schema_version", "kind", "binding",
              "frozen_at", "metadata", "sources"})
        _need(type(evidence["schema_version"]) is int and evidence["schema_version"] == 2
              and evidence["kind"] == EVIDENCE_KIND)
        _common(evidence, run, window)
        start = _ns(_stamp(window["body"]["starts_at"]))
        _need(witness.st_mtime_ns < start and witness.st_ctime_ns < start)
        for pin in SOURCE_PINS:
            content, _ = _read_protected(pin["path"], MAX_SOURCE, source=True)
            _need(len(content) == pin["bytes"] and _sha(content) == pin["sha256"])
        original, metadata_witness = _read_protected(METADATA_PIN["path"], MAX_METADATA)
        _need(len(original) == METADATA_PIN["bytes"] and _sha(original) == METADATA_PIN["sha256"])
        _need(metadata_witness.st_mtime_ns < start and metadata_witness.st_ctime_ns < start)
        metadata = _json(original, metadata=True)
        _need(type(metadata) is dict and type(metadata.get("symbols")) is list
              and 3 <= len(metadata["symbols"]) <= 10000)
        found = {}
        wanted = {base + "USDT" for base in PAIRS.values()}
        for row in metadata["symbols"]:
            _need(type(row) is dict)
            if row.get("symbol") in wanted:
                symbol = row["symbol"]
                _need(symbol not in found)
                found[symbol] = {k: row.get(k) for k in _symbol(binding["pair"])}
        _need(set(found) == wanted)
        for pair in PAIRS:
            _need(found[_symbol(pair)["symbol"]] == _symbol(pair))
        summary = {"schema_version": 2, "kind": SUMMARY_KIND, "representation": REPRESENTATION,
                   "binding": binding, "frozen_at": evidence["frozen_at"],
                   "evidence_source": {"ref": "native:control/" + EVIDENCE_FILE,
                                       "bytes": len(raw), "sha256": _sha(raw)},
                   "metadata": dict(METADATA_PIN), "sources": [dict(p) for p in SOURCE_PINS],
                   "symbol": found[_symbol(binding["pair"])["symbol"]], "units": dict(PRICE_ONLY)}
        units = validate_summary(summary, run, window)
        return {"units": units, "provenance": summary} if units is not None else None
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError, AttributeError):
        return None
