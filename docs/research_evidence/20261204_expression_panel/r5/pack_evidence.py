"""Seal this round's evidence without deleting failed versions or duplicating blobs."""
from pathlib import Path
import base64
import gzip
import hashlib
import io
import json
import lzma
import platform
import tarfile
import zlib

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "publication" / "repo" / "docs" / "research_evidence" / "20261204_expression_panel" / "r5"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main():
    target = DEST / "raw"
    target.mkdir(parents=True, exist_ok=False)
    entries = []
    blobs = {}
    decoded_cache = {}
    for dirname in ("experiment", "review", "runtime", "source", "impl"):
        for path in sorted((ROOT / dirname).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            original = path.read_bytes()
            original_digest = sha(original)
            if original_digest in decoded_cache:
                digest, transforms = decoded_cache[original_digest]
                entries.append({"path": str(path.relative_to(ROOT)), "size": len(original),
                                "sha256": original_digest, "blob_sha256": digest,
                                "transforms_decode_order": transforms})
                continue
            raw = original
            transforms = []
            if path.suffix == ".b64":
                try:
                    decoded = base64.b64decode(raw, validate=False)
                    for suffix in (b"", b"\n"):
                        if base64.b64encode(decoded) + suffix == raw:
                            raw = decoded
                            transforms.append({"kind": "base64", "newline": bool(suffix)})
                            break
                except ValueError:
                    pass
            if raw.startswith(b"\x1f\x8b"):
                decoded = gzip.decompress(raw)
                if gzip.compress(decoded, compresslevel=9, mtime=0) == raw:
                    raw = decoded
                    transforms.append({"kind": "gzip", "compresslevel": 9, "mtime": 0})
            digest = sha(raw)
            blobs.setdefault(digest, raw)
            decoded_cache[original_digest] = (digest, transforms)
            entries.append({"path": str(path.relative_to(ROOT)), "size": len(original),
                            "sha256": sha(original), "blob_sha256": digest,
                            "transforms_decode_order": transforms})
    manifest = {"schema": 1, "python": platform.python_version(), "zlib": zlib.ZLIB_RUNTIME_VERSION,
                "files": entries, "unique_blobs": len(blobs),
                "note": "Every transform was byte-for-byte round-trip checked before sealing; no pickle is loaded."}
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as archive:
        items = [("manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode())]
        items.extend(("blobs/" + key, value) for key, value in sorted(blobs.items()))
        for name, raw in items:
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mtime = 0
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(raw))
    compressed = lzma.compress(packed.getvalue(), preset=1)
    parts = []
    for i, start in enumerate(range(0, len(compressed), 245760)):
        raw = compressed[start:start + 245760]
        name = f"evidence.tar.xz.part{i:03d}"
        (target / name).write_bytes(raw)
        parts.append({"path": name, "size": len(raw), "sha256": sha(raw)})
    index = {"schema": 1, "archive_sha256": sha(compressed), "archive_size": len(compressed),
             "parts": parts, "source_files": len(entries), "manifest_sha256": sha(items[0][1]),
             "python": manifest["python"], "zlib": manifest["zlib"]}
    (target / "INDEX.json").write_text(json.dumps(index, indent=2) + "\n")
    (target / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"files": len(entries), "unique_blobs": len(blobs),
                      "archive_size": len(compressed), "parts": len(parts),
                      "archive_sha256": sha(compressed)}))

if __name__ == "__main__":
    main()
