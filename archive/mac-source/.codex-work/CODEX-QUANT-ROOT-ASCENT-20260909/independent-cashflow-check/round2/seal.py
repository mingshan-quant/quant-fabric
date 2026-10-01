import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
pin=json.loads((HERE/"PIN.json").read_text())
current=[]
for row in pin["files"]:
    if row.get("source"):continue
    original=BASE/row["path"]
    assert sha(original)==row["sha256"]==sha(HERE/"snapshot"/row["path"]),row["path"]
    current.append(row)
handoff=BASE/"worker-v105/HANDOFF.md"
shutil.copyfile(handoff,HERE/"snapshot/worker-v105/HANDOFF.md")
assert sha(handoff)==sha(HERE/"snapshot/worker-v105/HANDOFF.md")
old=json.loads((HERE.parent/"seal.json").read_text())
preserved=all(sha(HERE.parent/x["path"])==x["sha256"] for x in old["artifact_hashes"])
assert preserved,"round1 artifact changed"
results=json.loads((HERE/"results.json").read_text())["results"]
assert len(results)==48
assert "exception" not in results[-1]
files=[{"path":str(p.relative_to(HERE)),"sha256":sha(p)} for p in sorted(HERE.rglob("*")) if p.is_file() and not p.is_symlink() and p.name!="FINAL_PIN.json" and "sandbox" not in p.relative_to(HERE).parts]
final={"finished_at":datetime.now(timezone.utc).isoformat(),"user_final_pin_confirmed":True,"final_package_sha256":pin["receipt"]["package_sha256"],
       "all_challenged_final_sources_unchanged":True,"round1_artifacts_preserved":preserved,"formal_acceptance":False,"sources":current,
       "handoff_sha256":sha(handoff),"named_probe_count":47,"artifact_hashes":files}
(HERE/"FINAL_PIN.json").write_text(json.dumps(final,indent=2)+"\n")
print(json.dumps({k:v for k,v in final.items() if k not in {"sources","artifact_hashes"}},indent=2))
print("report_sha256",sha(HERE/"REPORT.md"))
