"""Local nonsecret delta manifest; deliberately excludes the private original."""
from datetime import datetime,timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
sha=lambda raw:hashlib.sha256(raw).hexdigest()

def create(name,raw):
    with (HERE/name).open("xb") as stream:stream.write(raw)

def main():
    old=HERE.parent/"bundle/collect_preflight181.py"
    new=HERE/"collect_preflight181.py"
    assert sha(old.read_bytes())=="4a225852b865eb4754b05151db09c2ccc16294bf3eb11a8cddd0930bb47f78e1"
    assert sha(new.read_bytes())=="b37c785d3db566ffba0019cad363b1caa205cbb49a9d4af7dda2487381f3be0f"
    test=(HERE/"AUTHOR_TEST_1.stderr").read_bytes()
    assert b"Ran 13 tests" in test and test.rstrip().endswith(b"OK")
    diff="".join(difflib.unified_diff(old.read_text().splitlines(True),new.read_text().splitlines(True),
        fromfile="frozen-r1/collect_preflight181.py",tofile="presence-candidate/collect_preflight181.py"))
    create("SOURCE_DELTA.patch",diff.encode())
    rows=[]
    for path in sorted(HERE.iterdir()):
        assert path.is_file() and not path.is_symlink() and path.stat().st_nlink==1
        assert path.name!="MANIFEST.json"
        raw=path.read_bytes()
        rows.append({"path":path.name,"bytes":len(raw),"sha256":sha(raw),
            "git_blob_sha1":hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()})
    manifest={"schema":"collector181_presence_only_candidate_v1","frozen_utc":datetime.now(timezone.utc).isoformat(),
        "status":"PRESENCE_DELTA_FROZEN_WAIT_FIXED_CLOUD_DIAGNOSTIC_SCHEMA",
        "file_count":len(rows),"total_bytes":sum(r["bytes"] for r in rows),"files":rows,
        "author_tests":{"run":13,"passed":13,"failures":0,"errors":0},
        "base_collector_sha256":sha(old.read_bytes()),"candidate_collector_sha256":sha(new.read_bytes()),
        "private_raw_included":False,"private_raw_values_exported":False,"production_writes":0,
        "Hub":0,"Windows":0,"Provider":0,"SDK":0,"dispatches":0,"independent_review_issued":False,
        "deployment_qualified":False,"future_Cloud_diagnostic_schema_qualified":False}
    create("MANIFEST.json",(json.dumps(manifest,ensure_ascii=True,sort_keys=True,indent=2)+"\n").encode())
    print(json.dumps({"path":str(HERE/"MANIFEST.json"),"sha256":sha((HERE/"MANIFEST.json").read_bytes()),
        "file_count":len(rows),"total_bytes":manifest["total_bytes"]}))

if __name__=="__main__":main()
