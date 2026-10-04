"""Deterministic receipt for the fixed SDK candidate, not acceptance."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
MANIFEST_SHA = "5a0e22b0a28bf4f3d9d104d932d82646ab546117889422f68e0222bd5590350a"
path = HERE / "CLOUD_SDK_MANIFEST_efa988f.json"
raw = path.read_bytes()
assert len(raw) <= 32768 and hashlib.sha256(raw).hexdigest() == MANIFEST_SHA
manifest = json.loads(raw)
assert manifest["commit"] == "2119ecf99dd70723a501590d185cc66de3e3c6ad"
assert manifest["repository_id"] == 1400728485 and manifest["total_files"] == 21
prefix = "evidence/sdk-executor-r1-20261005/"
base = (HERE / "sdk-executor-r1-20261005").resolve()
rows = []
for item in manifest["files"]:
    assert item["path"].startswith(prefix)
    relative = item["path"][len(prefix):]
    assert "/" not in relative and relative not in ("", ".", "..")
    p = (base / relative).resolve()
    assert p.parent == base
    b = p.read_bytes()
    h = hashlib.sha256(b).hexdigest()
    rows.append({"path": str(p), "bytes": len(b), "sha256": h,
                 "matches": len(b) == item["size_bytes"] and h == item["sha256"]})
assert all(x["matches"] for x in rows) and sum(x["bytes"] for x in rows) == 100845
value = {"schema": "quant-fabric/sdk-candidate-custody/1",
         "observed_at_utc": datetime.now(timezone.utc).isoformat(),
         "payload_commit": manifest["commit"], "metadata_commit": "efa988ffcca1a4e58bd5d88b011f0745943b2563",
         "manifest_sha256": MANIFEST_SHA, "receiver": "MAC_ONSITE_SSH_INTEGRATOR",
         "total_files": 21, "total_bytes": 100845, "all_match": True, "files": rows,
         "hermes_claim": False, "production_adoption": False, "canonical_acceptance": False,
         "economic_execution": False, "qualification": "STAGED_PENDING_INDEPENDENT_RUNTIME_AND_RESOURCE_QUALIFICATION"}
with (HERE / "sdk-candidate-reception.json").open("x", encoding="utf-8") as out:
    json.dump(value, out, ensure_ascii=False, indent=2)
    out.write("\n")
print(json.dumps({k: v for k, v in value.items() if k != "files"}))
