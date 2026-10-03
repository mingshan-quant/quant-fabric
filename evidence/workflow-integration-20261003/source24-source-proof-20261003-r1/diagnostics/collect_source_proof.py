#!/usr/bin/env python3
"""Preserve an already finished command from bounded native session evidence."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    with args.session.open("rb") as stream:
        stream.seek(0, 2)
        start = max(0, stream.tell() - 1500000)
        stream.seek(start)
        raw = stream.read(1500000)
    if start:
        raw = raw.partition(b"\n")[2]
    matches = []
    related = {"38556": [], "44755": []}
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload", {})
        item = payload.get("item", {})
        if (row.get("type") == "event_msg" and payload.get("type") == "item_completed"
                and item.get("type") == "CommandExecution"
                and str(item.get("process_id")) in related):
            related[str(item["process_id"])].append(row)
        if (row.get("type") == "event_msg"
                and payload.get("type") == "item_completed"
                and item.get("type") == "CommandExecution"
                and str(item.get("process_id")) == "4754"
                and "qf-source24-no-dispatch-source-proof-20261003" in str(item.get("command"))):
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("exact_completed_command_not_unique")
    row = matches[0]
    item = row["payload"]["item"]
    if item.get("status") != "completed" or item.get("exit_code") != 0:
        raise ValueError("not_a_successful_finished_command")
    stdout = item.get("stdout", "")
    candidates = []
    for line in stdout.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if value.get("schema_version") == "installed_source_closure34_readback_v1":
            candidates.append((line, value))
    if len(candidates) != 1 or len(candidates[0][1]["source_pins"]) != 24:
        raise ValueError("exact_source_proof_missing")
    proof_line, proof = candidates[0]
    if any(proof[k] is not False for k in ("new_allocation", "registered", "resource_reset",
                                          "candidate_independently_accepted")):
        raise ValueError("source_proof_exceeds_scope")
    args.destination.mkdir(parents=True, exist_ok=True)
    artifacts = {"completed-command.json": json.dumps(row, ensure_ascii=False, indent=2)+"\n",
                 "ssh-output.txt": stdout, "source-proof.json": proof_line+"\n"}
    extra_files = {"38556": "journal-command.json", "44755": "intake-preflight-command.json"}
    for process_id, target_name in extra_files.items():
        rows = related[process_id]
        if len(rows) != 1 or rows[0]["payload"]["item"].get("exit_code") != 0:
            raise ValueError("related_finished_command_not_unique:"+process_id)
        artifacts[target_name] = json.dumps(rows[0], ensure_ascii=False, indent=2)+"\n"
    records = []
    for name, text in artifacts.items():
        body = text.encode("utf-8")
        target = args.destination / name
        if target.exists() and target.read_bytes() != body:
            raise ValueError("existing_evidence_conflict:"+name)
        if not target.exists():
            target.write_bytes(body)
        records.append({"path": name, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
    index = {"schema": "source24-existing-command-custody/1", "files": records,
             "command_completed_at_utc": row["timestamp"], "exit_code": item["exit_code"],
             "new_execution_by_collector": False, "formal_acceptance": False,
             "paid_calls": 0, "Worker_runs": 0, "request002_release": False}
    encoded = (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()
    target = args.destination / "index.json"
    if target.exists() and target.read_bytes() != encoded:
        old = json.loads(target.read_bytes())
        if old.get('files') != records[:3] or any(old.get(k) != v for k, v in index.items() if k != 'files'):
            raise ValueError("existing_index_conflict")
        target.write_bytes(encoded)
    elif not target.exists():
        target.write_bytes(encoded)
    print(json.dumps(index, ensure_ascii=False))


if __name__ == "__main__":
    main()
