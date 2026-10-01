#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path


TASK_ID = "CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907"
REMOTE = f"/opt/quant-fabric/04_reports/{TASK_ID}"
ROOT = Path(__file__).resolve().parent
DELIVERY = ROOT / "delivery"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


artifacts = []
for name in (
    "builder_delivery.json",
    "independent_acceptance_package.json",
    "rollback.sh",
    "canonical_delivery_registry.py",
    "test_registry_acceptance_projection.py",
):
    path = DELIVERY / name
    artifacts.append({
        "path": f"{REMOTE}/{name}",
        "sha256": sha256(path),
        "size_bytes": path.stat().st_size,
    })
for name in ("local-worker-client_windows_v1_v102.zip", "local-worker-client_windows_v1_v102_manifest.json"):
    path = ROOT / name
    artifacts.append({
        "path": f"{REMOTE}/{name}",
        "sha256": sha256(path),
        "size_bytes": path.stat().st_size,
    })

manifest = {
    "schema_version": "codex_frozen_delivery_manifest_v1",
    "manifest_id": TASK_ID,
    "delivery_id": TASK_ID,
    "task_id": TASK_ID,
    "generated_at": "2026-09-07T16:55:00Z",
    "active_root_sha256": "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619",
    "registry_role": "CURRENT_FROZEN_DELIVERY",
    "builder_status": "TRANSPORT_FIXED_BLIND_RESEARCH_COMPLETE_REGISTRY_PROJECTION_CORRECTED",
    "independent_acceptance_status": "PENDING",
    "supersedes_delivery_identity": "48426e11950cef8f60f64d33c9ea46a2a6a4bd84ab02c71befc0e0371b39296e",
    "artifact_count": len(artifacts),
    "artifacts": artifacts,
}
(DELIVERY / "frozen_delivery_manifest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps({
    "manifest": str(DELIVERY / "frozen_delivery_manifest.json"),
    "sha256": sha256(DELIVERY / "frozen_delivery_manifest.json"),
    "artifacts": artifacts,
}, ensure_ascii=False, indent=2))
