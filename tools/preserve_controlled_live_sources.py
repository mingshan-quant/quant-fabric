"""Preserve four exact read-only collections in controlled Hub custody."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

NAMES = (
    "live-handoff-audit-20261004-r1.json",
    "missing-live-bindings-20261004-r1.json",
    "collect_live_handoff_20261004.py",
    "collect_missing_bindings_20261004.py",
)
TARGET = "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/workflow-integration-20261003-r1/controlled-live-source-20261004-r1"
REMOTE = r"""
import base64,hashlib,json,os,sys
from pathlib import Path
from datetime import datetime,timezone
root=Path('/opt/quant-fabric')
expected='04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/workflow-integration-20261003-r1/controlled-live-source-20261004-r1'
packet=json.loads(sys.stdin.buffer.read(900000))
assert packet['target']==expected and len(packet['files'])==4
target=root/expected
assert target.parent.resolve()==target.parent and target.parent.is_dir()
target.mkdir(mode=0o750,exist_ok=True)
assert target.resolve()==target
rows=[]
for row in packet['files']:
 name=row['path']
 assert name in packet['allowed_names'] and Path(name).name==name
 b=base64.b64decode(row['body_base64'],validate=True)
 assert len(b)==row['bytes'] and len(b)<600000 and hashlib.sha256(b).hexdigest()==row['sha256']
 p=target/name
 assert p.resolve()==p
 try:
  with p.open('xb') as stream:
   os.fchmod(stream.fileno(),0o640)
   assert stream.write(b)==len(b)
   stream.flush();os.fsync(stream.fileno())
 except FileExistsError:
  assert p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],'custody_conflict'
 received=p.read_bytes()
 assert received==b
 rows.append({'path':str(p.relative_to(root)),'bytes':len(received),'sha256':hashlib.sha256(received).hexdigest()})
fd=os.open(target,os.O_RDONLY|os.O_DIRECTORY)
os.fsync(fd);os.close(fd)
print(json.dumps({'schema':'quant-fabric/controlled-live-source-custody/1','observed_at_utc':datetime.now(timezone.utc).isoformat(),'files':rows,'accepted':False,'production_changed':False,'economic_execution':False}))
"""

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    if args.receipt.exists():
        raise ValueError("immutable_receipt_exists")
    rows = []
    patterns = [
        rb"-----BEGIN (?:OPENSSH|RSA|EC) PRIVATE KEY-----",
        rb"apikey_[a-z0-9]{24,}",
        rb"sk-(?:proj-|ant-)?[A-Za-z0-9_-]{24,}",
        rb"gh[pousr]_[A-Za-z0-9]{24,}",
    ]
    for name in NAMES:
        path = args.source / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 600000:
            raise ValueError("physical_source_bound")
        body = path.read_bytes()
        if any(re.search(pattern, body) for pattern in patterns):
            raise ValueError("literal_credential")
        rows.append({"path": name, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
                     "body_base64": base64.b64encode(body).decode()})
    payload = json.dumps({"target": TARGET, "allowed_names": list(NAMES), "files": rows}).encode()
    if len(payload) >= 900000:
        raise ValueError("transport_bound")
    command = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c " + shlex.quote(REMOTE)
    result = subprocess.run(["ssh", "-o", "ConnectTimeout=12", "cloud-hub-01", command],
                            input=payload, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError("custody_failed:" + str(result.returncode) + ":" + result.stderr.decode()[-1000:])
    receipt = json.loads(result.stdout)
    expected = [(row["bytes"], row["sha256"]) for row in rows]
    if [(row["bytes"], row["sha256"]) for row in receipt["files"]] != expected:
        raise ValueError("received_identity_mismatch")
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with args.receipt.open("xb") as stream:
        stream.write((json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode())
    print(json.dumps({"receipt": str(args.receipt), "files": len(rows),
                      "payload_bytes": sum(row["bytes"] for row in rows),
                      "receipt_sha256": hashlib.sha256(args.receipt.read_bytes()).hexdigest()}))

if __name__ == "__main__":
    main()

