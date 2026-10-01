#!/usr/bin/env python3
"""Three-way rebase of our local staging only; preserve prior staging receipts."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
name = "research_program_controller.py"
base, ours = HERE / "base" / name, HERE / "patched" / name
current = HERE.parent.parent / "candidate" / name
sha = lambda data: hashlib.sha256(data).hexdigest()
old, latest, patched = base.read_bytes(), current.read_bytes(), ours.read_bytes()
if old == latest:
    raise SystemExit("Already matches Main's current source")
archive = HERE / "source_revisions"
archive.mkdir(exist_ok=True)
for label, data in (("base", old), ("patched", patched)):
    (archive / (sha(data) + "." + label + ".py")).write_bytes(data)
manifest_path = HERE / "base_manifest.json"
manifest_raw = manifest_path.read_bytes()
(archive / (sha(manifest_raw) + ".base_manifest.json")).write_bytes(manifest_raw)
result = subprocess.run(["git", "merge-file", "--diff3", "-p", str(ours), str(base), str(current)], capture_output=True)
if result.returncode not in (0, 1, 2, 3):
    raise SystemExit(result.stderr.decode())
ours.write_bytes(result.stdout)
base.write_bytes(latest)
manifest = json.loads(manifest_raw)
for row in manifest["sources"]:
    if row["name"] == name:
        row["previous_base_sha256"] = row["base_sha256"]
        row["base_sha256"] = sha(latest)
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
(archive / (sha(latest) + ".rebase.json")).write_text(json.dumps({"source": str(current),
    "prior_base_sha256": sha(old), "current_base_sha256": sha(latest),
    "merge_conflicts_to_resolve": result.returncode, "shared_files_modified": False}, indent=2) + "\n")
print(json.dumps({"merge_conflicts_to_resolve": result.returncode, "current_base_sha256": sha(latest)}))
