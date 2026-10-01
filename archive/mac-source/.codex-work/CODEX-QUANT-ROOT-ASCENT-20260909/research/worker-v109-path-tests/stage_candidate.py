"""Mechanical, local-only copy of verified v108 package members. Run once."""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
OLD = BASE / "worker-v108"
NEW = BASE / "worker-v109"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assert not NEW.exists(), "candidate already exists"
    manifest_path = OLD / "local-worker-client_windows_v1_v108_manifest.json"
    archive_path = OLD / "local-worker-client_windows_v1_v108.zip"
    manifest = json.loads(manifest_path.read_bytes())
    assert sha(OLD / "local_worker_client.py") == manifest["source_hash"] == "850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44"
    assert sha(archive_path) == manifest["package_hash"] == manifest["zip_sha256"]
    with zipfile.ZipFile(archive_path) as archive:
        assert len(manifest["files"]) == 22
        assert set(archive.namelist()) == {item["path"] for item in manifest["files"]}
        for item in manifest["files"]:
            name = item["path"]
            assert Path(name).name == name and not (OLD / name).is_symlink()
            assert sha(OLD / name) == item["sha256"]
            assert archive.read(name) == (OLD / name).read_bytes()
    pins = {str(path.relative_to(BASE)): sha(path) for path in OLD.rglob("*") if path.is_file()}
    for path in (HERE.parent / "v7-result.json", HERE.parent / "v8-result.json",
                 HERE.parent / "worker-v108-publication/publish_worker_v108.py"):
        pins[str(path.relative_to(BASE))] = sha(path)
    with (HERE / "BASE_PINS.json").open("x") as handle:
        json.dump(pins, handle, sort_keys=True, indent=2)
        handle.write("\n")
    NEW.mkdir()
    for item in manifest["files"]:
        shutil.copy2(OLD / item["path"], NEW / item["path"])
    print(json.dumps({"copied_verified_members": 22, "version_bump_deferred_to_freeze": True,
                      "published": False, "base_inventory_files": len(pins)}, sort_keys=True))


if __name__ == "__main__":
    main()
