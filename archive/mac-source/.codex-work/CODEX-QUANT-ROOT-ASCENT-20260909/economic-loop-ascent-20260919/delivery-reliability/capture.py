"""Identity-gated remote reads; immutable local evidence in this sidecar only."""
import base64
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", BASE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)


def capture(paths, name):
    code = "PATHS=" + repr(paths) + r'''
import base64,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'identity':{'hostname':'cloud-hub-01','instance_id':'i-j6c5p1lit9c8w4oq4wlr',
                 'region':'cn-hongkong','public_ip':'47.239.19.85'},'files':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():
  out['files'][rel]={'missing':True};continue
 b=p.read_bytes()
 out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),
                   'mode':oct(p.stat().st_mode & 0o777),
                   'raw_base64':base64.b64encode(b).decode()}
print(json.dumps(out))
'''
    result = context.run(code, 120)
    dest = BASE / "evidence" / name
    dest.mkdir(parents=True, exist_ok=False)
    for rel, entry in result["files"].items():
        if "raw_base64" not in entry:
            continue
        raw = base64.b64decode(entry.pop("raw_base64"))
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
    for rel in ("MISSION.received.md", "SOP.received.md", "context.py"):
        raw = (BASE.parent / rel).read_bytes()
        result.setdefault("local_inputs", {})[rel] = {
            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    result["scope"] = "read-only remote capture; no imports or execution of captured code"
    with (dest / "receipt.json").open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    capture(sys.argv[2:], sys.argv[1])
