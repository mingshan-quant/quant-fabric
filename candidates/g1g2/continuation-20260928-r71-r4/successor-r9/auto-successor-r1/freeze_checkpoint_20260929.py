"""Freeze small local review artifacts, excluding Hub-only raw evidence."""
import hashlib
import json
from pathlib import Path
import tarfile

root = Path(__file__).resolve().parent
files = []
for name in ("abstention-null-parent-r1", "signed-recovery-candidate-r1"):
    files.extend(p for p in sorted((root / name).iterdir())
                 if p.is_file() and p.suffix in {".py", ".md", ".json", ".diff", ".patch", ".txt"})
files.append(root / "qualification-recovery-r1/SIGNED_SIDE_EFFECT_RECOVERY.md")
inventory = [{"path": str(p.relative_to(root)), "bytes": p.stat().st_size,
              "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]
manifest = root / "checkpoint-1805-local-manifest.json"
with manifest.open("x") as f:
    json.dump({"scope": "LOCAL_UNDEPLOYED_CANDIDATES_AND_REVIEW_NOT_FULL_HUB_RAW",
               "files": inventory, "production_acceptance": False}, f, indent=2)
    f.write("\n")
archive = root / "checkpoint-1805-local-candidates.tgz"
with tarfile.open(archive, "x:gz") as tf:
    for p in [*files, manifest]:
        tf.add(p, arcname=str(p.relative_to(root)), recursive=False)
print(json.dumps({"path": str(archive), "bytes": archive.stat().st_size,
                  "members": len(files) + 1,
                  "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                  "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest()}))
