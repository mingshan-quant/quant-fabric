"""Bounded authenticated status read; never prints secrets or response bodies."""
import argparse
import os
import ssl
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from datetime import datetime, timezone
import contract_v1 as C
import supply_core as S

ROOT = Path(r"D:\qf_thin")
CA = r"C:\quant-fabric\workers\local-01\work\worker_releases\V1.1.23.214\cloud_hub_worker_ca.pem"
HUB = "https://47.239.19.85:18080"
MAX_RESPONSE = 50000
MAX_GZIP_LOGICAL_BYTES = 256 * 1024  # explicit candidate, not the wire limit
MAX_GZIP_RATIO = 64


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect_rejected")


def opener():
    return urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA)))


def _content_encoding(response):
    headers = getattr(response, 'headers', None)
    if headers is None:
        return 'identity'  # legacy local response fixtures; urllib supplies headers
    values = headers.get_all('Content-Encoding', [])
    if len(values) > 1:
        raise ValueError('status_duplicate_content_encoding')
    coding = values[0].strip().lower() if values else 'identity'
    if coding not in ('identity', 'gzip'):
        raise ValueError('status_content_encoding')
    return coding


def _decode_gzip(wire):
    if type(wire) is not bytes or not 0 < len(wire) <= MAX_RESPONSE:
        raise ValueError('status_wire_size')
    # max_length bounds every expansion, including unconsumed_tail. Never call
    # flush(): its length is not an expansion ceiling. eof validates CRC/size.
    limit = min(MAX_GZIP_LOGICAL_BYTES, len(wire) * MAX_GZIP_RATIO)
    decoded = bytearray()
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        for start in range(0, len(wire), 4096):
            chunk = wire[start:start+4096]
            while chunk:
                decoded.extend(stream.decompress(chunk, limit - len(decoded) + 1))
                if len(decoded) > limit:
                    raise ValueError('status_gzip_expansion_limit')
                if stream.unused_data:
                    raise ValueError('status_gzip_multiple_or_trailing')
                chunk = stream.unconsumed_tail
        if not stream.eof:
            raise ValueError('status_gzip_truncated')
    except zlib.error:
        raise ValueError('status_gzip_invalid') from None
    return bytes(decoded)


def refresh(root=ROOT, *, accept_gzip=False, signer=None, opener_factory=None):
    if type(accept_gzip) is not bool:
        raise ValueError('status_transport_option')
    from cryptography.hazmat.primitives import serialization
    root = Path(root)
    priv = signer if signer is not None else serialization.load_pem_private_key(
        (root / "handoff/keys/producer_ed25519.pem").read_bytes(), password=None)
    producer = S.load(root / "handoff/HANDOFF.json")["producer_id"]
    env = {"schema_version": 1, "domain": "qf.research.read.v1", "method": "GET",
           "path": "/api/research/status", "query": "", "producer_id": producer,
           "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "nonce": os.urandom(16).hex()}
    env["signature"] = priv.sign(C.canonical_bytes(env)).hex()
    headers = {"x-qf-read-envelope": C.canonical_bytes(env).decode()}
    if accept_gzip:
        headers['Accept-Encoding'] = 'gzip'
    req = urllib.request.Request(HUB + env["path"], method="GET", headers=headers)
    with (opener_factory or opener)().open(req, timeout=20) as response:
        wire = response.read(MAX_RESPONSE + 1)
        if response.status != 200 or len(wire) > MAX_RESPONSE:
            raise ValueError("status_or_size")
        encoding = _content_encoding(response)
    if encoding == 'gzip' and not accept_gzip:
        raise ValueError('status_unrequested_gzip')
    raw = _decode_gzip(wire) if encoding == 'gzip' else wire
    import json
    doc = json.loads(raw.decode("utf-8"))
    if type(doc) is not dict or not isinstance(doc.get("simulation"), dict):
        raise ValueError("status_schema")
    if encoding == 'gzip' and raw != S.canonical(doc) + b'\n':
        raise ValueError('status_gzip_not_canonical_json')
    if encoding == 'gzip':
        S.atomic_bytes(root / 'inbox/hub_status.http_body.gz', wire, MAX_RESPONSE)
    S.atomic_bytes(root / "inbox/hub_status.json", raw,
                   MAX_GZIP_LOGICAL_BYTES if encoding == 'gzip' else MAX_RESPONSE)
    S.atomic(root / "state/hub_feedback.json", {"collected_at": S.now(), "state": "RECEIVED",
             "source_sha256": S.digest(raw), "source_generated_at": doc.get("generated_at", "UNKNOWN"),
             "source_representation": 'HTTP_CONTENT_DECODED_JSON' if encoding == 'gzip' else 'HTTP_BODY_AS_RECEIVED',
             "http_content_encoding": encoding, "http_wire_bytes": len(wire),
             "http_wire_sha256": S.digest(wire), "logical_bytes": len(raw),
             "logical_sha256": S.digest(raw),
             "http_wire_ref": 'inbox/hub_status.http_body.gz' if encoding == 'gzip' else 'inbox/hub_status.json'})
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument('--accept-gzip', action='store_true', help='Explicit bounded gzip candidate; default remains identity')
    args = ap.parse_args()
    try:
        refresh(args.root, accept_gzip=args.accept_gzip)
        print("status_received")
        return 0
    except Exception as exc:
        code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
        S.atomic(Path(args.root) / "state/hub_feedback.json", {"collected_at": S.now(), "state": "UNKNOWN", "error": type(exc).__name__, "http_status": code})
        print("status_error", type(exc).__name__, code)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
