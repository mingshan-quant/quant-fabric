"""Consume the real frozen receipt through unchanged183 read-only gates, scratch only."""
import hashlib,json,os,sys,tempfile,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
TRANSPORT=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/collector-v4-candidate-r1/transport183-r1")
BASE=TRANSPORT/"bound-r1"
H=lambda b:hashlib.sha256(b).hexdigest()
TICKET_SHA="4b3a7f03bc848116f36e6659c921b009fd14142bd67037c5611ad5cdeb70e043"
denials=[]
def audit(event,args):
    if event.startswith(("socket.","subprocess.")) or event in ("os.system","os.fork","os.exec","os.posix_spawn","sqlite3.connect","ctypes.dlopen","os.kill","os.killpg"):
        denials.append(event);raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event=="open":
        p,mode,flags=args
        writing=(isinstance(mode,str) and any(x in mode for x in "wax+")) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        if writing and not isinstance(p,int) and not Path(p).absolute().is_relative_to(HERE):
            raise RuntimeError("WRITE_OUTSIDE_REVIEW")
sys.dont_write_bytecode=True;sys.addaudithook(audit)
checks=json.loads((HERE/"CLOSURE_CHECKS.json").read_bytes())
for path,row in checks["read_hashes"].items():
    raw=Path(path).read_bytes()
    assert len(raw)==row["bytes"] and H(raw)==row["sha256"],path
delivery=json.loads((TRANSPORT/"delivery-r2/DELIVERY_MANIFEST.json").read_bytes())
indexed={r["path"]:r for r in delivery["files"]}
for path,row in checks["read_hashes"].items():
    relative=str(Path(path).relative_to(TRANSPORT))
    if relative in indexed:
        original=indexed[relative]
        assert row["bytes"]==original["bytes"] and row["sha256"]==original["sha256"]
plan=json.loads((TRANSPORT/"delivery-r2/STAGE_PLAN.json").read_bytes())
ticket=(HERE/"PUBLICATION_REVIEW.json").read_bytes()
assert H(ticket)==TICKET_SHA
with tempfile.TemporaryDirectory(prefix="actual-ticket-readonly-",dir=HERE) as temp:
    pub=Path(temp)/"publication";pub.mkdir()
    for row in plan["files"]:
        raw=Path(row["local_path"]).read_bytes()
        assert len(raw)==row["bytes"] and H(raw)==row["sha256"]
        target=pub/row["path"];target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as out:out.write(raw)
    with (pub/"review/results.json").open("xb") as out:out.write(ticket)
    script=pub/"orchestration/run_publication183.py"
    raw=script.read_bytes()
    assert H(raw)=="7c514d62b1ba3dc00fbf9d3d93084bec0e076f9234062f5bc9dee3aef0436d56"
    module=types.ModuleType("actual183_readonly_receipt_gate");module.__file__=str(script)
    exec(compile(raw,str(script),"exec"),module.__dict__)
    module.reviewed_launch(TICKET_SHA,script.parent,pub)
    assert not (pub/"publication.json").exists() and not (script.parent/"runlogs").exists()
    assert (pub/"review/results.json").read_bytes()==ticket
assert not denials
result={"schema":"real183_composite_receipt_readonly_consumption_v1","success":True,
    "review_sha256":TICKET_SHA,"publisher_review_binding":True,"supervisor_reviewed_launch":True,
    "exact_current_delivery_refs":True,"actual_source19_material_used":True,
    "copied_actual_review_not_synthetic_approval":True,"main_executed":False,
    "launch_intent_created":False,"publication_receipt_created":False,
    "actual_Hub":False,"actual_Windows":False,"Provider":False,"actual_children":0,
    "production_writes":False,"denials":denials}
raw=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
with (HERE/"ACTUAL_COMPOSITE_GATE.json").open("xb") as out:out.write(raw)
print(json.dumps({"success":True,"bytes":len(raw),"sha256":H(raw),"review_sha256":TICKET_SHA}))

