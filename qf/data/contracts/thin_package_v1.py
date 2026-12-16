"""qf_thin producer contract v1 (shared module).

Rules of the common contract:
  * package = strategy.py, params.json, config_fragment.json, evidence.json,
    manifest.json
  * public_key = 64 lowercase hex (raw Ed25519 public key)
  * signature  = 128 lowercase hex (raw Ed25519 signature)
  * sha256     = 64 lowercase hex
  * time       = RFC3339 UTC with trailing Z
  * test       = JSON boolean
  * canonicalisation = RFC8785 subset (ASCII keys, strings, safe integers,
    booleans, null, arrays, objects)
  * signature and manifest idempotency hash are both taken over the canonical
    bytes of the manifest with "signature" removed
  * evidence is verified by hash of its original bytes
"""
import base64
import hashlib
import json
import os
from datetime import datetime, timezone

SAFE_INT = 2 ** 53 - 1
ESC = {0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r",
       0x22: "\\\"", 0x5C: "\\\\"}
PACKAGE_FILES = ("strategy.py", "params.json", "config_fragment.json", "evidence.json")
SCHEMA_VERSION = 1


# ── encoding helpers ───────────────────────────────────────────────────────
def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def sha256_file_hex(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def public_key_hex(pub):
    return pub.public_bytes(encoding=__import__(
        "cryptography.hazmat.primitives.serialization", fromlist=["Encoding"]).Encoding.Raw,
        format=__import__(
            "cryptography.hazmat.primitives.serialization",
            fromlist=["PublicFormat"]).PublicFormat.Raw).hex()


def signature_hex(private_key, payload_bytes):
    return private_key.sign(payload_bytes).hex()


def verify_hex(pub, sig_hex, payload_bytes):
    from cryptography.exceptions import InvalidSignature
    try:
        pub.verify(bytes.fromhex(sig_hex), payload_bytes)
        return True
    except (InvalidSignature, ValueError):
        return False


def rfc3339_z(dt=None):
    dt = dt or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── RFC8785 subset canonicalisation ────────────────────────────────────────
def _escape(s):
    out = ['"']
    for ch in s:
        code = ord(ch)
        if code in ESC:
            out.append(ESC[code])
        elif code < 0x20:
            out.append("\\u%04x" % code)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def canonicalize(value):
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _escape(value)
    if isinstance(value, int):
        if abs(value) > SAFE_INT:
            raise ValueError("integer outside safe range")
        return str(value)
    if isinstance(value, float):
        raise ValueError("float not allowed in signed payload")
    if isinstance(value, list):
        return "[" + ",".join(canonicalize(v) for v in value) + "]"
    if isinstance(value, dict):
        parts = []
        for k in sorted(value.keys(), key=lambda x: x.encode("utf-16-be")):
            if not isinstance(k, str):
                raise ValueError("non-string key")
            k.encode("ascii")  # raises for non-ASCII keys
            parts.append(_escape(k) + ":" + canonicalize(value[k]))
        return "{" + ",".join(parts) + "}"
    raise ValueError("unsupported type: %s" % type(value).__name__)


def canonical_bytes(value):
    return canonicalize(value).encode("utf-8")


# ── manifest ───────────────────────────────────────────────────────────────
def build_manifest(package_dir, producer_id, package_id, package_version,
                   strategy_class, public_key_hex_value, test, private_key,
                   validity_days=30, generated_at=None):
    files = {}
    for name in PACKAGE_FILES:
        p = os.path.join(package_dir, name)
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        files[name] = sha256_file_hex(p)
    now = generated_at or datetime.now(timezone.utc)
    core = {
        "schema_version": SCHEMA_VERSION,
        "package_version": package_version,
        "producer_id": producer_id,
        "package_id": package_id,
        "public_key": public_key_hex_value,
        "test": bool(test),
        "strategy_class": strategy_class,
        "validity": {
            "not_before": rfc3339_z(now),
            "not_after": rfc3339_z(now.replace(tzinfo=timezone.utc)
                                   + __import__("datetime").timedelta(days=validity_days)),
        },
        "files": files,
    }
    payload = canonical_bytes(core)
    manifest = dict(core)
    manifest["signature"] = signature_hex(private_key, payload)
    manifest["idempotency_hash"] = sha256_hex(payload)
    return manifest, payload


def verify_manifest(manifest):
    """Verify a manifest against its own signature (positive path)."""
    core = {k: v for k, v in manifest.items()
            if k not in ("signature", "idempotency_hash")}
    payload = canonical_bytes(core)
    if sha256_hex(payload) != manifest.get("idempotency_hash"):
        return False, "idempotency_hash_mismatch"
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(manifest["public_key"]))
    if not verify_hex(pub, manifest["signature"], payload):
        return False, "signature_invalid"
    return True, "ok"


def signed_envelope(payload_obj, producer_id, private_key, nonce=None):
    """Generic signed envelope (used for daily summary)."""
    env = {
        "schema_version": SCHEMA_VERSION,
        "producer_id": producer_id,
        "generated_at": rfc3339_z(),
        "nonce": nonce or hashlib.sha256(os.urandom(16)).hexdigest(),
        "body": payload_obj,
    }
    env["signature"] = signature_hex(private_key, canonical_bytes(env))
    return env
