#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Issue narrow ED_2 capabilities inside the protected authority domain.

The capability issuer and qf-ed2-authority intentionally share the same
HMAC material. They are therefore one cryptographic Protected Authority trust
domain, not independent cryptographic acceptors. Independent acceptance is
performed by the external cloud-hub-01 / Hermes red-team lane. This issuer can
only issue the non-production ED2_SHADOW_COMMIT scope.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import pwd
import re
import secrets
import sys
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
POLICY_PATH = ROOT / "09_configs/v10_ed2/boundary_policy.json"
SECRET_PATH = ROOT / "09_configs/v10_ed2/capability_shared_secret"
ISSUER_USER = "qf-ed2-capability-issuer"
SCHEMA = "v10_ed2_capability_envelope_v1"
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")


def stable_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ttl-seconds", type=int, default=300)
    parser.add_argument("--authority-epoch", type=int, default=1)
    parser.add_argument("--capability-generation", type=int, default=1)
    args = parser.parse_args()
    if os.geteuid() != pwd.getpwnam(ISSUER_USER).pw_uid:
        raise SystemExit("capability_issuer_principal_required")
    if not -300 <= args.ttl_seconds <= 600:
        raise SystemExit("ttl_out_of_test_range")
    request = json.load(sys.stdin)
    if not isinstance(request, dict):
        raise SystemExit("request_object_required")
    request_id = str(request.get("request_id") or f"ed2-test-{secrets.token_hex(12)}")
    if not REQUEST_ID_RE.fullmatch(request_id):
        raise SystemExit("request_id_invalid")
    artifact_payload = request.get("payload")
    if not isinstance(artifact_payload, dict):
        raise SystemExit("payload_object_required")
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    scope = "ED2_SHADOW_COMMIT"
    issued = dt.datetime.now(dt.timezone.utc)
    expires = issued + dt.timedelta(seconds=args.ttl_seconds)
    envelope = {
        "schema_version": SCHEMA,
        "issuer": ISSUER_USER,
        "subject": "qf-ed2-builder",
        "audience": "v10_ed2_protected_commit",
        "authority_epoch": args.authority_epoch,
        "capability_generation": args.capability_generation,
        "issued_at": issued.isoformat(),
        "expires_at": expires.isoformat(),
        "nonce": secrets.token_hex(32),
        "request": {
            "request_id": request_id,
            "scope": scope,
            "artifact": {
                "artifact_type": "ed2_shadow_test_evidence",
                "payload": artifact_payload,
            },
        },
        "signature_algorithm": "HMAC-SHA256-CAPABILITY",
    }
    signature = hmac.new(SECRET_PATH.read_bytes(), stable_bytes(envelope), hashlib.sha256).hexdigest()
    print(json.dumps({**envelope, "signature": signature}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
