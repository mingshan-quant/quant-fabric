"""Bounded authenticated status read; never prints secrets or response bodies."""
import argparse
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from datetime import datetime, timezone
import contract_v1 as C
import supply_core as S

ROOT = Path(r"D:\qf_thin")
CA = r"C:\quant-fabric\workers\local-01\work\worker_releases\V1.1.23.214\cloud_hub_worker_ca.pem"
HUB = "https://47.239.19.85:18080"
MAX_RESPONSE = 50000


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect_rejected")


def opener():
    return urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA)))


def refresh(root=ROOT):
    from cryptography.hazmat.primitives import serialization
    root = Path(root)
    priv = serialization.load_pem_private_key((root / "handoff/keys/producer_ed25519.pem").read_bytes(), password=None)
    producer = S.load(root / "handoff/HANDOFF.json")["producer_id"]
    env = {"schema_version": 1, "domain": "qf.research.read.v1", "method": "GET",
           "path": "/api/research/status", "query": "", "producer_id": producer,
           "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "nonce": os.urandom(16).hex()}
    env["signature"] = priv.sign(C.canonical_bytes(env)).hex()
    req = urllib.request.Request(HUB + env["path"], method="GET", headers={"x-qf-read-envelope": C.canonical_bytes(env).decode()})
    with opener().open(req, timeout=20) as response:
        raw = response.read(MAX_RESPONSE + 1)
        if response.status != 200 or len(raw) > MAX_RESPONSE:
            raise ValueError("status_or_size")
    import json
    doc = json.loads(raw.decode("utf-8"))
    if type(doc) is not dict or not isinstance(doc.get("simulation"), dict):
        raise ValueError("status_schema")
    S.atomic_bytes(root / "inbox/hub_status.json", raw, MAX_RESPONSE)
    S.atomic(root / "state/hub_feedback.json", {"collected_at": S.now(), "state": "RECEIVED",
             "source_sha256": S.digest(raw), "source_generated_at": doc.get("generated_at", "UNKNOWN")})
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    try:
        refresh(args.root)
        print("status_received")
        return 0
    except Exception as exc:
        code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
        S.atomic(Path(args.root) / "state/hub_feedback.json", {"collected_at": S.now(), "state": "UNKNOWN", "error": type(exc).__name__, "http_status": code})
        print("status_error", type(exc).__name__, code)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
