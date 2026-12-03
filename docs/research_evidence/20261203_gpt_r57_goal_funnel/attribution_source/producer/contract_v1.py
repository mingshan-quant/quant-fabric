"""RFC8785 subset agreed by producer/executor. No float coercion or normalization.

ASCII object keys make Python's sort order equal to JCS UTF-16 key order.
Evidence bytes are hashed separately and are never reserialized for signing.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

SAFE_INT = 2**53 - 1
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
FILES = frozenset(("strategy.py", "params.json", "config_fragment.json", "evidence.json"))
# Owner's current USD-M validation pool. A signed package may select any subset;
# its original whitelist remains the authority for that run.
AUTHORIZED_USDM_PAIRS = frozenset(symbol + "/USDT:USDT" for symbol in
    ("BTC", "ETH", "BNB", "SOL", "ZEC", "XRP", "HYPE", "DOGE", "1000PEPE", "ENA", "SUI", "PUMP", "XAU", "XAG"))
MANIFEST_KEYS = frozenset(("schema_version", "producer_id", "package_version", "test",
                           "strategy_class", "generated_at", "expires_at", "files", "signature"))


class ContractError(ValueError):
    """Only fixed reason codes should be returned to a remote caller."""


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _valid_string(value: str) -> None:
    for c in value:
        n = ord(c)
        if 0xD800 <= n <= 0xDFFF or 0xFDD0 <= n <= 0xFDEF or n & 0xFFFF in (0xFFFE, 0xFFFF):
            raise ContractError("illegal_unicode")


def validate_subset(value, depth=0):
    if depth > 16:
        raise ContractError("json_depth")
    if type(value) is str:
        _valid_string(value)
    elif type(value) is bool:
        pass
    elif type(value) is int:
        if abs(value) > SAFE_INT:
            raise ContractError("unsafe_integer")
    elif type(value) is list:
        for x in value:
            validate_subset(x, depth + 1)
    elif type(value) is dict:
        for k, x in value.items():
            if type(k) is not str or not k.isascii():
                raise ContractError("ascii_object_keys_required")
            validate_subset(x, depth + 1)
    else:
        raise ContractError("unsupported_json_value")


def canonical(value) -> bytes:
    validate_subset(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("duplicate_key")
        result[key] = value
    return result


def _forbid_number(_):
    raise ContractError("float_or_constant_forbidden")


def _safe_integer(raw):
    # Bound before int(): Python's own digit guard otherwise raises ValueError
    # outside the contract and may become an HTTP 500.
    if len(raw.lstrip('-')) > 16:
        raise ContractError("unsafe_integer")
    value = int(raw)
    if abs(value) > SAFE_INT:
        raise ContractError("unsafe_integer")
    return value


def strict_json(raw: bytes, *, limit=50_000):
    if type(raw) is not bytes or len(raw) > limit or raw.startswith(b"\xef\xbb\xbf"):
        raise ContractError("json_bytes_or_limit")
    try:
        value = json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=_pairs,
                           parse_int=_safe_integer, parse_float=_forbid_number, parse_constant=_forbid_number)
        validate_subset(value)
        return value
    except (UnicodeError, json.JSONDecodeError, RecursionError) as e:
        raise ContractError("invalid_json") from e


def unsigned(value: dict) -> dict:
    if type(value) is not dict:
        raise ContractError("signed_object_required")
    return {k: v for k, v in value.items() if k != "signature"}


def identity_hash(value: dict) -> str:
    return sha256(canonical(unsigned(value)))


def sign(value: dict, private_key) -> dict:
    result = unsigned(value)
    result["signature"] = private_key.sign(canonical(result)).hex()
    return result


def verify(value: dict, public_key_hex: str) -> None:
    # Import lazily. Missing cryptography blocks signatures, not local backtests.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if type(public_key_hex) is not str or not HEX64.fullmatch(public_key_hex):
        raise ContractError("public_key_format")
    signature = value.get("signature")
    if type(signature) is not str or not re.fullmatch(r"[0-9a-f]{128}", signature):
        raise ContractError("signature_format")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex)).verify(
            bytes.fromhex(signature), canonical(unsigned(value)))
    except ContractError:
        raise
    except Exception as e:
        raise ContractError("signature_invalid") from e


def utc(value: str) -> datetime:
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ContractError("utc_z_required")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise ContractError("invalid_utc") from e


def validate_manifest(m: dict, now=None) -> dict:
    if type(m) is not dict:
        raise ContractError("manifest_object_required")
    canonical(m)
    if set(m) != MANIFEST_KEYS or type(m["schema_version"]) is not int or m["schema_version"] != 1:
        raise ContractError("manifest_schema")
    for key in ("producer_id", "package_version"):
        if type(m[key]) is not str or not IDENTIFIER.fullmatch(m[key]):
            raise ContractError("manifest_identity")
    if (type(m["test"]) is not bool or type(m["strategy_class"]) is not str
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,95}", m["strategy_class"])):
        raise ContractError("manifest_class_or_test")
    now = now or datetime.now(timezone.utc)
    generated, expires = utc(m["generated_at"]), utc(m["expires_at"])
    if expires <= now or expires <= generated or (generated - now).total_seconds() > 60:
        raise ContractError("manifest_expired_or_future")
    files = m["files"]
    if type(files) is not dict or set(files) != FILES:
        raise ContractError("manifest_file_set")
    for name, row in files.items():
        if type(row) is not dict or set(row) != {"sha256", "bytes"}:
            raise ContractError("manifest_file_entry")
        if not isinstance(row["sha256"], str) or not HEX64.fullmatch(row["sha256"]):
            raise ContractError("manifest_file_hash")
        if type(row["bytes"]) is not int or not 0 < row["bytes"] <= 1_000_000:
            raise ContractError("manifest_file_size")
    return m


def validate_summary(m: dict, now=None) -> dict:
    if type(m) is not dict:
        raise ContractError("summary_object_required")
    canonical(m)
    keys = {"schema_version", "producer_id", "date", "summary", "body_sha256",
            "generated_at", "nonce", "signature"}
    if set(m) != keys or type(m["schema_version"]) is not int or m["schema_version"] != 1:
        raise ContractError("summary_schema")
    if any(type(m[k]) is not str or not IDENTIFIER.fullmatch(m[k]) for k in ("producer_id", "nonce")):
        raise ContractError("summary_identity")
    generated = utc(m["generated_at"])
    now = now or datetime.now(timezone.utc)
    if abs((now - generated).total_seconds()) > 300:
        raise ContractError("summary_time_window")
    if m["date"] != generated.date().isoformat():
        raise ContractError("summary_date")
    s = m["summary"]
    if type(s) is not dict or set(s) != {"research_count", "keep_count", "reject_count", "effective_bytes", "first_blocker", "next_step"}:
        raise ContractError("summary_body_fields")
    for k in ("research_count", "keep_count", "reject_count", "effective_bytes"):
        if type(s[k]) is not int or s[k] < 0:
            raise ContractError("summary_counter")
    if s["keep_count"] + s["reject_count"] > s["research_count"] or any(type(s[k]) is not str for k in ("first_blocker", "next_step")):
        raise ContractError("summary_counts_or_text")
    if m["body_sha256"] != sha256(canonical(s)):
        raise ContractError("summary_body_hash")
    return m
