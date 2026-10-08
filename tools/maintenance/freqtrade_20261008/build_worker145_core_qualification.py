"""Build immutable145 for fixed synthetic qualification; never install or dispatch."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

BASE = Path(__file__).resolve().parent
PINS = {
    "qf_freqtrade_core_maintenance.py": "7d6be07ec882dedff9031c680b7ffe35948eaf4d56048b5db4847063ce362b4a",
    "qf_freqtrade_candidate_health.py": "3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f",
    "qf_process_scope.py": "25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326",
}
SHA = lambda raw: hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    args = p.parse_args()
    baseline = (BASE / "local-worker-client_windows_v1.1.23.144.zip").read_bytes()
    raw_manifest = (BASE / "local-worker-client_windows_v1.1.23.144_manifest.json").read_bytes()
    assert SHA(baseline) == "c16a728d84dec3b58dc053e02ee1c50831bf41816c83f8188216fb5a1f2d9391"
    assert SHA(raw_manifest) == "1c5d5525ffd3ebeba3c745a71d151d7ac8cccd3b812e0a53563906b1c522ef29"
    manifest = json.loads(raw_manifest)
    with zipfile.ZipFile(io.BytesIO(baseline)) as z:
        infos = z.infolist()
        old = {x.filename: z.read(x.filename) for x in infos}
    assert len(old) == len(infos) == len(manifest["files"]) == 42
    for row in manifest["files"]:
        assert SHA(old[row["path"]]) == row["sha256"] and len(old[row["path"]]) == row["size_bytes"]
    files = dict(old)
    source = (args.repo / "runtime/worker/local_worker_client.py").read_bytes()
    assert SHA(source) == "f50b3a268b657193e3eb51e92cad8912d79f954e7c1bae0eff825d12dc46de2d"
    assert source.count(b'VERSION = "1.1.23.144"') == 1
    files["local_worker_client.py"] = source.replace(b'VERSION = "1.1.23.144"', b'VERSION = "1.1.23.145"', 1)
    for name, expected in PINS.items():
        raw = (args.repo / "runtime/worker" / name).read_bytes()
        assert SHA(raw) == expected
        files[name] = raw
    descriptor = BASE / "core-maintenance-abi-r1/cloud-delivery-r5/freqtrade-core-maintenance-delivery.json"
    files["freqtrade-core-maintenance-delivery.json"] = descriptor.read_bytes()
    delivery = json.loads(files["freqtrade-core-maintenance-delivery.json"])
    assert delivery["payload"] == "8d7de2e3882a9d99d2dfcf4a9fd59325dbab2fa4"
    assert delivery["namespace"] == "evidence/freqtrade-core-child-bridge-r1-20261008/"
    cloud = BASE / "cloud-core-child-bridge-80e382" / delivery["namespace"].rstrip("/")
    body = (cloud / "delivery-manifest.json").read_bytes()
    assert SHA(body) == delivery["manifest_sha256"] == "7a01b1a56ef79d971341372e4c755d0eeb7b94bca31ea4320f4d1140fbd49d32"
    declaration = json.loads(body)
    assert declaration["total_files"] == len(declaration["files"]) == 13
    for row in declaration["files"]:
        assert row["path"].startswith(delivery["namespace"])
        relative = row["path"][len(delivery["namespace"]):]
        assert all(x not in ("", ".", "..") for x in relative.split("/"))
        raw = (cloud / relative).read_bytes()
        assert SHA(raw) == row["sha256"] and len(raw) == row["size_bytes"]
        files["freqtrade-core-r2/" + relative] = raw
    files["freqtrade-core-r2/delivery-manifest.json"] = body
    assert SHA(files[delivery["outer_file"]]) == delivery["outer_sha256"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for info in infos:
            z.writestr(copy.copy(info), files[info.filename])
        for name in sorted(set(files) - set(old)):
            info = zipfile.ZipInfo(name, (2026, 10, 8, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            z.writestr(info, files[name])
    package = buffer.getvalue()
    original_manifest = copy.deepcopy(manifest)
    manifest.update(worker_version="V1.1.23.145", current_worker_version="V1.1.23.145",
                    generated_at=datetime.now(timezone.utc).isoformat(), package_hash=SHA(package),
                    package_size_bytes=len(package), source_hash=SHA(files["local_worker_client.py"]),
                    download_url="https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.1.23.145.zip")
    for row in manifest["files"]:
        raw = files[row["path"]]
        row.update(sha256=SHA(raw), size_bytes=len(raw))
    template = next(x for x in manifest["files"] if x["path"] == "qf_worker_lifecycle_maintenance.py")
    for name in sorted(set(files) - set(old)):
        row = copy.deepcopy(template)
        row.update(path=name, sha256=SHA(files[name]), size_bytes=len(files[name]))
        manifest["files"].append(row)
    allowed = {"worker_version", "current_worker_version", "generated_at", "package_hash", "package_size_bytes", "source_hash", "download_url", "files"}
    assert all(manifest[k] == v for k, v in original_manifest.items() if k not in allowed)
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2)+"\n").encode()
    result = {"schema": "qf_fixed_core_native_qualification_build_v1", "status": "BUILT_NOT_QUALIFIED_NOT_PUBLISHED",
              "version": "1.1.23.145", "package_sha256": SHA(package), "manifest_sha256": SHA(manifest_bytes),
              "manifest_identity_hash": SHA(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()),
              "source_sha256": manifest["source_hash"], "files": len(files), "package_bytes": len(package),
              "baseline_package_sha256": SHA(baseline), "baseline_manifest_sha256": SHA(raw_manifest),
              "changed_existing": sorted(x for x in old if old[x] != files[x]),
              "added": sorted(set(files)-set(old)), "removed": [], "policy_fields_unchanged": True,
              "qualifications_required": ["independent new fixed sources", "actual145 package and publisher", "current144 CAS and idle", "native startup/lease", "fixed Maint execution and original bytes upload"],
              "known_P2": "Cloud child-cleanup first cancellation source identity; no false-success reproduced, original author repairing separately",
              "formal_hermes_acceptance": False, "FT_reinstalled": False, "research_default_switched": False,
              "new_paid_calls": 0, "new_economic_results": 0}
    outputs = {"local-worker-client_windows_v1.1.23.145.zip": package,
               "local-worker-client_windows_v1.1.23.145_manifest.json": manifest_bytes,
               "worker145-candidate-build.json": (json.dumps(result, indent=2)+"\n").encode()}
    assert not any((BASE / name).exists() for name in outputs)
    for name, raw in outputs.items():
        with (BASE / name).open("xb") as f: f.write(raw)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
