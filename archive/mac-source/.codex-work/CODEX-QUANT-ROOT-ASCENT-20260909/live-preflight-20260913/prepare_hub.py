"""Read current integration sources and copy immutable preimages for local edits."""
import hashlib,json,shutil
from pathlib import Path
from context import B,run,save

names=['10_scripts/safe_task_ingestion.py','10_scripts/task_semantics.py']
rows=run('from pathlib import Path\nimport json,hashlib\nnames='+repr(names)+'\nR=Path("/opt/quant-fabric")\nprint(json.dumps([{ "path":n,"sha256":hashlib.sha256((R/n).read_bytes()).hexdigest(),"text":(R/n).read_text()} for n in names if (R/n).is_file()]))')
for row in rows:
    p=B/'preimage'/row['path'];p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
    else:p.write_bytes(row['text'].encode())
for rel in ['06_services/cloud-hub-api/main.py','10_scripts/paired_research_contract.py','10_scripts/safe_task_ingestion.py']:
    source=B/'preimage'/rel;target=B/'hub/candidate'/rel
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():shutil.copyfile(source,target)
print(json.dumps([{k:v for k,v in row.items() if k!='text'} for row in rows]))
