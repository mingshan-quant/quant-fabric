"""Append-only local test transcript and exact source identities."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

B = Path(__file__).resolve().parent
if __name__ == "__main__":
    name = sys.argv[1]
    assert name.isalnum()
    output = B / ("test-run-" + name + ".json")
    assert not output.exists()
    paths = [B / "test_readiness.py"] + sorted((B / "candidate").glob("*.py")) + [B / "candidate/qf_paired_readiness_synthetic.json"]
    hashes = {str(p.relative_to(B)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    command = [sys.executable, "-B", str(B / "test_readiness.py")]
    start = time.monotonic()
    p = subprocess.run(command, capture_output=True, text=True, timeout=180)
    record = {"at": datetime.now(timezone.utc).isoformat(), "command": command,
              "seconds": time.monotonic() - start, "returncode": p.returncode,
              "source_sha256": hashes, "stdout": p.stdout, "stderr": p.stderr,
              "scope": "LOCAL ENGINEERING; mocked private transfer, real core subprocess; no dispatch or economic result"}
    with output.open("x") as handle:
        json.dump(record, handle, indent=2); handle.write("\n")
    print(p.stderr)
    print(json.dumps({"artifact": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}))
    raise SystemExit(p.returncode)
