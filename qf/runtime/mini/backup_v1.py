"""Import-safe one-shot Mini backups; no scheduler, signer or VM lifecycle."""
from pathlib import Path, PurePosixPath
import argparse, base64, contextlib, errno, fcntl, gzip, hashlib, inspect, io, json, os
import plistlib, re, sqlite3, stat, subprocess, sys, tarfile, tempfile, time, uuid, zlib

# Keep the deployed Hub helper and live-writer reserve byte-identical.
HUB_LIMITS = dict(file=16000000, manifest=128000000, data=8000000000,
 files=500000, gzip=10000000000, archive=7000000000)
# Existing local bounds also govern the cold readback of Hub archives.
LIMITS = dict(HUB_LIMITS, data=18000000000, gzip=20000000000, archive=18000000000)
# Mini's research and paper data share one capture/restore envelope.
MINI_LIMITS = dict(LIMITS, data=32_000_000_000, files=680_000, manifest=224_000_000, gzip=35_000_000_000)
MINI_PHASE_TIMEOUT = {"capture":840, "restore":1200, "transfer":90}
MINI_INIT_TIMEOUT = 35
MINI_CAPTURE_TIMEOUT_EXIT = 124
MINI_PHASES = ("capture", "init", "restore", "paper-owners")
MINI_GUEST_PHASES = MINI_PHASES+("transfer",)
MINI_TRANSFER_CHUNK = 16*1048576
MINI_TRANSFER_SECONDS = 1800
MINI_TRANSFER_IDENTITY_TIMEOUT = 15
# Late guest promotion checks may briefly yield to an existing data writer.
MINI_WRITER_YIELD_SECONDS = 15
MINI_WRITER_YIELD_ATTEMPTS = 15
MINI_WRITER_YIELD_PAUSE = 1
SCHEMA = "qf.mini-backup.v1"
ALERT_FORMAL_REPOSITORY = "quant-fabric-labs/quant-fabric"
ALERT_LEGACY_REPOSITORY = "aba415319ming/quant-fabric"
ALERT_STATUS_LABEL = "loop-status"
ENGINE_DIGEST = "sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"
ENGINE_VERSIONS = {
    ENGINE_DIGEST: "2026.10",
    "sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a": "2026.11",
}
SCIENCE_DEPS = 'qf-r159-freqai-deps-py314-arm64'
PAPER_MODEL_SOURCE = '/opt/qf-paper-original'
MANIFEST = "_QF_BACKUP_MANIFEST.json"
JOURNAL = "runtime/records/qfthin_research.jsonl"
UNSIGNED_DIR = "unsigned-research"
UNSIGNED_JOURNAL = UNSIGNED_DIR + "/qfthin_research.jsonl"
FROZEN_PAPER = "papers/native_frozen_rounds"
TRIALS_DIR = "paper-trials"
FORMAL_TARGET = "/qf-paper"
PROJECTION_TARGET = "/qf/model-public"
REGISTERED_TARGET = "/registered-return"
REGISTERED_VOLUME = r"qf-r55-(?:mini-ft11-registered-[0-9a-f]{12}|r124-risk-registered-[0-9a-f]{20})"
PROJECTION_FILE = "model-public/MODEL_PUBLIC_CONFIG.json"
FORMAL_ORIGINALS = ("SOURCE_PIN.json", "rolling/COMPARISON_PREREGISTER.json",
                    "baseline/COMPARISON_PREREGISTER.json", "rolling/QUALIFICATION_INPUTS.json",
                    "rolling/config.json", "baseline/config.json")
FROZEN_TRIALS = TRIALS_DIR + "/native_frozen_rounds"
PROSPECTIVE_PAPER = "papers/prospective_cohorts"
PROSPECTIVE_PUBLIC = ("SOURCE_PIN.json", "rolling/COMPARISON_PREREGISTER.json",
                      "rolling/QUALIFICATION_INPUTS.json", "rolling/MODEL_PUBLIC_CONFIG.json")
PROSPECTIVE_QUALIFICATION_ORIGINALS = ("frozen-paper-fee-original.json", "frozen-risk-original.json",
                                        "records/qfthin_research.jsonl")
RETURN_PAPER_ORIGINALS = ("strategies/FORWARD.json", "SOURCE_PLAN.json", "CANDIDATE.json", "strategies/strategy.py")
RW = ("freeze", "handoff", "inbox", "items", "outbox", "packages", "records", "state", "strategies")
NODE_CMD = ["-I","-B","-X","pycache_prefix=/qf/runtime/tmp/fresh-pycache",
 "/qf/runtime/producer/node_runtime_v1.py","--inside-native-resident","--root","/qf/runtime",
 "--ca-file","/qf/engineering/public/worker-ca.pem"]

class Refusal(RuntimeError):
 def __init__(self, code, unknown=False, diagnostic=None):
  super().__init__(code);self.code,self.unknown,self.diagnostic=code,unknown,diagnostic

def need(ok, code, *, diagnostic=None):
 if not ok: raise Refusal(code, diagnostic=diagnostic)

def sha(raw): return hashlib.sha256(raw).hexdigest()
def wire(v): return (json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)+"\n").encode()
def decode(raw):
 def pairs(rows):
  out={}
  for k,v in rows:
   need(k not in out,"DUPLICATE_JSON_KEY");out[k]=v
  return out
 def invalid(_): raise Refusal("NONFINITE_JSON")
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
def hexval(v,n=64): return type(v)is str and re.fullmatch("[0-9a-f]{%d}"%n,v)is not None
def ident(s): return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,stat.S_IMODE(s.st_mode))

def physical(p):
 p=Path(p);need(p.is_absolute()and p.resolve(strict=True)==p,"PHYSICAL_PATH")
 q=p
 while q!=q.parent:
  need(not q.is_symlink(),"PATH_SYMLINK");q=q.parent
 return p

def read_file(p,limit,protected=True):
 p=physical(p);fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_nlink==1 and 0<=s.st_size<=limit,"REGULAR_BOUND")
  if protected:need(s.st_uid in(0,os.getuid())and not s.st_mode&0o022,"PROTECTED_FILE")
  chunks=[];count=0
  while True:
   b=os.read(fd,min(1048576,limit+1-count))
   if not b:break
   count+=len(b);need(count<=limit,"READ_BOUND");chunks.append(b)
  need(ident(s)==ident(os.fstat(fd))==ident(p.lstat()),"FILE_CHANGED")
  raw=b"".join(chunks);need(len(raw)==s.st_size,"FILE_CHANGED");return raw
 finally:os.close(fd)

class JournalReader:
 """Hash exact journal bytes with bounded reads and cross-block secret checks."""
 def __init__(self,source,size,secret_code):
  self.source,self.size,self.secret_code=source,size,secret_code
  self.count,self.tail,self.hash=0,b"",hashlib.sha256()
 def read(self,size=1048576):
  need(0<=size<=1048576,"JOURNAL_READ_BOUND")
  block=self.source.read(size);self.count+=len(block)
  need(self.count<=self.size,"JOURNAL_SIZE")
  scanned=self.tail+block;marker=b"PRIVATE KEY-----"
  need(marker not in scanned,self.secret_code)
  self.tail=scanned[-(len(marker)-1):];self.hash.update(block);return block
 def pin(self):
  need(self.count==self.size,"JOURNAL_SIZE")
  return dict(bytes=self.count,sha256=self.hash.hexdigest())

@contextlib.contextmanager
def journal_reader(path,limit,*,expected=None):
 path=physical(path);fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
 with os.fdopen(fd,'rb')as source:
  before=os.fstat(source.fileno())
  need(stat.S_ISREG(before.st_mode)and before.st_nlink==1 and 0<=before.st_size<=limit,"REGULAR_BOUND")
  need(expected is None or ident(before)==expected,"SNAPSHOT_CHANGED")
  reader=JournalReader(source,before.st_size,"PRIVATE_KEY_CONTENT")
  yield reader
  reader.pin();need(ident(before)==ident(os.fstat(source.fileno()))==ident(path.lstat()),"FILE_CHANGED")

def consume_journal(reader,out=None):
 while True:
  block=reader.read()
  if not block:break
  if out is not None:out.write(block)
 return reader.pin()

def streamed_data_file(name):
 # Only these two frozen inputs can outgrow the ordinary per-file bound.
 return name in (JOURNAL,UNSIGNED_JOURNAL,
  'runtime/freeze/fine-analysis-sources/coarse/blocks.jsonl',
  'runtime/freeze/fine-analysis-sources/pit/manifest.json') or re.fullmatch(
  r'(?:qf-paper/rolling|papers/(?:prospective_cohorts/[^/]+/rolling|[A-Za-z0-9][A-Za-z0-9_.-]{0,127}))/user_data/models/[^/]+/qf_forward_dd_sources_[0-9a-f]{16}\.json',
  name) is not None

def data_file_pin(path,name,limits):
 if streamed_data_file(name):
  with journal_reader(path,limits['data'])as reader:return consume_journal(reader)
 raw=read_file(path,limits['file'],False);need(b"PRIVATE KEY-----"not in raw,"PRIVATE_KEY_CONTENT")
 return dict(bytes=len(raw),sha256=sha(raw))

@contextlib.contextmanager
def archive_reader(path,hub=False):
 """Borrow a stable private archive without materializing its bytes."""
 path=physical(path);fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
 with os.fdopen(fd,'rb')as f:
  before=os.fstat(f.fileno())
  regular=stat.S_ISREG(before.st_mode)and before.st_nlink==1 and 0<=before.st_size<=LIMITS['archive']
  if hub:
   need(regular and before.st_uid==os.getuid()and stat.S_IMODE(before.st_mode)==0o600,'HUB_ARCHIVE_FILE')
  else:
   need(regular,'REGULAR_BOUND');need(before.st_uid in(0,os.getuid())and not before.st_mode&0o022,'PROTECTED_FILE')
  yield f
  need(ident(before)==ident(os.fstat(f.fileno()))==ident(path.lstat()),'HUB_ARCHIVE_CHANGED'if hub else'FILE_CHANGED')

def archive_pin(path,hub=False):
 with archive_reader(path,hub)as f:
  size=0;h=hashlib.sha256()
  for block in iter(lambda:f.read(1048576),b''):
   size+=len(block);need(size<=LIMITS['archive'],'COMPRESSED_BOUND');h.update(block)
  need(size==os.fstat(f.fileno()).st_size,'HUB_ARCHIVE_CHANGED'if hub else'FILE_CHANGED')
 return dict(bytes=size,sha256=h.hexdigest())

def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)

def exclusive(p,raw,*,mode=0o600,sync_parent=True):
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,"wb")as f:
  os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
 if sync_parent:fsync_dir(Path(p).parent)

def cas(p,raw,expected,*,resume=False):
 p=Path(p)
 def pin():return sha(read_file(p,524288))if p.exists()else None
 need(pin()==expected,"CAS_CHANGED");tmp=p.with_name(p.name+".tmp")
 if resume and os.path.lexists(tmp):
  need(read_file(tmp,524288)==raw,"CAS_PENDING_CHANGED")
 else:exclusive(tmp,raw)
 need(pin()==expected,"CAS_CHANGED");os.replace(tmp,p);fsync_dir(p.parent)

def private_dir(p):
 p=Path(p);need(p.is_absolute(),"ABSOLUTE_BACKUP_DIRECTORY")
 if not p.exists():physical(p.parent);p.mkdir(mode=0o700);fsync_dir(p.parent)
 physical(p);s=p.stat();need(stat.S_ISDIR(s.st_mode)and s.st_uid==os.getuid()
  and stat.S_IMODE(s.st_mode)==0o700,"PRIVATE_BACKUP_DIRECTORY");return p

# Real CPU count of the research VM (Colima profile quant-fabric, 14 CPUs). Was 2 (hard-coded).
RESEARCH_CONTAINER_NANO_CPUS=14_000_000_000

def container_resources(c):
 raw=c.get('guest_env',{}).get('QF_RESEARCH_RESOURCES')
 need(raw is None or type(raw)is str,'NODE_RESOURCE_CONFIG')
 value=dict(memory_bytes=4*1024**3,nano_cpus=RESEARCH_CONTAINER_NANO_CPUS)if raw is None else decode(raw)
 need(type(value)is dict and set(value)=={'memory_bytes','nano_cpus'}
  and type(value['memory_bytes'])is int and 6*1024**2<=value['memory_bytes']<2**63
  and type(value['nano_cpus'])is int and 0<value['nano_cpus']<2**63,'NODE_RESOURCE_CONFIG')
 return value

# The standalone controller and backup are installed as a reviewed pair.
HISTORY_START_MODULE = "e560aa7a354f2d9f2af3e9354806583cb829a3e578961e1553aa513e1a392d8b"

def history_probe(docker,args):
 # Only read-only observations. Losing a reply here cannot create or start a helper.
 code="HISTORY_START_UNCONFIRMED"
 need(args[:2]in (["info","--format"],["ps","-a"],["inspect","--type"]),code)
 try:r=docker.call(args,timeout=MINI_TRANSFER_IDENTITY_TIMEOUT)
 except Refusal as error:
  if error.code!="DOCKER_RESULT_UNKNOWN" or not isinstance(error.__cause__,(subprocess.TimeoutExpired,OSError)):raise
  raise Refusal(code)from error
 need(r.returncode==0 and r.stderr==b"" and type(r.stdout)is bytes,code)
 return r.stdout

def confirm_retirement(docker,slot):
 # Independent verification of the original controller's destruction receipt.
 code="HISTORY_START_UNCONFIRMED"
 proof=slot.get("retirement")
 cid=slot["container_id"];name="qf-native-history-"+slot["running_record_id"][:24]
 need(type(proof)is dict and set(proof)=={"daemon","destroyed_ns","observed_until","sha256"}
  and slot.get("name")==name and hexval(slot.get("start_source"))
  and "completion"not in slot and "start_refusal_sha256"not in slot,code)
 daemon,stamp,until=proof["daemon"],proof["destroyed_ns"],proof["observed_until"]
 started=slot.get("start_intent_ns")
 need(type(daemon)is str and re.fullmatch("[a-zA-Z0-9:_-]{12,128}",daemon)
  and type(started)is type(stamp)is type(until)is int and 0<started<stamp<until*10**9<=time.time_ns(),code)
 record=["destroy",daemon,cid,name,slot["running_record_id"],slot["request_sha256"],
         slot["start_source"],started,stamp,until]
 need(proof["sha256"]==sha(wire(record)),code)
 info=["info","--format","{{.ID}}"]
 def read(args,expected):
  need(history_probe(docker,args)==expected,code)
 read(info,(daemon+"\n").encode("ascii"))
 for key in ("id="+cid,"name=^/"+name+"$"):
  read(["ps","-a","--no-trunc","--filter",key,"--format","{{.ID}}"],b"")
 read(info,(daemon+"\n").encode("ascii"))

def history_busy(docker,slot):
 # A failed empty-slot read contains no claim. Any partial identity is still ambiguous.
 code="HISTORY_START_UNCONFIRMED"
 need(type(slot)is dict,code)
 if not slot or set(slot)=={"observation","reason"}and slot["observation"]=="INSPECT_ORIGINAL_NO_RESTART":
  return False
 phase=slot.get("phase")
 if phase in ("CREATE_INTENT","CREATED","EXIT_PUBLISH_INTENT","EXITED_PUBLISHED"):return False
 need(phase in ("START_INTENT","START_REQUESTED","START_RETIRED")and
  all(hexval(slot.get(k))for k in ("container_id","request_sha256","running_record_id")),code)
 if phase=="START_RETIRED":
  confirm_retirement(docker,slot)
  return False
 cid=slot["container_id"]
 fields=(".Id",".State.Status",".State.Running",".State.Restarting",".State.Dead",
  '(index .Config.Labels "com.quant-fabric.native-history")',
  '(index .Config.Labels "com.quant-fabric.native-history.running")',
  '(index .Config.Labels "com.quant-fabric.native-history.request")')
 returned=slot.get("returned_start_sha256") if phase=="START_INTENT"else None
 if returned is not None:
  need(hexval(returned)and hexval(slot.get("start_source"))and type(slot.get("start_intent_ns"))is int
   and slot["start_intent_ns"]>0 and "completion"not in slot and "retirement"not in slot,code)
  fields+=(".Name",".Created",'(index .Config.Labels "com.quant-fabric.native-history.source")',
   ".State.Pid",".State.StartedAt",".State.FinishedAt",".State.Paused",".State.OOMKilled",".RestartCount",
   ".HostConfig.RestartPolicy.Name",".HostConfig.AutoRemove",'(ne .State.Error "")',".State.ExitCode")
  info=["info","--format","{{.ID}}"]
  daemon=history_probe(docker,info)
  need(re.fullmatch(rb"[A-Za-z0-9:_-]{12,128}\n",daemon),code)
 fmt='['+','.join('{{json '+k+'}}' for k in fields)+']'
 item=decode(history_probe(docker,["inspect","--type","container","--format",fmt,cid]))
 need(type(item)is list and len(item)==len(fields)and item[0]==cid
  and item[2]is(item[1]=="running")and item[3]is False and item[4]is False
  and item[5:8]==["QF_NATIVE_HISTORY_HOST_V1",slot["running_record_id"],slot["request_sha256"]],code)
 if returned is not None and item[1]=="created":
  # A provisional observation is never idle. It must match again under
  # the exclusive lock at the end of this particular protected interval.
  name,created,source,pid,start,finish,paused,oom,restarts,policy,auto,error,exitcode=item[8:]
  zero="0001-01-01T00:00:00Z"
  record=["start",cid,slot["request_sha256"],slot["running_record_id"],slot["start_source"],
          slot["start_intent_ns"],created,1]
  need(slot.get("name")=="qf-native-history-"+slot["running_record_id"][:24]
   and name=="/"+slot["name"]and type(created)is str and source==slot["start_source"]
   and type(pid)is type(restarts)is type(exitcode)is int and pid==restarts==0
   and 0<=exitcode<=255 and start==finish==zero and paused is False and oom is False
   and policy=="no"and auto is False and type(error)is bool and returned==sha(wire(record))
   and history_probe(docker,info)==daemon,code)
  # A returned CLI error may precede a delayed engine response. Both
  # observations must match, including the error flag and the exit code.
  # Never use this interval proof to settle the request or retry start.
  return (daemon,sha(wire(item)))
 if phase=="START_INTENT" and item[1]=="exited":
  need(slot.get("observation")=="EXACT_CHILD_RUNNING",code)
 need(item[1]in("running","exited"),code)
 return item[1]=="running"

def read_history_state(root):
 # An atomic replacement of the custody ledger may race with a read.
 # A changed archive is deliberately not covered by this retry path.
 try:return decode(read_file(root/"runtime-state/HOST_STATE.json",65536))
 except Refusal as exc:
  if exc.code!="FILE_CHANGED":raise
  raise Refusal("HISTORY_START_GATE_CHANGED")from exc

