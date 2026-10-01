import hashlib
import json
from pathlib import Path

here=Path(__file__).resolve().parent
target=here/"FILES_SHA256.json"
assert not target.exists()
prior=json.loads((here.parent/"FILES_SHA256.json").read_text())
for item in prior["files"]:
    assert hashlib.sha256((here.parent/item["path"]).read_bytes()).hexdigest()==item["sha256"]
tests=json.loads((here/"TEST_RESULTS.json").read_text())
assert tests["status"]=="PASS"
files=[{"path":p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size}
       for p in sorted(here.iterdir()) if p.is_file()]
target.write_text(json.dumps({"files":files,"tests":tests["tests"],"old_builder_seal_unchanged":True,
    "hub_writes":False,"activation_performed":False},indent=2,sort_keys=True)+"\n")
print(json.dumps({"seal_sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"tests":tests["tests"],
    "helper_sha256":hashlib.sha256((here/"enable_v7.py").read_bytes()).hexdigest(),"files_including_seal":len(files)+1}))
