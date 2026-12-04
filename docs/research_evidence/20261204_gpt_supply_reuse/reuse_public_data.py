"""Reapply the existing R52 offline consumer to three original exchange archives."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("archive_dir", type=Path)
parser.add_argument("prior_adapter", type=Path)
args = parser.parse_args()
code = args.prior_adapter.read_bytes()
assert hashlib.sha1(f"blob {len(code)}\0".encode() + code).hexdigest() == "bfae8eee91ce2aedf97cd19942572eb94a18a57b"
spec = importlib.util.spec_from_file_location("r52_adapter", args.prior_adapter)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
# These files had been observed by this instant in the current session.
observed_by = "2026-12-04T06:34:45Z"
receipts = json.loads((args.archive_dir / "report.json").read_bytes())
results = []
for receipt in receipts:
    path = args.archive_dir / (Path(receipt["csv_member"]).stem + ".zip")
    checksum = path.with_name(path.name + ".CHECKSUM")
    meta = dict(status=200, sha256=receipt["zip_sha256"], bytes=receipt["zip_bytes"],
                url=receipt["source"], completed_at=observed_by)
    rows, result = adapter.normalize_archive(path.read_bytes(), checksum.read_bytes(), meta)
    historic = adapter.observed_asof(rows, receipt["symbol"], result["label_max_ms"], max_age_ms=300000)
    assert historic["status"] == "UNKNOWN_NOT_YET_OBSERVED"
    assert len(rows) == 288 and all(r["historical_available_at_ms"] is None for r in rows)
    normalized = b"".join((json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n").encode() for r in rows)
    results.append(dict(symbol=receipt["symbol"], rows=len(rows), normalized_sha256=hashlib.sha256(normalized).hexdigest(),
                        archive_sha256=result["raw_zip_sha256"], historical_asof=historic["status"]))
print(json.dumps(dict(prior_adapter_git_blob="bfae8eee91ce2aedf97cd19942572eb94a18a57b", seen_by=observed_by, symbols=results), indent=2))
