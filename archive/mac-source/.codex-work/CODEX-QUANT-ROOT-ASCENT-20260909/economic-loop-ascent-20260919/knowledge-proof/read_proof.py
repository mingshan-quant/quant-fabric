"""Read only current knowledge surfaces through the batch's guarded Hub route."""
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("context", HERE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import datetime,hashlib,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');M=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';K=M/'knowledge'
out={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'names':{}}
for rel in ['knowledge','knowledge/native-publication','knowledge/runtime']:
    path=M/rel
    if path.is_dir():
        names=sorted(path.iterdir(),key=lambda p:p.name)
        assert len(names)<=160
        out['names'][rel]=[{'name':p.name,'is_file':p.is_file(),'bytes':p.stat().st_size} for p in names]
paths=[K/'publication.json',K/'latest_handoff.md',K/'native-publication/consumer-state.json',
 K/'native-publication/publication-last-verified.json',K/'delivery-checkpoint.json',
 R/'10_scripts/qf_knowledge_publication/consumer.py',R/'10_scripts/qf_knowledge_publication/publisher.py',
 R/'10_scripts/qf_knowledge_publication/native_backend.py',R/'10_scripts/observer_knowledge_projection.py']
for path in paths:
    if path.is_file():
        assert path.stat().st_size<=180000
        raw=path.read_bytes()
        out['files'][str(path.relative_to(R))]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
out['knowledge_scripts']=[p.name for p in (R/'10_scripts').iterdir() if p.is_file() and 'knowledge' in p.name]
out['service_units']=subprocess.check_output(['systemctl','list-units','--all','*knowledge*','--no-pager'],text=True,timeout=10)
out['timer_units']=subprocess.check_output(['systemctl','list-timers','--all','*knowledge*','--no-pager'],text=True,timeout=10)
print(json.dumps(out,ensure_ascii=True))
'''

if __name__ == "__main__":
    result = context.run(CODE, limit=45)
    for rel, row in result["files"].items():
        path = HERE / "snapshot" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = row["text"].encode()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"]
        with path.open("xb") as handle:
            handle.write(raw)
    receipt = {k:v for k,v in result.items() if k != "files"}
    receipt["files"] = {k:{a:b for a,b in v.items() if a != "text"} for k,v in result["files"].items()}
    with (HERE / "hub-proof-read.json").open("x") as handle:
        json.dump(receipt, handle, ensure_ascii=True, indent=2)
    print(json.dumps(receipt, indent=2))
