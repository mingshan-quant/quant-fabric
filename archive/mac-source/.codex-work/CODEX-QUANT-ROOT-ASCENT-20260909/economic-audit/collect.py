#!/usr/bin/env python3
"""Collect explicitly selected read-only Hub probes into this audit only."""
import hashlib
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
mode = sys.argv[1]
script = HERE / "remote_probe.py"
cmd = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
       "-o", "ConnectTimeout=15", "-i", str(pathlib.Path.home() / ".ssh/aliyun_cloud_hub_01"),
       "root@47.239.19.85", "python3 -B - " + mode]
run = subprocess.run(cmd, input=script.read_bytes(), capture_output=True, timeout=240)
if run.returncode:
    raise SystemExit(run.stderr.decode("utf-8", "replace")[-1500:])
data = json.loads(run.stdout)
dest = HERE / (mode + ".json")
dest.write_bytes(run.stdout)
if "files" in data:
    source_dir = HERE / "source"
    source_dir.mkdir(exist_ok=True)
    for item in data["files"]:
        (source_dir / pathlib.Path(item["path"]).name).write_text(item["source"])
receipt = {"mode": mode, "collected_at": datetime.now(timezone.utc).isoformat(),
           "host": "root@47.239.19.85", "remote_bytecode_disabled": True,
           "probe_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
           "output_sha256": hashlib.sha256(run.stdout).hexdigest(),
           "output_bytes": len(run.stdout), "path": str(dest)}
(HERE / (mode + ".receipt.json")).write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps(receipt, indent=2))
