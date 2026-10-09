"""Single bounded readonly Hub capture; writes only this review directory."""
import datetime,hashlib,json,subprocess
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent
OUT=BASE/"review"
ROOT="/opt/quant-fabric"
REMOTE=ROOT+"/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/cost-r4-stage"
PARENT=ROOT+"/04_reports/freqtrade-upgrade-capacity-20261007"
doc=json.loads((BASE/"MATERIALIZATION.json").read_bytes())
names=["NATIVE_STAGE.json","NATIVE_STAGE_EXECUTION.json","PREIMAGE.json","MAIN_EXECUTION_INTENT.json","FIXTURE.json","NATIVE_STAGE_STDOUT.txt","NATIVE_STAGE_STDERR.txt","GROUP_cost-source-namespace-r4.json","GROUP_cost-consumer-entry-r2.json","GROUP_cost-program-seam-r1.json"]
cfg={"remote":REMOTE,"parent":PARENT,"groups":doc["groups"],"names":names}
remote=r"""
import datetime,hashlib,json,os,stat,subprocess
from pathlib import Path
C=CONFIG
root=Path("/opt/quant-fabric"); base=Path(C["remote"]); parent=Path(C["parent"])
def state(s):return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_uid,s.st_gid]
def read(path,limit=524288):
    assert path.resolve(strict=True)==path, "nonphysical"
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        before=os.fstat(fd)
        assert stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=limit
        raw=b""
        while len(raw)<=limit:
            part=os.read(fd,min(65536,limit+1-len(raw)))
            if not part:break
            raw+=part
        after=os.fstat(fd)
        assert len(raw)<=limit and state(before)==state(after)==state(path.stat())
        return raw,{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"state":state(before)}
    finally:os.close(fd)
result={"captured_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"evidence":{},"groups":{},"controls":{},"journals":{}}
for name in C["names"]:
    raw,ident=read(base/name)
    result["evidence"][name]={"identity":ident,"text":raw.decode()}
native=json.loads(result["evidence"]["NATIVE_STAGE.json"]["text"])
for group,pins in C["groups"].items():
    tree=parent/group
    assert tree.resolve(strict=True)==tree and tree.is_dir()
    rows={}; dirs=[]
    for here,subdirs,files in os.walk(tree,followlinks=False):
        for d in subdirs:
            p=Path(here)/d
            assert not p.is_symlink() and p.resolve(strict=True)==p
            dirs.append(p.relative_to(tree).as_posix())
        for name in files:
            p=Path(here)/name; rel=p.relative_to(tree).as_posix()
            assert rel in pins and len(rows)<64
            _,ident=read(p)
            assert ident["sha256"]==pins[rel]
            rows[rel]=ident
    assert set(rows)==set(pins)
    expected_dirs={str(p) for name in pins for p in Path(name).parents if str(p)!="."}
    assert set(dirs)==expected_dirs
    for rel,ident in rows.items():assert read(tree/rel)[1]==ident
    result["groups"][group]=rows
    j=native["receipts"][group]["journal"]
    assert j.startswith(".cost-ns-journal-") and Path(j).name==j
    jp=parent/j
    rec={}
    for n in ("INTENT.json","PREPARED.json","COMMITTED.json"):
        raw,ident=read(jp/n)
        rec[n]={"identity":ident,"document":json.loads(raw)}
    rec["uncertainty_or_retirement_present"]={n:os.path.lexists(jp/n) for n in ("HELD.json","RETIRE_UNKNOWN.json","RETIRE_INTENT.json","RETIRED.json")}
    result["journals"][group]=rec
for name in ("00_root_seed/current_root_package.json","09_configs/research_programs_v1.json","10_scripts/research_program_controller.py"):
    result["controls"][name]=read(root/name)[1]
result["current_boot_id"]=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
for name in ("stage.py","run_native.py","MATERIALIZATION.json","original_r3_installer.py","review/RESULTS.json"):
    result.setdefault("helper_identity",{})[name]=read(base/name)[1]
execdoc=json.loads(result["evidence"]["NATIVE_STAGE_EXECUTION.json"]["text"])
cg=Path(execdoc["actual_cgroup_directory"])
assert str(cg)=="/sys/fs/cgroup/systemd/system.slice/qf-cost-r4-custody-20261009.service"
result["current_cgroup_exists"]=cg.exists()
p=subprocess.run(["/usr/bin/systemctl","show","qf-cost-r4-custody-20261009","--property=LoadState,ActiveState,MainPID,ControlGroup,Result,ExecMainCode,ExecMainStatus"],capture_output=True,text=True,timeout=4)
result["current_unit"]={"returncode":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
result["current_api_interpreter_resolved"]=str((root/"06_services/cloud-hub-api/venv/bin/python").resolve(strict=True))
print(json.dumps(result,ensure_ascii=False))
""".replace("CONFIG",repr(cfg),1)
intent={"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"scope":"ONE_READONLY_CAPTURE_NO_BUSINESS_IMPORTS","remote_program_sha256":hashlib.sha256(remote.encode()).hexdigest(),"ssh_attempts":1}
with (OUT/"NATIVE_CAPTURE_INTENT.json").open("x") as f:json.dump(intent,f,indent=2)
argv=["ssh","-p","443","-o","BatchMode=yes","-o","ConnectTimeout=12","-o","ConnectionAttempts=1","cloud-hub-01","/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -"]
try:
    p=subprocess.run(argv,input=remote.encode(),capture_output=True,timeout=40)
    (OUT/"NATIVE_HUB_READBACK.json").write_bytes(p.stdout)
    (OUT/"NATIVE_HUB_READBACK.stderr").write_bytes(p.stderr)
    result={"exit":p.returncode,"stdout_bytes":len(p.stdout),"stderr_bytes":len(p.stderr),"sha256":hashlib.sha256(p.stdout).hexdigest()}
except subprocess.TimeoutExpired as error:
    result={"timeout":True,"automatic_retry":False}
    (OUT/"NATIVE_HUB_READBACK.partial").write_bytes(error.stdout or b"")
with (OUT/"NATIVE_CAPTURE_RESULT.json").open("x") as f:json.dump(result,f,indent=2)
print(json.dumps(result))

