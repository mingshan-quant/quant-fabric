"""Seal local challenger artifacts and identify concurrent source drift."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

original = json.loads((HERE / "source_manifest.json").read_text())
sources = []
for row in original["files"]:
    current = sha(HERE.parent / row["path"])
    sources.append(dict(row, current_sha256=current, snapshot_matches=sha(HERE / "snapshot" / row["path"]) == row["sha256"], current_matches=current == row["sha256"]))
results = json.loads((HERE / "results.json").read_text())["results"]
assert len(results) == 33
assert all(results[-1]["result"].values())
files = [{"path": str(p.relative_to(HERE)), "sha256": sha(p)} for p in sorted(HERE.rglob("*")) if p.is_file() and p.name != "seal.json"]
seal = {"finished_at": datetime.now(timezone.utc).isoformat(), "scope": "independent component challenge only", "product_acceptance": False,
    "canonical_changes": False, "sources": sources, "probe_count": len(results)-1, "artifact_hashes": files,
    "official_git_tag": {"tag": "2026.8", "commit": "9f10e357a93c1dcf10c2a2b367659214d89c073e", "method": "public git ls-remote observed this turn"}}
(HERE / "seal.json").write_text(json.dumps(seal, indent=2) + "\n")
print(json.dumps({"finished_at": seal["finished_at"], "probe_count": seal["probe_count"], "sources": sources, "report_sha256": sha(HERE / "REPORT.md")}, indent=2))
