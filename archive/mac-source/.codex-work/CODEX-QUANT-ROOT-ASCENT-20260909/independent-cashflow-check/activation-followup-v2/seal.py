"""Append-only local evidence seal; never runs target code or contacts the Hub."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
pins = json.loads((own / "READ_PINS.json").read_bytes())
source = Path(pins["source_base"])
digest = lambda raw: hashlib.sha256(raw).hexdigest()
checks = {}
for name, expected in pins["sha256"].items():
    current = digest((source / name).read_bytes())
    snapshot = digest((own / "snapshot/activation" / name).read_bytes())
    checks[name] = {"expected": expected, "current": current,
                    "snapshot": snapshot, "unchanged": expected == current == snapshot}
results = json.loads((own / "RESULTS.json").read_bytes())
assert len(results["cases"]) == 20
assert not any("harness_or_unexpected_error" in row for row in results["cases"])
artifacts = {}
for path in sorted(own.rglob("*")):
    if path.is_file() and path.name != "FINAL_RECEIPT.json":
        artifacts[str(path.relative_to(own))] = digest(path.read_bytes())
receipt = {
    "sealed_at": datetime.now(timezone.utc).isoformat(),
    "scope": "independent staged activation policy/failure boundary review only",
    "source_unchanged": all(row["unchanged"] for row in checks.values()),
    "source_checks": checks,
    "cases": [{"name": row["name"], "met": row["met"]} for row in results["cases"]],
    "met": results["met"], "total": results["total"],
    "Hub_access": False, "production_writes": False, "new_economic_access": False,
    "activation_authorized": False, "formal_acceptance": False,
    "artifacts_sha256": artifacts,
}
with (own / "FINAL_RECEIPT.json").open("x") as handle:
    json.dump(receipt, handle, indent=2)
print(json.dumps({"source_unchanged": receipt["source_unchanged"],
                  "met": receipt["met"], "total": receipt["total"],
                  "receipt_sha256": digest((own / "FINAL_RECEIPT.json").read_bytes()),
                  "report_sha256": artifacts["REPORT.md"]}, indent=2))
