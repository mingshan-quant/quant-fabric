"""Guarded read-only source fetch for the lineage-encoding correction."""
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B = HERE.parents[1]
spec = importlib.util.spec_from_file_location("batch_context", B / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

if __name__ == "__main__":
    result = context.run(r'''
import datetime,hashlib,json
from pathlib import Path
root=Path('/opt/quant-fabric')
files={}
for rel in ['10_scripts/research_identity_v7.py','10_scripts/research_program_controller.py',
            '10_scripts/hypothesis_execution_gate.py','10_scripts/safe_task_ingestion.py']:
    raw=(root/rel).read_bytes()
    assert len(raw)<200000
    files[rel]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
print(json.dumps({'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files}))
''')
    for rel, record in result["files"].items():
        dest = HERE / "snapshot" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        raw = record["text"].encode()
        assert hashlib.sha256(raw).hexdigest() == record["sha256"]
        dest.write_bytes(raw)
    (HERE / "source-receipt.json").write_text(json.dumps({
        "observed_at": result["observed_at"],
        "read_only": True,
        "files": {k: {"sha256": v["sha256"]} for k, v in result["files"].items()}
    }, indent=2) + "\n")
    print(json.dumps({"observed_at": result["observed_at"], "files": len(result["files"])}))
