"""Final bounded identity, exact historical command, and reference checks."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import signal
import socket
import sqlite3
import subprocess
import urllib.request

signal.alarm(35)
ROOT = Path("/opt/quant-fabric")
BASE = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
out = {"observed_at": datetime.now(timezone.utc).isoformat(), "hostname": socket.gethostname()}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
expected = {"instance-id": "i-j6c5p1lit9c8w4oq4wlr", "region-id": "cn-hongkong", "eipv4": "47.239.19.85"}
out["host_identity"] = {k: opener.open("http://100.100.100.200/latest/meta-data/" + k, timeout=3).read(200).decode().strip() for k in expected}
assert out["host_identity"] == expected and out["hostname"] == "cloud-hub-01"
out["service_metadata"] = subprocess.check_output(["systemctl", "show", "hermes-gateway-cloud-hub.service", "-p", "User", "-p", "WorkingDirectory", "-p", "MainPID", "-p", "ActiveState"], text=True, timeout=5).splitlines()
sid = "20260909_205429_a32ebe"
db = sqlite3.connect((ROOT / "09_configs/hermes/state.db").as_uri() + "?mode=ro", uri=True, timeout=2)
db.execute("PRAGMA query_only=ON")
out["historical_commands"] = []
for mid in (92111, 92115, 92119, 92123):
    calls = json.loads(db.execute("SELECT tool_calls FROM messages WHERE session_id=? AND id=?", (sid, mid)).fetchone()[0])
    for call in calls:
        function = call["function"]
        if function["name"] not in ("terminal", "execute_code"):
            continue
        args = function["arguments"]
        args = json.loads(args) if isinstance(args, str) else args
        encoded = json.dumps(args, sort_keys=True, ensure_ascii=False)
        text = args.get("command", args.get("code", ""))
        assert len(text) < 12000
        if re.search(r"(?i)bearer|password\s*=|api_?key\s*=|secret\s*=|token\s*=|\.env|/auth|credential", text):
            text = "WITHHELD_BY_NO_SECRET_OUTPUT_GUARD"
        text = re.sub(r"https?://[^\s<>\x22\x27]+", "[URL_WITHHELD]", text)
        out["historical_commands"].append({"call_message_id": mid, "tool": function["name"], "arguments_sha256": hashlib.sha256(encoded.encode()).hexdigest(), "historical_text_not_executed": text})
db.close()
query_path = BASE / "research/HERMES_REVIEW_QUERY_MAIN.txt"
query = query_path.read_bytes()
out["historical_query"] = {"path": str(query_path), "sha256": hashlib.sha256(query).hexdigest(), "bytes": len(query), "scope_lines": [{"line": i, "text": line} for i, line in enumerate(query.decode().splitlines(), 1) if i in (1, 10, 11, 12, 19, 27)]}
out["public_dev_files"] = {}
for name in ("v7-native.zip", "v7-result.json", "v9-native.zip", "v9-result.json"):
    path = BASE / "research" / name
    assert not path.is_symlink() and path.stat().st_size < 1024 * 1024
    data = path.read_bytes()
    out["public_dev_files"][str(path)] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "hash_only_not_economic_reverification": True}
jobs = json.loads((ROOT / "09_configs/hermes/cron/jobs.json").read_bytes())
jobs = jobs if isinstance(jobs, list) else jobs["jobs"]
needles = ("CODEX-QUANT-ROOT-ASCENT-20260909", "a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd", "research_governance", "autonomous_development", "research_program_state.json")
out["cron_reference_matches"] = [{"id": job.get("id"), "name": job.get("name"), "enabled": job.get("enabled"), "references": [n for n in needles if n in json.dumps(job)]} for job in jobs if any(n in json.dumps(job) for n in needles)]
out["root_pointer_sha256"] = hashlib.sha256((ROOT / "00_root_seed/current_root_package.json").read_bytes()).hexdigest()
out["manifest_sha256"] = hashlib.sha256((BASE / "closure_R2_manifest.json").read_bytes()).hexdigest()
print(json.dumps(out, ensure_ascii=False, indent=2))
