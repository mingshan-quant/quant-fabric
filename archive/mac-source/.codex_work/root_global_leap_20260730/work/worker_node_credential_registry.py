#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Create random per-node worker credentials and RSA-OAEP delivery payloads.

Only one-way token hashes and ciphertext are persisted. Plaintext credentials
exist in process memory only and are never printed or written to a ledger.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


NODES = ("local-01", "local-02")


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def atomic_json(path: Path, payload: dict, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.chmod(mode)
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--public-key-dir", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--payload-dir", type=Path, required=True)
    parser.add_argument("--rotation-id", required=True)
    args = parser.parse_args()

    if args.registry.exists():
        raise SystemExit("credential registry already exists; explicit rotation tool required")
    generated_at = datetime.now(timezone.utc).isoformat()
    registry = {
        "schema_version": "worker_node_credential_registry_v1",
        "rotation_id": args.rotation_id,
        "generated_at": generated_at,
        "nodes": {},
    }
    report = {"rotation_id": args.rotation_id, "nodes": {}}
    for node in NODES:
        public_path = args.public_key_dir / f"{node}.pem"
        public_bytes = public_path.read_bytes()
        public_key = serialization.load_pem_public_key(public_bytes)
        token = secrets.token_urlsafe(48)
        token_bytes = token.encode("utf-8")
        token_sha256 = sha256(token_bytes)
        ciphertext = public_key.encrypt(
            token_bytes,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )
        payload = {
            "schema_version": "worker_node_credential_ciphertext_v1",
            "rotation_id": args.rotation_id,
            "node_id": node,
            "algorithm": "RSA-3072-OAEP-SHA256",
            "public_key_sha256": sha256(public_bytes),
            "credential_sha256": token_sha256,
            "credential_id": token_sha256[:16],
            "ciphertext_sha256": sha256(ciphertext),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
            "generated_at": generated_at,
        }
        payload_path = args.payload_dir / f"worker-node-credential-{node}.json"
        atomic_json(payload_path, payload, 0o644)
        registry["nodes"][node] = {
            "token_sha256": token_sha256,
            "credential_id": token_sha256[:16],
            "status": "pending_activation",
            "payload_sha256": sha256(payload_path.read_bytes()),
            "public_key_sha256": sha256(public_bytes),
            "created_at": generated_at,
        }
        report["nodes"][node] = {
            "credential_id": token_sha256[:16],
            "payload_path": str(payload_path),
            "payload_sha256": sha256(payload_path.read_bytes()),
        }
        token = ""
        token_bytes = b""
    atomic_json(args.registry, registry, 0o600)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
