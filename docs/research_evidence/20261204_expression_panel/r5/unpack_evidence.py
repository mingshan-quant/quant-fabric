"""Restore and verify R5 raw files; never loads pickle or executes archived code.

python unpack_evidence.py --output /tmp/qf-r5-evidence
The output directory must not already exist. The original Python/zlib versions
are recorded in raw/INDEX.json; a different compressor must not silently change
the recorded compressed file bytes.
"""
from pathlib import Path, PurePosixPath
import argparse
import base64
import gzip
import hashlib
import io
import json
import lzma
import tarfile

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "raw"
    index = json.loads((root / "INDEX.json").read_text())
    chunks = []
    for part in index["parts"]:
        if Path(part["path"]).name != part["path"]:
            raise ValueError("invalid_part_path")
        raw = (root / part["path"]).read_bytes()
        if sha(raw) != part["sha256"] or len(raw) != part["size"]:
            raise ValueError("part_hash_mismatch")
        chunks.append(raw)
    compressed = b"".join(chunks)
    if sha(compressed) != index["archive_sha256"] or len(compressed) != index["archive_size"]:
        raise ValueError("archive_hash_mismatch")
    args.output.mkdir(parents=True, exist_ok=False)
    with tarfile.open(fileobj=io.BytesIO(lzma.decompress(compressed)), mode="r:") as archive:
        manifest_raw = archive.extractfile("manifest.json").read()
        if sha(manifest_raw) != index["manifest_sha256"]:
            raise ValueError("manifest_hash_mismatch")
        manifest = json.loads(manifest_raw)
        restored = {}
        for entry in manifest["files"]:
            path = PurePosixPath(entry["path"])
            if path.is_absolute() or any(p in (".", "..") for p in path.parts):
                raise ValueError("invalid_output_path")
            raw = restored.get(entry["sha256"])
            if raw is None:
                raw = archive.extractfile("blobs/" + entry["blob_sha256"]).read()
                if sha(raw) != entry["blob_sha256"]:
                    raise ValueError("blob_hash_mismatch")
                for transform in reversed(entry["transforms_decode_order"]):
                    if transform["kind"] == "gzip":
                        raw = gzip.compress(raw, compresslevel=transform["compresslevel"], mtime=transform["mtime"])
                    elif transform["kind"] == "base64":
                        raw = base64.b64encode(raw) + (b"\n" if transform["newline"] else b"")
                    else:
                        raise ValueError("unknown_transform")
                restored[entry["sha256"]] = raw
            if sha(raw) != entry["sha256"] or len(raw) != entry["size"]:
                raise ValueError("original_hash_mismatch: " + str(path))
            destination = args.output.joinpath(*path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(raw)
    print(json.dumps({"verified_files": len(manifest["files"]), "archive_sha256": index["archive_sha256"]}))

if __name__ == "__main__":
    main()
