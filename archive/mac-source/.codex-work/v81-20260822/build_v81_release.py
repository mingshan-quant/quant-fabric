#!/usr/bin/env python3
"""Build immutable V1.1.23.81 with private full probe-envelope capture."""

import argparse
import hashlib
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path


VERSION = "V1.1.23.81"
NEW_CAPABILITIES = ["deepseek_harness_full_probe_envelope_capture_v1123_81"]


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest_identity(value):
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def append_unique(values, additions):
    result = list(values or [])
    for item in additions:
        if item not in result:
            result.append(item)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--package-dir", required=True)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--helper", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--rollback-dir", required=True)
    args = parser.parse_args()

    source_manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if source_manifest.get("worker_version") != "V1.1.23.80":
        raise SystemExit("preimage_worker_version_not_v80")
    source_package = Path(args.package_dir)
    expected_files = {
        item.get("path"): item.get("sha256")
        for item in source_manifest.get("files") or []
        if item.get("path") and item.get("sha256")
    }
    actual_files = {
        path.name for path in source_package.iterdir() if path.is_file()
    }
    if actual_files != set(expected_files):
        raise SystemExit("preimage_file_set_mismatch missing=%s extra=%s" % (
            sorted(set(expected_files) - actual_files),
            sorted(actual_files - set(expected_files)),
        ))
    for name, expected_hash in expected_files.items():
        if file_sha(source_package / name) != expected_hash:
            raise SystemExit("preimage_file_hash_mismatch:%s" % name)
    output = Path(args.output)
    if output.exists():
        shutil.rmtree(str(output))
    package = output / "local-worker-client_windows_v1"
    shutil.copytree(args.package_dir, str(package))
    shutil.copy2(args.worker, str(package / "local_worker_client.py"))
    shutil.copy2(args.helper, str(package / "deepseek_harness_canary.py"))

    zip_path = output / "local-worker-client_windows_v1.zip"
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(package.iterdir(), key=lambda item: item.name.lower()):
            if not path.is_file():
                continue
            info = zipfile.ZipInfo(path.name, date_time=(2026, 8, 22, 13, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 & 0xFFFF) << 16
            archive.writestr(info, path.read_bytes())

    manifest = source_manifest
    generated = datetime.now(timezone.utc).isoformat()
    source_hash = file_sha(package / "local_worker_client.py")
    package_hash = file_sha(zip_path)
    manifest.update({
        "manifest_id": "local-worker-client_windows_v1_" + VERSION,
        "worker_version": VERSION,
        "current_worker_version": VERSION,
        "generated_at": generated,
        "updated_at": generated,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": zip_path.stat().st_size,
        "files": [
            {"path": path.name, "sha256": file_sha(path)}
            for path in sorted(package.iterdir(), key=lambda item: item.name.lower())
            if path.is_file()
        ],
        "codex_patch": {
            "id": "codex_v81_full_probe_envelope_capture_v112381_20260822",
            "summary": "Retains complete DeepSeek helper stdout only in the private process result for structured decoding while public evidence keeps the bounded tail, hashes, decoded contract, and usage.",
            "trading_boundary": "research-only; no exchange, trade, OOS promotion, forward, live-small, capital, or API-key authorization change",
        },
        "codex_patch_notes": {
            "hub_only_changes": False,
            "purpose": "close the outer Worker process-envelope truncation after the v79 helper already succeeded; no model, prompt, hypothesis, escrow, owner, dependency, service, or trading boundary changes",
            "trading_boundary": "engineering and discovery research only; all trading gates unchanged",
        },
        "rollback": {
            "note": "Restore the captured V1.1.23.80 package and manifest, or execute the full V8.1 candidate rollback to V1.1.23.73.",
            "path": args.rollback_dir + "/rollback_v81_to_v80.sh",
            "preimage": args.rollback_dir + "/preimage_v81",
            "restores_worker_version": "V1.1.23.80",
        },
    })
    manifest["capabilities"] = append_unique(manifest.get("capabilities"), NEW_CAPABILITIES)
    manifest["required_capabilities"] = append_unique(manifest.get("required_capabilities"), NEW_CAPABILITIES)
    manifest["routing_capabilities"] = append_unique(manifest.get("routing_capabilities"), NEW_CAPABILITIES)
    manifest["runtime_capabilities"] = append_unique(manifest.get("runtime_capabilities"), NEW_CAPABILITIES)
    manifest["supported_task_types"] = append_unique(manifest.get("supported_task_types"), ["deepseek_harness_blind_hypothesis"])
    manifest.setdefault("release_notes", {})["outcome_blind_hypothesis"] = (
        "V1.1.23.81 retains v80's complete implementation and permits only DeepSeek probes to parse their complete private helper envelope. Uploaded evidence still excludes private stdout/stderr and retains bounded tails, hashes, structured output, and usage."
    )
    contract = manifest.setdefault("v8_deepseek_harness_contract", {})
    contract["task_types"] = append_unique(contract.get("task_types"), ["deepseek_harness_blind_hypothesis"])
    contract["artifact_scope"] = "hash-bound non-fixture, outcome-blind research packet plus official model/session usage; hidden deterministic outcomes remain Hub-side and are not model-visible"
    contract["declared_release_tag"] = "dsh-v0.1.1-rc.2"
    contract["independent_information_claim"] = "hypothesis generation is separated from outcome evaluation; economic value remains unqualified until deterministic Freqtrade/OOS evidence"
    manifest_path = output / "local-worker-client_windows_v1_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    result = {
        "worker_version": VERSION,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "manifest_identity_hash": manifest_identity(manifest),
        "manifest_file_sha256": file_sha(manifest_path),
        "package_size_bytes": zip_path.stat().st_size,
        "capabilities": len(manifest.get("capabilities") or []),
        "supported_task_types": len(manifest.get("supported_task_types") or []),
    }
    (output / "release_identity.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
