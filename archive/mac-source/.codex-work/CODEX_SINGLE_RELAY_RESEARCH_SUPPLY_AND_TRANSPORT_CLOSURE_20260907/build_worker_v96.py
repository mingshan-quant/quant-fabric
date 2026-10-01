#!/usr/bin/env python3
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STAGE = ROOT / "worker_v96_stage"
BASE = ROOT / "base_manifest_v94.json"
ZIP = ROOT / "local-worker-client_windows_v1_v102.zip"
MANIFEST = ROOT / "local-worker-client_windows_v1_v102_manifest.json"
VERSION = "V1.1.23.102"
CAPABILITY = "deepseek_harness_structured_stderr_semantics_v1123_102"
TASK_TYPE = "deepseek_harness_profile_repair"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def append_unique(values, value):
    if value not in values:
        values.append(value)


manifest = json.loads(BASE.read_text(encoding="utf-8"))
paths = [item["path"] for item in manifest["files"]]
missing = [path for path in paths if not (STAGE / path).is_file()]
if missing:
    raise SystemExit(f"missing staged package files: {missing}")

# Stable timestamps and sorted paths make the transport ZIP reproducible.
with zipfile.ZipFile(ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for relative in sorted(paths):
        data = (STAGE / relative).read_bytes()
        info = zipfile.ZipInfo(relative, date_time=(2026, 9, 7, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

now = datetime.now(timezone.utc).isoformat()
for key in ("capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities"):
    append_unique(manifest.setdefault(key, []), CAPABILITY)
append_unique(manifest.setdefault("supported_task_types", []), TASK_TYPE)
manifest.update({
    "worker_version": VERSION,
    "current_worker_version": VERSION,
    "manifest_id": f"local-worker-client_windows_v1_{VERSION}",
    "generated_at": now,
    "updated_at": now,
    "package_hash": sha256(ZIP),
    "zip_sha256": sha256(ZIP),
    "package_size_bytes": ZIP.stat().st_size,
    "source_hash": sha256(STAGE / "local_worker_client.py"),
    "files": [{"path": path, "sha256": sha256(STAGE / path)} for path in paths],
    "rollback": {
        "scope": "restore the pre-publication V1.1.23.94 package and manifest",
        "restores_worker_version": "V1.1.23.94",
        "preimage": "/opt/quant-fabric/04_reports/CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907/preimage-v94",
    },
    "deepseek_headless_profile_repair_patch": {
        "id": "CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907",
        "capability": CAPABILITY,
        "task_type": TASK_TYPE,
        "repair_mode": "profile_manifest_freeze_then_exact_install",
        "command": "npm install --package-lock-only; npm ci (profile-local only)",
        "scope": "repair the declared DeepSeek Harness headless profile only",
        "arbitrary_command_execution": False,
        "research_only": True,
        "trading_forbidden": True,
    },
    "deepseek_structured_stderr_semantics_patch": {
        "id": "CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907",
        "capability": CAPABILITY,
        "scope": "blind hypothesis DSH process success classification only",
        "success_contract": "returncode_zero_and_not_timeout_plus_existing_structured_contract_gates",
        "stderr_contract": "captured_diagnostic_not_failure_by_presence_alone",
        "schema_nonce_usage_operator_response_horizon_guards_preserved": True,
        "research_only": True,
        "trading_forbidden": True,
    },
})
MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(json.dumps({
    "zip": str(ZIP),
    "zip_sha256": sha256(ZIP),
    "manifest": str(MANIFEST),
    "manifest_sha256": sha256(MANIFEST),
    "source_sha256": manifest["source_hash"],
    "size": ZIP.stat().st_size,
}, indent=2))
