#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def load(path: Path):
    spec = importlib.util.spec_from_file_location("worker_security_cutover_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def main() -> None:
    module = load(Path(sys.argv[1]))
    root = Path(tempfile.mkdtemp(prefix="qf-worker-security-cutover-"))
    module.MANIFEST = root / "manifest.json"
    module.NODE_STATE = root / "nodes.json"
    module.STATE = root / "state.json"
    module.EVENTS = root / "events.jsonl"
    module.LOCK = root / "cutover.lock"
    module.SECURITY_ENV = root / "security.env"
    module.BACKUP_ROOT = root / "backups"
    module.CA_FILE = root / "ca.pem"
    module.LEGACY_TOKEN_HANDOFF = root / "worker_token_for_local_nodes.txt"
    module.RETIRED_TOKEN_HANDOFF = root / "retired/worker_token_for_local_nodes.txt"
    module.LEGACY_TOKEN_HANDOFF.write_text("legacy-handoff", encoding="utf-8")
    module.CA_FILE.write_text("test-ca", encoding="utf-8")
    manifest = {
        "worker_version": "V1.1.23.46",
        "package_hash": "package-v46",
        "source_hash": "source-v46",
    }
    write(module.MANIFEST, manifest)
    identity = module.manifest_identity(manifest)

    def nodes(stamp: str, duplicate: bool = False) -> dict:
        return {
            "workers": {
                node: {
                    "timestamp": stamp,
                    "worker_version": "1.1.23.46",
                    "package_hash": "package-v46",
                    "runtime_source_hash": "source-v46",
                    "manifest_identity_hash": identity,
                    "startup_owner": "task_scheduler_worker_host",
                    "credential_scope": "node_bound_legacy",
                    "credential_id": "same" if duplicate else f"credential-{node}",
                    "current_task": "",
                    "current_claim_id": "",
                }
                for node in module.NODES
            }
        }

    stamp = datetime.now(timezone.utc).isoformat()
    duplicate_assessment, duplicate_ready = module.assess_workers(
        manifest, nodes(stamp, duplicate=True)
    )
    assert all(item["pass"] for item in duplicate_assessment.values())
    assert duplicate_ready is False

    write(module.NODE_STATE, nodes(stamp))
    backup = root / "backups/apply"
    backup.mkdir(parents=True)
    module.backup_security_env = lambda: (backup, False)
    module.restart_and_smoke = lambda expect_shared_disabled=None: {
        "pass": True,
        "expected_shared_disabled": expect_shared_disabled,
    }
    assert module.main() == 0
    pending = json.loads(module.STATE.read_text(encoding="utf-8"))
    assert pending["status"] == "CUTOVER_PENDING_RUNTIME_PROOF"
    assert module.shared_disabled() is True

    activated = datetime.fromisoformat(pending["activated_at"])
    write(module.NODE_STATE, nodes((activated + timedelta(seconds=1)).isoformat()))
    assert module.main() == 0
    proved = json.loads(module.STATE.read_text(encoding="utf-8"))
    assert proved["status"] == "CUTOVER_PROVEN"
    assert proved["shared_worker_credential_disabled"] is True
    assert not module.LEGACY_TOKEN_HANDOFF.exists()
    assert module.RETIRED_TOKEN_HANDOFF.read_text(encoding="utf-8") == "legacy-handoff"
    assert proved["legacy_token_handoff_retirement"]["status"] == "RETIRED"
    print({
        "status": "PASS",
        "duplicate_node_credential_rejected": True,
        "two_phase_runtime_proof": True,
        "shared_credential_cutover": True,
        "legacy_token_handoff_retired_after_proof": True,
    })


if __name__ == "__main__":
    main()
