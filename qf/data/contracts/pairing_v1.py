"""Pure serializers for the existing pairing and signed-read contracts.

Callers supply an in-memory signer and original HANDOFF bytes. This module has
no file, environment, network, registration or posting operation. In particular,
HANDOFF.public_key may be an object; the *outer* envelope key is always raw
32-byte lowercase hex. The original HANDOFF bytes are never rewritten.
"""
import re

from producer.contract_v1 import (ContractError, HEX64, IDENTIFIER, MANIFEST_KEYS,
    canonical, sha256, sign, utc, validate_manifest, verify)

AUDIENCE = "https://47.239.19.85:18080"
PAIRING_PATH = "/api/research/pairing"
PAIRING_LIMIT = 50_000
HANDOFF_DOMAIN = "qf.research.pairing.handoff.v1"
PROOF_DOMAIN = "qf.research.pairing.proof.v1"
CHALLENGE_DOMAIN = "qf.research.pairing.challenge.v1"
REGISTRATION_DOMAIN = "qf.Main.independent_pairing_receipt.v1"
HANDOFF_KEY_ORDER = ("phase", "domain", "producer_id", "public_key", "handoff_utf8",
    "handoff_sha256", "generated_at", "nonce", "signature")
PROOF_KEY_ORDER = ("phase", "domain", "producer_id", "public_key", "challenge",
    "sample_manifest", "generated_at", "signature")
HANDOFF_KEYS = frozenset(HANDOFF_KEY_ORDER)
PROOF_KEYS = frozenset(PROOF_KEY_ORDER)
CHALLENGE_KEYS = frozenset(("domain", "producer_id", "public_key", "handoff_sha256",
    "owner_source_sha256", "challenge_id", "nonce", "audience", "issued_at", "expires_at"))
PAIRING_INFO_KEYS = frozenset(("schema_version", "pairing_enabled", "approved_public_key_sha256",
    "audience", "max_request_bytes", "challenge_seconds", "phases", "registration"))
REGISTRATION_KEYS = frozenset(("producer_id", "public_key_sha256", "registration_status",
    "handoff_receipt_sha256", "receipt_id", "source_receipt"))
REGISTRATION_SOURCE_KEYS = frozenset(("domain", "producer_id", "owner_source_sha256",
    "handoff_sha256", "public_key_sha256", "proof_sha256", "sample_manifest_sha256",
    "received_at", "receiver"))
READ_DOMAIN = "qf.research.read.v1"
READ_HEADER = "x-qf-read-envelope"
STATUS_PATH = "/api/research/status"
ARTIFACT_PATH = "/api/research/artifacts"
READ_ENVELOPE_KEYS = frozenset(("schema_version", "domain", "method", "path", "query",
    "producer_id", "generated_at", "nonce", "signature"))
ENCODING = {
    "canonical_contract": "RFC8785_ASCII_KEYS_SAFE_INTEGER_SUBSET",
    "public_key_format": "32_bytes_lowercase_hex",
    "signature_format": "64_bytes_lowercase_hex",
    "signed_bytes": "UTF-8 canonical JSON after removing only top-level signature",
    "json_subset": "ASCII keys; strings/safe integers/booleans/arrays/objects; no float/null/BOM/duplicate keys; depth<=16",
    "unicode": "No normalization; original HANDOFF UTF-8 bytes are hash-bound unchanged",
    "handoff_public_key": "Inner HANDOFF.public_key object or hex stays unchanged; outer public_key must be 64 lowercase hex",
    "manifest": "Exactly the existing nine MANIFEST_KEYS; no public_key field",
    "read_header": "Exact canonical signed JSON as x-qf-read-envelope; GET; exact path; empty query and body",
    "read_time": "0<=current UTC minus generated_at<=300 seconds; finite replay is readonly",
    "server_response": "Unsigned TLS JSON; comparison bytes use sorted compact UTF-8 JSON, may contain null and are not signed-subset input",
}


def pairing_description():
    """Existing GET description fields, shared with Main's route adapter."""
    return {**{name: ENCODING[name] for name in
        ("canonical_contract", "public_key_format", "signature_format")},
        "handoff_keys": list(HANDOFF_KEY_ORDER), "proof_keys": list(PROOF_KEY_ORDER),
        "domains": {"handoff": HANDOFF_DOMAIN, "proof": PROOF_DOMAIN}}


def _identity(producer_id, public_key):
    if type(public_key) is not str or not HEX64.fullmatch(public_key):
        raise ContractError("pairing_public_key_format")
    if type(producer_id) is not str or not IDENTIFIER.fullmatch(producer_id):
        raise ContractError("pairing_producer_identity")


