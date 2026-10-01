"""Bounded remote audit only. Standard library; no application imports or writes."""
import hashlib
import json
from pathlib import Path
import signal
import socket
import sqlite3
from datetime import datetime, timezone

signal.alarm(35)
assert socket.gethostname() == "cloud-hub-01"
ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
IDENTITY = "a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd"
MANIFEST = "96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469"
out = {"observed_at": datetime.now(timezone.utc).isoformat(), "scope": "R3_READ_ONLY_SIDECAR", "files": {}}


def read(path, limit=8 * 1024 * 1024):
    assert not path.is_symlink() and path.stat().st_size <= limit
    raw = path.read_bytes()
    out["files"][str(path)] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    return raw


fields = ("event_id", "event_type", "timestamp", "status", "delivery_identity", "manifest_path", "manifest_sha256", "registry_role", "canonical_accepted", "canonical_revalidation_required", "acceptance_evidence_path", "acceptance_evidence_sha256", "accepted_at", "canonical_decision", "supersedes_delivery_identity", "source")
raw = read(REPORT / "closure_R2_manifest.json")
assert hashlib.sha256(raw).hexdigest() == MANIFEST
manifest = json.loads(raw)
out["manifest"] = {"keys": list(manifest), "identity_matches_expected": IDENTITY in json.dumps(manifest)}
out["root_pointer_sha256"] = hashlib.sha256(read(ROOT / "00_root_seed/current_root_package.json")).hexdigest()
raw = read(ROOT / "14_ledgers/canonical_delivery_registry.jsonl", 32 * 1024 * 1024)
out["registry_rows"] = []
for line_number, line in enumerate(raw.splitlines(), 1):
    if IDENTITY.encode() not in line and MANIFEST.encode() not in line:
        continue
    row = json.loads(line)
    if row.get("delivery_identity") == IDENTITY or row.get("manifest_sha256") == MANIFEST:
        out["registry_rows"].append({"line": line_number, **{k: row.get(k) for k in fields}})
state = json.loads(read(ROOT / "14_ledgers/canonical_delivery_registry_state.json"))
out["registry_state"] = {k: state.get(k) for k in ("timestamp", "generated_at", "event", "schema_version")}
out["registry_state"]["matches"] = []


def walk(obj, location):
    if isinstance(obj, dict):
        if obj.get("delivery_identity") == IDENTITY:
            out["registry_state"]["matches"].append({"location": location, **{k: obj.get(k) for k in fields}})
        for key, value in obj.items():
            walk(value, location + "/" + key)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            walk(value, location + "/" + str(index))


walk(state, "")
out["acceptance_file_candidates"] = [str(p) for p in (ROOT / "15_hub_acceptance").glob(IDENTITY + "*")]
SID = "20260909_205429_a32ebe"
db = sqlite3.connect((ROOT / "09_configs/hermes/state.db").as_uri() + "?mode=ro", uri=True, timeout=2)
db.execute("PRAGMA query_only=ON")
db.row_factory = sqlite3.Row
out["session"] = {"id": SID, "counts": [dict(r) for r in db.execute("SELECT role,count(*) AS count FROM messages WHERE session_id=? GROUP BY role", (SID,))], "denied_calls": []}
calls = {}
for r in db.execute("SELECT id,tool_calls FROM messages WHERE session_id=? AND role='assistant' AND tool_calls IS NOT NULL LIMIT 20", (SID,)):
    for call in json.loads(r["tool_calls"] or "[]"):
        fn = call.get("function", {})
        args = fn.get("arguments", {})
        args = json.loads(args) if isinstance(args, str) else args
        calls[call.get("id")] = (r["id"], fn.get("name"), args)
for mid in (92113, 92116, 92120, 92124):
    r = db.execute("SELECT id,tool_call_id,tool_name,content FROM messages WHERE session_id=? AND id=? AND role='tool'", (SID, mid)).fetchone()
    assert r
    call_mid, name, args = calls[r["tool_call_id"]]
    result, _ = json.JSONDecoder().raw_decode(r["content"].lstrip())
    error = result.get("error", "")
    assert len(error) < 1500 and not any(s in error.lower() for s in ("api_key=", "bearer ", "password="))
    # Retain command identity without reproducing or resubmitting denied commands.
    raw_args = json.dumps(args, sort_keys=True, ensure_ascii=False)
    out["session"]["denied_calls"].append({"message_id": mid, "call_message_id": call_mid, "tool": name, "argument_keys": sorted(args), "arguments_sha256": hashlib.sha256(raw_args.encode()).hexdigest(), "error": error, "replayed": False})
out["session"]["table_columns"] = [r["name"] for r in db.execute("PRAGMA table_info(sessions)")]
columns = [k for k in ("id", "source", "model", "model_config", "started_at", "ended_at", "end_reason", "user_id") if k in out["session"]["table_columns"] and k != "model_config"]
out["session"]["metadata"] = [dict(r) for r in db.execute("SELECT " + ",".join(columns) + " FROM sessions WHERE id=?", (SID,))]
db.close()
out["actions"] = {"application_invocations": 0, "approval_changes": 0, "signer_invocations": 0, "remote_application_writes": 0, "protected_sample_reads": 0}
print(json.dumps(out, ensure_ascii=False, indent=2))
