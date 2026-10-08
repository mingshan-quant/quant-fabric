"""Collect exact task originals after their indexed hashes match; no re-execution."""
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path("/opt/quant-fabric")
OUT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--task", choices=["qf-ft-upgrade-capacity-20261007-core-maintenance-001", "qf-ft-upgrade-capacity-20261007-core-maintenance-002", "qf-ft-upgrade-capacity-20261007-core-maintenance-003", "qf-ft-upgrade-capacity-20261007-core-maintenance-004"], default="qf-ft-upgrade-capacity-20261007-core-maintenance-001")
TASK = parser.parse_args().task
sys.path.insert(0, str(ROOT / "10_scripts"))
from jsonl_safe_reader import read_jsonl_tail

sha = lambda raw: hashlib.sha256(raw).hexdigest()
fields = ("task_id", "event", "timestamp", "status", "result_status", "claim_id", "worker_generation",
          "result_id", "result_fence_status", "producer_attestation_status", "_v8_commit_seq", "_v8_commit_sha256")
report = {"observed_utc": datetime.now(timezone.utc).isoformat(), "task_id": TASK,
          "operation": "READ_ONLY_COLLECT_ORIGINALS", "lineage": {}, "originals": []}
for ledger in ("tasks.jsonl", "results.jsonl", "evidence_index.jsonl"):
    rows = [r for r in read_jsonl_tail(ROOT/"14_ledgers"/ledger,limit=300,max_bytes=2097152)["records"] if r.get("task_id")==TASK]
    report["lineage"][ledger] = [{k:r[k] for k in fields if k in r} for r in rows]
    if ledger != "evidence_index.jsonl": continue
    for row in rows:
        if row["evidence_type"] not in {"freqtrade_core_originals", "freqtrade_core_maintenance"}:
            continue
        name = row["stored_as"]
        assert Path(name).name == name
        path = ROOT/"03_evidence/inbox"/name
        assert path.is_file() and not path.is_symlink() and path.stat().st_size <= 24*1024**2
        raw = path.read_bytes()
        assert sha(raw)==row["content_sha256"] and len(raw)==row["size_bytes"]
        suffix = ".zip" if row["evidence_type"]=="freqtrade_core_originals" else ".json"
        copy = OUT/(TASK+"-"+sha(raw)+suffix)
        if copy.exists(): assert copy.read_bytes()==raw
        else:
            with copy.open("xb") as stream: stream.write(raw)
        item = {"path":str(copy),"inbox_path":str(path),"sha256":sha(raw),"bytes":len(raw),"evidence_type":row["evidence_type"]}
        if suffix==".json":
            value=json.loads(raw)
            assert value["task_id"]==TASK and value["node_id"]=="local-01"
            keys=("status_ok","phase","failure_reason","engine_run","launch_attempted","comparison_compatible",
                  "tree_exit_confirmed","process_result","local_result_persisted","original_transfer_confirmed",
                  "inventory_complete","returncode","timeout","outcome_kind","execution_checks_passed","errors",
                  "qualification_gaps","artifact_capsule","archive_upload","runtime_qualified","economic_evidence",
                  "daily_capacity","binding","created_at","workspace_attempt","preparation_diagnostic")
            item["safe_summary"]={k:value[k] for k in keys if k in value}
        else:
            with zipfile.ZipFile(path) as archive:
                infos=archive.infolist()
                assert len(infos)<=96 and len({x.filename for x in infos})==len(infos)
                assert sum(x.file_size for x in infos)<=32*1024**2
                assert all(not x.filename.startswith("/") and ".." not in Path(x.filename).parts for x in infos)
                item["member_count"]=len(infos)
                item["inventory"]=[{"path":x.filename,"bytes":x.file_size,"sha256":sha(archive.read(x.filename))} for x in infos]
        report["originals"].append(item)
path=OUT/("core-maintenance-"+TASK[-3:]+"-reception-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+".json")
body=(json.dumps(report,indent=2)+"\n").encode()
with path.open("xb") as stream: stream.write(body)
print(json.dumps({"path":str(path),"sha256":sha(body),"report":report}))