def admit_history(stack,selected,docker,plist):
 # The parent directory spans sibling releases. A moved release invalidates the gate.
 if "_history_release" not in selected:return lambda:None
 path,dev,ino=selected["_history_release"]
 root=physical(path)
 fd=os.open(root.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 stack.callback(os.close,fd)
 def check():
  st=os.fstat(fd);release=physical(root).lstat()
  need(os.path.samestat(st,root.parent.lstat())and(release.st_dev,release.st_ino)==(dev,ino)
   and st.st_uid==release.st_uid==os.getuid()and not(st.st_mode|release.st_mode)&0o022,"HISTORY_START_GATE_CHANGED")
  # Pin the actual loader and module again, including the final pre-publication check.
  latest=selector(plist,allow_stopped=True,capture_gate=True)
  need(all(latest.get(k)==selected.get(k)for k in ("_history_release","config_pin","cid","capture_mode")),
   "HISTORY_START_GATE_CHANGED")
  if selected.get("capture_mode")!="OFFLINE_NO_WRITERS":
   witness=os.open(root/"native_history_host.py",os.O_RDONLY|os.O_NOFOLLOW)
   try:
    try:fcntl.flock(witness,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:pass
    else:raise Refusal("HISTORY_MONITOR_NOT_BOUND")
   finally:os.close(witness)
 check()
 try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:return None
 check()
 current=read_history_state(root)
 need(current.get("container_id")==selected["cid"],"HISTORY_GATE_INSTANCE")
 def identity(slot):
  need(type(slot)is dict,"HISTORY_START_UNCONFIRMED")
  return {k:v for k,v in slot.items()if k not in ("reason","observation")}
 bound={};active=False
 for key,slot in current.items():
  if not re.fullmatch("native_history(?:_[1-9][0-9]*)?",key):continue
  result=history_busy(docker,slot)
  if result is True:active=True
  elif result is not False or slot.get("phase")=="START_RETIRED":
   bound[key]=(identity(slot),result)
 def recheck():
  check()
  if bound:
   latest=read_history_state(root)
   need(latest.get("container_id")==selected["cid"],"HISTORY_GATE_INSTANCE")
   for key,(prior,proof)in bound.items():
    slot=latest.get(key)
    need(identity(slot)==prior and history_busy(docker,slot)==proof,"HISTORY_START_UNCONFIRMED")
   check()
 return None if active else recheck

def selector(plist,allow_stopped=False,*,capture_gate=False):
 raw=read_file(plist,65536);v=plistlib.loads(raw);a=v.get("ProgramArguments",[])
 need(v.get("Label")=="com.quant-fabric.research01"and len(a)==7 and all(type(x)is str for x in a)
  and a[1:3]==["-I","-B"]and a[4:6]==["run","--config-sha256"]and hexval(a[6]),"AGENT_SHAPE")
 need(Path(a[0]).is_absolute(),"HOST_INTERPRETER_PATH");host=physical(a[3])
 c_raw=read_file(host.parent/"RESIDENT_FIXED.json",524288);need(sha(c_raw)==a[6],"CONFIG_PIN");c=decode(c_raw)
 need(c.get("schema_version")==1 and c.get("mode")=="TEST"and c.get("live")is False
  and c.get("label")==v["Label"]and hexval(c.get("source_commit"),40)
  and hexval(c.get("source_manifest_sha256"))and hexval(c.get("host_tool_sha256")),"TEST_SOURCE")
 need(sha(read_file(host,262144))==c["host_tool_sha256"],"HOST_PIN")
 need(Path(c["docker"]).is_absolute(),"DOCKER_PATH")
 adopted_raw=read_file(host.parent/"ADOPTED_CONTAINER.json",65536);adopted=decode(adopted_raw)
 try:state_raw=read_file(host.parent/"runtime-state/HOST_STATE.json",65536)
 except Refusal as exc:
  if exc.code!="FILE_CHANGED"or not capture_gate:raise
  raise Refusal("HISTORY_START_GATE_CHANGED")from exc
 state=decode(state_raw)
 stopped=(re.fullmatch(r"known_container_exit_([1-9][0-9]*)_original_loop_recovery_required",str(state.get("reason","")))
  if allow_stopped and state.get("state")=="BOUNDED_RESTART_PENDING"
  and adopted.get("state")=="PREPARED_NOT_STARTED" else None)
 if (allow_stopped and state.get("state")=="HOLD_INSPECT_NO_RESTART"
   and type(state.get("failures"))is int and state["failures"]==4
   and set(adopted)=={"container_id","creation_commands_sha256"}):
  stopped=re.fullmatch(r"known_container_exit_(1)_original_loop_recovery_required:restart_budget_exhausted",
   str(state.get("reason","")))
 need(hexval(adopted.get("container_id"))and hexval(c.get("creation_commands_sha256"))
  and adopted.get("creation_commands_sha256")==c["creation_commands_sha256"]
  and state.get("container_id")==adopted["container_id"]
  and (state.get("state")in("ATTACH_EXISTING","START_SAME_PREPARED_CONTAINER")or stopped),"ADOPTED_INSTANCE")
 # Never open, return or print host_key_path or arbitrary guest environment values.
 result=dict(cid=adopted["container_id"],docker=c["docker"],name=c["container_name"],
  source=c["source_commit"],manifest=c["source_manifest_sha256"],selector_pin=sha(raw),
  config_pin=sha(c_raw),host_pin=c["host_tool_sha256"],mounts=c["mount_contract"],subpaths=c["mount_subpaths"],
  resources=container_resources(c),research_only=c.get("research_only"),
  source_env={k:c["guest_env"].get(k)for k in("QF_NATIVE_SOURCE_COMMIT","QF_NODE_SOURCE_MANIFEST_SHA256","QF_RESEARCH_RESOURCES")})
 if capture_gate and (c.get("native_history")is not None or c["guest_env"].get("QF_NATIVE_HISTORY_HOST")=="1"):
  policy=c.get("native_history")
  mod=policy.get("module")if type(policy)is dict else None
  need(c["guest_env"].get("QF_NATIVE_HISTORY_HOST")=="1"and type(mod)is dict
   and mod.get("filename")=="native_history_host.py"and mod.get("sha256")==HISTORY_START_MODULE,"HISTORY_START_PAIR")
  module=read_file(host.parent/mod["filename"],65536)
  need(mod.get("bytes")==len(module)and sha(module)==HISTORY_START_MODULE,"HISTORY_START_PAIR")
  st=host.parent.lstat()
  result["_history_release"]=(str(host.parent),st.st_dev,st.st_ino)
 if stopped:result.update(capture_mode="OFFLINE_NO_WRITERS",adopted_pin=sha(adopted_raw),
  host_state_pin=sha(state_raw),exit_code=int(stopped.group(1)))
 return result

def container_contract(s,v):
 need(v.get("Id")==s["cid"]and v.get("Name")=="/"+s["name"]
  and type(v.get("Image"))is str and re.fullmatch("sha256:[0-9a-f]{64}",v["Image"]),"CONTAINER_IDENTITY")
 st,c,h=v["State"],v["Config"],v["HostConfig"]
 offline=s.get("capture_mode")=="OFFLINE_NO_WRITERS"
 if offline:
  need(st.get("Running")is False and st.get("Status")=="exited"and type(st.get("Pid"))is int and st["Pid"]==0
   and type(st.get("ExitCode"))is int and st["ExitCode"]==s["exit_code"]
   and all(st.get(k)is False for k in("Paused","Restarting","Dead")),"STOPPED_INSTANCE")
 else:
  need(st.get("Running")is True and st.get("Status")=="running"and not any(st.get(k)for k in("Paused","Restarting","Dead"))
   and type(st.get("Pid"))is int and st["Pid"]>0,"RUNNING_INSTANCE")
 need(type(st.get("StartedAt"))is str,"INSTANCE_START_TIME")
 need(c.get("User")=="1000:1000"and c.get("Entrypoint")==["/usr/local/bin/python3.14"]
  and c.get("Cmd")==NODE_CMD,"NODE_COMMAND")
 need(h.get("NetworkMode")=="bridge"and h.get("ReadonlyRootfs")is True and h.get("Privileged")is False
  and h.get("CapDrop")==["ALL"]and not h.get("CapAdd")
  and h.get("RestartPolicy")=={"Name":"no","MaximumRetryCount":0}
  and "no-new-privileges"in h.get("SecurityOpt",[])
  and h.get("Memory")==s["resources"]["memory_bytes"] and h.get("NanoCpus")==s["resources"]["nano_cpus"] and h.get("PidsLimit")==128,"NODE_ISOLATION")
 rows=v["Mounts"];mounts={m["Destination"]:[m.get("Name"),m["RW"]]for m in rows}
 rw={"/qf/runtime/"+n for n in RW};ro={"/qf/runtime","/qf/deps","/qf/runtime/config","/qf/engineering"}
 extra=set(s["mounts"])-rw-ro
 trial_target='/'+TRIALS_DIR
 signed_ft11=ENGINE_VERSIONS.get(v['Image'])=='2026.11'
 if signed_ft11:need(s.get('research_only') is False,'PAPER_TRIALS_RESIDENT_MODE')
 need((trial_target in extra)==signed_ft11,'PAPER_TRIALS_MOUNT')
 formal_targets={FORMAL_TARGET,PROJECTION_TARGET}
 formal=bool(formal_targets & extra)
 if formal:need(signed_ft11 and formal_targets<=extra,'FORMAL_PAPER_MOUNTS')
 registered=REGISTERED_TARGET in extra
 if registered:need(signed_ft11,'REGISTERED_RETURN_MOUNT')
 forward=extra-{'/deps',trial_target,REGISTERED_TARGET}-formal_targets
 model_source=PAPER_MODEL_SOURCE in forward
 fixed={'/papers','/opt/qf'}
 nested=forward-fixed-{PAPER_MODEL_SOURCE}
 need(not model_source or nested,"PAPER_MODEL_SOURCE_SCOPE")
 paper_subpaths={}
 if nested:
  need(len(nested)==1 and fixed<=forward,"NAMED_MOUNTS")
  target=next(iter(nested))
  match=re.fullmatch(r'/papers/([A-Za-z0-9][A-Za-z0-9_-]{0,63})',target)
  need(match and match[1] not in {'freqai','native_frozen_rounds','rules','prospective_cohorts'},"NAMED_MOUNTS")
  paper_subpaths[target]=match[1]
 else:
  need(forward in (set(),{'/papers','/opt/qf'}),"NAMED_MOUNTS")
 if model_source:paper_subpaths[PAPER_MODEL_SOURCE]='runtime'
 ro|=extra
 if '/deps'in extra:need(s['mounts']['/deps']==[SCIENCE_DEPS,False]
  and s['mounts']['/deps'][1]is False,'SCIENCE_DEPS_MOUNT')
 need(len(rows)==len(mounts)==len(rw|ro)and mounts==s["mounts"]and set(mounts)==rw|ro
  and all(mounts[n][1]is True for n in rw)and all(mounts[n][1]is False for n in ro)
  and len({mounts[n][0]for n in rw})==1
  and all(type(x[0])is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",x[0])for x in mounts.values()),"NAMED_MOUNTS")
 rows=h["Mounts"];subs={m["Target"]:m.get("VolumeOptions",{}).get("Subpath","")for m in rows}
 expected={"/qf/runtime/"+n:"runtime/"+n for n in RW}
 expected.update({n:paper_subpaths.get(n,"")for n in ro})
 expected["/qf/runtime"]="" if formal else "runtime"
 need(len(rows)==len(expected)and subs==s["subpaths"]==expected,"SUBPATHS")
 for target in paper_subpaths:
  name=mounts[target][0]
  need(all(other==target or mount[0]!=name for other,mount in mounts.items()),"PAPER_MOUNT_ALIAS")
  actual=next(m for m in v['Mounts']if m['Destination']==target)
  declared=next(m for m in rows if m['Target']==target)
  need(actual.get('Type')=='volume' and actual.get('Driver')=='local'
   and declared.get('Type')=='volume' and declared.get('Source')==actual['Name']
   and declared.get('ReadOnly')is True and declared.get('VolumeOptions',{}).get('NoCopy')is True,"PAPER_MOUNT_IDENTITY")
 for target in ([trial_target] if signed_ft11 else []) + (sorted(formal_targets) if formal else []):
  actual=next(m for m in v['Mounts']if m['Destination']==target)
  declared=next(m for m in rows if m['Target']==target)
  name=mounts[target][0]
  need('/papers' in mounts and len(name)>=2
   and all(other==target or link[0]!=name for other,link in mounts.items())
   and actual.get('Type')=='volume' and actual.get('Driver')=='local'
   and declared.get('Type')=='volume' and declared.get('Source')==name
   and declared.get('ReadOnly') is True,'PAPER_TRIALS_MOUNT')
 if formal:
  actual=next(m for m in v['Mounts']if m['Destination']=='/qf/runtime')
  declared=next(m for m in rows if m['Target']=='/qf/runtime')
  need(actual.get('Type')=='volume' and actual.get('Driver')=='local' and declared.get('Type')=='volume'
   and declared.get('ReadOnly') is True and declared.get('Source')==actual['Name'],'FORMAL_CODE_ROOT')
 if registered:
  # The registered FT11 switch and risk refresh both pin their public originals read-only.
  actual=next(m for m in v['Mounts']if m['Destination']==REGISTERED_TARGET)
  declared=next(m for m in rows if m['Target']==REGISTERED_TARGET)
  name=mounts[REGISTERED_TARGET][0]
  need(type(name)is str and re.fullmatch(REGISTERED_VOLUME,name)
   and all(other==REGISTERED_TARGET or link[0]!=name for other,link in mounts.items())
   and actual.get('Type')=='volume' and actual.get('Driver')=='local'
   and declared==dict(Type='volume',Source=name,Target=REGISTERED_TARGET,ReadOnly=True,VolumeOptions={'NoCopy':True}),
   'REGISTERED_RETURN_MOUNT')
 if '/deps'in extra:
  actual=next(m for m in v['Mounts']if m['Destination']=='/deps')
  declared=next(m for m in rows if m['Target']=='/deps')
  expected_science=dict(Type='volume',Source=SCIENCE_DEPS,Target='/deps',ReadOnly=True)
  if 'VolumeOptions' in declared:
   options=declared['VolumeOptions']
   need(type(options)is dict and set(options)=={'NoCopy'} and options['NoCopy'] is True,'SCIENCE_DEPS_MOUNT')
   expected_science['VolumeOptions']={'NoCopy':True}
  need(all(n=='/deps'or m[0]!=SCIENCE_DEPS for n,m in mounts.items())
   and actual.get('Type')=='volume'and actual.get('Driver')=='local'
   and declared.get('ReadOnly')is True and declared==expected_science,'SCIENCE_DEPS_MOUNT')
 env=dict(x.split("=",1)for x in c.get("Env",[]))
 need(all(env.get(k)==v for k,v in s["source_env"].items())
  and env.get("QF_NATIVE_SOURCE_COMMIT")==s["source"]
  and env.get("QF_NODE_SOURCE_MANIFEST_SHA256")==s["manifest"],"SOURCE_ENV")
 result=dict(cid=s["cid"],image=v["Image"],pid=st["Pid"],started=st["StartedAt"],source=s["source"],
  manifest=s["manifest"],selector_pin=s["selector_pin"],config_pin=s["config_pin"],mounts=mounts,subpaths=subs,
  data=mounts["/qf/runtime/state"][0],code=mounts["/qf/runtime"][0],deps=mounts["/qf/deps"][0])
 if offline:result.update({k:s[k]for k in("capture_mode","adopted_pin","host_state_pin","exit_code")})
 return result

def backup_code_mount(instance):
 subpath=instance['subpaths']['/qf/runtime']
 need(subpath in ('','runtime'),'SUBPATHS')
 return 'type=volume,src='+instance['code']+',dst=/code,readonly'+(',volume-subpath='+subpath if subpath else '')

def safe_name(n):
 need(type(n)is str and n and "\\"not in n and not n.startswith("/")
  and all(x not in("","..",".")for x in n.split("/"))and str(PurePosixPath(n))==n,"ARCHIVE_PATH");return n

def verify_source(root,pin,commit,image):
 root=Path(root);raw=read_file(root/"NODE_SOURCE_MANIFEST.json",524288,False);v=decode(raw)
 profile=v.get("engine_profile",{})
 need(sha(raw)==pin and v.get("source_commit")==commit
  and type(v.get("files"))is dict and v["files"],"SOURCE_MANIFEST")
 need(image in ENGINE_VERSIONS and v.get("engine_image")=="freqtradeorg/freqtrade@"+image
  and type(profile)is dict and profile.get("manifest_digest")==image
  and profile.get("platform")=="linux/arm64"and profile.get("version")==ENGINE_VERSIONS[image]
  and profile.get("python")=="3.14.10"and profile.get("executable")=="/usr/local/bin/python3.14"
  and profile.get("uid")==1000 and profile.get("gid")==1000
  and profile.get("home")=="/home/ftuser","OFFICIAL_ARM_ENGINE_MAPPING")
 source_dirs=('producer','runner','dashboard')
 # node_runtime_v1.SOURCE_FILES (932bf2d) installs these at their repository paths;
 # anything else under core/ or tools/ is outside the node source.
 extra={n for n in v['files'] if n.split('/')[0]in('core','tools')}
 need(extra<={'core/producer/development_funnel.py','tools/run_research_block.py','tools/alpha_factory.py',
  'tools/research_batch.py','tools/panel_from_pit.py','tools/vec_panel_screen.py'},'SOURCE_SCOPE')
 source_dirs+=('core','tools')
 if ENGINE_VERSIONS[image]=='2026.11':
  # node_runtime_v1.LOCAL_EXTRAS is shipped with this signed layout; the
  # isolated verifier must not import or execute the source it is checking.
  support={n for n in v['files'] if n.startswith('executor/')}
  need(not support or support=={'executor/__init__.py','executor/account_native_client.py',
   'executor/daily_probe_ctl.py','executor/position_policy.py'},'SOURCE_SCOPE')
  source_dirs+=('executor',)
 for n,p in v["files"].items():
  safe_name(n);need(n.split("/")[0]in source_dirs,"SOURCE_SCOPE")
  b=read_file(root/n,262144,False);mode="100755"if(root/n).stat().st_mode&0o111 else"100644"
  need(len(b)==p["bytes"]and sha(b)==p["sha256"]and mode==p["mode"],"SOURCE_MEMBER")
 actual={str(p.relative_to(root))for d in source_dirs for p in(root/d).rglob("*")
  if p.is_file()or p.is_symlink()}
 need(actual==set(v["files"]),"SOURCE_EXACT_SET")
 # A retained lock file alone does not prove an older rollback producer uses it.
 need("producer/loop.py"in v["files"]and b"\ndef snapshot_writes("in
  read_file(root/"producer/loop.py",262144,False),"SNAPSHOT_PROTOCOL_REQUIRED")
 return dict(source=commit,manifest=pin,members=len(v["files"]))

def paper_model_binding(root,manifest_pin):
 root=Path(root)
 need(os.statvfs(root).f_flag&os.ST_RDONLY,"PAPER_MODEL_SOURCE_WRITABLE")
 raw=read_file(root/"NODE_SOURCE_MANIFEST.json",524288)
 need(sha(raw)==manifest_pin,"PAPER_MODEL_SOURCE_PIN")
 source=decode(raw)
 proof=dict(verify_source(root,manifest_pin,source.get("source_commit"),ENGINE_DIGEST),tag=source.get("source_tag"))
 return paper_model_record(proof)

def paper_model_record(value):
 need(type(value)is dict and set(value)=={'source','manifest','members','tag'}
  and hexval(value["source"],40)and hexval(value["manifest"])
  and type(value["members"])is int and 1<=value["members"]<=128
  and type(value["tag"])is str and re.fullmatch(r'r55-mini-[a-z0-9][a-z0-9.-]{0,90}',value["tag"]),
  "PAPER_MODEL_SOURCE_IDENTITY")
 return value

def frozen_paper_spec(name):
    """The public TEST evidence, excluding live control, config and leases."""
    scope = FROZEN_TRIALS if name.partition('/')[0] == TRIALS_DIR else FROZEN_PAPER
    if name == scope:
        return ("directory", 0, 0, 0o755)
    if not name.startswith(scope + "/"):
        return None
    package, *rest = name[len(scope) + 1:].split("/")
    if not hexval(package):
        return None
    protected_dir = ("directory", 0, 1000, 0o750)
    protected_json = ("file", 0, 1000, 0o440)
    if not rest:
        return protected_dir
    if rest == ["consumer.sqlite3"]:
        return ("database", 0, 1000, 0o640)
    if rest[0] != package:
        return None
    suffix = rest[1:]
    if suffix in ([], ["paper_closed_rounds"], ["paper_closed_rounds", "slots"]):
        return protected_dir
    if suffix == ["state"]:
        return ("directory", 1000, 1000, 0o700)
    if suffix in (["state", "trades.dryrun.sqlite"], ["state", "entry_attempts.sqlite3"]):
        return ("database", 1000, 1000, 0o644)
    if not suffix or suffix[0] != "paper_closed_rounds":
        return None
    if len(suffix) == 2 and suffix[1].endswith(".json") and hexval(suffix[1][:-5]):
        return protected_json
    if len(suffix) >= 3 and suffix[1] == "slots" and hexval(suffix[2]):
        if len(suffix) == 3:
            return protected_dir
        if len(suffix) == 4 and suffix[3].endswith(".json") and hexval(suffix[3][:-5]):
            return protected_json
    return None


def frozen_paper_inventory(root, paths, dirs, ids, databases, namespace="papers"):
    def include(path):
        name = namespace + '/' + str(path.relative_to(root))
        spec = frozen_paper_spec(name)
        if spec is None:
            return False
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        kind, uid, gid, mode = spec
        directory = kind == 'directory'
        need(stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'PAPER_FROZEN_PATH')
        actual = (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode))
        if actual != (uid, gid, mode):
            # The root producer exposes a new file or subtree only after it is sealed.
            if name not in (FROZEN_PAPER, FROZEN_TRIALS) and actual == (0, 0, 0o700 if directory else 0o600):
                return False
            raise Refusal('PAPER_FROZEN_OWNER')
        if directory:
            dirs[name] = mode
        else:
            paths[name] = path
            if kind == 'database':
                databases.add(name)
                ids[name] = (info.st_dev, info.st_ino, mode)
            else:
                ids[name] = ident(info)
        return True

    scope = root / 'native_frozen_rounds'
    if not include(scope):
        return
    for package in sorted(scope.iterdir()):
        if not include(package):
            continue
        include(package / 'consumer.sqlite3')
        run = package / package.name
        if not include(run):
            continue
        state = run / 'state'
        if include(state):
            include(state / 'trades.dryrun.sqlite')
            include(state / 'entry_attempts.sqlite3')
        archive = run / 'paper_closed_rounds'
        if not include(archive):
            continue
        for outcome in sorted(archive.glob('*.json')):
            include(outcome)
        slots = archive / 'slots'
        if not include(slots):
            continue
        for slot in sorted(slots.iterdir()):
            if include(slot):
                for locator in sorted(slot.glob('*.json')):
                    if include(locator):
                        need(include(archive / locator.name), 'PAPER_FROZEN_OUTCOME_MISSING')


def return_paper_member(name):
 parts=PurePosixPath(name).parts
 if len(parts)>=3 and parts[0]=='papers'and re.fullmatch(r'return1h-[0-9a-f]{64}',parts[1]):
  return '/'.join(parts[2:])


def return_paper_parent(reference,plan_raw,candidate_raw,source,mechanism_sha256):
 for raw,pin in ((plan_raw,reference['parent_plan']),(candidate_raw,reference['parent_candidate'])):
  need(len(raw)==pin['bytes']and sha(raw)==pin['sha256'],'PAPER_RETURN_PIN')
 plan,candidate=decode(plan_raw),decode(candidate_raw)
 need(reference['parent_trial_id']==candidate['trial_id']and reference['candidate_id']==candidate['candidate_id']
  and reference['parent_candidate']==plan['generated_candidate'],'PAPER_RETURN_PARENT')
 mechanism=plan['source_files']['producer/historical_return_strategy.py']
 need(mechanism['sha256']==mechanism_sha256 and sha(source[:mechanism['bytes']])==mechanism_sha256,'PAPER_RETURN_PIN')
 need(plan['base_config'].get('dry_run')is True,'PAPER_RETURN_KEYLESS')
 return plan


def return_paper_bundle(group,raws):
 """Verify published unsigned return originals without loading any source."""
 need(set(raws)==set(RETURN_PAPER_ORIGINALS),'PAPER_RETURN_ORIGINAL_SET')
 frozen=decode(raws['strategies/FORWARD.json']);schema=frozen.get('schema')
 need(schema in ('generated_return_forward/v1','generated_return_forward/v2')
  and frozen.get('economic_qualification')=='NOT_GRANTED'
  and frozen.get('counts_as_new_hypothesis')is False,'PAPER_RETURN_SCOPE')
 source=raws['strategies/strategy.py'];mechanism=frozen['mechanism_sha256']
 need(sha(source)==frozen['strategy_sha256'],'PAPER_RETURN_PIN')
 execution=frozen['execution'];pending=[execution]
 if schema=='generated_return_forward/v1':
  plan=return_paper_parent(frozen,raws['SOURCE_PLAN.json'],raws['CANDIDATE.json'],source,mechanism)
  pairs=[frozen['pair']];pending.append(plan['base_config'])
  identity=dict(parent_trial_id=frozen['parent_trial_id'],pair=frozen['pair'])
 else:
  parents=frozen['parent_plans']
  plans,candidates=(decode(raws[n])for n in ('SOURCE_PLAN.json','CANDIDATE.json'))
  need(type(parents)is dict and len(parents)>1 and type(plans)is dict and type(candidates)is dict
   and parents.keys()==plans.keys()==candidates.keys(),'PAPER_RETURN_PARENT')
  pairs=sorted(parents)
  for pair in pairs:
   need(type(plans[pair])is str and type(candidates[pair])is str,'PAPER_RETURN_PARENT')
   plan=return_paper_parent(parents[pair],plans[pair].encode(),candidates[pair].encode(),source,mechanism)
   need(plan['recipe_identity']['pair']==pair,'PAPER_RETURN_PARENT')
   pending.append(plan['base_config'])
  need(execution.get('max_open_trades')==len(pairs),'PAPER_RETURN_SCOPE')
  identity=dict(parent_trial_ids={pair:parents[pair]['parent_trial_id']for pair in pairs})
 need(execution.get('dry_run')is True and execution.get('exchange')==dict(name='binance',pair_whitelist=pairs,
  pair_blacklist=[],skip_pair_validation=False,enable_ws=False),'PAPER_RETURN_KEYLESS')
 # These originals are public inputs. The executable config is deliberately
 # excluded, as are process locks, caches and unrelated paper directories.
 while pending:
  value=pending.pop()
  if type(value)is dict:
   need(not any(str(k).lower()in('key','secret','password','passphrase','apikey','api_key','token',
    'privatekey','private_key','walletaddress','api_server','telegram')and v not in(None,'',[],{})
    for k,v in value.items()),'PAPER_RETURN_KEYLESS')
   pending.extend(value.values())
  elif type(value)is list:pending.extend(value)
 identity.update({k:frozen[k]for k in('settings','forward_start','observation_end','strategy_sha256','execution')})
 canonical=(json.dumps(identity,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
 need(group=='return1h-'+sha(canonical),'PAPER_RETURN_IDENTITY')


def paper_path(name):
 if name==PROJECTION_FILE:return True
 if name.startswith('qf-paper/'):
  member=name.removeprefix('qf-paper/')
  return (member in FORMAL_ORIGINALS+PROSPECTIVE_QUALIFICATION_ORIGINALS+
    ('rolling/trades.dryrun.sqlite','baseline/trades.dryrun.sqlite') or member.startswith('rolling/user_data/models/'))
 if return_paper_member(name)in RETURN_PAPER_ORIGINALS:return True
 spec=frozen_paper_spec(name)
 if name.startswith((FROZEN_PAPER+'/',FROZEN_TRIALS+'/')):return spec is not None and spec[0]!='directory'
 if name.startswith(PROSPECTIVE_PAPER+'/'):
  cohort,_,member=name[len(PROSPECTIVE_PAPER)+1:].partition('/')
  return bool(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,63}',cohort) and (
   member in PROSPECTIVE_PUBLIC+PROSPECTIVE_QUALIFICATION_ORIGINALS+('rolling/trades.dryrun.sqlite','baseline/trades.dryrun.sqlite')
   or member.startswith('rolling/user_data/models/')))
 parts=PurePosixPath(name).parts
 return (len(parts)==4 and parts[:2]==('papers','rules') and parts[2]in('fade','follow')
  and parts[3]=='trades.dryrun.sqlite' or len(parts)>=3 and parts[0]=='papers' and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',parts[1])
  and (len(parts)==3 and parts[2]in('trades.dryrun.sqlite','scorecard.json')
       or len(parts)>4 and parts[2:4]==('user_data','models')))

def prospective_paper_scope(volume,cohort):
 need(type(volume)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',volume)
  and type(cohort)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,63}',cohort),'PAPER_PROSPECTIVE_SCOPE')
 return dict(volume=volume,cohort=cohort)

def paper_trials_identity(value):
 need(type(value)is dict and set(value)=={'Name','Driver','CreatedAt'} and value['Driver']=='local'
  and type(value['Name'])is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{1,127}',value['Name'])
  and type(value['CreatedAt'])is str and value['CreatedAt'],'PAPER_TRIALS_SOURCE')
 return value

def paper_capture_scope(instance,paper_volume,paper_prospective):
 scope=prospective_paper_scope(*paper_prospective)if paper_prospective else None
 if any(path.startswith('/papers/')for path in instance['mounts']):
  need(paper_volume and scope,'PAPER_MOUNT_CAPTURE_SCOPE_REQUIRED')
 if scope:need(paper_volume and scope['volume']!=paper_volume,'PAPER_PROSPECTIVE_SCOPE')
 return scope

def formal_originals(root,projection):
 # Only the registered dry-run configs and their public projection belong to this archive.
 root=Path(root);projection=Path(projection)
 def original(name):return read_file(root/name,524288,False)
 source=decode(original('SOURCE_PIN.json'))
 need(source.get('state')=='REGISTERED_EMPTY_BOOKS' and hexval(source.get('comparison_id'))
  and type(source.get('config_sha256'))is dict and type(source.get('registry_sha256'))is dict,'FORMAL_REGISTRATION')
 public=decode(read_file(projection/'MODEL_PUBLIC_CONFIG.json',524288,False))
 need(type(public)is dict and set(public)=={'freqai','freqaimodel','qf_freqai','strategy','timeframe'},'FORMAL_MODEL_PROJECTION')
 for role in ('rolling','baseline'):
  raw=original(role+'/config.json');cfg=decode(raw)
  registry=original(role+'/COMPARISON_PREREGISTER.json')
  need(sha(registry)==source['registry_sha256'].get(role),'FORMAL_REGISTRATION')
  reg=decode(registry)
  need(reg.get('record_id')==source['comparison_id'] and type(reg.get('account_configs'))is dict,'FORMAL_REGISTRATION')
  accounts=[k for k,v in reg['account_configs'].items() if v==FORMAL_TARGET+'/'+role+'/config.json']
  need(len(accounts)==1 and source['config_sha256'].get(accounts[0])==sha(raw),'FORMAL_CONFIG_BINDING')
  need(type(cfg)is dict and cfg.get('dry_run') is True and cfg.get('force_entry_enable') is False
   and not {'telegram','api_server','webhook','add_config_files'} & cfg.keys()
   and type(cfg.get('exchange'))is dict and cfg['exchange'].get('name') and set(cfg['exchange'])<={'name','pair_whitelist','pair_blacklist','enable_ws'},
   'FORMAL_PUBLIC_CONFIG')
  # Refuse a credential-shaped extension even on a public frozen paper config.
  pending=[cfg]
  while pending:
   obj=pending.pop()
   if isinstance(obj,dict):
    need(not any(re.search(r'(?:^|_)(?:key|secret|token|password|passphrase|credential|private)(?:$|_)',key,re.I)
                 for key in obj),'FORMAL_PUBLIC_CONFIG')
    pending.extend(obj.values())
   elif isinstance(obj,list):pending.extend(obj)
  if role=='rolling':
   need(all(cfg.get(k)==public[k] for k in public if k!='freqai')
    and type(public['freqai']) is dict and type(cfg.get('freqai')) is dict and public['freqai'].get('identifier')
    and public['freqai']['identifier']==cfg['freqai'].get('identifier'),'FORMAL_MODEL_PROJECTION')
   # Freqtrade expands defaults before export; compare against the loaded model's digest.
   digest=sha(json.dumps(public,sort_keys=True,allow_nan=False).encode());exports=0
   for export in (root/'rolling/user_data/models').glob('*/sub-train-*/*_qf_affine_export.json'):
    record=decode(read_file(export,MINI_LIMITS['file'],False))
    claimed=record.pop('export_sha256',None)
    need(record.get('configuration_sha256')==digest and record.get('schema')=='QF_RIDGE_AFFINE_V1'
     and claimed==sha(json.dumps(record,sort_keys=True,allow_nan=False).encode()),'FORMAL_MODEL_EXPORT')
    exports+=1

 qualification=decode(original('rolling/QUALIFICATION_INPUTS.json'))
 need(source.get('fee_original_sha256')==sha(original('frozen-paper-fee-original.json'))
  and qualification.get('risk_original_sha256')==sha(original('frozen-risk-original.json')),'FORMAL_ORIGINAL_BINDING')
 return dict(configuration_sha256=digest,matched_affine_exports=exports)

def paper_inventory(root,cohort=None,empty_mountpoint=None,*,trials=False,projection_root=None):
 """Only model/prediction originals, scorecards and paper databases; no config/keys."""
 root=physical(root);paths,dirs,ids,databases={}, {'papers':0o700}, {},set()
 if trials:
  dirs={TRIALS_DIR:0o700}
  frozen_paper_inventory(root,paths,dirs,ids,databases,TRIALS_DIR)
  need(FROZEN_TRIALS in dirs,'PAPER_TRIALS_BASE_REQUIRED')
  return paths,dirs,ids,databases
 prefix='papers'
 paired=(cohort is not None or projection_root is not None)
 if paired:
  if projection_root is not None:
   need(cohort is None,'FORMAL_PAPER_SCOPE')
   prefix='qf-paper';dirs={prefix:0o700,'model-public':0o700}
   projected=physical(projection_root)/'MODEL_PUBLIC_CONFIG.json'
   st=projected.lstat();need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,'FORMAL_MODEL_PROJECTION')
   paths[PROJECTION_FILE]=projected;ids[PROJECTION_FILE]=ident(st)
  else:
   prospective_paper_scope('local',cohort)
   root=physical(root/cohort)
   prefix=PROSPECTIVE_PAPER+'/'+cohort
   dirs.update({PROSPECTIVE_PAPER:0o700,prefix:0o700})
  groups=[root/'rolling',root/'baseline']
  for member in (FORMAL_ORIGINALS if projection_root is not None else PROSPECTIVE_PUBLIC)+PROSPECTIVE_QUALIFICATION_ORIGINALS:
   path=root/member;name=prefix+'/'+member
   parent=physical(path.parent)
   if parent!=root:dirs[prefix+'/'+str(parent.relative_to(root))]=stat.S_IMODE(parent.lstat().st_mode)
   st=path.lstat()
   need(stat.S_ISREG(st.st_mode)and st.st_nlink==1,'PAPER_PROSPECTIVE_ORIGINAL')
   paths[name]=path;ids[name]=ident(st)
 else:
  if empty_mountpoint is not None:
   marker=root/empty_mountpoint
   if os.path.lexists(marker):
    physical(marker)
    need(marker.is_dir()and not any(marker.iterdir()),'PAPER_COHORT_MOUNTPOINT_OCCUPIED')
  groups=sorted(root.iterdir());rules=root/'rules'
  if os.path.lexists(rules):
   need(not rules.is_symlink()and rules.is_dir(),'PAPER_DIRECTORY')
   for arm in('fade','follow'):
    child=rules/arm
    if os.path.lexists(child):
     need(not child.is_symlink()and child.is_dir(),'PAPER_DIRECTORY');groups.append(child)
 for group in groups:
  if group.name=='native_frozen_rounds'and group.parent==root:continue
  if not group.is_dir()and not paired:continue
  need(group.is_dir()and not group.is_symlink()and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',group.name),'PAPER_DIRECTORY')
  nested=group.parent!=root;db=group/'trades.dryrun.sqlite';models=group/'user_data/models'
  generated=not paired and not nested and re.fullmatch(r'return1h-[0-9a-f]{64}',group.name)is not None
  if generated:
   complete=all(os.path.lexists(group/n)for n in RETURN_PAPER_ORIGINALS)
   # Complete immutable originals survive before first start and after restore,
   # without reconstructing config or creating a DB. Only an unpublished partial
   # directory may wait; config/DB means missing originals are corruption.
   if not complete and not os.path.lexists(group/'config.json')and not os.path.lexists(db):continue
   originals={n:read_file(group/n,MINI_LIMITS['file'],False)for n in RETURN_PAPER_ORIGINALS}
   return_paper_bundle(group.name,originals)
  has_models=group.name=='rolling' if paired else not nested and models.exists()
  if generated:has_models=False
  if not generated and not paired and not nested and not db.exists()and not has_models:continue
  if not generated or os.path.lexists(db):need(not db.is_symlink()and db.is_file(),'PAPER_DATABASE_REQUIRED')
  for parent in(group.parent,group):
   if parent!=root:dirs[prefix+'/'+str(parent.relative_to(root))]=stat.S_IMODE(parent.lstat().st_mode)
  if has_models:
   if paired:physical(group/'user_data')
   dirs[prefix+'/'+str(group.relative_to(root))+'/user_data']=stat.S_IMODE((group/'user_data').lstat().st_mode)
  selected=([group/'strategies',*(group/n for n in RETURN_PAPER_ORIGINALS)]if generated else [])
  if db.exists():selected.append(db)
  if has_models:
   need(models.is_dir()and not models.is_symlink(),'PAPER_MODELS_DIRECTORY')
   selected += [models,*sorted(models.rglob('*'))]
  if not paired and not nested and(group/'scorecard.json').exists():selected.append(group/'scorecard.json')
  for path in selected:
   name=prefix+'/'+str(path.relative_to(root));safe_name(name)
   publication=re.fullmatch(r'(.+)\.[a-z0-9_]{8}\.tmp',name)
   publication_temp=publication is not None and (streamed_data_file(publication[1]) or paper_observation_file(publication[1]))
   # The observer atomically replaces the published JSON with this sibling.
   try:st=path.lstat()
   except FileNotFoundError:
    if publication_temp:continue
    raise
   if publication_temp and stat.S_ISREG(st.st_mode)and st.st_nlink==1:continue
   need(not stat.S_ISLNK(st.st_mode),'DATA_SYMLINK')
   if stat.S_ISDIR(st.st_mode):
    mode=stat.S_IMODE(st.st_mode)
    # The final inventory already verifies descendants and every selected file.
    # A transient directory timestamp is not a change to its restored contents.
    dirs[name]=mode;ids[name]=(st.st_dev,st.st_ino,mode)
    continue
   need(stat.S_ISREG(st.st_mode)and st.st_nlink==1 and paper_path(name),'PAPER_FILE_SCOPE')
   paths[name]=path
   if path==db:databases.add(name);ids[name]=(st.st_dev,st.st_ino,stat.S_IMODE(st.st_mode))
   else:ids[name]=ident(st)
 if not paired:
  frozen_paper_inventory(root,paths,dirs,ids,databases)
  need('papers/freqai/trades.dryrun.sqlite'in databases and any(n.startswith('papers/freqai/user_data/models/')for n in paths),'PAPER_NATIVE_MODELS_REQUIRED')
 else:
  need(any(n.startswith(prefix+'/rolling/user_data/models/')for n in paths),'PAPER_PROSPECTIVE_MODELS_REQUIRED')
 return paths,dirs,ids,databases

def paper_unchanged(before,after,phase,name=None):
 if before==after:return
 if name is None:
  if isinstance(before,set):
   name=min(before^after);before,after=name in before,name in after
  else:
   name=min(k for k in before.keys()|after.keys()if before.get(k)!=after.get(k))
   before,after=before.get(name),after.get(name)
 raise Refusal('PAPER_CHANGED',diagnostic=dict(phase=phase,path=name,before=before,after=after))

def paper_observation_file(name):
 # Prospective arms publish these by atomic replacement and have separately
 # pinned qualification originals. Keep legacy model coverage unchanged.
 return re.fullmatch(r'(?:qf-paper|'+re.escape(PROSPECTIVE_PAPER)+r'/[^/]+)/rolling/user_data/models/[^/]+/'
  r'qf_forward_(?:current|comparison|qualification|dd_sources)_[0-9a-f]{16}\.json',name)is not None

def paper_observation_replaced(before,after):
 return (after is not None and before[0]==after[0] and before[1]!=after[1]
  and before[-1]==after[-1])

def data_bound(total,count,limits,namespace):
 if total>limits['data']or count>limits['files']:
  raise Refusal('DATA_BOUND',diagnostic=dict(namespace=namespace,trigger_total=total,
   trigger_count=count,limits={k:limits[k]for k in('data','files')}))

def cold_frozen_paper_database(path, limit):
    """A closed WAL database can lack both sidecars on a read-only mount."""
    lock = physical(path.with_name('worker.lock'))
    with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as lease:
        info = os.fstat(lease.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_uid == 1000 and info.st_nlink == 1
             and not info.st_mode & 0o022, 'PAPER_FROZEN_WORKER_LOCK')
        try:
            fcntl.flock(lease.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refusal('WAIT_BUSY', diagnostic=dict(stage='frozen_paper_database')) from None
        sidecars = [path.with_name(path.name + suffix) for suffix in ('-wal', '-shm', '-journal')]
        need(not any(os.path.lexists(n) for n in sidecars), 'PAPER_FROZEN_DATABASE_SIDECAR')
        original = read_file(path, limit, False)
        locked = lock.lstat()
        need((info.st_dev, info.st_ino) == (locked.st_dev, locked.st_ino)
             and not any(os.path.lexists(n) for n in sidecars), 'PAPER_FROZEN_DATABASE_CHANGED')
    return original


def closed_paper_wal_snapshot(path, limit):
    """Copy a self-contained paper database left in WAL mode after exit."""
    sidecars = [path.with_name(path.name + suffix) for suffix in ('-wal', '-shm', '-journal')]
    identity = ident(path.lstat())
    need(not any(os.path.lexists(sidecar) for sidecar in sidecars), 'PAPER_DATABASE_SIDECAR')
    data = read_file(path, limit, False)
    need(ident(path.lstat()) == identity and not any(os.path.lexists(sidecar) for sidecar in sidecars),
         'PAPER_DATABASE_CHANGED')
    need(data.startswith(b'SQLite format 3\0') and data[18:20] == b'\x02\x02',
         'PAPER_DATABASE_WAL_HEADER')
    return data


def capture_papers(archive,root,volume,meta,limits,cohort=None,*,empty_mountpoint=None,trials_source=None,formal=None):
 options={'trials':True} if trials_source else {'projection_root':formal[0]} if formal else {}
 paths,dirs,ids,databases=paper_inventory(root,cohort,empty_mountpoint,**options)
 data_bound(meta['logical_bytes'],len(meta['files'])+len(paths),limits,'papers')
 existing_dirs=meta['directories'].keys()&dirs.keys()
 need(existing_dirs<={'papers'}and not meta['files'].keys()&paths.keys(),'PAPER_SCOPE_COLLISION')
 meta['directories'].update(dirs)
 if formal:
  formal_originals(root,formal[0])
  meta['formal_sources']=formal[1]
 elif trials_source:meta['paper_trials_source']=trials_source
 elif cohort is None:meta['paper_volume']=volume
 else:meta['paper_prospective']=prospective_paper_scope(volume,cohort)
 meta.setdefault('paper_databases',{})
 meta['paper_consistency']='PER_DB_SQLITE_BACKUP_AND_STABLE_MODEL_FILES_NOT_GLOBAL_INSTANT'
 rolling_scope='qf-paper/rolling' if formal else 'papers/freqai' if cohort is None else f'{PROSPECTIVE_PAPER}/{cohort}/rolling'
 prediction_name=re.escape(rolling_scope)+r'/user_data/models/[^/]+/historic_predictions\.pkl'
 pairs={name.removesuffix('.pkl')+'.backup.pkl':name for name in paths if re.fullmatch(prediction_name,name)}
 pairs={fallback:primary for fallback,primary in pairs.items() if fallback in paths}
 refreshed=set()
 for name,path in sorted(paths.items()):
  if name in pairs:
   # The inventory can precede this pair by other paper and database reads.
   # Re-anchor both before the first read, and require an identical captured
   # pair for a newly saved generation. The original in-read checks still apply.
   primary=pairs[name];current_pair={member:paths[member].lstat() for member in (name,primary)}
   observed={member:ident(info) for member,info in current_pair.items()}
   if any(ids[member]!=identity for member,identity in observed.items()):
    if all(stat.S_ISREG(info.st_mode) and info.st_nlink==1
           and ids[member][:2]+ids[member][-1:]==observed[member][:2]+observed[member][-1:]
           for member,info in current_pair.items()):
     ids.update(observed);refreshed.add(primary)
  current=path.lstat()
  if paper_observation_file(name) and stat.S_ISREG(current.st_mode) and current.st_nlink==1:
   # Pin one complete generation, even if a new candle published it after inventory.
   observed=ident(current)
   if paper_observation_replaced(ids[name],observed):ids[name]=observed
  mode=stat.S_IMODE(current.st_mode)
  namespace='/'.join(name.split('/')[:2])
  spec=frozen_paper_spec(name)
  uid,gid=spec[1:3]if spec else(1000,1000)
  info=tarfile.TarInfo(name);info.mode,info.uid,info.gid=mode,uid,gid
  if streamed_data_file(name):
   # This report retains original funding pages, so it grows with the observation window.
   paper_unchanged(ids[name],ident(path.lstat()),'file_before_read',name)
   with journal_reader(path,limits['data'])as reader:
    info.size=reader.size
    total=meta['logical_bytes']+reader.size
    data_bound(total,len(meta['files'])+1,limits,namespace)
    archive.addfile(info,reader)
    meta['files'][name]=dict(**reader.pin(),mode=mode)
   paper_unchanged(ids[name],ident(path.lstat()),'file_after_read',name)
   meta['logical_bytes']=total
   continue
  if name in databases:
   # One bounded scratch DB at a time. No source checkpoint, freeze or raw WAL copy.
   with tempfile.TemporaryDirectory(prefix='qf-paper-',dir=Path(tempfile.gettempdir()).resolve())as tmp:
    target=Path(tmp)/'snapshot.sqlite';deadline=time.monotonic()+240
    with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3))as src:
     src.execute('PRAGMA query_only=ON')
     try:
      journal_mode=src.execute('PRAGMA journal_mode').fetchone()[0]
     except sqlite3.OperationalError as error:
      if error.sqlite_errorcode!=sqlite3.SQLITE_CANTOPEN:raise
      if spec and path.name in ('trades.dryrun.sqlite','entry_attempts.sqlite3'):
       target.write_bytes(cold_frozen_paper_database(path,limits['file']))
      elif path.name=='trades.dryrun.sqlite':
       target.write_bytes(closed_paper_wal_snapshot(path,limits['file']))
      else:raise
     else:
      if journal_mode=='wal':
       src.execute('BEGIN')
       src.execute('SELECT count(*) FROM sqlite_schema').fetchone()
      def progress(*_):
       need(time.monotonic()<=deadline,'PAPER_SQLITE_TIMEOUT');need(target.stat().st_size<=limits['file'],'FILE_BOUND')
      with contextlib.closing(sqlite3.connect(target))as dst:
       src.backup(dst,pages=1024,progress=progress,sleep=.05)
    meta['paper_databases'][name]=hub_sql_summary(target,deadline)
    raw=read_file(target,limits['file'],False)
  else:
   paper_unchanged(ids[name],ident(path.lstat()),'file_before_read',name);raw=read_file(path,limits['file'],False)
   paper_unchanged(ids[name],ident(path.lstat()),'file_after_read',name)
  need(b'PRIVATE KEY-----'not in raw and path.suffix.lower()not in('.pem','.key')and path.name not in('.env','auth.json','id_rsa','id_ed25519'),'DATA_SECRET_SCOPE')
  meta['logical_bytes']+=len(raw)
  data_bound(meta['logical_bytes'],len(meta['files'])+1,limits,namespace)
  meta['files'][name]=dict(bytes=len(raw),sha256=sha(raw),mode=mode)
  info.size=len(raw);archive.addfile(info,io.BytesIO(raw))
 _,after_dirs,after_ids,after_db=paper_inventory(root,cohort,empty_mountpoint,**options)
 # One stable read of a published observation is enough. A subsequent atomic
 # refresh does not change it. Missing paths, mode changes and in-place edits
 # still fail the original final inventory check.
 for name in paths:
  if paper_observation_file(name) and paper_observation_replaced(ids[name],after_ids.get(name)):
   after_ids[name]=ids[name]
 # FreqAI writes the prediction pickle in place and then copies it to its
 # recovery file. A later save cannot invalidate an identical pair that this
 # capture already read stably. Keep both files and reject removal, replacement,
 # permission changes, or drift when the captured pair did not agree.
 for fallback,primary in pairs.items():
  pair=(primary,fallback)
  if primary in refreshed:
   paper_unchanged(meta['files'][primary],meta['files'][fallback],'prediction_pair_generation',primary)
  if any(name not in after_ids for name in pair) or meta['files'][primary]!=meta['files'][fallback]:
   continue
  if all(ids[name][:2]+ids[name][-1:]==after_ids[name][:2]+after_ids[name][-1:] for name in pair):
   for name in pair:after_ids[name]=ids[name]
 # New frozen rounds are append-only. They can be included by the next capture.
 # Losing or replacing anything in this capture's initial view still fails.
 paper_unchanged(ids,{n:v for n,v in after_ids.items()if n in ids or frozen_paper_spec(n)is None},'inventory_identity')
 paper_unchanged(dirs,{n:v for n,v in after_dirs.items()if n in dirs or frozen_paper_spec(n)is None},'inventory_directory')
 paper_unchanged(databases,{n for n in after_db if n in databases or frozen_paper_spec(n)is None},'inventory_database')
 for name,mode in dirs.items():
  if name in existing_dirs:continue
  spec=frozen_paper_spec(name)
  uid,gid=spec[1:3]if spec else(1000,1000)
  info=tarfile.TarInfo(name);info.type,info.mode,info.uid,info.gid=tarfile.DIRTYPE,mode,uid,gid;archive.addfile(info)

def rebuildable_observation_file(name):
 # Only this observer's disposable DELETE-mode SQLite cache is omitted. The
 # small JSON observation and all original research/business files stay in scope.
 return name in('runtime/state/native_operational.sqlite3',
                 'runtime/state/native_operational.sqlite3-journal')

def file_snapshot(root,limits):
 files,dirs,ids,total={},{},{},0
 for p in sorted(Path(root).rglob("*")):
  n=str(p.relative_to(root));safe_name(n);s=p.lstat();need(not stat.S_ISLNK(s.st_mode),"DATA_SYMLINK")
  if stat.S_ISDIR(s.st_mode):dirs[n]=stat.S_IMODE(s.st_mode);ids[n]=ident(s);continue
  need(stat.S_ISREG(s.st_mode)and s.st_nlink==1,"DATA_REGULAR")
  if rebuildable_observation_file(n):continue
  ids[n]=ident(s)
  need(n.startswith("runtime/")and p.suffix.lower()not in(".pem",".key")
   and p.name not in(".env","auth.json","id_rsa","id_ed25519"),"DATA_SECRET_SCOPE")
  total+=s.st_size
  namespace='runtime/'+(n.split('/')[1]if n.split('/')[1]in RW else 'other')
  data_bound(total,len(files)+1,limits,namespace)
  # Pin identity before reading any payload. The archive pass hashes the
  # bytes it actually emits while the existing writer fence is held.
  files[n]=dict(bytes=s.st_size,mode=stat.S_IMODE(s.st_mode))
 need(files,"EMPTY_BACKUP");return files,dirs,ids,total

class BoundedWriter:
 def __init__(self,out,limit,progress=None):
  self.out,self.limit,self.total,self.progress=out,limit,0,progress
  if progress is not None:self.write_seconds,self.next_report=0.0,64*1048576
 def write(self,b):
  if self.progress is None:
   self.total+=len(b);need(self.total<=self.limit,"COMPRESSED_BOUND");return self.out.write(b)
  need(self.total+len(b)<=self.limit,"COMPRESSED_BOUND")
  started=time.monotonic();written=self.out.write(b)
  self.write_seconds+=time.monotonic()-started;self.total+=written or 0
  if self.total>=self.next_report:
   self.next_report=(self.total//(64*1048576)+1)*64*1048576
   self.progress(self.total,self.write_seconds)
  return written
 def flush(self):return self.out.flush()

def unsigned_journal_scope(value):
 need(type(value)is dict and set(value)=={'volume','created_at'}
  and type(value['volume'])is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',value['volume'])
  and type(value['created_at'])is str and value['created_at'],'UNSIGNED_JOURNAL_VOLUME_IDENTITY')
 return value

def capture_unsigned_journal(tf,root,scope,meta,limits):
 """Keep the unsigned source separate, using its existing writer fence."""
 unsigned_journal_scope(scope)
 # Queue at the existing gate before paper capture. A running iteration
 # finishes under its fence, then the bounded snapshot gets the journal.
 with snapshot_boundary(Path(root)/'runtime',stage='unsigned_snapshot'):
  with journal_reader(Path(root)/JOURNAL,limits['data'])as reader:
   need(reader.size>0,'UNSIGNED_JOURNAL_EMPTY')
   total=meta['logical_bytes']+reader.size
   data_bound(total,len(meta['files'])+1,limits,UNSIGNED_DIR)
   directory=tarfile.TarInfo(UNSIGNED_DIR)
   directory.type,directory.mode,directory.uid,directory.gid=tarfile.DIRTYPE,0o700,1000,1000
   tf.addfile(directory)
   info=tarfile.TarInfo(UNSIGNED_JOURNAL)
   info.size,info.mode,info.uid,info.gid=reader.size,0o600,1000,1000
   tf.addfile(info,reader)
   meta['files'][UNSIGNED_JOURNAL]=dict(reader.pin(),mode=info.mode)
   meta['directories'][UNSIGNED_DIR]=directory.mode
   meta['logical_bytes']=total
   meta['unsigned_journal_source']=scope

def capture_tree(root,out,limits=None,before_second=None,*,paper_root=None,paper_volume=None,paper_prospective=None,
                 unsigned_journal=None,fenced=False,paper_model_source=None,paper_trials=None,formal_paper=None,
                 compress=True):
 root=Path(root);limits=MINI_LIMITS if limits is None else limits
 meta=dict(schema=SCHEMA,files={},directories={},logical_bytes=0,data_only=True,private_keys_included=False)
 if paper_model_source is not None:meta['paper_model_source']=paper_model_record(paper_model_source)
 stream_options = {'mode': 'w|gz', 'compresslevel': 1} if compress else {'mode': 'w|'}
 stream_limit = limits['archive'] if compress else limits['gzip']
 with tarfile.open(fileobj=BoundedWriter(out,stream_limit),**stream_options)as tf:
  if unsigned_journal is not None:
   source,scope=unsigned_journal
   capture_unsigned_journal(tf,source,scope,meta,limits)
  if formal_paper is not None:
   paper,projection,formal_sources=formal_paper
   need(paper_trials is not None,'FORMAL_PAPER_SCOPE')
   capture_papers(tf,Path(paper),None,meta,limits,formal=(Path(projection),formal_sources))
  if paper_trials is not None:
   source,trial=paper_trials
   paper_trials_identity(trial)
   need(trial['Name']!=paper_volume and (not paper_prospective or trial['Name']!=paper_prospective[1]),'PAPER_TRIALS_SOURCE')
   capture_papers(tf,Path(source),trial['Name'],meta,limits,trials_source=trial)
  if paper_prospective is not None:
   source,volume,cohort=paper_prospective
   need(paper_root is not None and volume!=paper_volume,'PAPER_PROSPECTIVE_SCOPE')
   capture_papers(tf,Path(source),volume,meta,limits,cohort)
  if paper_root is not None:
   mountpoint=paper_prospective[2] if paper_prospective is not None else None
   capture_papers(tf,Path(paper_root),paper_volume,meta,limits,empty_mountpoint=mountpoint)
  # Paper never acquires the research-node gate. The original two fences and
  # quiescence still cover the entire original-node snapshot, unchanged.
  with snapshot_boundary(root/'runtime')if fenced else contextlib.nullcontext():
   if fenced:quiescent(root/'runtime')
   files,dirs,ids,total=file_snapshot(root,limits)
   data_bound(meta['logical_bytes']+total,len(meta['files'])+len(files),limits,'runtime+papers')
   if before_second:before_second()
   meta['directories'].update(dirs);meta['logical_bytes']+=total
   for n,mode in dirs.items():
    info=tarfile.TarInfo(n);info.type,info.mode,info.uid,info.gid=tarfile.DIRTYPE,mode,1000,1000;tf.addfile(info)
   for n,pin in files.items():
    path=root/n;need(ident(path.lstat())==ids[n],'SNAPSHOT_CHANGED')
    info=tarfile.TarInfo(n);info.size,info.mode,info.uid,info.gid=pin['bytes'],pin['mode'],1000,1000
    if streamed_data_file(n):
     with journal_reader(path,limits['data'],expected=ids[n])as reader:
      tf.addfile(info,reader);pin.update(reader.pin())
    else:
     with io.BytesIO()as content:
      with journal_reader(path,limits['file'],expected=ids[n])as reader:
       pin.update(consume_journal(reader,content))
      content.seek(0);tf.addfile(info,content)
   meta['files'].update(files)
   need({str(path.relative_to(root))for path in root.rglob('*')
         if not rebuildable_observation_file(str(path.relative_to(root)))}==set(ids),'SNAPSHOT_SET_CHANGED')
   need(all(ident((root/n).lstat())==v for n,v in ids.items()),'SNAPSHOT_CHANGED')
  raw=wire(meta);need(len(raw)<=limits['manifest'],'MANIFEST_BOUND')
  info=tarfile.TarInfo(MANIFEST);info.size,info.mode,info.uid,info.gid=len(raw),0o600,1000,1000;tf.addfile(info,io.BytesIO(raw))
 return meta

def pax_path_matches(member):
 if not set(member.pax_headers)<= {"path"}:return False
 path=member.pax_headers.get("path",member.name)
 # tarfile strips the one conventional directory suffix from TarInfo.name,
 # while retaining it in the original PAX path. No general normalization.
 return path==member.name or member.isdir()and path==member.name+"/"

def validate_archive(data,limits=None):
 limits=MINI_LIMITS if limits is None else limits;data=io.BytesIO(data)if isinstance(data,bytes)else data
 data.seek(0,os.SEEK_END);need(0<data.tell()<=limits["archive"],"COMPRESSED_BOUND");data.seek(0);size=0
 stream=zlib.decompressobj(16+zlib.MAX_WBITS)
 for chunk in iter(lambda:data.read(65536),b''):
  while chunk:
   b=stream.decompress(chunk,min(1048576,limits["gzip"]-size+1));size+=len(b)
   need(size<=limits["gzip"],"GZIP_BOUND")
   need(not stream.unused_data,"GZIP_TRAILING_MEMBER")
   chunk=stream.unconsumed_tail
 need(stream.eof,"GZIP_TRUNCATED")
 data.seek(0)
 with tarfile.open(fileobj=data,mode="r:gz")as tf:
  members=tf.getmembers();names=[safe_name(m.name)for m in members]
  need(len(names)==len(set(names))and names and names[-1]==MANIFEST,"ARCHIVE_EXACT_SET")
  need(members[-1].isfile()and members[-1].size<=limits["manifest"],"MANIFEST_TYPE_BOUND")
  meta=decode(tf.extractfile(MANIFEST).read(limits["manifest"]+1))
  need(meta.get("schema")==SCHEMA and meta.get("data_only")is True and meta.get("private_keys_included")is False
   and type(meta.get("files"))is dict and type(meta.get("directories"))is dict,"MANIFEST_SCHEMA")
  files,dirs=meta["files"],meta["directories"]
  if 'paper_model_source'in meta:paper_model_record(meta['paper_model_source'])
  need(0<len(files)<=limits["files"]and not files.keys()&dirs.keys()
   and set(names)==files.keys()|dirs.keys()|{MANIFEST},"ARCHIVE_EXACT_SET");total=0
  unsigned_members={n for n in names if n==UNSIGNED_DIR or n.startswith(UNSIGNED_DIR+'/')}
  if 'unsigned_journal_source'in meta:
   unsigned_journal_scope(meta['unsigned_journal_source'])
   need(unsigned_members=={UNSIGNED_DIR,UNSIGNED_JOURNAL} and dirs.get(UNSIGNED_DIR)==0o700
    and UNSIGNED_JOURNAL in files and files[UNSIGNED_JOURNAL]['mode']==0o600
    and files[UNSIGNED_JOURNAL]['bytes']>0,'UNSIGNED_JOURNAL_ARCHIVE_SET')
  else:need(not unsigned_members,'UNSIGNED_JOURNAL_ARCHIVE_SET')
  trials={n for n in files if n.startswith(TRIALS_DIR+'/')}
  trials_members={n for n in names if n==TRIALS_DIR or n.startswith(TRIALS_DIR+'/')}
  if 'paper_trials_source' in meta:
   trial=paper_trials_identity(meta['paper_trials_source'])
   prospective=meta.get('paper_prospective')
   need(prospective is None or type(prospective)is dict,'PAPER_PROSPECTIVE_SCOPE')
   disjoint=(meta.get('paper_volume'),(prospective or {}).get('volume'))
   need(trial['Name'] not in disjoint and dirs.get(TRIALS_DIR)==0o700 and FROZEN_TRIALS in dirs
    and all(n==TRIALS_DIR or frozen_paper_spec(n) is not None for n in trials_members),'PAPER_TRIALS_ARCHIVE_SET')
  else:need(not trials_members,'PAPER_TRIALS_ARCHIVE_SET')
  formal_names={n for n in names if n.split('/',1)[0] in ('qf-paper','model-public')}
  formal_files=formal_names & files.keys()
  formal_sources=meta.get('formal_sources')
  if formal_sources is not None:
   need(type(formal_sources)is dict and set(formal_sources)=={'formal','projection'} and 'paper_trials_source' in meta,'FORMAL_PAPER_SCOPE')
   identities=[paper_trials_identity(v)['Name'] for v in formal_sources.values()]
   others=[meta.get('paper_volume'),(meta.get('paper_prospective') or {}).get('volume'),trial['Name']]
   need(identities[0]!=identities[1] and not set(identities).intersection(others),'FORMAL_PAPER_SCOPE')
   required={'qf-paper/'+n for n in FORMAL_ORIGINALS+PROSPECTIVE_QUALIFICATION_ORIGINALS+('rolling/trades.dryrun.sqlite','baseline/trades.dryrun.sqlite')}
   need(required|{PROJECTION_FILE}<=formal_files and all(paper_path(n) for n in formal_files)
    and any(n.startswith('qf-paper/rolling/user_data/models/') for n in formal_files),'FORMAL_PAPER_ARCHIVE')
   expected_dirs={str(p) for n in formal_files for p in PurePosixPath(n).parents if str(p)!='.'}
   need(expected_dirs<=formal_names & dirs.keys() and all(n in expected_dirs or n.startswith('qf-paper/rolling/user_data/models/') for n in formal_names & dirs.keys()),'FORMAL_PAPER_ARCHIVE')
  else:need(not formal_names,'FORMAL_PAPER_ARCHIVE')
  paper={n for n in files if n.startswith('papers/')}
  return_groups={PurePosixPath(n).parts[1]for n in paper if return_paper_member(n)in RETURN_PAPER_ORIGINALS}
  for group in return_groups:
   prefix='papers/'+group+'/'
   need(all(prefix+n in files for n in RETURN_PAPER_ORIGINALS)
    and prefix+'strategies'in dirs and prefix[:-1]in dirs,'PAPER_RETURN_ORIGINAL_SET')
  return_pending={};return_bytes=0
  for m in members[:-1]:
   if m.name in (FROZEN_PAPER,FROZEN_TRIALS) or m.name.startswith((FROZEN_PAPER+'/',FROZEN_TRIALS+'/')):
    spec=frozen_paper_spec(m.name)
    need(spec is not None and (m.uid,m.gid,m.mode)==spec[1:]
      and (m.name in dirs)==(spec[0]=='directory'),'PAPER_FROZEN_ARCHIVE_OWNER')
    need(str(PurePosixPath(m.name).parent) in dirs,'PAPER_FROZEN_ARCHIVE_PARENT')
   if m.name in dirs:
    need(m.isdir()and m.mode==dirs[m.name]and not m.mode&~0o777,"ARCHIVE_DIRECTORY");continue
   pin=files[m.name]
   streamed=streamed_data_file(m.name)
   need(m.isfile()and not m.islnk()and (m.name.startswith("runtime/")or m.name==UNSIGNED_JOURNAL or paper_path(m.name))and 0<=m.size<=(limits['data']if streamed else limits["file"])
    and m.size==pin["bytes"]and m.mode==pin["mode"]and not m.mode&~0o777,"ARCHIVE_FILE_TYPE_BOUND")
   total+=m.size;need(total<=limits["data"],"ARCHIVE_LOGICAL_BOUND")
   if streamed:
    with tf.extractfile(m)as source:actual=consume_journal(JournalReader(source,m.size,"ARCHIVE_SECRET"))
    need(actual=={k:pin[k]for k in('bytes','sha256')},"ARCHIVE_HASH")
   else:
    b=tf.extractfile(m).read(limits["file"]+1);need(len(b)==m.size and sha(b)==pin["sha256"],"ARCHIVE_HASH")
    need(b"PRIVATE KEY-----"not in b,"ARCHIVE_SECRET")
   p=Path(m.name);need(p.suffix.lower()not in(".pem",".key")
    and p.name not in(".env","auth.json","id_rsa","id_ed25519"),"ARCHIVE_SECRET")
   member=return_paper_member(m.name)
   if member in RETURN_PAPER_ORIGINALS:
    # Use the already hash-verified bytes, never seek back through gzip. Normal
    # captures group these members together; release each complete set at once.
    return_bytes+=len(b);need(return_bytes<=len(RETURN_PAPER_ORIGINALS)*limits['file'],'PAPER_RETURN_CACHE_BOUND')
    group=PurePosixPath(m.name).parts[1]
    originals=return_pending.setdefault(group,{})
    originals[member]=b
    if len(originals)==len(RETURN_PAPER_ORIGINALS):
     return_paper_bundle(group,originals)
     return_bytes-=sum(map(len,originals.values()));del return_pending[group];del originals
  need(not return_pending,'PAPER_RETURN_ORIGINAL_SET')
  prospective_members={n for n in files.keys()|dirs.keys() if n==PROSPECTIVE_PAPER or n.startswith(PROSPECTIVE_PAPER+'/')}
  prospective=meta.get('paper_prospective')
  if prospective is not None:
   need(type(prospective)is dict and set(prospective)=={'volume','cohort'},'PAPER_PROSPECTIVE_SCOPE')
   prospective_paper_scope(**prospective)
   prefix=PROSPECTIVE_PAPER+'/'+prospective['cohort']
   need(prospective['volume']!=meta.get('paper_volume') and PROSPECTIVE_PAPER in dirs
    and prefix in dirs and all(n==PROSPECTIVE_PAPER or n==prefix or n.startswith(prefix+'/') for n in prospective_members)
    and all(prefix+'/'+n in files for n in PROSPECTIVE_PUBLIC+('rolling/trades.dryrun.sqlite','baseline/trades.dryrun.sqlite'))
    and any(n.startswith(prefix+'/rolling/user_data/models/')for n in paper)
    and all(str(PurePosixPath(n).parent) in dirs for n in prospective_members),'PAPER_PROSPECTIVE_SET')
   originals={prefix+'/'+n for n in PROSPECTIVE_QUALIFICATION_ORIGINALS}
   # The first dual-volume release captured no qualification originals.
   # It remains readable as a partial recovery of its archived contents.
   need(not originals&paper or originals<=paper,'PAPER_PROSPECTIVE_QUALIFICATION_SET')
  else:
   need(not prospective_members,'PAPER_PROSPECTIVE_SCOPE')
  if paper:
   need(type(meta.get('paper_volume'))is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',meta['paper_volume']),'PAPER_VOLUME')
   need('papers/freqai/trades.dryrun.sqlite'in meta.get('paper_databases',{})
    and any(n.startswith('papers/freqai/user_data/models/')for n in paper),'PAPER_DATABASE_SET')
  if paper or 'paper_trials_source' in meta:
   need(set(meta.get('paper_databases',{}))=={n for n in paper|trials|formal_files
    if n.endswith('/trades.dryrun.sqlite') or (frozen_paper_spec(n) or (None,))[0]=='database'},'PAPER_DATABASE_SET')
   for n in paper|trials:
    if n.startswith((FROZEN_PAPER+'/',FROZEN_TRIALS+'/')) and '/slots/' in n:
     archive,locator=n.split('/slots/',1)
     need(archive+'/'+PurePosixPath(locator).name in (paper|trials),'PAPER_FROZEN_OUTCOME_MISSING')
  need(total==meta["logical_bytes"],"ARCHIVE_TOTAL")
  end=max(m.offset_data+((m.size+511)//512)*512 for m in members)
  need(not tf.pax_headers and all(pax_path_matches(m)for m in members),"UNDECLARED_TAR_HEADERS")
 # tarfile stops at the first end marker; a second gzip/tar payload must not hide after it.
 data.seek(0)
 with gzip.GzipFile(fileobj=data)as stream:
  stream.seek(end);padding=0
  while True:
   block=stream.read(1048576)
   if not block:break
   need(not any(block),"ARCHIVE_TRAILING_PAYLOAD");padding+=len(block)
  need(padding>=1024 and padding%512==0,"ARCHIVE_END_PADDING")
 return meta

def core_modules(code="/code",deps="/deps"):
 sys.path[:0]=[code,code+"/producer",code+"/runner",deps+"/site","/freqtrade","/home/ftuser/.local/lib/python3.14/site-packages"]
 import supply_core
 import consume_feedback
 return supply_core,consume_feedback

def quiescent(root):
 S,_=core_modules();s=S.load(Path(root)/"state/continuation.json")
 need(not any(j.get("status")in("STARTING","RESEARCHING","RECONCILE_REQUIRED")for j in s["supply"]["jobs"]),"WAIT_BUSY",
      diagnostic=dict(stage='resident_quiescence',condition='research_jobs'))
 need(s.get("input_update",{}).get("state")not in("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"),"WAIT_BUSY",
      diagnostic=dict(stage='resident_quiescence',condition='input_update'))
 progress=s.get("native_test",{}).get("bo2_preheat")
 need(progress is None or type(progress)is dict and progress.get("state")not in("DECLARED","UNKNOWN"),"WAIT_BUSY",
      diagnostic=dict(stage='resident_quiescence',condition='bo2_preheat'))

@contextlib.contextmanager
def snapshot_boundary(root,timeout=240,*,stage='resident_snapshot'):
 """Only capture at a boundary shared by both existing native write cycles."""
 with contextlib.ExitStack()as files:
  deadline=time.monotonic()+timeout
  for name in(".core-snapshot-gate.lock",".core-snapshot.lock"):
   path=Path(root)/"state"/name
   try:fd=os.open(physical(path),os.O_RDONLY|os.O_NOFOLLOW)
   except FileNotFoundError:raise Refusal("WAIT_DEPENDENCY")from None
   files.callback(os.close,fd);s=os.fstat(fd)
   need(stat.S_ISREG(s.st_mode)and s.st_nlink==1 and s.st_uid==os.getuid(),"SNAPSHOT_FENCE_OWNER")
   while True:
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
    except BlockingIOError:
     need(time.monotonic()<deadline,"WAIT_BUSY",diagnostic=dict(stage=stage,fence=name))
     time.sleep(.1)
   need((s.st_dev,s.st_ino)==(path.stat().st_dev,path.stat().st_ino),"SNAPSHOT_FENCE_CHANGED")
  yield

def capture_consistent(root,out,*,paper_root=None,paper_volume=None,paper_prospective=None,unsigned_journal=None,
                       paper_model_source=None,paper_trials=None,formal_paper=None):
 return capture_tree(root,out,paper_root=paper_root,paper_volume=paper_volume,paper_prospective=paper_prospective,
                     unsigned_journal=unsigned_journal,fenced=True,paper_model_source=paper_model_source,paper_trials=paper_trials,formal_paper=formal_paper)

def journal_summary(path):
 h=hashlib.sha256();rows=0;last=b"";size=0
 with Path(path).open("rb")as f:
  for block in iter(lambda:f.read(1048576),b""):
   h.update(block);rows+=block.count(b"\n");size+=len(block);last=block[-1:]
 return dict(rows=rows+bool(size and last!=b"\n"),sha256=h.hexdigest())

def logical_summary(root,meta,modules=None):
 S,F=core_modules()if modules is None else modules;root=Path(root)
 raw=read_file(root/"state/continuation.json",524288,False);control=decode(raw);s=S.load(root/"state/continuation.json")
 jobs=s["supply"]["jobs"];store=S._job_store();pointer=control["supply"].get("closed_jobs_v1")
 count=pointer["total_count"]if pointer else len(control["supply"]["jobs"])
 pin=pointer["full_jobs_sha256"]if pointer else store._jobs_hash(control["supply"]["jobs"])
 need(len(jobs)==count and store._jobs_hash(jobs)==pin,"LOGICAL_JOBS_CHANGED")
 c=F.transport_cursor(root);fp=root/"state/feedback_consumed.json";fb=decode(read_file(fp,524288,False))if fp.exists()else{}
 metadata=fb.get("metadata",{})if fb.get("feedback_layout")=="QF_FEEDBACK_RECORDS_V1"else fb
 expected=metadata.get("transport",{}).get("signed_cursor_v1",dict(schema_version=1,actor="research-01",
  handled_cursor=0,fetch_cursor=0,remote_ack_cursor=0,pending_ack=None))
 need(c==expected,"NORMAL_CURSOR_CHANGED")
 journal=journal_summary(root/"records/qfthin_research.jsonl");rows=[]
 for n in sorted(meta["files"]):
  if n.startswith("runtime/outbox/")and n.endswith(".result-queued"):
   row=decode(read_file(root.parent/n,LIMITS["file"],False));need(type(row)is dict,"RESULT_RECORD")
   rows.append([n,row.get("item"),row.get("result_sha256"),meta["files"][n]["sha256"]])
 return dict(jobs=len(jobs),jobs_sha256=pin,journal_rows=journal["rows"],journal_sha256=journal["sha256"],
  results=len(rows),results_sha256=sha(wire(rows)),cursor=c)

def restore_tree(data,dest,limits=None,modules=None):
 limits=MINI_LIMITS if limits is None else limits;meta=validate_archive(data,limits);dest=Path(dest)
 need(dest.is_dir()and not list(dest.iterdir()),"EMPTY_ISOLATED_RESTORE")
 data=io.BytesIO(data)if isinstance(data,bytes)else data;data.seek(0)
 with tarfile.open(fileobj=data,mode="r:gz")as tf:
  # The preceding validation already checked the complete member list and tail.
  # Extract in archive order so gzip does not scan and rewind before writing.
  for m in tf:
   if m.name==MANIFEST:break
   p=dest/m.name
   if m.isdir():p.mkdir(parents=True,exist_ok=True);continue
   # Flush each file with its final mode once. The loop below flushes every
   # directory before verification; a crash before that cannot promote a backup.
   p.parent.mkdir(parents=True,exist_ok=True)
   if streamed_data_file(m.name):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as out,tf.extractfile(m)as source:
     os.fchmod(out.fileno(),m.mode)
     actual=consume_journal(JournalReader(source,m.size,"ARCHIVE_SECRET"),out)
     need(actual=={k:meta['files'][m.name][k]for k in('bytes','sha256')},"RESTORE_HASH")
     out.flush();os.fsync(out.fileno())
   else:exclusive(p,tf.extractfile(m).read(limits["file"]+1),mode=m.mode,sync_parent=False)
  for n,mode in sorted(meta["directories"].items(),reverse=True):os.chmod(dest/n,mode);fsync_dir(dest/n)
 for n,pin in meta["files"].items():
  need(data_file_pin(dest/n,n,limits)=={k:pin[k]for k in('bytes','sha256')}
   and stat.S_IMODE((dest/n).stat().st_mode)==pin["mode"],"RESTORE_HASH")
 fsync_dir(dest);proof=logical_summary(dest/"runtime",meta,modules)
 for n,pin in meta["files"].items():need(data_file_pin(dest/n,n,limits)['sha256']==pin["sha256"],"READER_CHANGED_ORIGINAL")
 actual={str(p.relative_to(dest))for p in dest.rglob("*")}
 expected=set(meta["files"])|set(meta["directories"])
 need(actual-expected <= {"runtime/state/.core-feedback.lock"},"READER_CREATED_UNEXPECTED_FILE")
 paper={}
 if meta.get('paper_volume') or 'paper_trials_source' in meta:
  tables={n:hub_sql_summary(dest/n,time.monotonic()+240)for n in meta['paper_databases']}
  need(tables==meta['paper_databases'],'PAPER_RESTORE_TABLES')
  paper['paper_databases']=tables
  if 'paper_volume' in meta:
   paper.update(paper_volume=meta['paper_volume'],paper_files=sum(n.startswith('papers/')for n in meta['files']))
  if 'paper_trials_source' in meta:
   paper['paper_trials_source']=meta['paper_trials_source']
  if 'formal_sources' in meta:
   paper['formal_model_projection']=formal_originals(dest/'qf-paper',dest/'model-public')
   paper['formal_sources']=meta['formal_sources']
   paper['formal_projection_sha256']=meta['files'][PROJECTION_FILE]['sha256']
  if 'paper_prospective'in meta:
   paper['paper_prospective']=meta['paper_prospective']
   prefix=PROSPECTIVE_PAPER+'/'+meta['paper_prospective']['cohort']+'/'
   paper['paper_qualification_originals']=all(prefix+n in meta['files']for n in PROSPECTIVE_QUALIFICATION_ORIGINALS)
 if 'unsigned_journal_source'in meta:
  journal=journal_summary(dest/UNSIGNED_JOURNAL)
  need(journal['sha256']==meta['files'][UNSIGNED_JOURNAL]['sha256'],'UNSIGNED_JOURNAL_RESTORE_HASH')
  proof['unsigned_journal']=dict(source=meta['unsigned_journal_source'],**journal)
 if 'paper_model_source'in meta:proof['paper_model_source']=meta['paper_model_source']
 return dict(state="RESTORE_VERIFIED",files=len(meta["files"]),logical_bytes=meta["logical_bytes"],**proof,**paper)

def restore_stream(source,dest,limits=None,modules=None):
 """Spool only in the existing isolated volume; never retain a second archive."""
 limits=MINI_LIMITS if limits is None else limits;block=source.read(1048576)
 need(bool(block),'COMPRESSED_BOUND');dest=Path(dest)
 need(dest.is_dir()and not list(dest.iterdir()),'EMPTY_ISOLATED_RESTORE')
 space=os.statvfs(dest)
 need(space.f_bavail*space.f_frsize>=limits['archive']+limits['data']+limits['manifest'],'VM_SPACE_OR_INIT_FAILED')
 with tempfile.TemporaryFile(dir=dest)as archive:
  size=0
  while block:
   size+=len(block);need(size<=limits['archive'],'COMPRESSED_BOUND');archive.write(block)
   block=source.read(1048576)
  archive.flush();archive.seek(0)
  return restore_tree(archive,dest,limits,modules)


def guest_archive_pin(path):
 with archive_reader(path) as original:
  identity=list(ident(os.fstat(original.fileno())))
  pin=archive_pin(path)
  need(pin["bytes"]==identity[2] and 0<pin["bytes"]<=MINI_LIMITS["archive"],"GUEST_ARCHIVE_BOUND")
  return dict(pin,identity=identity)

def capture_guest_archive(root,path,**sources):
 need(not list(path.parent.iterdir()),"EMPTY_GUEST_STAGE")
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,"wb") as out:
  space = os.statvfs(path.parent)
  # Keep the existing capture/restore allowance available while the raw
  # intermediate exists. Low space keeps the direct streaming path.
  stage_capacity = sum(MINI_LIMITS[name] for name in ('archive','data','manifest','gzip'))
  if space.f_bavail * space.f_frsize >= stage_capacity:
   # Stage the same validated tar on the private backup volume. Commit the
   # gzip only after capture_tree has released both research fences.
   with tempfile.TemporaryFile(dir=path.parent) as spool:
    capture_tree(root,spool,fenced=True,compress=False,**sources)
    spool.seek(0)
    bounded = BoundedWriter(out,MINI_LIMITS['archive'])
    with gzip.GzipFile(fileobj=bounded,mode='wb',compresslevel=1,mtime=0) as archive:
     for block in iter(lambda: spool.read(1048576), b''):
      archive.write(block)
  else:
   capture_consistent(root,out,**sources)
  out.flush();os.fchmod(out.fileno(),0o400);os.fsync(out.fileno())
 fsync_dir(path.parent)
 return guest_archive_pin(path)

def restore_guest_archive(path,expected,dest):
 need(guest_archive_pin(path)==expected,"GUEST_ARCHIVE_CHANGED")
 dest.mkdir(mode=0o700)
 with archive_reader(path) as original:
  need(list(ident(os.fstat(original.fileno())))==expected["identity"],"GUEST_ARCHIVE_CHANGED")
  proof=restore_tree(original,dest)
 fsync_dir(dest.parent)
 return proof

def guest_archive_range(path,expected,offset,out):
 need(type(offset)is int and 0<=offset<expected["bytes"],"GUEST_TRANSFER_OFFSET")
 with archive_reader(path) as original:
  need(list(ident(os.fstat(original.fileno())))==expected["identity"],"GUEST_ARCHIVE_CHANGED")
  original.seek(offset)
  remaining=min(MINI_TRANSFER_CHUNK,expected["bytes"]-offset)
  while remaining:
   block=original.read(min(1048576,remaining));need(block,"GUEST_TRANSFER_SHORT")
   need(out.write(block)==len(block),"GUEST_TRANSFER_SHORT")
   remaining-=len(block)
  out.flush()

def restore_frozen_paper_owners(dest):
    """Restore the fixed Linux ownership only in the disposable restore volume."""
    dest = Path(dest)
    scopes = [physical(dest/n) for n in (FROZEN_PAPER,FROZEN_TRIALS) if os.path.lexists(dest/n)]
    need(scopes,'PAPER_FROZEN_RESTORE_PATH')
    count = 0
    for path in sorted((p for scope in scopes for p in (scope,*scope.rglob('*'))), reverse=True):
        spec = frozen_paper_spec(str(path.relative_to(dest)))
        need(spec is not None, 'PAPER_FROZEN_RESTORE_PATH')
        kind, uid, gid, mode = spec
        st = path.lstat()
        need(stat.S_ISDIR(st.st_mode) if kind == 'directory' else
             stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'PAPER_FROZEN_RESTORE_TYPE')
        need(stat.S_IMODE(st.st_mode) == mode, 'PAPER_FROZEN_RESTORE_MODE')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if (st.st_uid, st.st_gid) != (uid, gid):
                os.fchown(fd, uid, gid)
                os.fsync(fd)
            st = os.fstat(fd)
            need((st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) == (uid, gid, mode),
                 'PAPER_FROZEN_RESTORE_OWNER')
        finally:
            os.close(fd)
        count += 1
    return count


HELPER_FUNCTIONS=(Refusal,need,sha,wire,decode,hexval,ident,physical,read_file,JournalReader,journal_reader,consume_journal,
  streamed_data_file,data_file_pin,archive_reader,archive_pin,fsync_dir,exclusive,safe_name,
  verify_source,paper_model_binding,paper_model_record,frozen_paper_spec,frozen_paper_inventory,paper_trials_identity,formal_originals,return_paper_member,return_paper_parent,return_paper_bundle,paper_path,prospective_paper_scope,paper_observation_file,paper_observation_replaced,paper_inventory,paper_unchanged,data_bound,
  cold_frozen_paper_database,closed_paper_wal_snapshot,capture_papers,rebuildable_observation_file,file_snapshot,BoundedWriter,
  unsigned_journal_scope,capture_unsigned_journal,capture_tree,pax_path_matches,validate_archive,core_modules,quiescent,
  snapshot_boundary,capture_consistent,journal_summary,logical_summary,restore_tree,restore_stream,restore_frozen_paper_owners,
  guest_archive_pin,capture_guest_archive,restore_guest_archive,guest_archive_range)

def helper_source(action,expected=None,paper_volume=None,paper_prospective=None,unsigned_journal_source=None,
                  model_source_root=None,model_source_manifest=None,guest_pin=None,transfer=None,staged=False,paper_trials=None,formal_sources=None):
 text=("from pathlib import Path,PurePosixPath\nimport os,sys,stat,json,re,hashlib,io,tarfile,gzip,zlib,contextlib,fcntl,time,sqlite3,tempfile\n"
  +"MINI_LIMITS=LIMITS="+repr(MINI_LIMITS)+"\nRW="+repr(RW)+"\nMANIFEST="+repr(MANIFEST)+"\nJOURNAL="+repr(JOURNAL)+"\nSCHEMA="+repr(SCHEMA)
  +"\nENGINE_DIGEST="+repr(ENGINE_DIGEST)+"\nENGINE_VERSIONS="+repr(ENGINE_VERSIONS)+"\nUNSIGNED_DIR="+repr(UNSIGNED_DIR)+"\nUNSIGNED_JOURNAL="+repr(UNSIGNED_JOURNAL)+"\n"
  +"FORMAL_TARGET="+repr(FORMAL_TARGET)+"\nFORMAL_ORIGINALS="+repr(FORMAL_ORIGINALS)+"\nPROJECTION_FILE="+repr(PROJECTION_FILE)+"\n"
  +"FROZEN_PAPER="+repr(FROZEN_PAPER)+"\nTRIALS_DIR="+repr(TRIALS_DIR)+"\nFROZEN_TRIALS="+repr(FROZEN_TRIALS)+"\n"
  +"PROSPECTIVE_PAPER="+repr(PROSPECTIVE_PAPER)+"\nPROSPECTIVE_PUBLIC="+repr(PROSPECTIVE_PUBLIC)+"\n"
  +"PROSPECTIVE_QUALIFICATION_ORIGINALS="+repr(PROSPECTIVE_QUALIFICATION_ORIGINALS)+"\n"
  +"RETURN_PAPER_ORIGINALS="+repr(RETURN_PAPER_ORIGINALS)+"\n"
  +"MINI_TRANSFER_CHUNK="+repr(MINI_TRANSFER_CHUNK)+"\n"
  +"\n\n".join(inspect.getsource(f)for f in (*HELPER_FUNCTIONS,hub_sql_summary)))
 if action=="source":tail="proof=verify_source(Path('/qf/runtime'),*%r)"%(expected,)
 elif action=="capture":
  tail=("proof=capture_guest_archive(Path('/backup'),Path('/restore/archive.tar.gz')" if staged
        else "capture_consistent(Path('/backup'),sys.stdout.buffer")
  if paper_volume:tail+=",paper_root=Path('/paper-source'),paper_volume="+repr(paper_volume)
  if formal_sources:tail+=",formal_paper="+repr(('/qf-paper','/model-public',formal_sources))
  if paper_trials:tail+=",paper_trials="+repr(('/paper-trials',paper_trials))
  if paper_prospective:tail+=",paper_prospective="+repr(('/paper-prospective',*paper_prospective))
  if unsigned_journal_source:tail+=",unsigned_journal="+repr(('/unsigned-source',unsigned_journal_source))
  if model_source_root is not None:tail+=",paper_model_source=model_source"
  tail+=")"
 elif action=="paper-owners":
  tail="print(json.dumps(restore_frozen_paper_owners(Path(%r))))"%("/restore/restored"if staged else"/restore")
 elif action=="transfer":
  need(staged and guest_pin is not None and transfer is not None,"GUEST_TRANSFER_SCOPE")
  tail="guest_archive_range(Path('/restore/archive.tar.gz'),%r,%r,sys.stdout.buffer)"%(guest_pin,transfer)
 else:
  need(action=="restore","HELPER_ACTION")
  tail=("proof=restore_guest_archive(Path('/restore/archive.tar.gz'),%r,Path('/restore/restored'))"%guest_pin if staged
        else "proof=restore_stream(sys.stdin.buffer,Path('/restore'))")
 if model_source_root is not None:
  need(hexval(model_source_manifest),"PAPER_MODEL_SOURCE_PIN")
  probe="paper_model_binding(Path(%r),%r)"%(model_source_root,model_source_manifest)
  tail="model_source="+probe+";"+tail+";need(model_source=="+probe+",'PAPER_MODEL_SOURCE_CHANGED')"
  if action=="source":tail+=";proof['paper_model_source']=model_source"
  if action=="restore":tail+=";need(proof.get('paper_model_source')==model_source,'PAPER_MODEL_SOURCE_RESTORE')"
 elif action=="restore":
  tail+=";need('paper_model_source' not in proof,'PAPER_MODEL_SOURCE_RESTORE_SCOPE')"
 if action in("source","restore")or(staged and action=="capture"):tail+=";print(json.dumps(proof,sort_keys=True))"
 if action in("capture","restore")and expected is not None:
  # A stopped resident cannot exec the source probe. Keep it inside the same
  # read-only capture/restore helpers, before Core imports and after their work.
  probe="verify_source(Path('/code'),*%r)"%(expected,)
  tail=probe+";"+tail+";"+probe
 deadline_cleanup=""
 if action in("capture","transfer"):
  # A timed-out Docker client can leave its container holding both fences.
  # Exit inside the helper, including during a blocked write. Flushing a
  # partial archive in the signal handler could wait on the same broken pipe.
  text+=("\nimport signal\n"
         f"signal.signal(signal.SIGALRM,lambda *_:os._exit({MINI_CAPTURE_TIMEOUT_EXIT}))\n"
         f"signal.setitimer(signal.ITIMER_REAL,{MINI_PHASE_TIMEOUT[action]-15!r})\n")
  tail+=";sys.stdout.buffer.flush()"
  deadline_cleanup="finally:\n signal.setitimer(signal.ITIMER_REAL,0)\n"
 return text+"\ntry:\n "+tail+"\nexcept Exception as e:\n if getattr(e,'code',None)in('PAPER_CHANGED','DATA_BOUND','WAIT_BUSY') and isinstance(e.diagnostic,dict):print(json.dumps(e.diagnostic,sort_keys=True),file=sys.stderr)\n print(getattr(e,'code','HELPER_REFUSED'),file=sys.stderr);raise SystemExit(2)\n"+deadline_cleanup

def stderr_diagnostic(raw,returncode,partial=False,exception=None):
 raw=raw or b""
 if type(raw)is str:raw=raw.encode("utf-8",errors="replace")
 value=dict(raw=raw[:65536],returncode=returncode,partial=partial,truncated=len(raw)>65536,
  observed_bytes=len(raw),observed_sha256=sha(raw),exception_type=exception)
 # Preserve one complete bounded terminal event separately from verbose progress.
 # The original prefix and its honest truncation/full-stream pins remain intact.
 end=len(raw)-int(raw.endswith(b'\n'));start=raw.rfind(b'\n',max(0,end-4097),end)
 if end-start-1<=4096 and(start>=0 or end<=4096):
  terminal=raw[start+1:end]
  try:
   event=decode(terminal)
   if(type(event)is dict and event.get('error_class')=='Refusal'
    and type(event.get('code'))is str and re.fullmatch('[A-Z][A-Z0-9_]{0,95}',event['code'])
    and type(event.get('frames'))is list):
    value['terminal_refusal']=dict(bytes=len(terminal),sha256=sha(terminal),raw_b64=base64.b64encode(terminal).decode())
  except(Refusal,ValueError,TypeError):pass
 return value

def phase_stderr(directory,run,phase,diagnostic):
 need(hexval(run,32)and phase in MINI_GUEST_PHASES,"DIAGNOSTIC_SLOT_SCOPE")
 raw=diagnostic["raw"];need(type(raw)is bytes and len(raw)<=65536,"DIAGNOSTIC_BOUND")
 path=directory/(phase+".stderr.raw");meta=directory/(phase+".stderr.json")
 cas(path,raw,sha(read_file(path,65536))if path.exists()else None)
 value={k:v for k,v in diagnostic.items()if k!="raw"}
 value.update(run_id=run,phase=phase,bytes=len(raw),sha256=sha(raw),at_epoch=time.time())
 cas(meta,wire(value),sha(read_file(meta,65536))if meta.exists()else None)

class Docker:
 def __init__(self,selected,runner=None,phase_sink=None,model_source_manifest=None):
  self.prefix=[selected["docker"],"--context","colima-quant-fabric"];self.runner=subprocess.run if runner is None else runner
  self.phase_sink=phase_sink
  self.model_source_manifest=model_source_manifest
  self.transfer_route=None
  self.transfer_daemon=None
 def call(self,args,timeout=30,input=None,stdout=None,*,route=None):
  prefix,env=route if route is not None else (self.prefix,None)
  incoming={'stdin':input}if input is not None and not isinstance(input,bytes)else{'input':input}
  if env is not None:incoming['env']=env
  try:r=self.runner([*prefix,*args],stdout=subprocess.PIPE if stdout is None else stdout,
   stderr=subprocess.PIPE,timeout=timeout,**incoming)
  except subprocess.TimeoutExpired as e:
   diagnostic=stderr_diagnostic(e.stderr,None,True,type(e).__name__);diagnostic["timeout_seconds"]=e.timeout
   raise Refusal("DOCKER_RESULT_UNKNOWN",True,diagnostic)from e
  except OSError as e:
   raise Refusal("DOCKER_RESULT_UNKNOWN",True,stderr_diagnostic(str(e),None,True,type(e).__name__))from e
  if len(r.stderr or b"")>65536:
   raise Refusal("DOCKER_STDERR_BOUND",diagnostic=stderr_diagnostic(r.stderr,r.returncode))
  if stdout is None:need(len(r.stdout or b"")<=524288,"DOCKER_RESPONSE_BOUND")
  return r
 def guest_transfer_route(self):
  """Stream only archive chunks via the VM-local socket of the same daemon."""
  if self.transfer_route is None:
   docker=Path(self.prefix[0]);colima=docker.with_name('colima')
   if not docker.is_absolute() or not colima.is_file() or not os.access(colima,os.X_OK):
    need(self.transfer_daemon is None,'DOCKER_RESULT_UNKNOWN')
    return None
   env=dict(os.environ)
   env['PATH']=str(colima.parent)+os.pathsep+(env.get('PATH') or os.defpath)
   route=([str(colima),'ssh','--profile','quant-fabric','--','/usr/bin/docker'],env)
   identity=['info','--format','{{.ID}}']
   host=self.call(identity,timeout=MINI_TRANSFER_IDENTITY_TIMEOUT)
   guest=self.call(identity,timeout=MINI_TRANSFER_IDENTITY_TIMEOUT,route=route)
   need(host.returncode==guest.returncode==0 and bool(host.stdout.strip())
    and bool(guest.stdout.strip()),'DOCKER_RESULT_UNKNOWN')
   daemon=host.stdout.strip()
   need(daemon==guest.stdout.strip() and self.transfer_daemon in (None,daemon),
    'GUEST_TRANSFER_DAEMON_MISMATCH')
   self.transfer_daemon=daemon
   self.transfer_route=route
  return self.transfer_route
 def current(self,s):
  r=self.call(["inspect",s["cid"]]);need(r.returncode==0,"WAIT_DEPENDENCY");rows=decode(r.stdout)
  need(type(rows)is list and len(rows)==1,"CONTAINER_INSPECT_SHAPE");v=container_contract(s,rows[0])
  offline=v.get("capture_mode")=="OFFLINE_NO_WRITERS"
  model_source_root=PAPER_MODEL_SOURCE if PAPER_MODEL_SOURCE in v["mounts"]else None
  need(bool(model_source_root)==(self.model_source_manifest is not None)
   and (not model_source_root or hexval(self.model_source_manifest)),"PAPER_MODEL_SOURCE_PIN")
  self.unique_writer(v["data"],s["cid"],offline=offline)
  if offline:return v  # Exact source bytes are checked by the existing helpers.
  r=self.call(["exec","--user","1000:1000",s["cid"],"/usr/local/bin/python3.14","-I","-B","-c",
   helper_source("source",(s["manifest"],s["source"],v["image"]),model_source_root=model_source_root,
    model_source_manifest=self.model_source_manifest)])
  need(r.returncode==0,"SOURCE_UNVERIFIED");proof=decode(r.stdout)
  need(proof.get("source")==s["source"]and proof.get("manifest")==s["manifest"]
   and type(proof.get("members"))is int and proof["members"]>0,"SOURCE_UNVERIFIED")
  if model_source_root:
   v["paper_model_source"]=paper_model_record(proof.get("paper_model_source"))
   need(v["paper_model_source"]["manifest"]==self.model_source_manifest,"PAPER_MODEL_SOURCE_PIN")
  return v
 def unique_writer(self,data,cid,offline=False):
  # Only public mount metadata of matching running containers: never their Env.
  r=self.call(["ps","--no-trunc","--filter","volume="+data,"--format","{{.ID}}"])
  need(r.returncode==0,"DATA_WRITER_LIST_UNKNOWN")
  ids=r.stdout.decode("ascii").splitlines()
  need((0 if offline else 1)<=len(ids)<=64 and len(ids)==len(set(ids))and (offline or cid in ids)
   and all(hexval(x)for x in ids),"DATA_WRITER_LIST_BOUND_OR_UNKNOWN")
  selected_rw=False
  for other in ids:
   r=self.call(["inspect","--format","{{json .Mounts}}",other])
   need(r.returncode==0,"DATA_WRITER_MOUNTS_UNKNOWN");mounts=decode(r.stdout)
   need(type(mounts)is list and len(mounts)<=64 and all(type(x)is dict for x in mounts),"DATA_WRITER_MOUNTS_BOUND")
   matches=[x for x in mounts if x.get("Name")==data]
   need(matches and all(type(x.get("RW"))is bool for x in matches),"DATA_WRITER_MOUNTS_CHANGED")
   writes=any(x["RW"]for x in matches)
   need(not writes or not offline and other==cid,"OTHER_DATA_WRITER")
   if other==cid:selected_rw=writes
  need(offline or selected_rw,"SELECTED_DATA_WRITER_NOT_OBSERVED")
 def paper_trials_source(self,instance):
  mount=instance['mounts'].get('/'+TRIALS_DIR)
  if mount is not None:
   return paper_trials_identity(self.paper_source(mount[0],instance,trials=True))
 def formal_sources(self,instance):
  if FORMAL_TARGET in instance['mounts']:
   return {role:paper_trials_identity(self.paper_source(instance['mounts'][path][0],instance,target=path))
    for role,path in (('formal',FORMAL_TARGET),('projection',PROJECTION_TARGET))}
 def paper_source(self,volume,instance,cohort=None,*,trials=False,target=None):
  target=target or (('/'+TRIALS_DIR if trials else '/papers') if cohort is None else '/papers/'+cohort)
  mounts=instance['mounts']
  if trials or '/'+TRIALS_DIR in mounts or any(path.startswith('/papers/')for path in mounts):
   need(mounts.get(target)==[volume,False]
    and instance['subpaths'].get(target)==(cohort or ''),'PAPER_SEPARATE_VOLUME_REQUIRED')
  need(type(volume)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',volume)
   and all(m[0]!=volume or (path==target and m[1] is False)
    for path,m in mounts.items()),'PAPER_SEPARATE_VOLUME_REQUIRED')
  fmt='{"Name":{{json .Name}},"Driver":{{json .Driver}},"CreatedAt":{{json .CreatedAt}}}'
  result=self.call(['volume','inspect','--format',fmt,volume]);need(result.returncode==0,'PAPER_VOLUME_MISSING')
  value=decode(result.stdout);need(value.get('Name')==volume and value.get('Driver')=='local'and type(value.get('CreatedAt'))is str,'PAPER_VOLUME_IDENTITY')
  return value
 def unsigned_journal_source(self,volume,instance,paper_volume=None,paper_prospective=None):
  need(type(volume)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',volume)
   and volume not in {m[0]for m in instance['mounts'].values()}
   and volume!=paper_volume and (not paper_prospective or volume!=paper_prospective['volume']),
   'UNSIGNED_JOURNAL_SOURCE_ALIAS')
  fmt='{"Name":{{json .Name}},"Driver":{{json .Driver}},"CreatedAt":{{json .CreatedAt}}}'
  result=self.call(['volume','inspect','--format',fmt,volume]);need(result.returncode==0,'UNSIGNED_JOURNAL_VOLUME_MISSING')
  value=decode(result.stdout)
  need(value.get('Name')==volume and value.get('Driver')=='local','UNSIGNED_JOURNAL_VOLUME_IDENTITY')
  return unsigned_journal_scope(dict(volume=volume,created_at=value.get('CreatedAt')))
 def data_storage(self,instance):
  volume=instance['data']
  fmt='{"Name":{{json .Name}},"Driver":{{json .Driver}},"CreatedAt":{{json .CreatedAt}}}'
  result=self.call(['volume','inspect','--format',fmt,volume]);need(result.returncode==0,'DATA_VOLUME_UNAVAILABLE')
  value=decode(result.stdout);need(value.get('Name')==volume and value.get('Driver')=='local'
    and type(value.get('CreatedAt'))is str and bool(value['CreatedAt']),'DATA_VOLUME_IDENTITY')
  return value
 def helper(self,run,purpose,image,mounts,code,input=None,stdout=None,root=False,paper=False,init_mode=None):
  if root:
   need(hexval(run,32) and purpose in ("init","paper-owners")
    and mounts==["type=volume,src=qf-backup-restore-"+run+",dst=/restore"],
    "RESTORE_ROOT_SCOPE")
  if purpose=="paper-owners":need(root,"RESTORE_ROOT_SCOPE")
  a=["run","--rm","--name","qf-backup-"+purpose+"-"+run,"--label","qf.backup.run_id="+run,
   "--label","qf.backup.purpose="+purpose,"--pull","never","--platform","linux/arm64","--network","none",
   "--read-only","--user","0:0"if root else"1000:1000","--cap-drop","ALL","--security-opt","no-new-privileges",
   "--memory","8192m","--cpus","1","--pids-limit","16"]
  if purpose in ("capture","transfer"):
   # The attached host stream owns the binary archive and captures stderr separately.
   a+=["--log-driver","none"]
  if paper:
   need(purpose=="capture"and not root,"PAPER_SCRATCH_SCOPE");a += ["--tmpfs","/tmp:rw,nosuid,nodev,noexec,size="+str(2*LIMITS["file"])]
  if input is not None:
   need(purpose=="restore"and not root,"RESTORE_STDIN_SCOPE")
   if isinstance(input,bytes):need(0<len(input)<=LIMITS['archive'],'RESTORE_STDIN_SCOPE')
   else:
    st=os.fstat(input.fileno());need(stat.S_ISREG(st.st_mode)and 0<st.st_size<=LIMITS['archive']
     and input.tell()==0,'RESTORE_STDIN_SCOPE')
   # A borrowed descriptor feeds the CLI; Docker needs -i to forward binary stdin.
   # Never use a TTY, which would alter the archive byte stream.
   a+=["--interactive"]
  if root:a+=["--cap-add","CHOWN"]
  if purpose=="paper-owners":a+=["--cap-add","DAC_READ_SEARCH"]
  for m in mounts:a+=["--mount",m]
  a+=["--entrypoint","/usr/local/bin/python3.14",image,"-I","-B","-c",code]
  try:
   # Restore includes a durable flush of every file and the normal Core reader.
   budget=MINI_PHASE_TIMEOUT.get("restore" if purpose=="paper-owners" else purpose,MINI_INIT_TIMEOUT)
   if init_mode is None:
    route=self.guest_transfer_route() if purpose=="transfer" else None
    result=self.call(a,timeout=budget,input=input,stdout=stdout,route=route)
   else:
    need(root and purpose=="init" and image in ENGINE_VERSIONS and init_mode in ("create","resume")
     and input is None and stdout is None,"GUEST_INIT_SCOPE")
    expected=None
    if init_mode=="create":
     created=self.call(["create",*a[1:]],timeout=budget)
     expected=created.stdout.decode("ascii",errors="replace").strip()
     if created.returncode!=0 or not hexval(expected):raise Refusal("GUEST_INIT_CREATE_UNKNOWN",True)
    try:cid=self.check_staged_init(run,image,code,expected)
    except Refusal as error:raise Refusal(error.code,True,error.diagnostic)from error
    except (ValueError,TypeError)as error:raise Refusal("GUEST_INIT_IDENTITY",True)from error
    result=self.call(["start","--attach",cid],timeout=budget)
  except Refusal as error:
   if self.phase_sink and error.diagnostic is not None:
    try:self.phase_sink(run,purpose,error.diagnostic)
    except Exception as e:raise Refusal("PHASE_DIAGNOSTIC_PERSISTENCE_UNKNOWN",True)from e
   raise
  if self.phase_sink:
   try:self.phase_sink(run,purpose,stderr_diagnostic(result.stderr,result.returncode))
   except Exception as e:raise Refusal("PHASE_DIAGNOSTIC_PERSISTENCE_UNKNOWN",True)from e
  return result
 def check_staged_init(self,run,image,code,expected):
  """Only reopen the exact never-started helper on its one disposable volume."""
  name="qf-backup-init-"+run
  volume="qf-backup-restore-"+run
  self.check_restore_volume(volume,run)
  fields={
   ".Name":"/"+name,".Image":image,".Config.Image":image,
   ".Config.Entrypoint":["/usr/local/bin/python3.14"],".Config.Cmd":["-I","-B","-c",code],
   ".Config.User":"0:0",".Config.Labels":{"qf.backup.run_id":run,"qf.backup.purpose":"init"},
   ".State.Status":"created",".State.Running":False,".State.Pid":0,
   ".State.StartedAt":"0001-01-01T00:00:00Z",
   ".HostConfig.AutoRemove":True,".HostConfig.Privileged":False,".HostConfig.ReadonlyRootfs":True,
   ".HostConfig.NetworkMode":"none",".HostConfig.CapAdd":["CAP_CHOWN"],".HostConfig.CapDrop":["ALL"],
   ".HostConfig.SecurityOpt":["no-new-privileges"],".HostConfig.Binds":None,
   ".HostConfig.Mounts":[{"Type":"volume","Source":volume,"Target":"/restore"}],
   ".HostConfig.Devices":[],".HostConfig.DeviceRequests":None,".HostConfig.Tmpfs":None,
   ".HostConfig.VolumesFrom":None,".HostConfig.GroupAdd":None,".HostConfig.PidMode":"",
   ".HostConfig.IpcMode":"private",".HostConfig.UsernsMode":"",".HostConfig.PortBindings":{},
   ".HostConfig.RestartPolicy":{"Name":"no","MaximumRetryCount":0},
   ".HostConfig.Runtime":"runc",".HostConfig.PublishAllPorts":False,
   ".HostConfig.CgroupnsMode":"private",".HostConfig.Memory":8192*1048576,
   ".HostConfig.NanoCpus":1000000000,".HostConfig.PidsLimit":16,
  }
  # The environment may contain unrelated values. Read only the fields above.
  fmt=["{{json .Id}}"]
  for key,value in fields.items():
   if value is None:
    parent,leaf=key.rsplit(".",1)
    fmt.append('{{json (index '+parent+' "'+leaf+'")}}')
   else:fmt.append("{{json "+key+"}}")
  fmt="["+",".join(fmt)+"]"
  result=self.call(["inspect","--type","container","--format",fmt,name])
  need(result.returncode==0,"GUEST_INIT_INSPECT")
  cid,*values=decode(result.stdout)
  need(hexval(cid) and (expected is None or cid==expected)and values==list(fields.values()),
   "GUEST_INIT_IDENTITY")
  owned=self.call(["ps","-a","--no-trunc","--filter","label=qf.backup.run_id="+run,"--format","{{.ID}}"])
  need(owned.returncode==0 and owned.stdout.splitlines()==[cid.encode("ascii")],"GUEST_INIT_HELPERS_UNKNOWN")
  return cid
 def remove_volume(self,name,run):
  self.check_restore_volume(name,run)
  if self.call(["volume","rm",name]).returncode:raise Refusal("RESTORE_VOLUME_REMOVE_UNKNOWN",True)
 def check_restore_volume(self,name,run):
  r=self.call(["volume","inspect",name]);need(r.returncode==0,"RESTORE_VOLUME_INSPECT")
  rows=decode(r.stdout);need(len(rows)==1 and rows[0]["Name"]==name and rows[0].get("Labels")=={
   "qf.backup.run_id":run,"qf.backup.purpose":"restore"},"RESTORE_VOLUME_OWNER")

def read_index(directory):
 p=directory/"LATEST_VERIFIED.json"
 if not p.exists():return None,dict(schema=SCHEMA,history=[])
 raw=read_file(p,524288);v=decode(raw)
 need(v.get("schema")==SCHEMA and type(v.get("history"))is list and 1<=len(v["history"])<=2,"INDEX_SHAPE")
 for row in v["history"]:
  need(hexval(row.get("run_id"),32)and row["archive"]==row["run_id"]+".tar.gz"
   and row["receipt"]==row["run_id"]+".verified.json","MANAGED_ARCHIVE_SCOPE")
  pin=archive_pin(directory/row["archive"]);r=decode(read_file(directory/row["receipt"],524288))
  need(pin['sha256']==row["sha256"]and r.get("state")=="RESTORE_VERIFIED"and r.get("run_id")==row["run_id"]
   and r.get("archive_sha256")==row["sha256"],"PREVIOUS_VERIFIED_CHANGED")
 return sha(raw),v

def seed_reference(path):
 if path is None:return None
 v=decode(read_file(path,65536));need(v.get("state")=="CURRENT_MINI_DATA_BACKUP_AND_ISOLATED_RESTORE_PASS"
  and v.get("restore",{}).get("state")=="CURRENT_DATA_RESTORE_HASH_AND_NORMAL_CURSOR_READER_PASS","SEED_RECEIPT")
 pin=archive_pin(v["archive"]);need(v.get("archive_pin")==pin,"SEED_PIN")
 return dict(receipt=str(path),archive=v["archive"],sha256=pin['sha256'],verified_at=v.get("at"),external_protected_reference_only=True)

def check_space(directory,usage=None):
 s=os.statvfs(directory)if usage is None else usage
 need(s.f_bavail*s.f_frsize>=3*LIMITS["archive"],"MAC_SPACE_LOW")

def promote(directory,state,proof,before,index_pin,index,seed=None,expected_archive=None):
 run=state["run_id"];captured=directory/(run+".captured.tar.gz");final=directory/(run+".tar.gz")
 rn=run+".verified.json";receipt_path=directory/rn
 published_archive=state.get("guest_stage") is True and os.path.lexists(final)
 if published_archive:
  need(os.path.lexists(receipt_path) and not os.path.lexists(captured),"GUEST_PROMOTION_CHANGED")
 pin=archive_pin(final if published_archive else captured)
 need(proof.get("state")=="RESTORE_VERIFIED","FULL_RESTORE_REQUIRED")
 need(expected_archive is None or pin==expected_archive,'FILE_CHANGED')
 receipt=dict(schema=SCHEMA,state="RESTORE_VERIFIED",run_id=run,archive_sha256=pin['sha256'],
  instance=before,restore=proof)
 if state.get("guest_stage") is True and os.path.lexists(receipt_path):
  saved=decode(read_file(receipt_path,524288));at=saved.pop("at_epoch",None)
  need(saved==receipt and type(at) in (float,int) and 0<at<float('inf'),"GUEST_PROMOTION_CHANGED")
  receipt["at_epoch"]=at
 else:
  receipt["at_epoch"]=time.time();exclusive(receipt_path,wire(receipt))
 if not published_archive:
  need(not os.path.lexists(final),"FINAL_ALREADY_EXISTS");os.rename(captured,final)
 fsync_dir(directory)
 row=dict(run_id=run,archive=final.name,receipt=rn,sha256=pin['sha256'],bytes=pin['bytes'],at_epoch=receipt["at_epoch"])
 new=dict(schema=SCHEMA,history=[row])
 if seed or index.get("seed"):new["seed"]=seed or index["seed"]
 if state.get("guest_stage") is True:
  cas(directory/"LATEST_VERIFIED.json",wire(new),index_pin,resume=True)
 else:cas(directory/"LATEST_VERIFIED.json",wire(new),index_pin)
 for old in index["history"]:
  need(archive_pin(directory/old["archive"])['sha256']==old["sha256"],"RETENTION_ARCHIVE_CHANGED")
  old_receipt=decode(read_file(directory/old["receipt"],524288))
  need(old_receipt.get("run_id")==old["run_id"]and old_receipt.get("archive_sha256")==old["sha256"]
   and old_receipt.get("state")=="RESTORE_VERIFIED","RETENTION_RECEIPT_CHANGED")
  for name,bound in((old["archive"],LIMITS["archive"]),(old["receipt"],524288)):
   target=directory/name
   if name==old['archive']:archive_pin(target)
   else:read_file(target,bound)
   target.unlink();fsync_dir(directory)
 return row

@contextlib.contextmanager
def backup_lock(directory,name="backup.lock"):
 fd=os.open(directory/name,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and s.st_nlink==1
   and stat.S_IMODE(s.st_mode)==0o600,"BACKUP_LOCK")
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise Refusal("BACKUP_LOCK_BUSY")from None
  yield
 finally:os.close(fd)

def inspect_backup(plist,directory,runner=None,paper_volume=None,paper_prospective=None,unsigned_journal_volume=None,
                   model_source_manifest=None):
 s=selector(plist,allow_stopped=True);docker=Docker(s,runner,model_source_manifest=model_source_manifest);result=dict(state="INSPECTED_NO_WRITE",instance=docker.current(s),
  alarm_delivery="NOT_CONFIGURED",limits=MINI_LIMITS);directory=Path(directory)
 trials=docker.paper_trials_source(result['instance'])
 formal=docker.formal_sources(result['instance'])
 if formal:result['formal_sources']=formal
 if trials:
  result['paper_trials_source']=trials
  if paper_volume is None:paper_volume=result['instance']['mounts']['/papers'][0]
 scope=paper_capture_scope(result["instance"],paper_volume,paper_prospective)
 if paper_volume:result["paper_source"]=docker.paper_source(paper_volume,result["instance"])
 if scope:
  result["paper_prospective"]=dict(scope,source=docker.paper_source(scope['volume'],result["instance"],scope['cohort']))
 if unsigned_journal_volume is not None:
  result['unsigned_journal_source']=docker.unsigned_journal_source(unsigned_journal_volume,result['instance'],paper_volume,scope)
 phases=MINI_PHASES
 if directory.exists():
  physical(directory);_,result["verified"]=read_index(directory);p=directory/"RUN_STATE.json"
  if p.exists():
   state=decode(read_file(p,524288));result["run"]=state
   if state.get("guest_stage") is True:phases=MINI_GUEST_PHASES
   if state.get("state")not in("VERIFIED","FAILED","WAIT_BUSY","WAIT_DEPENDENCY"):
    result["state"]="TRANSFER_PENDING"if state.get("state")=="GUEST_TRANSFERRING"else"INSPECT_REQUIRED"
    result["helpers"]=[]
    need(hexval(state.get("run_id"),32),"RUN_ID_SCOPE")
    for purpose in phases:
     # The restore volume shares this name. Generic inspect can return a volume
     # after --rm removed the container, falsely suggesting an unknown helper.
     r=docker.call(["inspect","--type","container","qf-backup-"+purpose+"-"+state["run_id"]])
     if r.returncode==0:
      v=decode(r.stdout)[0];labels=v.get("Config",{}).get("Labels",{})
      result["helpers"].append(dict(purpose=purpose,id=v.get("Id"),image=v.get("Image"),
       running=v.get("State",{}).get("Running"),matches_run_labels=labels=={
        "qf.backup.run_id":state["run_id"],"qf.backup.purpose":purpose}))
    r=docker.call(["volume","inspect","qf-backup-restore-"+state["run_id"]])
    result["restore_volume"]={"observed":r.returncode==0}
    if r.returncode==0:
     v=decode(r.stdout)[0];result["restore_volume"]["matches_run_labels"]=v.get("Labels")=={
      "qf.backup.run_id":state["run_id"],"qf.backup.purpose":"restore"}
  result["phase_diagnostics"]=[]
  for phase in phases:
   meta=directory/(phase+".stderr.json");raw=directory/(phase+".stderr.raw")
   if meta.exists():
    value=decode(read_file(meta,65536));body=read_file(raw,65536)
    result["phase_diagnostics"].append({k:value.get(k)for k in
     ("phase","run_id","returncode","partial","truncated","bytes","sha256","exception_type")})
    result["phase_diagnostics"][-1]["integrity"]=len(body)==value.get("bytes")and sha(body)==value.get("sha256")
 return result

def reclaim_storage(selected,runner=None):
 """One optional discard after verified restore/volume removal, never a retry."""
 colima=Path(selected['docker']).with_name('colima')
 try:
  if not colima.is_file()or not os.access(colima,os.X_OK):return dict(state='PENDING',reason='COLIMA_UNAVAILABLE')
  env=dict(os.environ);env['PATH']=str(colima.parent)+os.pathsep+(env.get('PATH')or os.defpath)
  result=(subprocess.run if runner is None else runner)([str(colima),'ssh','--profile','quant-fabric','--',
   'sudo','-n','fstrim','-v','/var/lib/docker'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,env=env)
 except Exception as error:return dict(state='PENDING',reason=type(error).__name__)
 return dict(state='COMMAND_SUCCEEDED'if result.returncode==0 else'PENDING',returncode=result.returncode,
  stdout=(result.stdout or b'')[:4096].decode('utf-8','replace'),stderr=(result.stderr or b'')[:4096].decode('utf-8','replace'),
  physical_reclaimed_bytes='UNKNOWN_NOT_MEASURED')

def captured_inventory(meta):
 """Attribute the already validated manifest, without another filesystem pass."""
 import heapq
 groups={};overflow=False
 for name,entry in meta['files'].items():
  namespace='/'.join(name.split('/')[:2])
  if namespace not in groups and len(groups)>=64:
   namespace='OTHER_NAMESPACES';overflow=True
  group=groups.setdefault(namespace,dict(files=0,logical_bytes=0))
  group['files']+=1;group['logical_bytes']+=entry['bytes']
 largest=heapq.nlargest(20,((entry['bytes'],name)for name,entry in meta['files'].items()))
 return dict(scope='CAPTURED_MANIFEST_LOGICAL_BYTES_NOT_DISK_OR_COMPRESSED_BYTES',
  files=len(meta['files']),logical_bytes=meta['logical_bytes'],
  namespaces=dict(sorted(groups.items())),namespace_overflow=overflow,
  largest_files=[dict(path=name,bytes=size)for size,name in largest])

def retain_interrupted_capture(directory,prior,run,docker,before):
 """Only an explicitly selected, stopped capture may give way to a new run."""
 need(hexval(run,32)and prior.get("run_id")==run and prior.get("state")=="INSPECT_REQUIRED",
  "CAPTURE_RESUME_RUN")
 evidence=decode(read_file(directory/"capture.stderr.json",65536))
 stderr=read_file(directory/"capture.stderr.raw",65536)
 need(evidence.get("run_id")==run and evidence.get("phase")=="capture"
  and evidence.get("bytes")==len(stderr) and evidence.get("sha256")==sha(stderr),"CAPTURE_RESUME_DIAGNOSTIC")
 timed_out=(prior.get("reason")=="DOCKER_RESULT_UNKNOWN"and evidence.get("exception_type")=="TimeoutExpired"
  and evidence.get("partial") is True and evidence.get("returncode") is None
  and evidence.get("timeout_seconds")==MINI_PHASE_TIMEOUT["capture"])
 exited=(prior.get("reason")=="MINI_CAPTURE_DEADLINE"and evidence.get("returncode")==MINI_CAPTURE_TIMEOUT_EXIT
  and evidence.get("partial") is False)
 need(timed_out or exited,"CAPTURE_RESUME_PHASE")
 need(prior.get("instance")==before,"CAPTURE_RESUME_INSTANCE_CHANGED")
 need(not any(os.path.lexists(directory/(run+suffix))for suffix in
  (".captured.tar.gz",".tar.gz",".verified.json")),"CAPTURE_RESUME_LATER_ARTIFACT")
 partial=directory/(run+".partial")
 with archive_reader(partial)as archive:
  identity=ident(os.fstat(archive.fileno()))
  need(0<=identity[2]<=MINI_LIMITS["archive"],"CAPTURE_RESUME_PARTIAL_BOUND")
  for purpose in MINI_PHASES:
   name="qf-backup-"+purpose+"-"+run
   result=docker.call(["inspect","--type","container","--format","{{.Id}}",name])
   need(result.returncode==1 and not result.stdout.strip()
    and (result.stderr or b"").strip().lower()==("Error response from daemon: No such container: "+name).lower().encode(),
    "CAPTURE_RESUME_HELPER_UNKNOWN")
  result=docker.call(["ps","-a","--no-trunc","--filter","label=qf.backup.run_id="+run,"--format","{{.ID}}"])
  need(result.returncode==0 and not result.stdout.strip(),"CAPTURE_RESUME_HELPER_UNKNOWN")
  name="qf-backup-restore-"+run
  result=docker.call(["volume","inspect","--format","{{.Name}}",name])
  need(result.returncode==1 and not result.stdout.strip()
   and (result.stderr or b"").strip().lower()==("Error response from daemon: get "+name+": no such volume").lower().encode(),
   "CAPTURE_RESUME_RESTORE_UNKNOWN")
  partial_pin=archive_pin(partial)
 retained=wire(dict(run_id=run,original=prior,diagnostic=evidence,stderr_b64=base64.b64encode(stderr).decode(),
  partial=partial.name,partial_identity=identity,partial_pin=partial_pin))
 receipt=directory/(run+".interrupted-capture.json")
 if not os.path.lexists(receipt):exclusive(receipt,retained)
 need(read_file(receipt,1048576)==retained,"CAPTURE_RESUME_ORIGINAL_CHANGED")
 return dict(run_id=run,receipt=receipt.name,sha256=sha(retained))

def prove_backup_helpers_absent(docker,run):
 need(hexval(run,32),"CAPTURE_RESUME_RUN")
 for purpose in MINI_GUEST_PHASES:
  name="qf-backup-"+purpose+"-"+run
  result=docker.call(["inspect","--type","container","--format","{{.Id}}",name])
  need(result.returncode==1 and not result.stdout.strip()
   and (result.stderr or b"").strip().lower().endswith(("No such container: "+name).lower().encode()),
   "CAPTURE_RESUME_HELPER_UNKNOWN")
 result=docker.call(["ps","-a","--no-trunc","--filter","label=qf.backup.run_id="+run,"--format","{{.ID}}"])
 need(result.returncode==0 and not result.stdout.strip(),"CAPTURE_RESUME_HELPER_UNKNOWN")

def guest_volume_exists(docker,run):
 need(hexval(run,32),"GUEST_TRANSFER_RUN")
 name="qf-backup-restore-"+run
 result=docker.call(["volume","inspect","--format","{{.Name}}",name])
 if result.returncode==0:
  need(result.stdout.strip()==name.encode(),"RESTORE_VOLUME_OWNER")
  docker.check_restore_volume(name,run)
  return True
 error=(result.stderr or b"").strip().lower()
 if result.returncode==1 and not result.stdout.strip() and name.encode() in error and b"no such volume" in error:
  return False
 raise Refusal("GUEST_VOLUME_UNAVAILABLE",True)

def retain_interrupted_guest(directory,prior,run,docker):
 retired=(prior.get("state")in("INSPECT_REQUIRED","INTENT")or
          prior.get("state")=="GUEST_TRANSFERRING"and prior.get("transfer_alert")=="GUEST_TRANSFER_STALLED")
 need(hexval(run,32)and prior.get("run_id")==run and prior.get("guest_stage") is True
  and retired,"GUEST_RESUME_RUN")
 need(not any(os.path.lexists(directory/(run+s)) for s in (".verified.json",".tar.gz")),
  "GUEST_RESUME_LATER_ARTIFACT")
 prove_backup_helpers_absent(docker,run)
 # Keep the old stage state, pins and all host bytes. Only the disposable VM
 # volume with these labels may be removed; a stale source can then be replaced.
 retained=wire(prior);receipt=directory/(run+".interrupted-guest.json")
 if not os.path.lexists(receipt):exclusive(receipt,retained)
 need(read_file(receipt,1048576)==retained,"GUEST_RESUME_ORIGINAL_CHANGED")
 cleanup_guest_volume(docker,run)
 return dict(run_id=run,receipt=receipt.name,sha256=sha(retained))

def interrupted_guest_init(directory,prior,run):
 if not (run and prior.get("run_id")==run and prior.get("guest_stage") is True
         and prior.get("state")=="INSPECT_REQUIRED" and prior.get("reason")=="DOCKER_RESULT_UNKNOWN"):
  return None
 meta=directory/"init.stderr.json"
 if not meta.exists():return None
 evidence=decode(read_file(meta,65536))
 if evidence.get("run_id")!=run:return None
 if not (evidence.get("phase")=="init" and evidence.get("exception_type")=="TimeoutExpired"
  and evidence.get("partial") is True and evidence.get("returncode") is None
  and evidence.get("timeout_seconds")==MINI_INIT_TIMEOUT):return None
 need(hexval(run,32),"GUEST_INIT_DIAGNOSTIC")
 stderr=read_file(directory/"init.stderr.raw",65536)
 need(evidence.get("bytes")==len(stderr) and evidence.get("sha256")==sha(stderr),"GUEST_INIT_DIAGNOSTIC")
 need("guest_archive" not in prior and "guest_restore" not in prior and "resumed_init" not in prior
  and not any(os.path.lexists(directory/(run+suffix)) for suffix in
   (".partial",".captured.tar.gz",".tar.gz",".verified.json")),"GUEST_INIT_LATER_ARTIFACT")
 return wire(dict(run_id=run,original=prior,diagnostic=evidence,stderr_b64=base64.b64encode(stderr).decode()))

def transfer_prefix(partial,offset,digest):
 check=hashlib.sha256()
 with archive_reader(partial) as original:
  before=os.fstat(original.fileno())
  need(offset<=before.st_size,"GUEST_TRANSFER_LOCAL_CHANGED")
  remaining=offset
  while remaining:
   block=original.read(min(1048576,remaining));need(block,"GUEST_TRANSFER_SHORT")
   check.update(block);remaining-=len(block)
  need(check.hexdigest()==digest,"GUEST_TRANSFER_LOCAL_CHANGED")
 if before.st_size>offset:
  # Only uncommitted bytes beyond the last durable, reverified checkpoint.
  with os.fdopen(os.open(partial,os.O_WRONLY|os.O_NOFOLLOW),'wb') as out:
   need(ident(os.fstat(out.fileno()))==ident(before)==ident(partial.lstat()),"GUEST_TRANSFER_LOCAL_CHANGED")
   out.truncate(offset);out.flush();os.fsync(out.fileno())
 return check

def receive_guest_archive(docker,run,image,volume,partial,expected,offset,digest,commit):
 """Receive one immutable guest archive without a writable live data mount."""
 need(type(expected)is dict and set(expected)=={"bytes","sha256","identity"}
  and type(expected["bytes"])is int and 0<expected["bytes"]<=MINI_LIMITS["archive"]
  and hexval(expected["sha256"]) and type(expected["identity"])is list
  and len(expected["identity"])==6 and all(type(n)is int for n in expected["identity"])
  and expected["identity"][2]==expected["bytes"] and expected["identity"][5]==0o400,
  "GUEST_ARCHIVE_DESCRIPTOR")
 need(type(offset)is int and 0<=offset<=expected["bytes"]and hexval(digest),"GUEST_TRANSFER_BOUND")
 if not os.path.lexists(partial):
  need(offset==0,"GUEST_TRANSFER_LOCAL_CHANGED")
  exclusive(partial,b'')
 check=transfer_prefix(partial,offset,digest)
 deadline=time.monotonic()+MINI_TRANSFER_SECONDS
 retried_route=False
 while offset<expected["bytes"]:
  # Start only a bounded chunk within this invocation. Hub runs independently
  # after this Mini invocation and retains its own pending-state policy.
  probe_budget=2*MINI_TRANSFER_IDENTITY_TIMEOUT if docker.transfer_route is None else 0
  if time.monotonic()+probe_budget+MINI_PHASE_TIMEOUT["transfer"]>=deadline:return offset
  length=min(MINI_TRANSFER_CHUNK,expected["bytes"]-offset)
  with tempfile.TemporaryFile(dir=partial.parent) as scratch:
   try:
    result=docker.helper(run,"transfer",image,
     ["type=volume,src="+volume+",dst=/restore,readonly,volume-nocopy"],
     helper_source("transfer",guest_pin=expected,transfer=offset,staged=True),stdout=scratch)
   except Refusal as error:
    if error.code=="DOCKER_RESULT_UNKNOWN":return offset
    raise
   if (not retried_route and docker.transfer_route is not None and result.returncode==1
       and scratch.tell()==0 and re.fullmatch(
        rb'time="[^"\r\n]{1,64}" level=fatal msg="colima \[profile=quant-fabric\] not running"\r?\n?',
        result.stderr or b"")):
    # Recheck host and guest daemon identities before retrying the same offset.
    # The loop's original deadline also bounds this retry.
    docker.transfer_route=None
    retried_route=True
    continue
   if result.returncode not in (0,2):return offset
   need(result.returncode==0,"GUEST_TRANSFER_REJECTED")
   need(scratch.tell()==length,"GUEST_TRANSFER_SHORT")
   scratch.seek(0)
   with os.fdopen(os.open(partial,os.O_WRONLY|os.O_APPEND|os.O_NOFOLLOW),'ab') as out:
    before=os.fstat(out.fileno());token=ident(before)[:2]
    need(ident(before)==ident(partial.lstat()) and stat.S_ISREG(before.st_mode) and before.st_nlink==1
     and before.st_uid==os.getuid() and stat.S_IMODE(before.st_mode)==0o600
     and before.st_size==offset,"GUEST_TRANSFER_LOCAL_CHANGED")
    while True:
     block=scratch.read(1048576)
     if not block:break
     need(out.write(block)==len(block),"GUEST_TRANSFER_SHORT")
     check.update(block)
    out.flush();os.fsync(out.fileno())
    after=os.fstat(out.fileno())
    need(ident(after)[:2]==token and ident(after)==ident(partial.lstat())
     and after.st_size==offset+length,"GUEST_TRANSFER_LOCAL_CHANGED")
  offset+=length
  commit(offset,check.hexdigest())
  retried_route=False
 need(archive_pin(partial)=={k:expected[k] for k in ("bytes","sha256")},"GUEST_TRANSFER_HASH")
 return offset

def cleanup_guest_volume(docker,run):
 if guest_volume_exists(docker,run):docker.remove_volume("qf-backup-restore-"+run,run)

def same_guest_data_scope(capture,current,restored_model):
 # Source, config and container PID may advance after an isolated restore.
 # A data, interpreter, dependency or model-source change needs inspection.
 fixed=('image','data','deps')
 if any(capture.get(key)!=current.get(key)for key in fixed):return False
 if PAPER_MODEL_SOURCE in capture['mounts']:
  if restored_model is None:return False
  for instance in (capture,current):
   if instance.get('capture_mode')!='OFFLINE_NO_WRITERS' and instance.get('paper_model_source')!=restored_model:
    return False
 mutable={'/qf/runtime','/qf/runtime/config'}
 return capture['subpaths']==current['subpaths'] and (
  {p:v for p,v in capture['mounts'].items()if p not in mutable}==
  {p:v for p,v in current['mounts'].items()if p not in mutable})

def once(plist,directory,runner=None,seed_receipt=None,paper_volume=None,paper_prospective=None,unsigned_journal_volume=None,
         model_source_manifest=None,resume_capture=None,guest_stage=False):
 directory=private_dir(directory)
 with backup_lock(directory),contextlib.ExitStack()as starts:
  statepath=directory/"RUN_STATE.json"
  prior_raw=None;continuing=False;retained_complete=False
  if statepath.exists():
   prior_raw=read_file(statepath,524288);prior=decode(prior_raw)
   if guest_stage and resume_capture is None and prior.get("guest_stage") is True:
    # The selector changed after a complete, guest-verified transfer.
    archive=prior.get("guest_archive") or {}
    retained_complete=(prior.get("state")=="INSPECT_REQUIRED" and prior.get("reason")=="ADOPTED_INSTANCE"
     and (prior.get("guest_restore") or {}).get("state")=="RESTORE_VERIFIED"
     and type(archive.get("bytes")) is int and archive["bytes"]>0
     and archive["bytes"]==prior.get("received_bytes")
     and hexval(archive.get("sha256")) and archive["sha256"]==prior.get("received_sha256"))
    continuing=prior.get("state")=="GUEST_TRANSFERRING" or retained_complete
   if resume_capture is None:
    need(continuing or prior.get("state")in("VERIFIED","FAILED","WAIT_BUSY","WAIT_DEPENDENCY"),"PRIOR_UNKNOWN_INSPECT_ONLY")
  else:need(resume_capture is None,"CAPTURE_RESUME_RUN")
  index_pin,index=read_index(directory);seed=index.get("seed")or seed_reference(seed_receipt);check_space(directory)
  if continuing and index["history"]and index["history"][0]["run_id"]==prior.get("run_id"):
   # Publication already succeeded before a process stop. The normal reader
   # just verified the full archive and receipt; finish the same transaction.
   published=index["history"][0]
   need(published["bytes"]==prior["guest_archive"]["bytes"]
    and published["sha256"]==prior["guest_archive"]["sha256"],"GUEST_PROMOTION_CHANGED")
   prior.update(state="VERIFIED",last_verified=published,guest_cleanup_pending=True,at_epoch=time.time())
   cas(statepath,wire(prior),sha(prior_raw))
   return prior
  selected=selector(plist,allow_stopped=True,capture_gate=guest_stage)
  docker=Docker(selected,runner,lambda run,phase,d:phase_stderr(directory,run,phase,d),model_source_manifest)
  if prior_raw is not None and prior.get("guest_cleanup_pending"):
   need(prior.get("state")=="VERIFIED"and index["history"]and index["history"][0]["run_id"]==prior.get("run_id"),
    "GUEST_CLEANUP_PREIMAGE")
   cleanup_guest_volume(docker,prior["run_id"])
   prior["guest_cleanup_pending"]=False
   cleaned=wire(prior);cas(statepath,cleaned,sha(prior_raw));prior_raw=cleaned
  if guest_stage:
   check_start=admit_history(starts,selected,docker,plist)
   if check_start is None:return dict(state="WAIT_BUSY",reason="HISTORY_START_ACTIVE")
  before=docker.current(selected)
  if continuing:check_start();starts.close()
  trials=docker.paper_trials_source(before)
  formal=docker.formal_sources(before)
  if trials and paper_volume is None:paper_volume=before['mounts']['/papers'][0]
  prospective=paper_capture_scope(before,paper_volume,paper_prospective)
  paper=docker.paper_source(paper_volume,before)if paper_volume else None
  init_original=interrupted_guest_init(directory,prior,resume_capture)if guest_stage and resume_capture else None
  run=prior["run_id"] if continuing or init_original is not None else uuid.uuid4().hex
  need(hexval(run,32),"GUEST_TRANSFER_RUN")
  prospective_source=None
  if prospective:
   prospective_source=docker.paper_source(prospective['volume'],before,prospective['cohort'])
  unsigned_source=docker.unsigned_journal_source(unsigned_journal_volume,before,paper_volume,prospective)if unsigned_journal_volume is not None else None
  source_check=(before["manifest"],before["source"],before["image"])if before.get("capture_mode")=="OFFLINE_NO_WRITERS"else None
  state=dict(schema=SCHEMA,run_id=run,state="INTENT",instance=before,alarm_delivery="NOT_APPLICABLE",
   previous_verified_retained=bool(index["history"]or seed),last_verified=index["history"][0]if index["history"]else seed)
  if guest_stage:state.update(guest_stage=True,data_storage=docker.data_storage(before))
  if unsigned_source:state['unsigned_journal_source']=unsigned_source
  if trials:state["paper_trials_source"]=trials
  if formal:state["formal_sources"]=formal
  if paper:state["paper_source"]=paper
  if prospective:state["paper_prospective"]=dict(prospective,source=prospective_source)
  if init_original is not None:
   need(all(prior.get(key)==state.get(key)for key in ("instance","data_storage","last_verified",
    "paper_source","paper_prospective","unsigned_journal_source","paper_trials_source","formal_sources")),"GUEST_INIT_SOURCE_CHANGED")
   receipt=directory/(run+".interrupted-init.json")
   if not os.path.lexists(receipt):exclusive(receipt,init_original)
   need(read_file(receipt,1048576)==init_original,"GUEST_INIT_ORIGINAL_CHANGED")
   state["resumed_init"]=dict(run_id=run,receipt=receipt.name,sha256=sha(init_original))
   if "resumed_capture" in prior:state["resumed_capture"]=prior["resumed_capture"]
  elif resume_capture is not None:
   if prior.get("guest_stage"):
    need(guest_stage,"GUEST_RESUME_RUN")
    state["resumed_capture"]=retain_interrupted_guest(directory,prior,resume_capture,docker)
   else:state["resumed_capture"]=retain_interrupted_capture(directory,prior,resume_capture,docker,before)
  if continuing:
   if not same_guest_data_scope(prior['instance'],before,prior['guest_restore'].get('paper_model_source')) or any(prior.get(k)!=state.get(k) for k in
     ("data_storage","last_verified","paper_source","paper_prospective","unsigned_journal_source","paper_trials_source","formal_sources")):
    if retained_complete:
     raise Refusal("GUEST_TRANSFER_SOURCE_CHANGED")
    prior.update(state="INSPECT_REQUIRED",reason="GUEST_TRANSFER_SOURCE_CHANGED",at_epoch=time.time())
    cas(statepath,wire(prior),sha(prior_raw))
    return prior
   if retained_complete:
    retained=directory/(run+".interrupted-guest.json")
    prove_backup_helpers_absent(docker,run)
    need(guest_volume_exists(docker,run),"GUEST_STAGED_VOLUME_MISSING")
    partial=directory/(run+".partial")
    expected={k:prior["guest_archive"][k] for k in ("bytes","sha256")}
    need(archive_pin(partial)==expected,"GUEST_TRANSFER_HASH")
    if not os.path.lexists(retained):exclusive(retained,prior_raw)
    need(read_file(retained,1048576)==prior_raw,"GUEST_RESUME_ORIGINAL_CHANGED")
    prior.update(state="GUEST_TRANSFERRING",at_epoch=time.time())
    prior.pop("reason")
    cas(statepath,wire(prior),sha(prior_raw))
   state=prior
  else:cas(statepath,wire(state),sha(prior_raw)if prior_raw is not None else None)
  partial=directory/(run+".partial");captured=directory/(run+".captured.tar.gz");final=directory/(run+".tar.gz")
  volume="qf-backup-restore-"+run;volume_known=continuing
  restore_mount="type=volume,src="+volume+",dst=/restore"
  def status(name,reason=None):
   state.update(state=name,at_epoch=time.time())
   if reason:state["reason"]=reason
   cas(statepath,wire(state),sha(read_file(statepath,524288)));return state
  writer_yield=dict(deadline=None,left=MINI_WRITER_YIELD_ATTEMPTS)
  def verify_current(reason,exact=False,yield_writer=False):
   # Only the late guest checks, after a verified restore and complete transfer, may
   # wait for an existing data writer; each retry rereads the selector in full.
   while True:
    try:return verify_current_once(reason,exact)
    except Refusal as error:
     now=time.monotonic()
     if not yield_writer or error.code!='OTHER_DATA_WRITER':raise
     if writer_yield['deadline'] is None:writer_yield['deadline']=now+MINI_WRITER_YIELD_SECONDS
     if writer_yield['left']<=0 or now>=writer_yield['deadline']:raise
     writer_yield['left']-=1
     time.sleep(min(MINI_WRITER_YIELD_PAUSE,writer_yield['deadline']-now))
     # Waking at or past the deadline keeps the original conflict: no further retry or promotion.
     if time.monotonic()>=writer_yield['deadline']:raise
  def verify_current_once(reason,exact):
   current=docker.current(selector(plist,allow_stopped=True))
   if not guest_stage or exact:need(current==before,reason)
   else:need(same_guest_data_scope(state['instance'],current,state['guest_restore'].get('paper_model_source')),reason)
   if trials:need(docker.paper_trials_source(current)==trials,'PAPER_VOLUME_CHANGED')
   if formal:need(docker.formal_sources(current)==formal,'FORMAL_PAPER_VOLUME_CHANGED')
   if guest_stage:need(docker.data_storage(current)==state['data_storage'],'DATA_VOLUME_CHANGED')
  def transfer_checkpoint(offset,digest):
   state.update(received_bytes=offset,received_sha256=digest,transfer_stalls=0)
   status("GUEST_TRANSFERRING")
  def transfer_pending(blocker=None):
   if not advanced_transfer:
    state["transfer_stalls"]=state.get("transfer_stalls",0)+1
   reason="GUEST_TRANSFER_STALLED" if state["transfer_stalls"]>=2 else None
   if reason:state["transfer_alert"]=reason
   else:state.pop("transfer_alert",None)
   if blocker:state["transfer_blocked_by"]=blocker
   else:state.pop("transfer_blocked_by",None)
   status("GUEST_TRANSFERRING")
   response=dict(state="TRANSFER_PENDING",run_id=run,received_bytes=state["received_bytes"],
     total_bytes=state["guest_archive"]["bytes"],previous_verified_retained=state["previous_verified_retained"])
   if blocker:response["blocked_by"]=blocker
   if reason:response.update(state="TRANSFER_DELAYED",reason=reason)
   return response
  def init_restore(mode=None):
   nonlocal volume_known
   if mode!="resume":
    r=docker.call(["volume","inspect",volume])
    if r.returncode==0 or b"no such volume"not in r.stderr.lower():raise Refusal("RESTORE_VOLUME_UNKNOWN",True)
    r=docker.call(["volume","create","--label","qf.backup.run_id="+run,"--label","qf.backup.purpose=restore",volume])
    if r.returncode:raise Refusal("RESTORE_VOLUME_CREATE_UNKNOWN",True)
   volume_known=True
   # Only the new, labeled empty volume is writable by root.
   init=("from pathlib import Path;import os\np=Path('/restore')\n"
    "if list(p.iterdir()):raise SystemExit(2)\nos.chmod(p,0o700);os.chown(p,1000,1000)\n"
    "s=os.statvfs(p)\nif s.f_bavail*s.f_frsize<%d:raise SystemExit(2)\n"%(MINI_LIMITS["archive"]+MINI_LIMITS["data"]+MINI_LIMITS["manifest"]))
   r=docker.helper(run,"init",before["image"],[restore_mount],init,root=True,init_mode=mode)
   need(r.returncode==0,"VM_SPACE_OR_INIT_FAILED")
  advanced_transfer=False
  try:
   dm="type=volume,src="+before["data"]+",dst=/backup,readonly"
   cm=backup_code_mount(before)
   deps="type=volume,src="+before["deps"]+",dst=/deps,readonly"
   mounts=[dm,cm,deps]
   model_source_root=None;model_mounts=[]
   if PAPER_MODEL_SOURCE in before["mounts"]:
    model_source_root="/paper-model-source"
    model_volume=before["mounts"][PAPER_MODEL_SOURCE][0]
    model_mounts=[f"type=volume,src={model_volume},dst={model_source_root},readonly,volume-nocopy,volume-subpath=runtime"]
    mounts+=model_mounts
   if formal:
    mounts+=[f"type=volume,src={formal[role]['Name']},dst={path},readonly,volume-nocopy"
             for role,path in (('formal','/qf-paper'),('projection','/model-public'))]
   if trials:mounts+=[f"type=volume,src={trials['Name']},dst=/paper-trials,readonly,volume-nocopy"]
   if paper:mounts+=["type=volume,src="+paper_volume+",dst=/paper-source,readonly"]
   if prospective:mounts+=["type=volume,src="+prospective['volume']+",dst=/paper-prospective,readonly,volume-nocopy"]
   if unsigned_source:mounts+=["type=volume,src="+unsigned_source['volume']+",dst=/unsigned-source,readonly,volume-nocopy"]
   if not continuing:
    capture=helper_source("capture",source_check,paper_volume=paper_volume,paper_prospective=paper_prospective,
     unsigned_journal_source=unsigned_source,model_source_root=model_source_root,
     model_source_manifest=model_source_manifest,staged=guest_stage,paper_trials=trials,formal_sources=formal)
    if guest_stage:
     init_restore("resume" if init_original is not None else "create")
     r=docker.helper(run,"capture",before["image"],mounts+[restore_mount],capture,paper=bool(paper or trials))
    else:
     fd=os.open(partial,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
     with os.fdopen(fd,"wb")as out:
      r=docker.helper(run,"capture",before["image"],mounts,capture,stdout=out,paper=bool(paper or trials))
      out.flush();os.fsync(out.fileno())
    if r.returncode==MINI_CAPTURE_TIMEOUT_EXIT:
     raise Refusal("MINI_CAPTURE_DEADLINE",True)
    if r.returncode:
     reason=r.stderr.strip().splitlines()[-1:]
     raise Refusal(reason[0].decode()if reason in([b"WAIT_BUSY"],[b"WAIT_DEPENDENCY"])else"CAPTURE_FAILED")
    if guest_stage:
     state["guest_archive"]=decode(r.stdout)
     verify_current('INSTANCE_CHANGED_CAPTURE',exact=True)
     check_start();starts.close()  # Restore and transfer do not hold back history starts.
     r=docker.helper(run,"restore",before["image"],[restore_mount,cm,deps]+model_mounts,
      helper_source("restore",source_check,model_source_root=model_source_root,model_source_manifest=model_source_manifest,
       staged=True,guest_pin=state["guest_archive"]))
     need(r.returncode==0,"ISOLATED_RESTORE_FAILED")
     state["guest_restore"]=decode(r.stdout)
     need(state["guest_restore"].get("state")=="RESTORE_VERIFIED","FULL_RESTORE_REQUIRED")
     transfer_checkpoint(0,sha(b''))
   local_archive=partial
   if guest_stage:
    expected=state["guest_archive"];proof=state["guest_restore"]
    need(proof.get("state")=="RESTORE_VERIFIED","FULL_RESTORE_REQUIRED")
    need(guest_volume_exists(docker,run),"GUEST_STAGED_VOLUME_MISSING")
    if os.path.lexists(final) or os.path.lexists(captured):
     local_archive=final if os.path.lexists(final) else captured
     if local_archive==final:
      need(not os.path.lexists(captured) and os.path.lexists(directory/(run+".verified.json")),"GUEST_PROMOTION_CHANGED")
     need(not os.path.lexists(partial)and archive_pin(local_archive)=={k:expected[k] for k in ("bytes","sha256")},
      "GUEST_TRANSFER_HASH")
    else:
     previous_offset=state["received_bytes"]
     offset=receive_guest_archive(docker,run,before["image"],volume,partial,expected,
      previous_offset,state["received_sha256"],transfer_checkpoint)
     advanced_transfer=offset>previous_offset
     if offset<expected["bytes"]:
      return transfer_pending()
   with archive_reader(local_archive)as source:meta=validate_archive(source)
   if model_source_root:
    need(paper_model_record(meta.get("paper_model_source"))["manifest"]==model_source_manifest,"PAPER_MODEL_SOURCE_PIN")
   need(meta.get('unsigned_journal_source')==unsigned_source,'UNSIGNED_JOURNAL_CAPTURE_SCOPE')
   if unsigned_source:
    need(docker.unsigned_journal_source(unsigned_journal_volume,before,paper_volume,prospective)==unsigned_source,
      'UNSIGNED_JOURNAL_VOLUME_CHANGED')
   state['captured_inventory']=captured_inventory(meta)
   captured_pin=archive_pin(local_archive)
   need(meta.get("formal_sources")==formal,"FORMAL_PAPER_CAPTURE_SCOPE")
   need(meta.get("paper_trials_source")==trials,"PAPER_TRIALS_CAPTURE_SCOPE")
   need(meta.get("paper_volume")==paper_volume and meta.get("paper_prospective")==prospective,"PAPER_CAPTURE_SCOPE")
   if paper:need(docker.paper_source(paper_volume,before)==paper,"PAPER_VOLUME_CHANGED")
   if prospective:need(docker.paper_source(prospective['volume'],before,prospective['cohort'])==prospective_source,"PAPER_VOLUME_CHANGED")
   if guest_stage:
    check_start=admit_history(starts,selector(plist,allow_stopped=True,capture_gate=True),docker,plist)
    if check_start is None:return transfer_pending("HISTORY_START_ACTIVE")
   verify_current('INSTANCE_CHANGED_CAPTURE',yield_writer=guest_stage)
   if local_archive==partial:os.rename(partial,captured);fsync_dir(directory)
   if not guest_stage:
    status("CAPTURED")
    init_restore()
    with archive_reader(captured)as source:
     r=docker.helper(run,"restore",before["image"],[restore_mount,cm,deps]+model_mounts,
      helper_source("restore",source_check,model_source_root=model_source_root,model_source_manifest=model_source_manifest),input=source)
    need(r.returncode==0,"ISOLATED_RESTORE_FAILED");proof=decode(r.stdout)
   need(proof.get("state")=="RESTORE_VERIFIED"and proof.get("paper_volume")==paper_volume
    and proof.get("formal_sources")==formal and (not formal or proof.get("formal_projection_sha256")==meta["files"][PROJECTION_FILE]["sha256"])
    and proof.get("paper_trials_source")==trials and proof.get("paper_prospective")==prospective
    and (not prospective or proof.get("paper_qualification_originals")is True),"FULL_RESTORE_REQUIRED")
   if guest_stage:
    need(proof.get("files")==len(meta["files"])and proof.get("logical_bytes")==meta["logical_bytes"],
     "GUEST_RESTORE_ARCHIVE_SCOPE")
   if model_source_root:
    restored_model=proof.get("paper_model_source")
    need(restored_model==meta["paper_model_source"] and (source_check is not None
     or restored_model==before.get("paper_model_source")),"PAPER_MODEL_SOURCE_RESTORE")
   if unsigned_source:
    unsigned_proof=proof.get('unsigned_journal')or {}
    need(unsigned_proof.get('source')==unsigned_source
      and unsigned_proof.get('sha256')==meta['files'][UNSIGNED_JOURNAL]['sha256']
      and type(unsigned_proof.get('rows'))is int and unsigned_proof['rows']>0,'UNSIGNED_JOURNAL_RESTORE_SCOPE')
    need(docker.unsigned_journal_source(unsigned_journal_volume,before,paper_volume,prospective)==unsigned_source,
      'UNSIGNED_JOURNAL_VOLUME_CHANGED')
   frozen_members=sum(frozen_paper_spec(n)is not None for ns in (meta["directories"],meta["files"]) for n in ns)
   if frozen_members:
    r=docker.helper(run,"paper-owners",before["image"],[restore_mount],
     helper_source("paper-owners",staged=guest_stage),root=True)
    need(r.returncode==0 and decode(r.stdout)==frozen_members,"PAPER_FROZEN_RESTORE_OWNERS")
    proof["frozen_paper_members_with_verified_owners"]=frozen_members
   if not guest_stage:docker.remove_volume(volume,run);volume_known=False
   verify_current('INSTANCE_CHANGED_PROMOTE',yield_writer=guest_stage)
   # A writer yield may outlast the earlier unsigned check: recheck its original identity.
   if unsigned_source:need(docker.unsigned_journal_source(unsigned_journal_volume,before,paper_volume,prospective)==unsigned_source,
     'UNSIGNED_JOURNAL_VOLUME_CHANGED')
   if paper:need(docker.paper_source(paper_volume,before)==paper,"PAPER_VOLUME_CHANGED")
   if prospective:need(docker.paper_source(prospective['volume'],before,prospective['cohort'])==prospective_source,"PAPER_VOLUME_CHANGED")
   if guest_stage:check_start()
   state["last_verified"]=promote(directory,state,proof,state['instance'],index_pin,index,seed,captured_pin)
   if guest_stage:starts.close()
   if guest_stage:
    state.pop("transfer_alert",None)
    state.pop("transfer_blocked_by",None)
    state["guest_cleanup_pending"]=True
   status("VERIFIED")
   if guest_stage:
    try:cleanup_guest_volume(docker,run)
    except Refusal:return state
    state["guest_cleanup_pending"]=False;volume_known=False
   state['storage_reclaim']=reclaim_storage(selected,runner)
   return status("VERIFIED")
  except Exception as error:
   unknown=(isinstance(error,Refusal)and error.unknown)or state.get("state")=="GUEST_TRANSFERRING"
   code=error.code if isinstance(error,Refusal)else"BACKUP_FAILED"
   if state.get("state")=="GUEST_TRANSFERRING":
    # A competing writer blocks promotion. Keep the already restored archive
    # and checkpoint so the next attempt can recheck the original identities.
    # Retain a validated guest archive across a controller restart. Admission still
    # requires fresh proof before any future use of the same run.
    transient=code in {"HISTORY_START_PAIR","HISTORY_START_GATE_CHANGED",
     "HISTORY_MONITOR_NOT_BOUND","HISTORY_START_UNCONFIRMED","HISTORY_GATE_INSTANCE",
     "DOCKER_RESULT_UNKNOWN","GUEST_VOLUME_UNAVAILABLE","WAIT_DEPENDENCY","SOURCE_UNVERIFIED",
     "DATA_WRITER_LIST_UNKNOWN","DATA_WRITER_MOUNTS_UNKNOWN","OTHER_DATA_WRITER","PAPER_VOLUME_MISSING",
     "UNSIGNED_JOURNAL_VOLUME_MISSING","RESTORE_VOLUME_INSPECT","DATA_VOLUME_UNAVAILABLE"}
    if transient or isinstance(error,OSError) and error.errno in {errno.EIO,errno.EINTR,errno.ENOSPC,errno.EAGAIN,errno.ETIMEDOUT}:
     return transfer_pending(code if transient else type(error).__name__)
   if(directory/(run+".verified.json")).exists():unknown=True
   if not unknown:
    if volume_known:
     try:docker.remove_volume(volume,run)
     except Exception:unknown=True
    if not unknown:
     for own in(partial,captured):
      if own.exists():archive_pin(own);own.unlink();fsync_dir(directory)
   return status("INSPECT_REQUIRED"if unknown else code if code in("WAIT_BUSY","WAIT_DEPENDENCY")else"FAILED",code)

def failure_path(directory,hub=False):
 return (Path(directory)/'hub'if hub else Path(directory))/'LAST_FAILURE.json'

def preserve_unknown_alert(path,previous):
 """Keep the unconfirmed attempt addressable when its mutable slot changes."""
 if previous.get("alarm_delivery")!="UNKNOWN":return
 # Only the original send identity is needed to compare bodies in its issue.
 receipt={k:v for k,v in previous.items() if k.startswith("alarm_") or k in
  ("source","reason","first_failure_at_epoch","reference_sha256")}
 if not all(key in receipt for key in ("alarm_target","alarm_body_sha256","alarm_attempt_at_epoch")):
  receipt=previous  # Legacy slots may only identify distinct attempts by their original failure fields.
 raw=wire(receipt);saved=path.with_name(path.stem+".unknown-"+sha(raw)+".json")
 if saved.exists():
  need(read_file(saved,65536)==raw,"ALERT_RECEIPT_CONFLICT")
  fsync_dir(saved.parent)
 else:cas(saved,raw,None,resume=True)

def migrate_hub_failure(directory):
 """Caller holds root lock; preserve the legacy Hub slot before Mini can write."""
 path=failure_path(directory)
 if not path.exists():return
 raw=read_file(path,65536);value=decode(raw)
 if value.get('source','hub'if str(value.get('reason','')).startswith('HUB_')else'mini')!='hub':return
 source=private_dir(Path(directory)/'hub');target=failure_path(directory,True)
 with backup_lock(source):
  if target.exists():need(decode(read_file(target,65536))==value,'FAILURE_SLOT_MIGRATION_CONFLICT')
  if value.get('diagnostic',{}).get('state')=='PRESERVED':
   diagnostic=value['diagnostic'];body=read_file(Path(directory)/'LAST_FAILURE.stderr.raw',65536)
   need(diagnostic.get('path')=='LAST_FAILURE.stderr.raw'and len(body)==diagnostic.get('bytes')
    and sha(body)==diagnostic.get('sha256'),'FAILURE_DIAGNOSTIC_CHANGED')
   frozen=source/'LAST_FAILURE.stderr.raw'
   if frozen.exists():need(read_file(frozen,65536)==body,'FAILURE_SLOT_MIGRATION_CONFLICT')
   else:cas(frozen,body,None)
  if not target.exists():cas(target,raw,None)
  # Target and diagnostic are durable before retiring the old mutable JSON slot.
  fsync_dir(source);path.unlink();fsync_dir(directory)

def record_failure(directory,code,run=None,*,hub=False):
 """One bounded slot per existing source; no claim of remote delivery."""
 directory=private_dir(directory);hub=hub or code.startswith('HUB_')
 with backup_lock(directory):
  migrate_hub_failure(directory)
  source=private_dir(directory/'hub')if hub else directory
  with backup_lock(source)if hub else contextlib.nullcontext():
   return record_source_failure(directory,source,code,run,hub=hub)

def record_source_failure(directory,source,code,run,*,hub):
  # Caller holds root, then Hub when applicable, matching migration lock order.
  path=source/"LAST_FAILURE.json"
  raw=read_file(path,65536)if path.exists()else None;old=sha(raw)if raw else None
  value=dict(state="FAILED",reason=code,at_epoch=time.time(),alarm_delivery="PENDING_DELIVERY",
   run_id=run if hexval(run,32)else"UNKNOWN",diagnostic=dict(state="UNKNOWN",reason="NO_DIAGNOSTIC_FOR_RUN"))
  value["source"]="hub"if hub else"mini"
  # A mutable phase slot is evidence only for the explicitly supplied run.
  if hexval(run,32):
   phases=("capture",) if code=="CAPTURE_FAILED" else reversed(MINI_GUEST_PHASES)
   for phase in phases:
    meta=source/(phase+".stderr.json")
    if not meta.exists():continue
    try:
     diagnostic=decode(read_file(meta,65536))
     if diagnostic.get("run_id")!=run:continue
     body=read_file(source/(phase+".stderr.raw"),65536)
     need(diagnostic.get("phase")==phase and len(body)==diagnostic.get("bytes")
      and sha(body)==diagnostic.get("sha256"),"FAILURE_DIAGNOSTIC_CHANGED")
     frozen=source/"LAST_FAILURE.stderr.raw"
     cas(frozen,body,sha(read_file(frozen,65536))if frozen.exists()else None)
     value["diagnostic"]=dict(diagnostic,state="PRESERVED",path=frozen.name)
    except(OSError,ValueError,Refusal)as error:
     value["diagnostic"]["reason"]=getattr(error,"code",type(error).__name__)
    break
  try:
   _,index=read_index(directory);value["last_verified"]=index["history"][0]if index["history"]else index.get("seed")
  except Exception:value["last_verified"]="UNKNOWN"
  if hub:
   p=directory/'hub/LATEST_VERIFIED.json'
   value['last_verified']=decode(read_file(p,524288))if p.exists()else None
  prior=decode(raw)if raw else {}
  prior_source=prior.get("source",value['source'])
  if (prior_source==value["source"]and prior.get("reason")==code
      and prior.get("last_verified")==value["last_verified"]):
   for key in("first_failure_at_epoch","alarm_delivery","alarm_receipt","alarm_error",
    "alarm_target","alarm_body_sha256","alarm_attempt_at_epoch"):
    if key in prior:value[key]=prior[key]
   value.setdefault("first_failure_at_epoch",prior.get("at_epoch"))
  else:
   preserve_unknown_alert(path,prior)
   value["first_failure_at_epoch"]=value["at_epoch"]
  cas(path,wire(value),old)

def notify_failure(directory,gh,runner=None,*,hub=None):
 """Use the existing queue's coordination issue; preserve unknown sends."""
 directory=Path(directory);sources=(False,True)if hub is None else(hub,)
 if gh is None or not any(failure_path(directory,source).exists()for source in(False,True)):return
 with backup_lock(directory):
  migrate_hub_failure(directory)
  for source in sources:
   path=failure_path(directory,source)
   if not path.exists():continue
   with backup_lock(path.parent)if source else contextlib.nullcontext():
    raw=read_file(path,65536);v=decode(raw)
    if v.get("alarm_delivery")in("DELIVERED","UNKNOWN"):continue
    # Keep local diagnostics intact. Only fixed codes may reach the public thread.
    code=v.get("reason")
    if type(code)is not str or code not in (
     "DATA_BOUND","CAPTURE_FAILED","HUB_CAPTURE_FAILED","OTHER_DATA_WRITER","BACKUP_REFUSED",
     "HUB_BACKUP_REFUSED","MINI_CAPTURE_DEADLINE","ISOLATED_RESTORE_FAILED","GUEST_TRANSFER_STALLED",
     "HISTORY_START_UNCONFIRMED","PRIOR_UNKNOWN_INSPECT_ONLY","WAIT_DEPENDENCY"):
     code="UNKNOWN"
    body="【备份告警】"+("Hub"if source else"Mini")+" 本轮未通过验证。原因码 "+code+"。跟进见 #1228。"
    deliver_alert(path,gh,body,runner)

def deliver_alert(path,gh,body,runner=None):
 """Caller holds its slot lock; unknown sends are never blindly resent."""
 raw=read_file(path,65536);v=decode(raw)
 if gh is None or v.get("alarm_delivery")in("DELIVERED","UNKNOWN"):return v
 need(Path(gh).is_absolute(),"ALERT_EXECUTABLE_PATH")
 run=subprocess.run if runner is None else runner
 repositories=(ALERT_LEGACY_REPOSITORY,ALERT_FORMAL_REPOSITORY)
 repository=os.environ.get("QF_BACKUP_ALERT_REPOSITORY",ALERT_LEGACY_REPOSITORY)
 try:
  need(repository in repositories,"ALERT_REPOSITORY_INVALID")
  target=v.get("alarm_target")
  if target is None:
   # Same rule as tools/macos_claude_launch.current_issue: the single open issue
   # labelled loop-status, every page read; pull requests carrying the label do not count.
   r=run([str(gh),"api","repos/"+repository+"/issues?labels="+ALERT_STATUS_LABEL+"&state=open&per_page=100",
    "--paginate","--slurp"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
   need(r.returncode==0 and len(r.stdout)<=524288,"ALERT_QUEUE_UNAVAILABLE")
   pages=decode(r.stdout)
   need(type(pages)is list and all(type(page)is list for page in pages),"ALERT_QUEUE_BODY")
   numbers=[row.get("number")for page in pages for row in page if type(row)is dict and "pull_request" not in row]
   need(numbers,"ALERT_QUEUE_ENTRY_MISSING")
   need(len(numbers)==1 and type(numbers[0])is int and numbers[0]>0,"ALERT_QUEUE_ENTRY_AMBIGUOUS")
   target=dict(repository=repository,issue_number=numbers[0])
  # A frozen target retains its original spelling and issue number across transfer.
  need(type(target)is dict and target.get("repository") in repositories
   and type(target.get("issue_number"))is int and target["issue_number"]>0,"ALERT_TARGET_INVALID")
 except Exception as error:
  v["alarm_error"]=getattr(error,"code","ALERT_QUEUE_UNAVAILABLE")
  cas(path,wire(v),sha(raw));return v
 v.update(alarm_target=target,alarm_body_sha256=sha(body.encode()),
  alarm_attempt_at_epoch=time.time(),alarm_delivery="UNKNOWN")
 cas(path,wire(v),sha(raw));issue=str(target["issue_number"])
 try:
  r=run([str(gh),"api","--method","POST",
   "repos/"+repository+"/issues/"+issue+"/comments","--input","-"],input=wire(dict(body=body)),
   stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
  receipt=decode(r.stdout)if r.returncode==0 else{}
  number=receipt.get("id");url=receipt.get("html_url")
  if type(number)is int and number>0 and url=="https://github.com/"+repository+"/issues/"+issue+"#issuecomment-"+str(number):
   v["alarm_delivery"]="DELIVERED";v["alarm_receipt"]=dict(id=number,url=url,at_epoch=time.time())
  else:v["alarm_error"]="DELIVERY_UNCONFIRMED"
 except Exception:v["alarm_error"]="DELIVERY_UNCONFIRMED"
 cas(path,wire(v),sha(read_file(path,65536)));return v

def notify_stale_busy(directory,gh,stale_after,*,hub=False,runner=None):
 """Age the existing verified pointer, not the current busy attempt."""
 directory=Path(directory)/"hub"if hub else Path(directory);physical(directory)
 index=directory/"LATEST_VERIFIED.json";now=time.time();last=None
 if index.exists():
  value=decode(read_file(index,524288))
  if hub:last=value
  else:
   need(value.get("schema")==SCHEMA and type(value.get("history"))is list,"INDEX_SHAPE")
   if value["history"]:last=value["history"][0]
 if last is not None:
  need(type(last)is dict,"INDEX_SHAPE")
  since=last.get("source_at_epoch"if hub else"at_epoch")
  reference=dict(last_verified=last)
 else:
  # backup.lock is never written/touched: its mtime survives repeated starts,
  # including capture WAIT_BUSY runs that replace RUN_STATE.at_epoch.
  lock=physical(directory/"backup.lock");since=lock.stat().st_mtime
  reference=dict(no_verified_since_epoch=since)
 need(type(since)in(int,float)and 0<since<=now,"BACKUP_AGE_UNKNOWN")
 age=now-since
 if age<stale_after:return dict(state="FRESH"if last is not None else"WITHIN_GRACE",
  age_seconds=age,stale_after_seconds=stale_after)
 # The backup lock is precisely the busy resource. A separate bounded alert
 # slot/lock preserves its writer's state and the real failure diagnostic.
 with backup_lock(directory,"WAIT_BUSY_ALERT.lock"):
  path=directory/"WAIT_BUSY_ALERT.json";raw=read_file(path,65536)if path.exists()else None
  old=decode(raw)if raw else{};identity=sha(wire(reference))
  if old.get("reference_sha256")!=identity:
   preserve_unknown_alert(path,old)
   old=dict(state="WAIT_BUSY",reason="BACKUP_STALE",source="hub"if hub else"mini",
    reference_sha256=identity,reference=reference,at_epoch=now,stale_after_seconds=stale_after,
    alarm_delivery="PENDING_DELIVERY")
   cas(path,wire(old),sha(raw)if raw else None)
  threshold=str(stale_after)if type(stale_after)is int else"UNKNOWN"
  body=("【备份告警】"+("Hub"if hub else"Mini")+" WAIT_BUSY。已连续 "+str(round(age))
   +" 秒无新验证备份，阈值 "+threshold+" 秒。跟进见 #1228。")
  value=deliver_alert(path,gh,body,runner)
  return dict(state="STALE",age_seconds=age,stale_after_seconds=stale_after,
   alarm_delivery=value["alarm_delivery"]if gh else"NOT_CONFIGURED")

HUB_SCHEMA = "qf.hub-state-backup.v1"
HUB_MANIFEST = "_QF_HUB_MANIFEST.json"

def hub_sql_summary(path,deadline):
 """Read restored/snapshotted DBs only; never return row values or credentials."""
 # Completed, private backup files have no live writer or required WAL sidecar.
 # immutable is deliberately never used on any source/production database.
 with contextlib.closing(sqlite3.connect(physical(path).as_uri()+"?mode=ro&immutable=1",uri=True,timeout=3))as c:
  c.execute("PRAGMA query_only=ON");c.execute("PRAGMA trusted_schema=OFF")
  c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
  need(c.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"HUB_SQLITE_INTEGRITY")
  names=[r[0]for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
  return {n:c.execute('SELECT count(*) FROM "'+n.replace('"','""')+'"').fetchone()[0]for n in names}

def hub_empty_native_journal_bytes(raw):
 """Exact EntryGuard + LIVE WorkerPermit initialization; no erased-row heuristic."""
 need(type(raw)is bytes and 0<len(raw)<=LIMITS['file'],'HUB_EMPTY_JOURNAL_BOUND')
 schema=(
  'CREATE TABLE signals (key TEXT PRIMARY KEY, at TEXT NOT NULL)',
  'CREATE TABLE order_bindings (pair TEXT, order_id TEXT, signal_at TEXT, kind TEXT, at TEXT, PRIMARY KEY(pair,order_id))',
  'CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,phase TEXT NOT NULL,order_id TEXT,reason TEXT NOT NULL)',
  "CREATE UNIQUE INDEX live_request_pair_order ON account_native_requests(json_extract(body,'$.pair'),order_id)",
  'CREATE TABLE account_native_cancel_terminal(order_id TEXT PRIMARY KEY,client_id TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
 with contextlib.closing(sqlite3.connect(':memory:'))as expected,contextlib.closing(sqlite3.connect(':memory:'))as c:
  for sql in schema:expected.execute(sql)
  c.deserialize(raw);c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF')
  need(c.execute('PRAGMA quick_check').fetchall()==[('ok',)],'HUB_EMPTY_JOURNAL_INTEGRITY')
  query='SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name'
  actual=c.execute(query).fetchall()
  if any(name=='account_native_peer_inputs' for _,name,_,_ in actual):
   peer_sql='CREATE TABLE account_native_peer_inputs(client_id TEXT PRIMARY KEY,body_sha256 TEXT NOT NULL,observation TEXT NOT NULL)'
   expected.execute(peer_sql);schema+=(peer_sql,)
  need(actual==expected.execute(query).fetchall(),'HUB_EMPTY_JOURNAL_SCHEMA')
  tables={sql.split()[2].split('(')[0]:0 for sql in schema if sql.startswith('CREATE TABLE')}
  need(all(c.execute('SELECT 1 FROM "'+name+'" LIMIT 1').fetchone()is None for name in tables),'HUB_EMPTY_JOURNAL_HISTORY')
  need(c.execute('PRAGMA freelist_count').fetchone()==(0,)
   and c.execute('PRAGMA page_count').fetchone()[0]*c.execute('PRAGMA page_size').fetchone()[0]==len(raw),'HUB_EMPTY_JOURNAL_PAGES')
 return dict(bytes=len(raw),sha256=sha(raw),schema_sha256=sha(wire(actual)),tables=tables)

def hub_empty_native_journal(path,owner):
 """Read a quiescent worker-owned original without changing its journal or mode."""
 path=physical(path)
 for suffix in ('-wal','-shm','-journal'):need(not os.path.lexists(str(path)+suffix),'HUB_EMPTY_JOURNAL_SIDECAR')
 before=path.lstat()
 need(type(owner)is int and before.st_uid==owner and stat.S_ISREG(before.st_mode)
  and before.st_nlink==1 and not before.st_mode&0o022,'HUB_EMPTY_JOURNAL_OWNER')
 raw=read_file(path,LIMITS['file'],protected=False)
 proof=hub_empty_native_journal_bytes(raw)
 after=path.lstat();need(ident(before)==ident(after)and before.st_uid==after.st_uid,'HUB_EMPTY_JOURNAL_CHANGED')
 for suffix in ('-wal','-shm','-journal'):need(not os.path.lexists(str(path)+suffix),'HUB_EMPTY_JOURNAL_SIDECAR')
 return dict(proof,owner=owner,device=str(after.st_dev),inode=str(after.st_ino),
  mtime_ns=str(after.st_mtime_ns),ctime_ns=str(after.st_ctime_ns),mode=stat.S_IMODE(after.st_mode))

def hub_retirement_proof(raw,run,digest,record_sha):
 """Two retained Root retirement protocols, not a STOPPED/absence heuristic."""
 from datetime import datetime
 packet=decode(raw)
 need(type(packet)is dict and set(packet)=={'schema','kind','run_id','package_sha256','record_sha256','originals'}
  and packet['schema']=='qf.backup-never-loaded-retirement.v1'and packet['run_id']==run
  and packet['package_sha256']==digest and packet['record_sha256']==record_sha and type(packet['originals'])is dict,'HUB_RETIREMENT_BINDING')
 def original(name):
  ref=packet['originals'][name];need(type(ref)is dict and set(ref)=={'bytes','sha256','raw_b64'},'HUB_RETIREMENT_ORIGINAL')
  body=base64.b64decode(ref['raw_b64'],validate=True)
  need(len(body)==ref['bytes']and 0<len(body)<=LIMITS['file']and sha(body)==ref['sha256'],'HUB_RETIREMENT_ORIGINAL')
  return decode(body),ref
 if packet['kind']=='R187_IMPORT_FAILED':
  need(set(packet['originals'])=={'meta','quiet','sql','selection'},'HUB_RETIREMENT_ORIGINAL')
  m,_=original('meta');q,_=original('quiet');s,_=original('sql');done,_=original('selection')
  need(m['old_package_sha256']==digest and m['old_run_id']==run and m['old_record_sha256']==record_sha
   and m['uninitialized_predecessor']['kind']=='R185_EXECUTOR_IMPORT_FAILED'
   and hexval(m['uninitialized_predecessor']['selection_sha256'])and hexval(m['uninitialized_predecessor']['failure_sha256'])
   and m['preimages']['/opt/quant-fabric/14_ledgers/research_live_consumer_v1/'+digest+'/input/binding.json']==record_sha,'HUB_RETIREMENT_BINDING')
  need(q['old_run']==done['old_run']==run and q['new_run']==done['new_run']and q['new_run']!=run
   and re.fullmatch('live-[0-9a-f]{32}',q['new_run'])is not None and hexval(q['package_sha256'])and q['package_sha256']!=digest and q['record_rewritten']is False
   and q['flat']==dict(initialization='R185_EXECUTOR_IMPORT_FAILED',original_databases={'entry_attempts.sqlite3':{'absent':True},'trades.live.sqlite':{'absent':True}})
   and q['old_trades']=={'absent':True}and q['old_worker']=={'absent':True},'HUB_RETIREMENT_PREINITIALIZATION')
  need(hexval(q['scope_body_sha256'])and q['scope_body_sha256']==s['scope_body_sha256']==done['scope_body_sha256']
   and s['authorized_changed_cells']==(2 if m['old_policy_hash']!=q['policy_hash']else 1)
   and s['only_two_authorized_cells_changed']is(m['old_policy_hash']!=q['policy_hash'])
   and all(done[k]is True for k in ('old_record_preserved','new_record_preserved','scope_body_preserved','old_facts_retained'))
   and done['direct_order_commands']==0 and q['venue']['position_count']==q['venue']['open_order_count']==0,'HUB_RETIREMENT_COMMIT')
  times=[datetime.fromisoformat(d['atUTC'].replace('Z','+00:00'))for d in(q,s,done)]
  need(all(t.tzinfo is not None for t in times)and times[0]<=times[1]<=times[2],'HUB_RETIREMENT_COMMIT')
 elif packet['kind']=='FAILED_UNINITIALIZED_START':
  need(set(packet['originals'])in({'rotation','attempt','fault','venue'},
   {'rotation','attempt','fault','venue','journal'}),'HUB_RETIREMENT_ORIGINAL')
  event,_=original('rotation');attempt,ap=original('attempt');fault,fp=original('fault');venue,vp=original('venue')
  before=decode(base64.b64decode(event['before'],validate=True));after=decode(base64.b64decode(event['after'],validate=True))
  need(event['phase']=='SELECTED'and event['reason']=='FAILED_UNINITIALIZED_START'and event['old']==digest
   and hexval(event['next'])and event['next']!=digest and before['selected_package_sha256']==digest
   and before['preflight']['run_id']==run and before['preflight']['package_sha256']==digest
   and after['selected_package_sha256']==after['preflight']['package_sha256']==event['next']
   and after['preflight']['run_id']!=run and re.fullmatch('live-[0-9a-f]{32}',after['preflight']['run_id'])is not None,'HUB_RETIREMENT_COMMIT')
  need(event['retained_attempt_sha256']==ap['sha256']and event['retained_fault_sha256']==fp['sha256']
   and event['venue_original']==dict(path='/opt/quant-fabric/14_ledgers/research_live_consumer_v1/'+digest+'/control/failed_uninitialized_venue.json',bytes=vp['bytes'],sha256=vp['sha256'])
   and attempt==dict(schema_version=1,reason='CURRENT_TEST_PACKAGE',run_id=run,package_sha256=digest,
    plan_sha256=before['preflight']['plan_sha256'],preflight_sha256=sha(wire(before['preflight'])[:-1]))
   and fault['run_id']==run
   and fault['start_branch_paused']is True and type(fault['start_failures'])is int and fault['start_failures']>=2,'HUB_RETIREMENT_START_PROOF')
  if 'retained_start_identity_sha256'in event:
   identity=sha(wire(dict(limits=before['limits'],preflight=before['preflight']))[:-1])
   need(event['retained_start_identity_sha256']==fault['start_identity_sha256']==identity
    and event['retained_record_sha256']==record_sha
    and type(fault['reason'])is str and re.fullmatch('[a-z0-9_]{1,90}',fault['reason'])is not None,'HUB_RETIREMENT_START_PROOF')
   need(fault.get('preflight_sha256')==attempt['preflight_sha256']if 'preflight_sha256'in fault
    else fault['reason']=='live_same_run_restart_intent','HUB_RETIREMENT_START_PROOF')
  else:
   need(fault['reason']=='native_start_attempt_budget_exhausted'
    and attempt['preflight_sha256']==fault['preflight_sha256'],'HUB_RETIREMENT_START_PROOF')
  if 'journal'in packet['originals']:
   ref=packet['originals']['journal'];body=base64.b64decode(ref['raw_b64'],validate=True)
   need(set(ref)=={'bytes','sha256','raw_b64'}and len(body)==ref['bytes']and sha(body)==ref['sha256'],'HUB_RETIREMENT_ORIGINAL')
   proof=hub_empty_native_journal_bytes(body);pin=event['initialized_journal']
   need('retained_start_identity_sha256'in event and all(pin.get(k)==v for k,v in proof.items())
    and pin['owner']==before['limits']['uid'],'HUB_RETIREMENT_JOURNAL_BINDING')
  else:need('initialized_journal'not in event,'HUB_RETIREMENT_JOURNAL_MISSING')
  sources={}
  for ref in venue['original_sources']:
   body=base64.b64decode(ref['body_base64'],validate=True)
   need(len(body)==ref['bytes']and sha(body)==ref['sha256']and ref['endpoint']not in sources,'HUB_RETIREMENT_ORIGINAL')
   sources[ref['endpoint']]=decode(body)
  need(set(sources)=={'/fapi/v3/positionRisk','/fapi/v1/openOrders','/fapi/v1/positionSide/dual','/fapi/v1/multiAssetsMargin','/fapi/v3/account'}
   and type(sources['/fapi/v3/account'])is dict and sources.get('/fapi/v3/positionRisk')==[]and sources.get('/fapi/v1/openOrders')==[]
   and sources.get('/fapi/v1/positionSide/dual',{}).get('dualSidePosition')is False
   and sources.get('/fapi/v1/multiAssetsMargin',{}).get('multiAssetsMargin')is False,'HUB_RETIREMENT_VENUE')
 else:need(False,'HUB_RETIREMENT_KIND')
 return packet

def hub_unloaded_binding(c,run,digest,retirement=None):
 """Retained consumer evidence only; absence never establishes an empty account."""
 row=c.execute('SELECT digest,status,record FROM runs WHERE run_id=?',(run,)).fetchone()
 need(row is not None and row[0]==digest and(row[1]in('PREPARED','STARTING','UNVERIFIED')or row[1]=='STOPPED'and retirement is not None),'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN')
 if row[1]=='STOPPED':
  try:hub_retirement_proof(retirement,run,digest,sha(row[2].encode()if type(row[2])is str else row[2]))
  except (ValueError,KeyError,TypeError):raise Refusal('HUB_RETIREMENT_ORIGINAL')from None
 record=decode(row[2]);need(record.get('run_id')==run and record.get('package_sha256')==digest
  and record.get('mode')=='LIVE'and record.get('loaded_runtime')=='UNKNOWN','HUB_MISSING_TRADES_BINDING')
 need(c.execute('SELECT 1 FROM order_events WHERE run_id=? LIMIT 1',(run,)).fetchone()is None,'HUB_MISSING_TRADES_ORDER_EVIDENCE')
 tables={r[0]for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
 if 'live_funding_v1'in tables:
  need(c.execute('SELECT 1 FROM live_funding_v1 WHERE run_id=? LIMIT 1',(run,)).fetchone()is None,'HUB_MISSING_TRADES_ORDER_EVIDENCE')
 for table in ('account_gate_intents','live_venue_orders_v1','live_funding_v1'):
  if table not in tables:continue
  for raw, in c.execute('SELECT body FROM '+table):
   body=decode(raw)
   need(type(body)is dict,'HUB_MISSING_TRADES_ORDER_EVIDENCE')
   need(body.get('run_id')!=run and body.get('package_sha256')!=digest,'HUB_MISSING_TRADES_ORDER_EVIDENCE')
 return dict(run_id=run,package_sha256=digest,status=row[1],record_sha256=sha(row[2].encode()if type(row[2])is str else row[2]))

def hub_retired_missing(root,c,run,digest):
 base=root/'14_ledgers/research_live_consumer_v1'/digest;physical(base/'state')
 for name in ('loaded_runtime.json','guardian_heartbeat.json','trades.live.sqlite','trades.dryrun.sqlite'):
  for suffix in ('','-wal','-shm','-journal'):need(not os.path.lexists(base/'state'/(name+suffix)),'HUB_MISSING_TRADES_LOAD_EVIDENCE')
 path=base/'control/backup_never_loaded_retirement.json';need(os.path.lexists(path),'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN')
 raw=read_file(path,LIMITS['file'])
 binding=hub_unloaded_binding(c,run,digest,raw)
 packet=decode(raw);journal=base/'state/entry_attempts.sqlite3'
 if 'journal'in packet['originals']:
  event=decode(base64.b64decode(packet['originals']['rotation']['raw_b64'],validate=True))
  proof=hub_empty_native_journal(journal,event['initialized_journal']['owner'])
  need(proof==event['initialized_journal'],'HUB_RETIREMENT_JOURNAL_CHANGED')
 else:
  for suffix in ('','-wal','-shm','-journal'):need(not os.path.lexists(str(journal)+suffix),'HUB_MISSING_TRADES_LOAD_EVIDENCE')
 return dict(binding,packet=dict(bytes=len(raw),sha256=sha(raw),raw_b64=base64.b64encode(raw).decode()))

def hub_selected_missing(root,consumer,observation,run,digest):
 need(observation.get('phase')=='ON'and observation.get('run_id')==run and observation.get('actual_loaded_live')is False
  and observation.get('new_entries_allowed')is False,'HUB_MISSING_TRADES_STATUS')
 selected=read_file(root/'09_configs/research_executor_v1/live_switch.json',LIMITS['file']);value=decode(selected)
 need(value.get('run_id')==run and value.get('package_sha256')==digest
  and value.get('phase')==observation.get('phase'),'HUB_MISSING_TRADES_SELECTION')
 base=root/'14_ledgers/research_live_consumer_v1'/digest/'state';physical(base)
 for name in ('trades.live.sqlite','trades.live.sqlite-wal','trades.live.sqlite-shm','trades.live.sqlite-journal','loaded_runtime.json','guardian_heartbeat.json'):
  need(not os.path.lexists(base/name),'HUB_MISSING_TRADES_LOAD_EVIDENCE')
 with contextlib.closing(sqlite3.connect(physical(consumer).as_uri()+'?mode=ro',uri=True))as c:
  c.execute('PRAGMA query_only=ON');c.execute('BEGIN');binding=hub_unloaded_binding(c,run,digest)
 return dict(**binding,source=str(base/'trades.live.sqlite'),selection_sha256=sha(selected),
  observation={k:observation[k]for k in ('run_id','phase','actual_loaded_live','new_entries_allowed')},
  evidence='SELECTED_DATABASE_ABSENT_NO_RETAINED_LOAD_OR_ORDER_EVIDENCE',trading_state='UNKNOWN')

def hub_capture(out,root=Path('/opt/quant-fabric'),ledger=Path('/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json'),observe=None,*,reuse_hermes=None):
 """One current-state replica, SQLite backup API includes committed WAL pages.

 Each DB is transactionally consistent. These are not one global instant or a
 complete host image; restored exchange state still requires S26 reconciliation.
 The ledger is frozen at its first read; later revisions may proceed while the
 selected run must remain unchanged.
 """
 stage_started=time.monotonic()
 def stage(phase,name='',size=0,**metrics):print(json.dumps(dict(stage=phase,file=name,bytes=size,elapsed_seconds=round(time.monotonic()-stage_started,3),**metrics),separators=(',',':')),file=sys.stderr,flush=True)
 stage('status_begin')
 if observe is None:
  def observe():return decode(subprocess.check_output(['/usr/local/sbin/qf-live','status'],timeout=25))
 before=observe();run=before.get('run_id');deadline=time.monotonic()+480
 stage('status_done')
 need(before.get('phase')in('ON','OFF')and(before['phase']!='ON'or type(run)is str and bool(run)),'HUB_STATUS_UNKNOWN')
 sources={'intake.sqlite3':root/'14_ledgers/research_intake_v1/intake.sqlite3',
  'live_consumer.sqlite3':root/'14_ledgers/research_live_consumer_v1/consumer.sqlite3',
  'test_consumer.sqlite3':root/'14_ledgers/research_consumer_v1/consumer.sqlite3',
  'hermes.sqlite3':root/'09_configs/hermes/state.db'}
 missing=None;retirements={}
 with contextlib.closing(sqlite3.connect(physical(sources['live_consumer.sqlite3']).as_uri()+'?mode=ro',uri=True))as c:
  c.execute('PRAGMA query_only=ON');active_found=run is None
  for row in c.execute('SELECT run_id,record FROM runs'):
   record=decode(row[1]);digest=record.get('package_sha256')
   need(record.get('run_id')==row[0]and record.get('mode')=='LIVE'and hexval(digest),'HUB_RUN_BINDING')
   source=root/'14_ledgers/research_live_consumer_v1'/digest/'state/trades.live.sqlite'
   if row[0]==run:
    active_found=True
    if not os.path.lexists(source)and before.get('actual_loaded_live')is False:
     missing=hub_selected_missing(root,sources['live_consumer.sqlite3'],before,run,digest)
    else:physical(source)
   elif not os.path.lexists(source):
    # A missing historical loaded DB must not silently disappear from this set.
    status=c.execute('SELECT status FROM runs WHERE run_id=?',(row[0],)).fetchone()
    if status==('STOPPED',):retirements[digest]=hub_retired_missing(root,c,row[0],digest)
    else:hub_unloaded_binding(c,row[0],digest)
    for name in ('trades.live.sqlite-wal','trades.live.sqlite-shm','trades.live.sqlite-journal','loaded_runtime.json','guardian_heartbeat.json'):
     need(not os.path.lexists(source.parent/name),'HUB_MISSING_TRADES_LOAD_EVIDENCE')
   if os.path.lexists(source):sources['live_trades.'+digest+'.sqlite3']=source
  need(active_found,'HUB_RUN_MISSING')
 original=read_file(ledger,LIMITS['manifest']);ledger_value=decode(original)
 need(type(ledger_value.get('revision'))is int,'HUB_LEDGER_REVISION')
 manifest=dict(schema=HUB_SCHEMA,source_at_epoch=time.time(),run_id=run,engine=before.get('engine'),
  ledger_revision=ledger_value['revision'],scope='DATABASES_EXTANT_LIVE_TRADES_AND_HERMES_MEMORY_NOT_FULL_HOST',files={})
 if missing:
  need(any(n.startswith('live_trades.')for n in sources),'HUB_MISSING_TRADES_HISTORY_REQUIRED')
  manifest['selected_trades_missing']=missing
 if retirements:manifest['never_loaded_retirements']=retirements
 space=os.statvfs(root/'08_backups')
 estimated=sum(p.stat().st_size+(p.with_name(p.name+'-wal').stat().st_size if p.with_name(p.name+'-wal').exists()else 0)for p in sources.values())+len(original)
 # Reuse the existing 8GB data bound as a reserve; leave it free for live writers.
 need(space.f_bavail*space.f_frsize>=estimated+LIMITS['data'],'HUB_SOURCE_SPACE_LOW')
 need(not any((root/'08_backups').glob('.qf-state-*')),'HUB_STALE_TEMP_INSPECT')
 # Only project-local temporary snapshots; active databases, WAL/SHM and all
 # current backups remain untouched. No credentials/config files are selected.
 with tempfile.TemporaryDirectory(prefix='.qf-state-',dir=physical(root/'08_backups'))as tmp:
  tmp=Path(tmp);total=0
  for name,source in sources.items():
   stage('snapshot_begin',name)
   source=physical(source);target=tmp/name;started=time.monotonic()
   with contextlib.closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=3))as src,contextlib.closing(sqlite3.connect(target))as dst:
    src.execute('PRAGMA query_only=ON')
    # Pin WAL snapshots. For rollback journals, use backup's incremental locks
    # and restart-on-change instead of holding a read transaction across the DB.
    journal_mode=src.execute('PRAGMA journal_mode').fetchone()[0]
    if journal_mode=='wal':src.execute('BEGIN');src.execute('SELECT count(*) FROM sqlite_schema').fetchone()
    def progress(*_):
     need(time.monotonic()<=deadline,'HUB_CAPTURE_TIMEOUT');s=os.statvfs(root/'08_backups')
     need(s.f_bavail*s.f_frsize>=LIMITS['data'],'HUB_SOURCE_SPACE_LOW')
    src.backup(dst,pages=1024,progress=progress,sleep=.05)
   capture_seconds=time.monotonic()-started;os.chmod(target,0o600);total+=target.stat().st_size;need(total<=LIMITS['data'],'HUB_DATA_BOUND')
   stage('snapshot_done',name,target.stat().st_size)
   stage('integrity_begin',name,target.stat().st_size)
   tables=hub_sql_summary(target,deadline)
   stage('integrity_done',name,target.stat().st_size)
   stage('hash_begin',name,target.stat().st_size)
   h=hashlib.sha256()
   with target.open('rb')as f:
    for b in iter(lambda:f.read(1048576),b''):h.update(b)
   stage('hash_done',name,target.stat().st_size)
   manifest['files'][name]=dict(bytes=target.stat().st_size,sha256=h.hexdigest(),source=str(source),tables=tables,journal_mode=journal_mode,capture_seconds=capture_seconds)
  for name,rel in [('hermes_memory.md','memories/MEMORY.md'),('hermes_user.md','memories/USER.md')]:
   source=root/'09_configs/hermes'/rel;raw=read_file(source,LIMITS['file']);exclusive(tmp/name,raw)
   manifest['files'][name]=dict(bytes=len(raw),sha256=sha(raw),source=str(source))
  exclusive(tmp/'OPERATING_LEDGER.json',original)
  manifest['files']['OPERATING_LEDGER.json']=dict(bytes=len(original),sha256=sha(original),source=str(ledger))
  stage('status_check_begin')
  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')
  if missing:need(hub_selected_missing(root,sources['live_consumer.sqlite3'],after,run,missing['package_sha256'])==missing,'HUB_MISSING_TRADES_CHANGED')
  if retirements:
   with contextlib.closing(sqlite3.connect(physical(sources['live_consumer.sqlite3']).as_uri()+'?mode=ro',uri=True))as c:
    c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
    need({d:hub_retired_missing(root,c,r['run_id'],d)for d,r in retirements.items()}==retirements,'HUB_RETIREMENT_CHANGED')
  stage('status_check_done')
  # Reduce transfer bytes while retaining the existing gzip archive format.
  # Hub stdout completion is not Mini receipt; a write still blocked at timeout is uncounted.
  archive_started=time.monotonic();archive_cpu=time.process_time()
  def archive_progress(size,write_seconds,phase='archive_progress'):
   space=os.statvfs(root/'08_backups');need(space.f_bavail*space.f_frsize>=LIMITS['data'],'HUB_SOURCE_SPACE_LOW')
   stage(phase,size=size,archive_elapsed_seconds=round(time.monotonic()-archive_started,3),
    process_cpu_seconds=round(time.process_time()-archive_cpu,3),write_wall_seconds=round(write_seconds,3))
  output=BoundedWriter(out,LIMITS['archive'],archive_progress);stage('archive_begin')
  with gzip.GzipFile(fileobj=output,mode='wb',compresslevel=6)as zipped,tarfile.open(fileobj=zipped,mode='w|')as archive:
   for name in manifest['files']:
    if name=='hermes.sqlite3' and reuse_hermes=={k:manifest['files'][name][k]for k in ('bytes','sha256')}: # reuse-transport
     stage('archive_member_reused',name,reuse_hermes['bytes']);continue # reuse-transport
    stage('archive_member_begin',name,manifest['files'][name]['bytes'])
    archive.add(tmp/name,arcname=name,recursive=False)
    stage('archive_member_done',name,manifest['files'][name]['bytes'])
   stage('archive_member_begin',HUB_MANIFEST)
   raw=wire(manifest);info=tarfile.TarInfo(HUB_MANIFEST);info.size=len(raw);info.mode=0o600;archive.addfile(info,io.BytesIO(raw))
   stage('archive_member_done',HUB_MANIFEST,len(raw))
  archive_progress(output.total,output.write_seconds,'archive_done')

def hub_extract_member(archive,member,target):
 h=hashlib.sha256();count=0
 with target.open('xb')as out,archive.extractfile(member)as source:
  os.fchmod(out.fileno(),0o600)
  for block in iter(lambda:source.read(1048576),b''):
   count+=len(block);need(count<=member.size,'HUB_ARCHIVE_SIZE');h.update(block);out.write(block)
  out.flush();os.fsync(out.fileno())
 need(count==member.size,'HUB_ARCHIVE_SIZE')
 return dict(bytes=count,sha256=h.hexdigest())

def hub_restore(raw,directory,*,reuse_hermes=None,previous_archive=None,complete=None):
 """Cold readback in a private temporary directory; never restore production."""
 deadline=time.monotonic()+900;seen={};total=0;manifest=None
 allowed={'intake.sqlite3','live_consumer.sqlite3','test_consumer.sqlite3','hermes.sqlite3','hermes_memory.md','hermes_user.md','OPERATING_LEDGER.json'}
 with tempfile.TemporaryDirectory(prefix='.hub-readback-',dir=directory)as tmp:
  tmp=Path(tmp)
  with tarfile.open(fileobj=io.BytesIO(raw)if isinstance(raw,bytes)else raw,mode='r|gz')as archive:
   for member in archive:
    need(member.isfile()and not member.issym()and not member.islnk()and member.name not in seen,'HUB_ARCHIVE_MEMBER')
    need((member.name in allowed|{HUB_MANIFEST}or re.fullmatch(r'live_trades\.[0-9a-f]{64}\.sqlite3',member.name))and 0<=member.size<=LIMITS['data'],'HUB_ARCHIVE_SCOPE')
    total+=member.size;need(total<=LIMITS['data']+LIMITS['manifest'],'HUB_DATA_BOUND')
    seen[member.name]=hub_extract_member(archive,member,tmp/member.name)
  need(HUB_MANIFEST in seen,'HUB_MANIFEST_MISSING');manifest=decode(read_file(tmp/HUB_MANIFEST,LIMITS['manifest']))
  need(manifest.get('schema')==HUB_SCHEMA and type(manifest.get('files'))is dict,'HUB_MANIFEST')
  need(allowed<=set(manifest['files']),'HUB_REQUIRED_DATABASES')
  omitted=set(manifest['files'])-seen.keys()
  if omitted=={'hermes.sqlite3'} and reuse_hermes is not None:
   name='hermes.sqlite3';member_pin={k:manifest['files'][name][k]for k in ('bytes','sha256')}
   need(member_pin==reuse_hermes and previous_archive is not None and complete is not None,'HUB_REUSED_MEMBER_CHANGED')
   need(total+member_pin['bytes']<=LIMITS['data']+LIMITS['manifest'],'HUB_DATA_BOUND')
   with previous_archive.open('rb')as earlier,tarfile.open(fileobj=earlier,mode='r|gz')as archive:
    for member in archive:
     if member.name==name:
      need(member.isfile()and member.size==member_pin['bytes'],'HUB_REUSED_MEMBER_CHANGED')
      seen[name]=hub_extract_member(archive,member,tmp/name)
      break
   need(seen.get(name)==member_pin,'HUB_REUSED_MEMBER_CHANGED')
  need(set(manifest['files'])==set(seen)-{HUB_MANIFEST},'HUB_ARCHIVE_FILES')
  for name,pin in manifest['files'].items():
   need(seen[name]=={k:pin[k]for k in ('bytes','sha256')},'HUB_FILE_CHANGED')
   if name.endswith('.sqlite3'):need(hub_sql_summary(tmp/name,deadline)==pin['tables'],'HUB_TABLE_COUNTS_CHANGED')
  ledger=decode(read_file(tmp/'OPERATING_LEDGER.json',LIMITS['manifest']))
  need(ledger['revision']==manifest['ledger_revision'],'HUB_LEDGER_CHANGED')
  if manifest.get('run_id')is not None:
   with contextlib.closing(sqlite3.connect((tmp/'live_consumer.sqlite3').as_uri()+'?mode=ro&immutable=1',uri=True))as c:
    c.execute('PRAGMA query_only=ON');row=c.execute('SELECT record FROM runs WHERE run_id=?',(manifest['run_id'],)).fetchone()
   need(row is not None,'HUB_RUN_MISSING');record=decode(row[0]);digest=record.get('package_sha256')
   need(record.get('mode')=='LIVE'and record.get('run_id')==manifest['run_id']and hexval(digest),'HUB_RUN_BINDING')
   missing=manifest.get('selected_trades_missing')
   if 'selected_trades_missing'not in manifest:need('live_trades.'+digest+'.sqlite3'in manifest['files'],'HUB_TRADES_BINDING')
   else:
    need(type(missing)is dict and set(missing)=={'run_id','package_sha256','status','record_sha256','source','selection_sha256','observation','evidence','trading_state'},'HUB_MISSING_TRADES_MANIFEST')
    with contextlib.closing(sqlite3.connect((tmp/'live_consumer.sqlite3').as_uri()+'?mode=ro&immutable=1',uri=True))as c:
     c.execute('PRAGMA query_only=ON');binding=hub_unloaded_binding(c,manifest['run_id'],digest)
    need(all(missing.get(k)==v for k,v in binding.items())and hexval(missing.get('selection_sha256'))
     and missing['observation']==dict(run_id=manifest['run_id'],phase='ON',actual_loaded_live=False,new_entries_allowed=False)
     and missing['observation']['actual_loaded_live']is False and missing['observation']['new_entries_allowed']is False
     and missing['evidence']=='SELECTED_DATABASE_ABSENT_NO_RETAINED_LOAD_OR_ORDER_EVIDENCE'
     and missing['trading_state']=='UNKNOWN','HUB_MISSING_TRADES_BINDING')
    need('live_trades.'+digest+'.sqlite3'not in manifest['files']and any(n.startswith('live_trades.')for n in manifest['files']),'HUB_MISSING_TRADES_HISTORY_REQUIRED')
    need(Path(missing['source']).parts[-5:]==('14_ledgers','research_live_consumer_v1',digest,'state','trades.live.sqlite'),'HUB_TRADES_BINDING')
  else:need('selected_trades_missing'not in manifest,'HUB_MISSING_TRADES_BINDING')
  for name,pin in manifest['files'].items():
   if name.startswith('live_trades.'):
    digest=name.split('.')[1];source=Path(pin['source'])
    need(source.parts[-5:]==('14_ledgers','research_live_consumer_v1',digest,'state','trades.live.sqlite'),'HUB_TRADES_BINDING')
  if 'never_loaded_retirements'in manifest:
   retired=manifest['never_loaded_retirements'];need(type(retired)is dict and retired,'HUB_RETIREMENT_BINDING')
   with contextlib.closing(sqlite3.connect((tmp/'live_consumer.sqlite3').as_uri()+'?mode=ro&immutable=1',uri=True))as c:
    c.execute('PRAGMA query_only=ON')
    for digest,r in retired.items():
     need(hexval(digest)and type(r)is dict and set(r)=={'run_id','package_sha256','status','record_sha256','packet'}
      and r['run_id']!=manifest.get('run_id')and 'live_trades.'+digest+'.sqlite3'not in manifest['files'],'HUB_RETIREMENT_BINDING')
     pin=r['packet'];need(type(pin)is dict and set(pin)=={'bytes','sha256','raw_b64'},'HUB_RETIREMENT_ORIGINAL')
     raw=base64.b64decode(pin['raw_b64'],validate=True)
     need(0<len(raw)<=LIMITS['file']and len(raw)==pin['bytes']and sha(raw)==pin['sha256'],'HUB_RETIREMENT_ORIGINAL')
     need(dict(hub_unloaded_binding(c,r['run_id'],digest,raw),packet=pin)==r and r['status']=='STOPPED','HUB_RETIREMENT_BINDING')
  if omitted:
   with complete.open('xb')as out:
    os.fchmod(out.fileno(),0o600)
    with gzip.GzipFile(fileobj=BoundedWriter(out,LIMITS['archive']),mode='wb',compresslevel=6)as zipped,tarfile.open(fileobj=zipped,mode='w|')as archive:
     for name in (*manifest['files'],HUB_MANIFEST):
      archive.add(tmp/name,arcname=name,recursive=False)
    out.flush();os.fsync(out.fileno())
 result=dict(state='RESTORE_VERIFIED',schema=HUB_SCHEMA,source_at_epoch=manifest['source_at_epoch'],
  run_id=manifest.get('run_id'),ledger_revision=manifest['ledger_revision'],files=manifest['files'],
  scope=manifest['scope'],global_atomic_snapshot=False,exchange_reconciliation_still_required=True)
 if 'selected_trades_missing'in manifest:result['selected_trades_missing']=manifest['selected_trades_missing']
 if 'never_loaded_retirements'in manifest:result['never_loaded_retirements']=manifest['never_loaded_retirements']
 return result

def hub_helper_source(request):
 imports='from pathlib import Path\nimport base64,contextlib,fcntl,sqlite3,tempfile,subprocess,tarfile,gzip,io,hashlib,json,os,re,stat,time,sys,traceback\n'
 constants='LIMITS='+repr(HUB_LIMITS)+'\nHUB_SCHEMA='+repr(HUB_SCHEMA)+'\nHUB_MANIFEST='+repr(HUB_MANIFEST)+'\n'
 functions_for_hub=(Refusal,need,sha,wire,decode,hexval,ident,physical,read_file,archive_reader,archive_pin,fsync_dir,exclusive,private_dir,backup_lock,BoundedWriter,hub_sql_summary,hub_empty_native_journal_bytes,hub_empty_native_journal,hub_retirement_proof,hub_unloaded_binding,hub_retired_missing,hub_selected_missing,hub_capture,hub_archive_pin,hub_remote_archive)
 sources=[]
 for function in functions_for_hub:
  source=inspect.getsource(function)
  if 'reuse_hermes' not in request and function in (hub_capture,hub_remote_archive):
   # Original refusals carry the helper's exact hash and frame positions.
   source=''.join(line for line in source.splitlines(keepends=True)if not line.rstrip().endswith('# reuse-transport'))
   source=source.replace(',*,reuse_hermes=None','').replace(',reuse_hermes=None','').replace(',**capture_options','')
  sources.append(source)
 functions='\n\n'.join(sources)
 return imports+constants+functions+'\nREQUEST='+repr(request)+'\ntry:\n result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)\n if result is not None:sys.stdout.buffer.write(wire(result));sys.stdout.buffer.flush()\nexcept Exception as e:\n print(json.dumps(dict(code=getattr(e,"code","HUB_CAPTURE_FAILED"),error_class=type(e).__name__,sqlite_error=getattr(e,"sqlite_errorname",None),frames=[dict(file=f.filename,line=f.lineno,function=f.name)for f in traceback.extract_tb(e.__traceback__)])),file=sys.stderr);raise SystemExit(2)\n'

def hub_archive_pin(path):
 """Hash a private archive in bounded memory, including the prior generation."""
 return archive_pin(path,hub=True)['sha256']

def hub_remote_archive(run,action,*,expected=None,offset=0,prefix=None,out=None,
 root=Path('/opt/quant-fabric'),ledger=Path('/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json'),observe=None,empty_capture_only=False,reuse_hermes=None):
 """One immutable project archive per original run; no remote daemon or keys."""
 need(hexval(run,32)and action in('prepare','read','cleanup'),'HUB_TRANSFER_SCOPE')
 if reuse_hermes is not None: # reuse-transport
  need(action=='prepare'and type(reuse_hermes)is dict and set(reuse_hermes)=={'bytes','sha256'} and type(reuse_hermes['bytes'])is int # reuse-transport
   and 0<reuse_hermes['bytes']<=LIMITS['data'] and hexval(reuse_hermes['sha256']),'HUB_REUSED_MEMBER_SCOPE') # reuse-transport
 capture_options={'reuse_hermes':reuse_hermes}if reuse_hermes is not None else {} # reuse-transport
 parent=physical(root/'08_backups');folder=parent/('.qf-transfer-'+run)
 if action=='cleanup'and not folder.exists():return dict(state='CLEANED',run_id=run)
 need(action=='prepare'or folder.exists(),'HUB_REMOTE_MISSING')
 folder=private_dir(folder)
 with backup_lock(folder):
  final=folder/'archive.tar.gz';partial=folder/'archive.partial';meta=folder/'archive.json'
  need(type(empty_capture_only)is bool,'HUB_TRANSFER_SCOPE')
  if empty_capture_only:
   need(action=='prepare'and expected is None,'HUB_TRANSFER_SCOPE')
   need(not os.path.lexists(partial),'HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT')
   need({p.name for p in folder.iterdir()}<={'backup.lock'},'HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY')
  if action=='cleanup':
   need(type(expected)is dict and set(expected)=={'schema','run_id','bytes','sha256'}
    and type(expected['schema'])is int and expected['schema']==1 and expected['run_id']==run
    and type(expected['bytes'])is int and 0<expected['bytes']<=LIMITS['archive']and hexval(expected['sha256']),'HUB_REMOTE_PIN_REQUIRED')
   names={p.name for p in folder.iterdir()}
   need(names<={'backup.lock','archive.tar.gz','archive.json'},'HUB_REMOTE_EXTRA_INSPECT')
   if meta.name in names:need(decode(read_file(meta,4096))==expected,'HUB_REMOTE_CHANGED')
   if final.name in names:
    need(hub_archive_pin(final)==expected['sha256']and final.stat().st_size==expected['bytes'],'HUB_REMOTE_CHANGED')
   # Previous cleanup may have removed any prefix of these same bound objects.
   for p in(final,meta,folder/'backup.lock'):
    if p.name in names:p.unlink()
   fsync_dir(folder);folder.rmdir();fsync_dir(parent)
   return dict(state='CLEANED',run_id=run)
  if not final.exists():
   need(action=='prepare'and expected is None,'HUB_REMOTE_MISSING')
   need(not partial.exists(),'HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT')
   with partial.open('xb')as stream:
    created=ident(os.fstat(stream.fileno()))[:2]
    try:
     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe,**capture_options)
     stream.flush();os.fsync(stream.fileno())
    except BaseException:
     # A known failed capture must not poison its next scheduled attempt.
     # Unknown/pre-existing partials still require inspection, never replacement.
     with contextlib.suppress(OSError):
      if ident(partial.lstat())[:2]==created:
       partial.unlink();fsync_dir(folder)
     raise
   os.rename(partial,final);fsync_dir(folder)
  pin=dict(schema=1,run_id=run,bytes=final.stat().st_size,sha256=hub_archive_pin(final))
  if meta.exists():need(decode(read_file(meta,4096))==pin,'HUB_REMOTE_CHANGED')
  else:need(action=='prepare'and expected is None,'HUB_REMOTE_DESCRIPTOR_MISSING');exclusive(meta,wire(pin))
  if expected is not None:need(expected==pin,'HUB_REMOTE_CHANGED')
  if action=='prepare':return pin
  need(expected==pin,'HUB_REMOTE_PIN_REQUIRED')
  need(type(offset)is int and 0<=offset<=pin['bytes']and hexval(prefix),'HUB_TRANSFER_OFFSET')
  with os.fdopen(os.open(final,os.O_RDONLY|os.O_NOFOLLOW),'rb')as stream:
   before=ident(os.fstat(stream.fileno()));h=hashlib.sha256();left=offset
   while left:
    data=stream.read(min(left,1048576));need(bool(data),'HUB_REMOTE_CHANGED');h.update(data);left-=len(data)
   need(h.hexdigest()==prefix,'HUB_PARTIAL_CHANGED')
   left=min(16*1048576,pin['bytes']-offset)
   while left:
    data=stream.read(min(left,1048576));need(bool(data),'HUB_REMOTE_CHANGED')
    need(out.write(data)==len(data),'HUB_TRANSFER_SHORT_WRITE');left-=len(data)
   out.flush();need(before==ident(os.fstat(stream.fileno()))==ident(final.lstat()),'HUB_REMOTE_CHANGED')

def hub_remote_call(directory,run,ssh_config,request,*,runner=None,out=None,timeout=900):
 target=subprocess.PIPE if out is None else out
 helper=hub_helper_source(request).encode()
 try:
  result=(subprocess.run if runner is None else runner)(['/usr/bin/ssh','-T','-F',str(ssh_config),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','-o','ConnectTimeout=8','qf-hub-root','nice -n 19 ionice -c 3 /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -S -B -'],input=helper,stdout=target,stderr=subprocess.PIPE,timeout=timeout)
 except subprocess.TimeoutExpired as error:
  if out is not None:out.flush();os.fsync(out.fileno())
  diagnostic=stderr_diagnostic(error.stderr,None,True,type(error).__name__)
  diagnostic.update(timeout_seconds=error.timeout,stdout_bytes=os.fstat(out.fileno()).st_size if out is not None else 0)
  phase_stderr(directory,run,'capture',diagnostic)
  raise Refusal('HUB_TRANSFER_TIMEOUT'if request['action']=='read'else'HUB_CAPTURE_TIMEOUT')from error
 diagnostic=stderr_diagnostic(result.stderr,result.returncode)
 if request['action']=='prepare':
  diagnostic.update(stdout_bytes=len(result.stdout)if type(result.stdout)is bytes else None,helper_sha256=sha(helper),request=request)
 phase_stderr(directory,run,'capture',diagnostic)
 if result.returncode:
  try:
   last=decode((result.stderr or b'').splitlines()[-1]);code=last.get('code')if type(last)is dict else None
  except (ValueError,IndexError):code=None
  raise Refusal(code if type(code)is str and re.fullmatch('[A-Z][A-Z0-9_]{0,95}',code)else'HUB_CAPTURE_FAILED')
 if out is None:
  need(len(result.stdout)<=4096,'HUB_REMOTE_RESPONSE_BOUND');return decode(result.stdout)

def hub_prepare_request(run,reuse_hermes=None,*,empty_capture_only=False):
 request=dict(run=run,action='prepare')
 if empty_capture_only:request['empty_capture_only']=True
 if reuse_hermes is not None:request['reuse_hermes']=reuse_hermes
 return request

def hub_refusal_request(prior,saved):
 empty=type(saved)is dict and saved.get('empty_capture_only')is True
 request=hub_prepare_request(prior['run_id'],prior.get('reuse_hermes'),empty_capture_only=empty)
 need(saved==request,'HUB_SOURCE_REFUSAL_OUTPUT_UNKNOWN')
 return request

def hub_selection_refusal_frames(text,request):
 capture='     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe'
 capture+=',**capture_options)'if 'reuse_hermes'in request else ')'
 sites=[('<module>',' result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)'),
  ('hub_remote_archive',capture),
  ('hub_capture',"  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')"),('need',' if not ok: raise Refusal(code, diagnostic=diagnostic)')]
 return [dict(file='<stdin>',line=text[:text.index(line)].count('\n')+1,function=name)for name,line in sites]

def hub_truncated_selection_refusal_retry(prior,meta,raw):
 """Separate known-program/zero-output evidence; not a complete stderr claim."""
 run=prior['run_id'];saved=meta.get('request')
 need(prior['reason']=='HUB_SELECTION_CHANGED'and meta.get('run_id')==run
  and meta.get('phase')=='capture'and meta.get('returncode')==2
  and meta.get('partial')is False and meta.get('exception_type')is None
  and meta.get('truncated')is True and len(raw)==65536
  and meta.get('bytes')==len(raw)and meta.get('sha256')==sha(raw)
  and type(meta.get('observed_bytes'))is int and meta['observed_bytes']>len(raw)
  and hexval(meta.get('observed_sha256')),'HUB_SOURCE_REFUSAL_TRUNCATED_UNPROVEN')
 need(type(meta.get('stdout_bytes'))is int and meta['stdout_bytes']==0,'HUB_SOURCE_REFUSAL_OUTPUT_UNKNOWN')
 request=hub_refusal_request(prior,saved)
 # This exact Root program has one selection-change throw, before archive_begin.
 # Any source change requires its own evidence; never infer this from an error name.
 template=hub_helper_source(dict(run='0'*32,action='prepare'))
 need(sha(template.encode())=='2f82437ad6f647b92303b30dea0ca7e5c5e4a74d999ba254c1aad412f7a46642',
  'HUB_SOURCE_REFUSAL_TRUNCATED_HELPER_CHANGED')
 text=hub_helper_source(request)
 need(meta.get('helper_sha256')==sha(text.encode()),'HUB_SOURCE_REFUSAL_HELPER_CHANGED')
 lines=raw.splitlines()
 if not raw.endswith(b'\n'):lines=lines[:-1]
 rows=[decode(line)for line in lines]
 need(rows and all(type(row)is dict and type(row.get('stage'))is str and 'code'not in row
   and not row['stage'].startswith('archive_')for row in rows)
  and rows[0]['stage']=='status_begin'and any(row['stage']=='status_done'for row in rows),
  'HUB_SOURCE_REFUSAL_PREFIX_UNKNOWN')
 proof=dict(run_id=run,reason=prior['reason'],diagnostic_sha256=sha(raw),stdout_bytes=0,
  helper_sha256=meta['helper_sha256'],request=request,
  evidence='PINNED_PRE_ARCHIVE_PROGRAM_ZERO_STDOUT_TRUNCATED_PROGRESS',
  diagnostic_truncated=True,observed_bytes=meta['observed_bytes'],observed_sha256=meta['observed_sha256'],
  terminal_refusal_preserved=False,requires_remote_empty_capture=True)
 if 'terminal_refusal'in meta:
  terminal=meta['terminal_refusal']
  need(type(terminal)is dict and set(terminal)=={'bytes','sha256','raw_b64'}
   and type(terminal['bytes'])is int and 0<terminal['bytes']<=4096
   and type(terminal['raw_b64'])is str and len(terminal['raw_b64'])<=5464,'HUB_SOURCE_REFUSAL_TERMINAL_UNKNOWN')
  body=base64.b64decode(terminal['raw_b64'],validate=True)
  need(len(body)==terminal['bytes']and sha(body)==terminal['sha256'],'HUB_SOURCE_REFUSAL_TERMINAL_CHANGED')
  event=decode(body)
  frames=hub_selection_refusal_frames(text,request)
  need(type(event)is dict and event.get('code')==prior['reason']and event.get('error_class')=='Refusal'
   and event.get('frames')==frames,'HUB_SOURCE_REFUSAL_TERMINAL_CHANGED')
  proof.update(terminal_refusal_preserved=True,terminal_refusal=terminal)
 return proof

def hub_source_refusal_retry(directory,prior):
 """Only complete diagnostic or limited pinned-program refusal proof; never a reset."""
 if not(prior.get('state')=='INSPECT_REQUIRED'and prior.get('transfer_schema')in (1,2)
  and prior.get('reason')in('HUB_MISSING_TRADES_LOADED_OR_UNKNOWN','HUB_SELECTION_CHANGED')and hexval(prior.get('run_id'),32)
  and prior.get('remote')is None and not prior.get('remote_cleanup_pending')):return None
 run=prior['run_id']
 if any(os.path.lexists(directory/(run+s))for s in('.partial','.tar.gz','.verified.json')):return None
 try:
  meta=decode(read_file(directory/'capture.stderr.json',65536));raw=read_file(directory/'capture.stderr.raw',65536)
  if meta.get('truncated')is True:return hub_truncated_selection_refusal_retry(prior,meta,raw)
  last=decode(raw.splitlines()[-1])
  need(meta.get('run_id')==run and meta.get('phase')=='capture'and meta.get('returncode')==2
   and meta.get('partial')is False and meta.get('truncated')is False and meta.get('exception_type')is None
   and meta.get('bytes')==meta.get('observed_bytes')==len(raw)and meta.get('sha256')==meta.get('observed_sha256')==sha(raw)
   and last.get('code')==prior['reason']and last.get('error_class')=='Refusal'
   and {'hub_capture','hub_remote_archive'}<={f['function']for f in last['frames']},'HUB_SOURCE_REFUSAL_UNPROVEN')
  proof=dict(run_id=run,reason=prior['reason'],diagnostic_sha256=sha(raw));fields={'stdout_bytes','helper_sha256','request'}
  request=dict(run=run,action='prepare')
  if fields&meta.keys():
   need(fields<=meta.keys()and type(meta['stdout_bytes'])is int and meta['stdout_bytes']==0,'HUB_SOURCE_REFUSAL_OUTPUT_UNKNOWN')
   request=hub_refusal_request(prior,meta['request'])
   text=hub_helper_source(request);need(meta['helper_sha256']==sha(text.encode()),'HUB_SOURCE_REFUSAL_HELPER_CHANGED')
   proof.update(stdout_bytes=0,helper_sha256=meta['helper_sha256'])
  elif prior['reason']=='HUB_SELECTION_CHANGED':
   # Old receipts did not retain stdout. Accept only the exact old Root
   # program and its pre-archive call site; never invent an observed zero.
   text=hub_helper_source(dict(run='0'*32,action='prepare'))
   need(sha(text.encode())=='60768741018944dfbdfbe6a87fb6ac6165257dd0d3c279cc2262d683a9a667a6','HUB_SOURCE_REFUSAL_LEGACY_HELPER_CHANGED')
   proof.update(stdout_evidence='PINNED_LEGACY_PRE_ARCHIVE_PROGRAM',helper_template_sha256=sha(text.encode()))
  if prior['reason']=='HUB_SELECTION_CHANGED':
   expected=hub_selection_refusal_frames(text,request)
   rows=[decode(line)for line in raw.splitlines()]
   need(all(type(r)is dict for r in rows)and last['frames']==expected and any(r.get('stage')=='status_check_begin'for r in rows)
    and not any(str(r.get('stage','')).startswith('archive_')for r in rows),'HUB_SOURCE_REFUSAL_NOT_PRE_ARCHIVE')
  else:need('hub_unloaded_binding'in{f['function']for f in last['frames']},'HUB_SOURCE_REFUSAL_UNPROVEN')
  return proof
 except (Refusal,OSError,ValueError,KeyError,TypeError,IndexError):return None

def hub_once(directory,ssh_config,runner=None):
 """One rolling verified replica; resume the same immutable remote archive."""
 directory=private_dir(Path(directory)/'hub');physical(ssh_config)
 with backup_lock(directory),contextlib.ExitStack()as scratch:
  check_space(directory);deadline=time.monotonic()+4500
  index=directory/'LATEST_VERIFIED.json';state=directory/'RUN_STATE.json'
  old_raw=read_file(index,524288)if index.exists()else None;old=decode(old_raw)if old_raw else None
  if old:
   need(re.fullmatch('[0-9a-f]{32}\\.tar\\.gz',old.get('archive',''))is not None
    and old.get('receipt')==old['archive'][:-7]+'.verified.json'and hexval(old.get('sha256')),'HUB_PREVIOUS_SCOPE')
   previous=decode(read_file(directory/old['receipt'],LIMITS['manifest']))
   need(previous.get('state')=='RESTORE_VERIFIED'and previous.get('archive_sha256')==old['sha256']
    and hub_archive_pin(directory/old['archive'])==old['sha256'],'HUB_PREVIOUS_CHANGED')
  prior_raw=read_file(state,524288)if state.exists()else None
  prior=decode(prior_raw)if prior_raw is not None else{}
  refusal_retry=hub_source_refusal_retry(directory,prior)
  schema=prior.get('transfer_schema')
  retained_full=(type(schema)is int and schema in (1,2) and prior.get('state')=='INSPECT_REQUIRED'
   and prior.get('reason')=='HUB_SOURCE_REGRESSED_INSPECT' and old is not None
   and prior.get('previous_verified_retained')is True and prior.get('remote')is not None
   and not prior.get('remote_cleanup_pending'))
  resumed=(schema in (1,2) and prior.get('state')in('CAPTURING','TRANSFERRING')
           or bool(refusal_retry) or retained_full)
  if resumed:
   need((schema==2)==(prior.get('reuse_hermes')is not None),'HUB_REUSED_MEMBER_SCOPE')
  need(resumed or prior.get('state')in(None,'VERIFIED','FAILED'),'HUB_PRIOR_UNKNOWN_INSPECT_ONLY')
  # A previously verified publication may only owe remote temporary cleanup.
  # Never accumulate a second remote archive while that cleanup is unknown.
  if prior.get('remote_cleanup_pending'):
   try:
    cleaned=hub_remote_call(directory,prior['run_id'],ssh_config,
     dict(run=prior['run_id'],action='cleanup',expected=prior['remote']),runner=runner,timeout=60)
   except Exception as error:error.backup_run_id=prior['run_id'];raise
   need(cleaned==dict(state='CLEANED',run_id=prior['run_id']),'HUB_CLEANUP_UNKNOWN')
   prior['remote_cleanup_pending']=False;cas(state,wire(prior),sha(read_file(state,524288)))
  run=prior['run_id']if resumed else uuid.uuid4().hex
  need(hexval(run,32),'HUB_RUN_SCOPE');partial=directory/(run+'.partial');final=directory/(run+'.tar.gz')
  receipt_path=directory/(run+'.verified.json')
  remote=prior.get('remote')if resumed else None
  reusable=prior.get('reuse_hermes')if resumed else None
  if old:
   member=previous['files']['hermes.sqlite3']
   offer={k:member[k]for k in ('bytes','sha256')}
   # Below one existing transfer chunk the extra restore costs more I/O than it saves.
   if not resumed and offer['bytes']>16*1048576:reusable=offer
  if reusable is not None:
   need(old and reusable==offer,'HUB_REUSED_MEMBER_CHANGED')
  def status(value,**extra):
   row=dict(state=value,run_id=run,transfer_schema=2 if reusable is not None and value!='VERIFIED' else 1,
            previous_verified_retained=bool(old),**extra)
   if refusal_retry:row['source_refusal_retry_of']=refusal_retry
   if remote is not None:row['remote']=remote
   if reusable is not None and value!='VERIFIED':row['reuse_hermes']=reusable
   expected=sha(prior_raw)if retained_full and value=='PROMOTING'else (
    sha(read_file(state,524288))if state.exists()else None)
   cas(state,wire(row),expected)
  def pending(received):
   status('TRANSFERRING',received_bytes=received)
   return dict(state='TRANSFER_PENDING',run_id=run,received_bytes=received,total_bytes=remote['bytes'],previous_verified_retained=bool(old))
  try:
   if remote is None:
    status('CAPTURING')
    request=hub_prepare_request(run,reusable,empty_capture_only=bool(refusal_retry))
    remote=hub_remote_call(directory,run,ssh_config,request,runner=runner,timeout=900)
   need(type(remote)is dict and set(remote)=={'schema','run_id','bytes','sha256'}and type(remote['schema'])is int and remote['schema']==1
    and remote['run_id']==run and type(remote['bytes'])is int and 0<remote['bytes']<=LIMITS['archive']
    and hexval(remote['sha256']),'HUB_REMOTE_DESCRIPTOR')
   if retained_full:
    # This refusal happened after a complete cold readback. Recheck the
    # original descriptor and bytes without reopening transfer or capture.
    need(remote['bytes']<=HUB_LIMITS['archive']and os.path.lexists(partial)
     and not any(os.path.lexists(path)for path in (final,index.with_name(index.name+'.tmp'),
                                                  state.with_name(state.name+'.tmp'))),
     'HUB_RETAINED_ARCHIVE_SCOPE')
    partial_stat=partial.lstat()
    partial_identity=ident(partial_stat)
    need(partial_stat.st_size==remote['bytes']and archive_pin(partial,hub=True)
     =={k:remote[k]for k in ('bytes','sha256')},'HUB_PARTIAL_CHANGED')
   else:
    status('TRANSFERRING')
    if not partial.exists():exclusive(partial,b'')
   while not retained_full:
    prefix=hub_archive_pin(partial);offset=partial.stat().st_size
    need(offset<=remote['bytes'],'HUB_PARTIAL_CHANGED')
    if offset==remote['bytes']:break
    remaining=deadline-time.monotonic()
    if remaining<=0:return pending(offset)
    with os.fdopen(os.open(partial,os.O_RDWR|os.O_NOFOLLOW),'r+b')as out:
     need(ident(os.fstat(out.fileno()))==ident(partial.lstat())and os.fstat(out.fileno()).st_size==offset,'HUB_PARTIAL_CHANGED')
     out.seek(offset)
     try:
      hub_remote_call(directory,run,ssh_config,dict(run=run,action='read',expected=remote,offset=offset,prefix=prefix),
       runner=runner,out=out,timeout=min(900,remaining))
     except Refusal as error:
      received=os.fstat(out.fileno()).st_size
      # Only our shortened total budget, with bounded progress on the same file.
      if(error.code=='HUB_TRANSFER_TIMEOUT'and isinstance(error.__cause__,subprocess.TimeoutExpired)
       and 0<remaining<900 and error.__cause__.timeout==remaining and time.monotonic()>=deadline
       and ident(os.fstat(out.fileno()))[:2]==ident(partial.lstat())[:2]
       and offset<received<=offset+min(16*1048576,remote['bytes']-offset)):
       return pending(received)
      raise
     finally:out.flush();os.fsync(out.fileno())
    need(partial.stat().st_size==offset+min(16*1048576,remote['bytes']-offset),'HUB_TRANSFER_SIZE')
    status('TRANSFERRING',received_bytes=partial.stat().st_size)
   archive_sha=remote['sha256']if retained_full else hub_archive_pin(partial)
   need(archive_sha==remote['sha256'],'HUB_PARTIAL_CHANGED')
   complete=partial
   if reusable is not None and not retained_full:
    rebuilt=Path(scratch.enter_context(tempfile.TemporaryDirectory(prefix='.hub-complete-',dir=directory)))/'archive.tar.gz'
    with partial.open('rb')as raw:
     proof=hub_restore(raw,directory,reuse_hermes=reusable,previous_archive=directory/old['archive'],complete=rebuilt)
    if rebuilt.is_file():
     with rebuilt.open('rb')as raw:
      need(hub_restore(raw,directory)==proof,'HUB_REUSED_RESTORE_CHANGED')
     complete=rebuilt
   else:
    # A reuse offer in the old receipt does not allow rebuilding a compact
    # archive after inspection. The ordinary restore requires every member.
    with archive_reader(partial,hub=True)as raw:
     if retained_full:need(ident(os.fstat(raw.fileno()))==partial_identity,'HUB_ARCHIVE_CHANGED')
     proof=hub_restore(raw,directory)
   need(hub_archive_pin(partial)==archive_sha,'HUB_ARCHIVE_CHANGED')
   if complete!=partial:archive_sha=hub_archive_pin(complete)
   if old:
    need(proof['ledger_revision']>=previous['ledger_revision']and set(previous['files'])<=set(proof['files']),'HUB_SOURCE_REGRESSED_INSPECT')
    for name,before_db in previous['files'].items():
     if name!='hermes.sqlite3'and not name.startswith('live_trades.'):continue
     after_db=proof['files'][name]
     keys=before_db['tables'].keys() if name=='hermes.sqlite3' else ('trades','orders')
     # The holder releases or expires its turn lease by deleting the row.
     if name=='hermes.sqlite3' and 'session_turn_leases' in keys:
      need('session_turn_leases' in after_db['tables'],'HUB_SOURCE_REGRESSED_INSPECT')
      keys=keys-{'session_turn_leases'}
     need(after_db['bytes']>=before_db['bytes']and not any(before_db['tables'].get(k,0)>0 and after_db['tables'].get(k,0)==0 for k in keys),'HUB_SOURCE_REGRESSED_INSPECT')
   transfer=dict(bytes=remote['bytes'],sha256=remote['sha256'],reused_members=['hermes.sqlite3']if complete!=partial else [])
   receipt=dict(proof,archive_sha256=archive_sha,backup_run_id=run,transfer=transfer)
   if retained_full:
    need(read_file(index,524288)==old_raw and read_file(state,524288)==prior_raw
     and ident(partial.lstat())==partial_identity and not os.path.lexists(final),'HUB_RETAINED_ARCHIVE_CHANGED')
    receipt['source_regression_inspect_sha256']=sha(prior_raw)
   receipt_raw=wire(receipt)
   if retained_full and os.path.lexists(receipt_path):
    # A failed attempt can leave its exact receipt before the state CAS.
    need(read_file(receipt_path,LIMITS['manifest'])==receipt_raw,'HUB_RETAINED_RECEIPT_CHANGED')
   else:exclusive(receipt_path,receipt_raw)
   status('PROMOTING')
   if retained_full:
    # Claim the final name without replacing a late arrival. Make the new
    # name durable before dropping the source name of this exact inode.
    try:os.link(partial,final,follow_symlinks=False)
    except FileExistsError as error:raise Refusal('HUB_RETAINED_FINAL_CONFLICT')from error
    fsync_dir(directory)
    source_stat, linked_stat=partial.lstat(),final.lstat()
    linked=ident(linked_stat)
    need(ident(source_stat)==linked and linked[:2]==partial_identity[:2]
     and source_stat.st_nlink==linked_stat.st_nlink==2,'HUB_RETAINED_ARCHIVE_CHANGED')
    partial.unlink()
   else:
    if complete!=partial:os.replace(complete,partial)
    os.rename(partial,final)
   fsync_dir(directory)
   if retained_full:
    promoted=ident(final.lstat())
    need(promoted[:2]==partial_identity[:2] and archive_pin(final,hub=True)
     =={k:remote[k]for k in ('bytes','sha256')},'HUB_RETAINED_ARCHIVE_CHANGED')
    need(read_file(receipt_path,LIMITS['manifest'])==receipt_raw,'HUB_RETAINED_RECEIPT_CHANGED')
    need(ident(final.lstat())==promoted,'HUB_RETAINED_ARCHIVE_CHANGED')
   row=dict(archive=final.name,receipt=receipt_path.name,sha256=archive_sha,source_at_epoch=proof['source_at_epoch'])
   cas(index,wire(row),sha(old_raw)if old_raw else None);status('VERIFIED',remote_cleanup_pending=True)
   if old:
    for key in ('archive','receipt'):
     name=old[key];need(Path(name).name==name,'HUB_RETENTION_SCOPE');(directory/name).unlink();fsync_dir(directory)
   try:
    cleaned=hub_remote_call(directory,run,ssh_config,dict(run=run,action='cleanup',expected=remote),runner=runner,timeout=60)
    need(cleaned==dict(state='CLEANED',run_id=run),'HUB_CLEANUP_UNKNOWN');status('VERIFIED',remote_cleanup_pending=False)
   except Exception:return dict(state='VERIFIED',**row,restore=proof,remote_cleanup='PENDING_SAME_RUN')
   return dict(state='VERIFIED',**row,restore=proof)
  except Exception as error:
   error.backup_run_id=run
   if retained_full:raise
   current=decode(read_file(state,524288))
   # Transport failures preserve every received byte. A restart revalidates the
   # same remote object and prefix; it never starts a replacement snapshot.
   if current.get('state')not in('PROMOTING','VERIFIED'):
    code=getattr(error,'code','HUB_CAPTURE_FAILED')
    if code in('HUB_CAPTURE_TIMEOUT','HUB_TRANSFER_TIMEOUT','HUB_CAPTURE_FAILED')or isinstance(error,OSError):
     status(current['state'],reason=code,received_bytes=partial.stat().st_size if partial.exists()else 0)
    else:status('INSPECT_REQUIRED',reason=code)
   raise

def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__);a=parser.add_mutually_exclusive_group(required=True)
 a.add_argument("--inspect",action="store_true");a.add_argument("--once",action="store_true")
 parser.add_argument("--agent-plist",required=True,type=Path);parser.add_argument("--backup-dir",required=True,type=Path)
 parser.add_argument("--seed-receipt",type=Path);parser.add_argument("--alert-gh",type=Path)
 parser.add_argument("--stale-after-seconds",type=int,default=3*3600,
  help="WAIT_BUSY alarm age; three hourly periods allow two staggered attempts")
 parser.add_argument("--hub-ssh-config",type=Path);parser.add_argument("--paper-volume")
 parser.add_argument("--paper-prospective",nargs=2,metavar=("VOLUME","COHORT"))
 parser.add_argument("--paper-model-source-manifest",metavar="SHA256")
 parser.add_argument("--unsigned-journal-volume")
 parser.add_argument("--resume-capture",metavar="RUN_ID")
 parser.add_argument("--guest-stage",action="store_true",help="Verify the Mini restore in the VM before receiving the archive")
 args=parser.parse_args(argv)
 if args.stale_after_seconds<=0:parser.error("--stale-after-seconds must be positive")
 if args.resume_capture is not None and (not args.once or args.hub_ssh_config or not hexval(args.resume_capture,32)):
  parser.error("--resume-capture requires --once, a Mini run ID and no Hub operation")
 if args.guest_stage and not args.once:parser.error("--guest-stage requires --once")
 def report_failure(value,hub=False):
  code=value.get('reason',value['state']);value['alarm_delivery']='NOT_CONFIGURED'if args.alert_gh is None else'UNKNOWN'
  hub=hub or code.startswith('HUB_')
  try:
   record_failure(args.backup_dir,code,value.get('run_id'),hub=hub);notify_failure(args.backup_dir,args.alert_gh,hub=hub)
   receipt=decode(read_file(failure_path(args.backup_dir,hub),65536))
   if args.alert_gh and receipt.get('reason')==code:value['alarm_delivery']=receipt.get('alarm_delivery','UNKNOWN')
  except Exception:pass  # Keep the source failure even if its reporting also fails.
  return value
 def report_busy(value,hub=False):
  try:value['stale_backup']=notify_stale_busy(args.backup_dir,args.alert_gh,args.stale_after_seconds,hub=hub)
  except Exception as error:value['stale_backup']=dict(state='UNKNOWN',reason=getattr(error,'code',type(error).__name__))
  return value
 startup_alarm=None
 if args.once and args.resume_capture is None:
  try:notify_failure(args.backup_dir,args.alert_gh)
  except Exception as error:
   startup_alarm=dict(alarm_delivery='UNKNOWN',reason=getattr(error,'code',type(error).__name__))
 try:
  capture_options=dict(paper_volume=args.paper_volume,paper_prospective=args.paper_prospective,
                       unsigned_journal_volume=args.unsigned_journal_volume,model_source_manifest=args.paper_model_source_manifest)
  v=inspect_backup(args.agent_plist,args.backup_dir,**capture_options)if args.inspect else once(args.agent_plist,args.backup_dir,seed_receipt=args.seed_receipt,resume_capture=args.resume_capture,guest_stage=args.guest_stage,**capture_options)
  if args.hub_ssh_config and args.inspect:
   hub=args.backup_dir/'hub';v['hub']={}
   for name in ('LATEST_VERIFIED.json','RUN_STATE.json'):
    if(hub/name).exists():v['hub'][name]=decode(read_file(hub/name,524288))
 except Exception as e:
  v=dict(state='WAIT_BUSY'if isinstance(e,Refusal)and e.code=='BACKUP_LOCK_BUSY'else'INSPECT_REQUIRED',reason=e.code if isinstance(e,Refusal)else'BACKUP_REFUSED',
   run_id=getattr(e,'backup_run_id',None)or'UNKNOWN',alarm_delivery='NOT_CONFIGURED'if args.alert_gh is None else'UNKNOWN')
 if (args.once and v['state']not in('VERIFIED','WAIT_BUSY','WAIT_DEPENDENCY','TRANSFER_PENDING')
  and (args.resume_capture is None or hexval(v.get('run_id'),32))):report_failure(v)
 if args.once and v['state']=='WAIT_BUSY':report_busy(v)
 # Serial sources retain their own locks and prerequisites; neither needs the other's success.
 if args.once and args.hub_ssh_config:
  try:hub=hub_once(args.backup_dir,args.hub_ssh_config)
  except Exception as e:
   hub=dict(state='WAIT_BUSY'if isinstance(e,Refusal)and e.code=='BACKUP_LOCK_BUSY'else'INSPECT_REQUIRED',
    reason=e.code if isinstance(e,Refusal)else'BACKUP_REFUSED',run_id=getattr(e,'backup_run_id',None)or'UNKNOWN')
   if hub['state']!='WAIT_BUSY':hub=report_failure(hub,hub=True)
  if hub['state']=='WAIT_BUSY':report_busy(hub,hub=True)
  v=dict(hub,mini=v,hub=hub)if hub['state']!='VERIFIED'else dict(v,hub=hub)
 if startup_alarm is not None:v['startup_alarm']=startup_alarm
 print(json.dumps(v,sort_keys=True));return 0 if v['state']in('INSPECTED_NO_WRITE','VERIFIED','TRANSFER_PENDING')else 2

if __name__=="__main__":raise SystemExit(main())
