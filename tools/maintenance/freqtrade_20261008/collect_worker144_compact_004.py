"""Collect exact 004 compact original and bounded secret-free lineage."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path("/opt/quant-fabric")
OUT = Path(__file__).resolve().parent
TASK = "qf-ft-upgrade-capacity-20261007-lifecycle-compact-004"
sys.path.insert(0, str(ROOT / "10_scripts"))
from jsonl_safe_reader import read_jsonl_tail

sha = lambda raw: hashlib.sha256(raw).hexdigest()
FIELDS = ("task_id", "event", "timestamp", "status", "result_status", "claim_id",
          "worker_generation", "result_id", "result_fence_status", "producer_attestation_status",
          "_v8_commit_seq", "_v8_commit_sha256")
SAFE = ("status_ok", "phase", "failure_stage", "failure_reason", "error_category",
        "before_sha256", "after_sha256", "pointer_modified", "operation", "result_accepted",
        "research_run", "source_hash", "maintenance_claim_verified", "worker_generation",
        "historical_reference")
report = {"observed_utc": datetime.now(timezone.utc).isoformat(), "task_id": TASK,
          "lineage": {}, "originals": []}
for ledger in ("tasks.jsonl", "results.jsonl", "evidence_index.jsonl"):
    rows = [row for row in read_jsonl_tail(ROOT / "14_ledgers" / ledger,
            limit=300, max_bytes=2097152)["records"] if row.get("task_id") == TASK]
    report["lineage"][ledger] = [{key: row[key] for key in FIELDS if key in row} for row in rows]
    if ledger != "evidence_index.jsonl":
        continue
    for row in rows:
        assert row["evidence_type"] == "worker_lifecycle_maintenance"
        name = row["stored_as"]
        assert Path(name).name == name
        path = ROOT / "03_evidence/inbox" / name
        assert path.is_file() and not path.is_symlink() and path.stat().st_size <= 2097152
        raw = path.read_bytes()
        assert sha(raw) == row["content_sha256"] and len(raw) == row["size_bytes"]
        body = json.loads(raw)
        assert body["task_id"] == TASK and body["node_id"] == "local-01"
        destination = OUT / (TASK + "-" + sha(raw) + ".json")
        if destination.exists():
            assert destination.read_bytes() == raw
        else:
            with os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(raw)
        report["originals"].append({"path": str(destination), "sha256": sha(raw),
                                    "bytes": len(raw), "safe_evidence": {k: body[k] for k in SAFE if k in body}})
path = OUT / ("maintenance-result-" + TASK + "-" +
              datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
with path.open("xb") as stream:
    stream.write((json.dumps(report, indent=2) + "\n").encode())
print(json.dumps({"path": str(path), "sha256": sha(path.read_bytes()), "report": report}))
