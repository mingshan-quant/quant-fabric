"""Execute a read-only stdin probe and retain its generated JSON locally."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
name = sys.argv[1]
assert name in ("read_acceptance", "read_governance", "read_details")
source = (HERE / (name + ".py")).read_bytes()
compile(source, name + ".py", "exec")
proc = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR", "-i", str(Path.home() / ".ssh/aliyun_cloud_hub_01"), "root@47.239.19.85", "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -"], input=source, capture_output=True, timeout=50)
if proc.returncode:
    print(proc.stderr.decode(errors="replace")[-2000:])
    raise SystemExit(proc.returncode)
data = json.loads(proc.stdout)
path = HERE / (name + "_evidence.json")
with path.open("xb") as output:
    output.write(proc.stdout)
print(json.dumps({"path": str(path), "sha256": hashlib.sha256(proc.stdout).hexdigest(), "probe_sha256": hashlib.sha256(source).hexdigest(), "observed_at": data.get("observed_at")}, ensure_ascii=False, indent=2))