def _challenge(value, producer_id, public_key):
    if (type(value) is not dict or set(value) != CHALLENGE_KEYS
            or value["domain"] != CHALLENGE_DOMAIN or value["audience"] != AUDIENCE
            or value["producer_id"] != producer_id or value["public_key"] != public_key):
        raise ContractError("pairing_challenge_schema")
    for name in ("handoff_sha256", "owner_source_sha256", "nonce"):
        if type(value[name]) is not str or not HEX64.fullmatch(value[name]):
            raise ContractError("pairing_challenge_schema")
    if type(value["challenge_id"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", value["challenge_id"]):
        raise ContractError("pairing_challenge_schema")
    if utc(value["expires_at"]) <= utc(value["issued_at"]):
        raise ContractError("pairing_challenge_schema")


def encode_pairing_request(value):
    """Validate/encode an already signed envelope; never reinterpret its key."""
    if type(value) is not dict:
        raise ContractError("pairing_object_required")
    _identity(value.get("producer_id"), value.get("public_key"))
    phase = value.get("phase")
    if type(phase) is not str:
        raise ContractError("pairing_phase")
    keys, domain = {"handoff": (HANDOFF_KEYS, HANDOFF_DOMAIN),
                    "proof": (PROOF_KEYS, PROOF_DOMAIN)}.get(phase, ((), ""))
    if not keys:
        raise ContractError("pairing_phase")
    if set(value) != keys or value["domain"] != domain:
        raise ContractError("pairing_" + phase + "_schema")
    utc(value["generated_at"])
    if phase == "handoff":
        if type(value["nonce"]) is not str or not IDENTIFIER.fullmatch(value["nonce"]):
            raise ContractError("pairing_nonce")
        if type(value["handoff_utf8"]) is not str:
            raise ContractError("pairing_handoff_bytes")
        try:
            raw = value["handoff_utf8"].encode("utf-8")
        except UnicodeError:
            raise ContractError("illegal_unicode") from None
        if not 0 < len(raw) <= 32_000 or value["handoff_sha256"] != sha256(raw):
            raise ContractError("pairing_handoff_owner_hash_mismatch")
    else:
        _challenge(value["challenge"], value["producer_id"], value["public_key"])
        sample = validate_manifest(value["sample_manifest"], now=utc(value["generated_at"]))
        if sample["producer_id"] != value["producer_id"]:
            raise ContractError("pairing_sample_producer")
        verify(sample, value["public_key"])
    raw = canonical(value)
    if len(raw) > PAIRING_LIMIT:
        raise ContractError("json_bytes_or_limit")
    verify(value, value["public_key"])
    return raw


def build_handoff(*, producer_id, public_key, handoff_bytes, generated_at, nonce, private_key):
    """Return a signed envelope, using exactly the supplied original bytes."""
    _identity(producer_id, public_key)
    if type(handoff_bytes) is not bytes:
        raise ContractError("pairing_handoff_bytes")
    try:
        original = handoff_bytes.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ContractError("pairing_handoff_bytes") from None
    value = sign({"phase": "handoff", "domain": HANDOFF_DOMAIN, "producer_id": producer_id,
        "public_key": public_key, "handoff_utf8": original, "handoff_sha256": sha256(handoff_bytes),
        "generated_at": generated_at, "nonce": nonce}, private_key)
    encode_pairing_request(value)
    return value


def build_proof(*, producer_id, public_key, challenge, sample_manifest, generated_at, private_key):
    """Return a signed proof; PoP is not Main's independent registration."""
    _identity(producer_id, public_key)
    value = sign({"phase": "proof", "domain": PROOF_DOMAIN, "producer_id": producer_id,
        "public_key": public_key, "challenge": challenge, "sample_manifest": sample_manifest,
        "generated_at": generated_at}, private_key)
    encode_pairing_request(value)
    return value


def build_read_envelope(*, producer_id, path, generated_at, nonce, private_key):
    """Return signed GET metadata; the caller sends no query or request body."""
    if type(producer_id) is not str or not IDENTIFIER.fullmatch(producer_id):
        raise ContractError("read_auth_producer_scope")
    if (type(path) is not str or not path.isascii() or not path.startswith("/")
            or len(path) > 512 or any(c in path for c in "?#\r\n")):
        raise ContractError("read_auth_request_binding")
    if type(nonce) is not str or not re.fullmatch(r"[0-9a-f]{32}", nonce):
        raise ContractError("read_auth_nonce")
    utc(generated_at)
    value = sign({"schema_version": 1, "domain": READ_DOMAIN, "method": "GET", "path": path,
        "query": "", "producer_id": producer_id, "generated_at": generated_at, "nonce": nonce}, private_key)
    if len(canonical(value)) > 4096:
        raise ContractError("json_bytes_or_limit")
    return value


def encode_read_header(value):
    """Exact ASCII header value; verification still belongs to the receiver."""
    if (type(value) is not dict or set(value) != READ_ENVELOPE_KEYS
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or value["domain"] != READ_DOMAIN):
        raise ContractError("read_auth_schema")
    if value["method"] != "GET" or value["query"] != "":
        raise ContractError("read_auth_request_binding")
    if (type(value["path"]) is not str or not value["path"].isascii()
            or not value["path"].startswith("/") or len(value["path"]) > 512
            or any(c in value["path"] for c in "?#\r\n")):
        raise ContractError("read_auth_request_binding")
    if type(value["producer_id"]) is not str or not IDENTIFIER.fullmatch(value["producer_id"]):
        raise ContractError("read_auth_producer_scope")
    if type(value["nonce"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", value["nonce"]):
        raise ContractError("read_auth_nonce")
    if type(value["signature"]) is not str or not re.fullmatch(r"[0-9a-f]{128}", value["signature"]):
        raise ContractError("signature_format")
    utc(value["generated_at"])
    raw = canonical(value)
    if len(raw) > 4096:
        raise ContractError("json_bytes_or_limit")
    try:
        return raw.decode("ascii")
    except UnicodeError:
        raise ContractError("read_auth_schema") from None
