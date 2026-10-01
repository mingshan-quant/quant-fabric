"""Freeze local candidate inputs only; no transport or production operations."""
import difflib
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent / 'candidate-review-r8'
REVIEW = HERE.parent
BASE = REVIEW.parent


def save(path, raw):
    path.resolve().relative_to(HERE)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, path
    else:
        with path.open("xb") as stream:
            stream.write(raw)


manifest = {"captured_at": datetime.now(timezone.utc).isoformat(), "files": {}, "local_fixtures": {}}
for path in sorted((BASE / "build-r8/candidate").glob("*.py")):
    raw = path.read_bytes()
    save(HERE / "frozen-candidate" / path.name, raw)
    assert path.read_bytes() == raw
    original = REVIEW / "before-source" / path.name
    record = {"source": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if original.exists():
        before = original.read_bytes()
        record.update(original_sha256=hashlib.sha256(before).hexdigest(), changed=before != raw)
        if before != raw:
            diff = ''.join(difflib.unified_diff(before.decode().splitlines(True), raw.decode().splitlines(True),
                fromfile="before-source/" + path.name, tofile="frozen-candidate/" + path.name))
            save(HERE / "diffs" / (path.name + ".diff"), diff.encode())
    manifest["files"][path.name] = record
sources = {name: BASE / name for name in (
    "runtime-fixture.json", "successor-initial.json", "successor-support.json", "test_successor.py",
    "material-source.json", "feedback-correction.json", "feedback-correction-r2.json", "prepare_feedback.py",
    "query-prefilter-proof.json")}
sources.update({"actual-authority-fixture.json": BASE.parent / 'abstention-authority-correction/actual-authority-fixture.json',
    "SOP-2.14.6.received.md": BASE.parent / 'SOP-2.14.6.received.md',
    "deepseek_harness_canary.py": BASE / 'source/deepseek_harness_canary.py'})
for name, path in sources.items():
    raw = path.read_bytes()
    save(HERE / "provided" / name, raw)
    manifest["local_fixtures"][name] = {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
save(HERE / "before-hashes.json", (json.dumps(manifest, indent=2) + "\n").encode())
print(json.dumps({"captured_at": manifest["captured_at"], "changed_modules": [name for name, r in manifest["files"].items() if r.get("changed")], "additional_modules": [name for name,r in manifest["files"].items() if "changed" not in r]}, indent=2))
