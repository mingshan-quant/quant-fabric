"""Read-only guarded source/schema capture, with no economic payload reads."""
import base64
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


def save(name, result):
    path = BASE / "evidence" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


def capture(paths, name):
    result = context.run("PATHS=" + repr(paths) + r'''
import base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':{'hostname':'cloud-hub-01','instance_id':'i-j6c5p1lit9c8w4oq4wlr',
 'region':'cn-hongkong','public_ip':'47.239.19.85'},'files':{},'stats':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),
 'bytes':len(b),'mode':oct(p.stat().st_mode & 0o777),'raw_base64':base64.b64encode(b).decode()}
for rel in ['14_ledgers/commands.jsonl','14_ledgers/outbox.jsonl',
 '14_ledgers/research_program_state.json','14_ledgers/v8_canonical_core.sqlite3']:
 p=R/rel
 if p.exists():
  st=p.stat();out['stats'][rel]={'bytes':st.st_size,'mtime_ns':st.st_mtime_ns}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
c.execute('PRAGMA query_only=ON')
out['sqlite_schema']=[{'type':t,'name':n,'table':tb,'sql':s} for t,n,tb,s in
 c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('table','index') ORDER BY type,name")]
c.close()
print(json.dumps(out))
''', 90)
    for rel, entry in result["files"].items():
        if "raw_base64" not in entry:
            continue
        raw = base64.b64decode(entry.pop("raw_base64"))
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        path = BASE / "preimage" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            assert path.read_bytes() == raw
        else:
            with path.open("xb") as stream:
                stream.write(raw)
    save(name, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    capture(sys.argv[2:], sys.argv[1])
