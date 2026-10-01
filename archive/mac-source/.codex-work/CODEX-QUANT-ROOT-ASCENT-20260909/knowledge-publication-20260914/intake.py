"""Read and preserve the Owner package; never execute archive contents."""
import datetime
import hashlib
import io
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath
from context import B, save, stage_files

SOURCE = Path("/Users/dengmingshan/Downloads/Codex_知识投影修复与平台报障_唯一任务包.zip")


def checked_members(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = set()
    assert len(z.infolist()) <= 100
    assert sum(i.file_size for i in z.infolist()) <= 10_000_000
    assert z.testzip() is None
    result = {}
    for i in z.infolist():
        p = PurePosixPath(i.filename)
        assert not p.is_absolute() and ".." not in p.parts and "\\" not in i.filename
        assert not stat.S_ISLNK(i.external_attr >> 16)
        assert i.filename not in names
        names.add(i.filename)
        if not i.is_dir():
            result[i.filename] = z.read(i)
    return result


def keep(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw
    else:
        with path.open("xb") as f:
            f.write(raw)


if __name__ == "__main__":
    raw = SOURCE.read_bytes()
    files = checked_members(raw)
    manifest = json.loads(files["待发布清单与哈希.json"])
    for item in manifest["files"]:
        data = files[item["name"]]
        assert len(data) == item["bytes"]
        assert hashlib.sha256(data).hexdigest() == item["sha256"]
    old = manifest["previous_archive"]
    nested = files[old["archive_member"]]
    assert len(nested) == old["bytes"]
    assert hashlib.sha256(nested).hexdigest() == old["sha256"]
    historical = checked_members(nested)
    keep(B / "intake/OWNER_PACKAGE.zip", raw)
    for name, data in files.items():
        keep(B / "intake/originals" / name, data)
    receipt = {
        "record_id": "QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1",
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "received_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source": str(SOURCE), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "status": "RECEIVED_LOCAL_AND_READ", "archive_validation": "CRC_PATH_SIZE_AND_DECLARED_HASH_PASS",
        "archive_execution": False, "new_economic_allocation": False,
        "files": [{"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()],
        "nested_members": [{"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in historical.items()],
        "blocked_material_policy": "LOCAL_PRESERVATION_ONLY_NO_ALTERNATE_TRANSFER_OF_REJECTED_CONTENT",
        "hub_intake": "IDENTITY_RECEIPT_ONLY_NOT_PRIVATE_PACKAGE_UPLOAD",
    }
    p = save("intake/receipt.json", receipt)
    hub = stage_files([p])
    save("intake/hub-receipt.json", hub)
    print(json.dumps({"receipt": str(p), "hub": hub}, ensure_ascii=False))
