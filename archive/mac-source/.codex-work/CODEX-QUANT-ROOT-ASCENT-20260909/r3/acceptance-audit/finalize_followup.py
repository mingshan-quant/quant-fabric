"""Verify preserved audit artifacts and inventory the final readback supplement."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fingerprint(path):
    data = path.read_bytes()
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


original = json.loads((HERE / "FILES_SHA256.json").read_bytes())
for name, spec in original["audit_files"].items():
    assert fingerprint(HERE / name) == spec, name
final = json.loads((HERE / "FINAL_CHECK.json").read_bytes())
assert final["delivery"][0]["status"] == "NEW_UNREVIEWED"
assert final["delivery"][0]["canonical_accepted"] is False
assert len(final["exact_registry_events"]) == 2
assert final["program_state"]["programs"][0]["status"] == "BUDGET_COMPLETE"
assert not any(final["known_consumer_entries"].values())
receipt = HERE.parent.parent / "knowledge/r3-received/receipt.json"
remote_receipt = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/r3-received/receipt.json"
assert fingerprint(receipt) == final["files"][remote_receipt]
for path in HERE.glob("*.py"):
    compile(path.read_bytes(), str(path), "exec")
inventory = {"generated_at": datetime.now(timezone.utc).isoformat(), "verification": "PASS", "preserved_initial_inventory": True, "audit_files": {p.name: fingerprint(p) for p in sorted(HERE.iterdir()) if p.is_file() and p.name != "FILES_SHA256_FINAL.json"}}
with (HERE / "FILES_SHA256_FINAL.json").open("x") as handle:
    json.dump(inventory, handle, indent=2)
    handle.write("\n")
print(json.dumps({"verification": "PASS", "files": len(inventory["audit_files"]), "latest_note_sha256": fingerprint(HERE / "LATEST.md")["sha256"], "final_check_sha256": fingerprint(HERE / "FINAL_CHECK.json")["sha256"]}, indent=2))
