"""Import-safe one-shot Mini backups; no scheduler, signer or VM lifecycle."""
from pathlib import Path, PurePosixPath
import argparse, contextlib, fcntl, gzip, hashlib, inspect, io, json, os
import plistlib, re, stat, subprocess, sys, tarfile, tempfile, time, uuid, zlib

# The verified r22 archive reached 2,993,651,032 B before its next capture overflowed.
LEGACY_ARCHIVE_LIMIT = 3_000_000_000
LIMITS = dict(file=16000000, manifest=64000000, data=4000000000,
 files=180000, gzip=5000000000, archive=3_200_000_000)
SCHEMA = "qf.mini-backup.v1"
ENGINE_DIGEST = "sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"
MANIFEST = "_QF_BACKUP_MANIFEST.json"
RW = ("freeze", "handoff", "inbox", "items", "outbox", "packages", "records", "state", "strategies")
NODE_CMD = ["-I","-B","-X","pycache_prefix=/qf/runtime/tmp/fresh-pycache",
 "/qf/runtime/producer/node_runtime_v1.py","--inside-native-resident","--root","/qf/runtime",
 "--ca-file","/qf/engineering/public/worker-ca.pem"]

class Refusal(RuntimeError):
 def __init__(self, code, unknown=False, diagnostic=None):
  super().__init__(code);self.code,self.unknown,self.diagnostic=code,unknown,diagnostic

def need(ok, code):
 if not ok: raise Refusal(code)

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

@contextlib.contextmanager
def checked_file(path, limit, protected=True):
 path = physical(path)
 fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
 with os.fdopen(fd, "rb") as stream:
  initial = os.fstat(fd)
  need(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1 and initial.st_size <= limit, "REGULAR_BOUND")
  if protected:
   need(initial.st_uid in (0, os.getuid()) and not initial.st_mode & 0o022, "PROTECTED_FILE")
  yield stream
  need(ident(initial) == ident(os.fstat(fd)) == ident(path.lstat()), "FILE_CHANGED")

def read_file(path,limit,protected=True):
 with checked_file(path,limit,protected) as stream:
  size=os.fstat(stream.fileno()).st_size
  raw=stream.read(size+1)
  need(len(raw)==size,"FILE_CHANGED")
  return raw

def seek_archive(data,limit):
 stream=io.BytesIO(data) if isinstance(data,bytes) else data
 size=stream.seek(0,os.SEEK_END)
 need(0<size<=limit,"COMPRESSED_BOUND")
 stream.seek(0)
 return stream

def digest_archive(stream):
 seek_archive(stream,LIMITS["archive"])
 digest=hashlib.sha256();count=0
 for block in iter(lambda:stream.read(1<<20),b""):
  count+=len(block);need(count<=LIMITS["archive"],"COMPRESSED_BOUND");digest.update(block)
 return dict(bytes=count,sha256=digest.hexdigest())

def archive_pin(path):
 with checked_file(path,LIMITS["archive"]) as archive:
  return digest_archive(archive)

def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)

def exclusive(p,raw):
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,"wb")as f:
  os.fchmod(f.fileno(),0o600);f.write(raw);f.flush();os.fsync(f.fileno())
 fsync_dir(Path(p).parent)

def cas(p,raw,expected):
 p=Path(p)
 def pin():return sha(read_file(p,524288))if p.exists()else None
 need(pin()==expected,"CAS_CHANGED");tmp=p.with_name(p.name+".tmp");exclusive(tmp,raw)
 need(pin()==expected,"CAS_CHANGED");os.replace(tmp,p);fsync_dir(p.parent)

def private_dir(p):
 p=Path(p);need(p.is_absolute(),"ABSOLUTE_BACKUP_DIRECTORY")
 if not p.exists():physical(p.parent);p.mkdir(mode=0o700);fsync_dir(p.parent)
 physical(p);s=p.stat();need(stat.S_ISDIR(s.st_mode)and s.st_uid==os.getuid()
  and stat.S_IMODE(s.st_mode)==0o700,"PRIVATE_BACKUP_DIRECTORY");return p

def selector(plist):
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
 adopted=decode(read_file(host.parent/"ADOPTED_CONTAINER.json",65536))
 state=decode(read_file(host.parent/"runtime-state/HOST_STATE.json",65536))
 need(hexval(adopted.get("container_id"))and hexval(c.get("creation_commands_sha256"))
  and adopted.get("creation_commands_sha256")==c["creation_commands_sha256"]
  and state.get("container_id")==adopted["container_id"]
  and state.get("state")in("ATTACH_EXISTING","START_SAME_PREPARED_CONTAINER"),"ADOPTED_INSTANCE")
 # Never open, return or print host_key_path or arbitrary guest environment values.
 return dict(cid=adopted["container_id"],docker=c["docker"],name=c["container_name"],
  source=c["source_commit"],manifest=c["source_manifest_sha256"],selector_pin=sha(raw),
  config_pin=sha(c_raw),host_pin=c["host_tool_sha256"],mounts=c["mount_contract"],subpaths=c["mount_subpaths"],
  source_env={k:c["guest_env"].get(k)for k in("QF_NATIVE_SOURCE_COMMIT","QF_NODE_SOURCE_MANIFEST_SHA256")})

def container_contract(s,v):
 need(v.get("Id")==s["cid"]and v.get("Name")=="/"+s["name"]
  and type(v.get("Image"))is str and re.fullmatch("sha256:[0-9a-f]{64}",v["Image"]),"CONTAINER_IDENTITY")
 st,c,h=v["State"],v["Config"],v["HostConfig"]
 need(st.get("Running")is True and st.get("Status")=="running"and not any(st.get(k)for k in("Paused","Restarting","Dead"))
  and type(st.get("Pid"))is int and st["Pid"]>0 and type(st.get("StartedAt"))is str,"RUNNING_INSTANCE")
 need(c.get("User")=="1000:1000"and c.get("Entrypoint")==["/usr/local/bin/python3.14"]
  and c.get("Cmd")==NODE_CMD,"NODE_COMMAND")
 need(h.get("NetworkMode")=="bridge"and h.get("ReadonlyRootfs")is True and h.get("Privileged")is False
  and h.get("CapDrop")==["ALL"]and not h.get("CapAdd")
  and h.get("RestartPolicy")=={"Name":"no","MaximumRetryCount":0}
  and "no-new-privileges"in h.get("SecurityOpt",[])
  and h.get("Memory")==4*1024**3 and h.get("NanoCpus")==2000000000 and h.get("PidsLimit")==128,"NODE_ISOLATION")
 rows=v["Mounts"];mounts={m["Destination"]:[m.get("Name"),m["RW"]]for m in rows}
 rw={"/qf/runtime/"+n for n in RW};ro={"/qf/runtime","/qf/deps","/qf/runtime/config","/qf/engineering"}
 need(len(rows)==len(mounts)==13 and mounts==s["mounts"]and set(mounts)==rw|ro
  and all(mounts[n][1]is True for n in rw)and all(mounts[n][1]is False for n in ro)
  and len({mounts[n][0]for n in rw})==1
  and all(type(x[0])is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",x[0])for x in mounts.values()),"THIRTEEN_NAMED_MOUNTS")
 rows=h["Mounts"];subs={m["Target"]:m.get("VolumeOptions",{}).get("Subpath","")for m in rows}
 expected={"/qf/runtime/"+n:"runtime/"+n for n in RW}
 expected.update({n:"runtime"if n=="/qf/runtime"else""for n in ro})
 need(len(rows)==13 and subs==s["subpaths"]==expected,"SUBPATHS")
 env=dict(x.split("=",1)for x in c.get("Env",[]))
 need(all(env.get(k)==v for k,v in s["source_env"].items())
  and env.get("QF_NATIVE_SOURCE_COMMIT")==s["source"]
  and env.get("QF_NODE_SOURCE_MANIFEST_SHA256")==s["manifest"],"SOURCE_ENV")
 return dict(cid=s["cid"],image=v["Image"],pid=st["Pid"],started=st["StartedAt"],source=s["source"],
  manifest=s["manifest"],selector_pin=s["selector_pin"],config_pin=s["config_pin"],mounts=mounts,subpaths=subs,
  data=mounts["/qf/runtime/state"][0],code=mounts["/qf/runtime"][0],deps=mounts["/qf/deps"][0])

def safe_name(n):
 need(type(n)is str and n and "\\"not in n and not n.startswith("/")
  and all(x not in("","..",".")for x in n.split("/"))and str(PurePosixPath(n))==n,"ARCHIVE_PATH");return n

def verify_source(root,pin,commit,image):
 root=Path(root);raw=read_file(root/"NODE_SOURCE_MANIFEST.json",524288,False);v=decode(raw)
 profile=v.get("engine_profile",{})
 need(sha(raw)==pin and v.get("source_commit")==commit
  and type(v.get("files"))is dict and len(v["files"])==41,"SOURCE_MANIFEST")
 need(image==ENGINE_DIGEST and v.get("engine_image")=="freqtradeorg/freqtrade@"+ENGINE_DIGEST
  and type(profile)is dict and profile.get("manifest_digest")==ENGINE_DIGEST
  and profile.get("platform")=="linux/arm64"and profile.get("version")=="2026.10"
  and profile.get("python")=="3.14.10"and profile.get("executable")=="/usr/local/bin/python3.14"
  and profile.get("uid")==1000 and profile.get("gid")==1000
  and profile.get("home")=="/home/ftuser","OFFICIAL_ARM_ENGINE_MAPPING")
 for n,p in v["files"].items():
  safe_name(n);need(n.split("/")[0]in("producer","runner","dashboard"),"SOURCE_SCOPE")
  b=read_file(root/n,262144,False);mode="100755"if(root/n).stat().st_mode&0o111 else"100644"
  need(len(b)==p["bytes"]and sha(b)==p["sha256"]and mode==p["mode"],"SOURCE_MEMBER")
 actual={str(p.relative_to(root))for d in("producer","runner","dashboard")for p in(root/d).rglob("*")
  if p.is_file()or p.is_symlink()}
 need(actual==set(v["files"]),"SOURCE_EXACT_SET")
 # A retained lock file alone does not prove an older rollback producer uses it.
 need("producer/loop.py"in v["files"]and b"\ndef snapshot_writes("in
  read_file(root/"producer/loop.py",262144,False),"SNAPSHOT_PROTOCOL_REQUIRED")
 return dict(source=commit,manifest=pin,members=41)

def file_snapshot(root,limits):
 files,dirs,ids,total={},{},{},0
 for p in sorted(Path(root).rglob("*")):
  n=str(p.relative_to(root));safe_name(n);s=p.lstat();need(not stat.S_ISLNK(s.st_mode),"DATA_SYMLINK");ids[n]=ident(s)
  if stat.S_ISDIR(s.st_mode):dirs[n]=stat.S_IMODE(s.st_mode);continue
  need(stat.S_ISREG(s.st_mode)and s.st_nlink==1,"DATA_REGULAR")
  need(n.startswith("runtime/")and p.suffix.lower()not in(".pem",".key")
   and p.name not in(".env","auth.json","id_rsa","id_ed25519"),"DATA_SECRET_SCOPE")
  b=read_file(p,limits["file"],False);need(b"PRIVATE KEY-----"not in b,"PRIVATE_KEY_CONTENT")
  total+=len(b);need(total<=limits["data"]and len(files)<limits["files"],"DATA_BOUND")
  files[n]=dict(bytes=len(b),sha256=sha(b),mode=stat.S_IMODE(s.st_mode))
 need(files,"EMPTY_BACKUP");return files,dirs,ids,total

class BoundedWriter:
 def __init__(self,out,limit):self.out,self.limit,self.total=out,limit,0
 def write(self,b):
  self.total+=len(b);need(self.total<=self.limit,"COMPRESSED_BOUND");return self.out.write(b)
 def flush(self):return self.out.flush()

def capture_tree(root,out,limits=None,before_second=None):
 root=Path(root);limits=LIMITS if limits is None else limits
 files,dirs,ids,total=file_snapshot(root,limits)
 if before_second:before_second()
 meta=dict(schema=SCHEMA,files=files,directories=dirs,logical_bytes=total,data_only=True,private_keys_included=False)
 with tarfile.open(fileobj=BoundedWriter(out,limits["archive"]),mode="w|gz",compresslevel=1)as tf:
  for n,mode in dirs.items():
   t=tarfile.TarInfo(n);t.type,t.mode,t.uid,t.gid=tarfile.DIRTYPE,mode,1000,1000;tf.addfile(t)
  for n,pin in files.items():
   p=root/n;need(ident(p.lstat())==ids[n],"SNAPSHOT_CHANGED");b=read_file(p,limits["file"],False)
   need(ident(p.lstat())==ids[n]and sha(b)==pin["sha256"],"SNAPSHOT_CHANGED")
   t=tarfile.TarInfo(n);t.size,t.mode,t.uid,t.gid=len(b),pin["mode"],1000,1000;tf.addfile(t,io.BytesIO(b))
  need({str(p.relative_to(root))for p in root.rglob("*")}==set(ids),"SNAPSHOT_SET_CHANGED")
  need(all(ident((root/n).lstat())==v for n,v in ids.items()),"SNAPSHOT_CHANGED")
  b=wire(meta);need(len(b)<=limits["manifest"],"MANIFEST_BOUND")
  t=tarfile.TarInfo(MANIFEST);t.size,t.mode,t.uid,t.gid=len(b),0o600,1000,1000;tf.addfile(t,io.BytesIO(b))
 return meta

def pax_path_matches(member):
 if not set(member.pax_headers)<= {"path"}:return False
 path=member.pax_headers.get("path",member.name)
 # tarfile strips the one conventional directory suffix from TarInfo.name,
 # while retaining it in the original PAX path. No general normalization.
 return path==member.name or member.isdir()and path==member.name+"/"

class _GzipArchiveReader(io.RawIOBase):
 """Inflate one checked gzip member with bounded compressed and plain buffers."""
 def __init__(self,source,limits):
  super().__init__()
  self.source=source
  self.decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
  self.remaining_plain=limits["gzip"]
  self.remaining_input=limits["archive"]
  self.checked_end=False

 def readable(self):return True

 def readinto(self,dest):
  if not len(dest) or self.checked_end:return 0
  while True:
   if self.decoder.eof:
    need(not self.decoder.unused_data and not self.source.read(1),"GZIP_TRAILING_MEMBER")
    self.checked_end=True
    return 0
   block=self.decoder.unconsumed_tail
   if not block:
    block=self.source.read(min(65536,self.remaining_input+1))
    self.remaining_input-=len(block)
    need(self.remaining_input>=0,"COMPRESSED_BOUND")
   plain=self.decoder.decompress(block,min(len(dest),65536,self.remaining_plain+1))
   self.remaining_plain-=len(plain)
   need(self.remaining_plain>=0,"GZIP_BOUND")
   need(not self.decoder.unused_data,"GZIP_TRAILING_MEMBER")
   if plain:
    dest[:len(plain)]=plain
    return len(plain)
   need(block or self.decoder.eof,"GZIP_TRUNCATED")


def _pax_archive_path(body):
 """The project's writer emits one length-prefixed UTF-8 path override."""
 length,space,field=body.partition(b" ")
 need(space and 0<len(length)<=5 and length.isdigit() and int(length)==len(body)
  and field.startswith(b"path=") and field.endswith(b"\n"),"UNDECLARED_TAR_HEADERS")
 try: path=field[5:-1].decode("utf-8")
 except UnicodeDecodeError as e:raise Refusal("UNDECLARED_TAR_HEADERS")from e
 need(path and "\x00" not in path,"ARCHIVE_PATH")
 return path


def validate_archive(data,limits=None):
 limits=LIMITS if limits is None else limits
 source=seek_archive(data,limits["archive"])
 files={};dirs={};total=0;name_bytes=0;meta=None;pending_path=None
 # A 4 KiB Linux path fits in a single 8 KiB local PAX record. The limit
 # applies to the raw header before any library can allocate its declared size.
 with io.BufferedReader(_GzipArchiveReader(source,limits),buffer_size=65536)as stream:
  def read_exact(size,code):
   value=stream.read(size)
   need(len(value)==size,code)
   return value
  while True:
   header=read_exact(512,"ARCHIVE_END_PADDING")
   if header==bytes(512):
    need(pending_path is None,"UNDECLARED_TAR_HEADERS")
    padding=512
    while True:
     block=stream.read(65536)
     if not block:break
     need(not any(block),"ARCHIVE_TRAILING_PAYLOAD");padding+=len(block)
    need(padding>=1024 and padding%512==0,"ARCHIVE_END_PADDING")
    break
   need(meta is None,"ARCHIVE_EXACT_SET")
   m=tarfile.TarInfo.frombuf(header,"utf-8","strict")
   if m.type==tarfile.XHDTYPE:
    need(pending_path is None and 0<m.size<=8192,"UNDECLARED_TAR_HEADERS")
    pending_path=_pax_archive_path(read_exact(m.size,"UNDECLARED_TAR_HEADERS"))
    read_exact(-m.size%512,"UNDECLARED_TAR_HEADERS")
    continue
   need(m.type in(tarfile.REGTYPE,tarfile.AREGTYPE,tarfile.DIRTYPE),"ARCHIVE_FILE_TYPE_BOUND")
   path=m.name if pending_path is None else pending_path
   name=path[:-1]if m.isdir()and path.endswith("/")else path
   name=safe_name(name);pending_path=None
   need(len(name.encode("utf-8"))<=4096,"ARCHIVE_PATH")
   name_bytes+=len(name.encode("utf-8"))
   need(name_bytes<=limits["manifest"],"MANIFEST_TYPE_BOUND")
   need(name not in dirs and name not in files,"ARCHIVE_EXACT_SET")
   if name==MANIFEST:
    need(m.isfile()and 0<=m.size<=limits["manifest"],"MANIFEST_TYPE_BOUND")
    meta=decode(read_exact(m.size,"MANIFEST_TYPE_BOUND"))
    need(type(meta)is dict and meta.get("schema")==SCHEMA and meta.get("data_only")is True
     and meta.get("private_keys_included")is False and type(meta.get("files"))is dict
     and type(meta.get("directories"))is dict,"MANIFEST_SCHEMA")
   elif m.isdir():
    need(m.size==0 and not m.mode&~0o777,"ARCHIVE_DIRECTORY")
    need(len(dirs)<limits.get("directories",2*limits["files"]),"ARCHIVE_EXACT_SET")
    dirs[name]=m.mode
   else:
    need(name.startswith("runtime/")and 0<=m.size<=limits["file"]and not m.mode&~0o777,
     "ARCHIVE_FILE_TYPE_BOUND")
    need(len(files)<limits["files"],"ARCHIVE_EXACT_SET")
    total+=m.size;need(total<=limits["data"],"ARCHIVE_LOGICAL_BOUND")
    p=Path(name);needle=b"PRIVATE KEY-----"
    need(p.suffix.lower()not in(".pem",".key")and p.name not in(".env","auth.json","id_rsa","id_ed25519"),
     "ARCHIVE_SECRET")
    digest=hashlib.sha256();remaining=m.size;tail=b""
    while remaining:
     b=read_exact(min(remaining,65536),"ARCHIVE_HASH")
     need(needle not in tail+b,"ARCHIVE_SECRET")
     tail=(tail+b)[-(len(needle)-1):];digest.update(b);remaining-=len(b)
    files[name]=(m.size,m.mode,digest.hexdigest())
   read_exact(-m.size%512,"ARCHIVE_END_PADDING")
 need(meta is not None and files and len(files)==len(meta["files"])
  and len(dirs)==len(meta["directories"]),"ARCHIVE_EXACT_SET")
 for name,mode in dirs.items():
  need(name in meta["directories"],"ARCHIVE_EXACT_SET")
  need(meta["directories"][name]==mode,"ARCHIVE_DIRECTORY")
 for name,(size,mode,pin)in files.items():
  need(name in meta["files"],"ARCHIVE_EXACT_SET")
  expected=meta["files"][name]
  need(type(expected)is dict and expected.get("bytes")==size and expected.get("mode")==mode,
   "ARCHIVE_FILE_TYPE_BOUND")
  need(expected.get("sha256")==pin,"ARCHIVE_HASH")
 need(total==meta.get("logical_bytes"),"ARCHIVE_TOTAL")
 return meta

def core_modules(code="/code",deps="/deps"):
 sys.path[:0]=[code,code+"/producer",code+"/runner",deps+"/site","/freqtrade","/home/ftuser/.local/lib/python3.14/site-packages"]
 import supply_core
 import consume_feedback
 return supply_core,consume_feedback

def quiescent(root):
 S,_=core_modules();s=S.load(Path(root)/"state/continuation.json")
 need(not any(j.get("status")in("STARTING","RESEARCHING","RECONCILE_REQUIRED")for j in s["supply"]["jobs"]),"WAIT_BUSY")
 need(s.get("input_update",{}).get("state")not in("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"),"WAIT_BUSY")
 progress=s.get("native_test",{}).get("bo2_preheat")
 need(progress is None or type(progress)is dict and progress.get("state")not in("DECLARED","UNKNOWN"),"WAIT_BUSY")

@contextlib.contextmanager
def snapshot_boundary(root,timeout=240):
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
     need(time.monotonic()<deadline,"WAIT_BUSY");time.sleep(.1)
   need((s.st_dev,s.st_ino)==(path.stat().st_dev,path.stat().st_ino),"SNAPSHOT_FENCE_CHANGED")
  yield

def capture_consistent(root,out):
 with snapshot_boundary(Path(root)/"runtime"):
  quiescent(Path(root)/"runtime")
  return capture_tree(root,out)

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
 limits=LIMITS if limits is None else limits;meta=validate_archive(data,limits);dest=Path(dest)
 check_restore_space(dest,0,meta)
 need(dest.is_dir()and not list(dest.iterdir()),"EMPTY_ISOLATED_RESTORE")
 with tarfile.open(fileobj=seek_archive(data,limits["archive"]),mode="r:gz")as tf:
  for m in tf:
   name=safe_name(m.name)
   need(pax_path_matches(m),"UNDECLARED_TAR_HEADERS")
   if name==MANIFEST:break
   p=dest/name
   if m.isdir():
    need(name in meta["directories"] and m.mode==meta["directories"][name],"ARCHIVE_DIRECTORY")
    p.mkdir(parents=True,exist_ok=True);continue
   pin=meta["files"].get(name)
   need(m.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and pin and m.mode==pin["mode"] and m.size==pin["bytes"],"ARCHIVE_FILE_TYPE_BOUND")
   content=tf.extractfile(m).read(m.size+1)
   need(len(content)==m.size and sha(content)==pin["sha256"],"RESTORE_HASH")
   p.parent.mkdir(parents=True,exist_ok=True);exclusive(p,content)
   os.chmod(p,m.mode)
   with p.open("rb")as f:os.fsync(f.fileno())
  for n,mode in sorted(meta["directories"].items(),reverse=True):os.chmod(dest/n,mode);fsync_dir(dest/n)
 for n,pin in meta["files"].items():
  b=read_file(dest/n,limits["file"],False);need(len(b)==pin["bytes"]and sha(b)==pin["sha256"]
   and stat.S_IMODE((dest/n).stat().st_mode)==pin["mode"],"RESTORE_HASH")
 fsync_dir(dest);proof=logical_summary(dest/"runtime",meta,modules)
 for n,pin in meta["files"].items():need(sha(read_file(dest/n,limits["file"],False))==pin["sha256"],"READER_CHANGED_ORIGINAL")
 actual={str(p.relative_to(dest))for p in dest.rglob("*")}
 expected=set(meta["files"])|set(meta["directories"])
 need(expected<=actual and actual-expected <= {"runtime/state/.core-feedback.lock"},"READER_CREATED_UNEXPECTED_FILE")
 return dict(state="RESTORE_VERIFIED",files=len(meta["files"]),logical_bytes=meta["logical_bytes"],**proof)

def check_restore_space(dest,compressed_bytes,meta,usage=None):
 usage=os.statvfs(dest) if usage is None else usage
 entries=len(meta["files"])+len(meta["directories"])
 # The archive is anonymous on this volume. Reserve an inode and at least a
 # block per member for small files, directories, and the reader's lock.
 block=usage.f_frsize
 need(usage.f_favail>=entries+3,"VM_INODES_LOW")
 need(usage.f_bavail*block>=compressed_bytes+meta["logical_bytes"]+(entries+3)*block,"VM_SPACE_LOW")

def restore_stdin(source,dest,limits=None,modules=None,expected=None):
 limits=LIMITS if limits is None else limits
 bound=limits["archive"]
 if expected is not None:
  need(type(expected.get("bytes")) is int and 0<expected["bytes"]<=bound and hexval(expected.get("sha256")),"CAPTURE_PIN")
  bound=expected["bytes"]
 first=source.read(min(1<<20,bound+1));need(first and len(first)<=bound,"COMPRESSED_BOUND")
 check_restore_space(dest,bound,dict(files={},directories={},logical_bytes=0))
 with tempfile.TemporaryFile(dir=dest) as archive:
  digest=hashlib.sha256();total=0;block=first
  while block:
   total+=len(block);need(total<=bound,"COMPRESSED_BOUND");archive.write(block);digest.update(block)
   block=source.read(min(1<<20,bound-total+1))
  if expected is not None:
   need(expected==dict(bytes=total,sha256=digest.hexdigest()),"RESTORE_STREAM_CHANGED")
  archive.flush()
  return restore_tree(archive,dest,limits,modules)

HELPER_FUNCTIONS=(Refusal,need,sha,wire,decode,hexval,ident,physical,checked_file,read_file,seek_archive,fsync_dir,exclusive,safe_name,
  verify_source,file_snapshot,BoundedWriter,capture_tree,pax_path_matches,_GzipArchiveReader,_pax_archive_path,validate_archive,core_modules,quiescent,
  snapshot_boundary,capture_consistent,journal_summary,logical_summary,check_restore_space,restore_tree,restore_stdin)

def helper_source(action,expected=None):
 text=("from pathlib import Path,PurePosixPath\nimport os,sys,stat,json,re,hashlib,io,tarfile,gzip,zlib,contextlib,fcntl,tempfile,time\n"
  +"LIMITS="+repr(LIMITS)+"\nMANIFEST="+repr(MANIFEST)+"\nSCHEMA="+repr(SCHEMA)
  +"\nENGINE_DIGEST="+repr(ENGINE_DIGEST)+"\n"
  +"\n\n".join(inspect.getsource(f)for f in HELPER_FUNCTIONS))
 if action=="source":tail="print(json.dumps(verify_source(Path('/qf/runtime'),*%r)))"%(expected,)
 elif action=="capture":tail="capture_consistent(Path('/backup'),sys.stdout.buffer)"
 else:
  need(action=="restore","HELPER_ACTION")
  tail="print(json.dumps(restore_stdin(sys.stdin.buffer,Path('/restore'),expected=%r),sort_keys=True))"%expected
 return text+"\ntry:\n "+tail+"\nexcept Exception as e:\n print(getattr(e,'code','HELPER_REFUSED'),file=sys.stderr);raise SystemExit(2)\n"

def stderr_diagnostic(raw,returncode,partial=False,exception=None):
 raw=raw or b""
 if type(raw)is str:raw=raw.encode("utf-8",errors="replace")
 return dict(raw=raw[:65536],returncode=returncode,partial=partial,truncated=len(raw)>65536,
  observed_bytes=len(raw),observed_sha256=sha(raw),exception_type=exception)

def phase_stderr(directory,run,phase,diagnostic):
 need(hexval(run,32)and phase in("capture","init","restore"),"DIAGNOSTIC_SLOT_SCOPE")
 raw=diagnostic["raw"];need(type(raw)is bytes and len(raw)<=65536,"DIAGNOSTIC_BOUND")
 path=directory/(phase+".stderr.raw");meta=directory/(phase+".stderr.json")
 cas(path,raw,sha(read_file(path,65536))if path.exists()else None)
 value={k:v for k,v in diagnostic.items()if k!="raw"}
 value.update(run_id=run,phase=phase,bytes=len(raw),sha256=sha(raw),at_epoch=time.time())
 cas(meta,wire(value),sha(read_file(meta,65536))if meta.exists()else None)

class Docker:
 def __init__(self,selected,runner=None,phase_sink=None):
  self.prefix=[selected["docker"],"--context","colima-quant-fabric"];self.runner=subprocess.run if runner is None else runner
  self.phase_sink=phase_sink
 def call(self,args,timeout=30,input=None,stdout=None):
  argv=[*self.prefix,*args]
  if stdout is not None and self.runner is subprocess.run:
   # Bound the actual file receiving Docker stdout in the child process. The
   # helper also enforces the same ceiling before emitting compressed bytes.
   cap_code=("import os,resource,sys; n=int(sys.argv[1]); "
    "resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); os.execv(sys.argv[2],sys.argv[2:])")
   argv=[sys.executable,"-I","-B","-c",cap_code,str(LIMITS["archive"]),*argv]
  feed={"stdin":input} if input is not None and not isinstance(input,bytes) else {"input":input}
  try:r=self.runner(argv,stdout=subprocess.PIPE if stdout is None else stdout,
   stderr=subprocess.PIPE,timeout=timeout,**feed)
  except subprocess.TimeoutExpired as e:
   diagnostic=stderr_diagnostic(e.stderr,None,True,type(e).__name__);diagnostic["timeout_seconds"]=e.timeout
   raise Refusal("DOCKER_RESULT_UNKNOWN",True,diagnostic)from e
  except OSError as e:
   raise Refusal("DOCKER_RESULT_UNKNOWN",True,stderr_diagnostic(str(e),None,True,type(e).__name__))from e
  if len(r.stderr or b"")>65536:
   raise Refusal("DOCKER_STDERR_BOUND",diagnostic=stderr_diagnostic(r.stderr,r.returncode))
  if stdout is None:need(len(r.stdout or b"")<=524288,"DOCKER_RESPONSE_BOUND")
  return r
 def current(self,s):
  r=self.call(["inspect",s["cid"]]);need(r.returncode==0,"WAIT_DEPENDENCY");rows=decode(r.stdout)
  need(type(rows)is list and len(rows)==1,"CONTAINER_INSPECT_SHAPE");v=container_contract(s,rows[0])
  self.unique_writer(v["data"],s["cid"])
  r=self.call(["exec","--user","1000:1000",s["cid"],"/usr/local/bin/python3.14","-I","-B","-c",
   helper_source("source",(s["manifest"],s["source"],v["image"]))])
  need(r.returncode==0 and decode(r.stdout)==dict(source=s["source"],manifest=s["manifest"],members=41),"SOURCE_UNVERIFIED")
  return v
 def unique_writer(self,data,cid):
  # Only public mount metadata of matching running containers: never their Env.
  r=self.call(["ps","--no-trunc","--filter","volume="+data,"--format","{{.ID}}"])
  need(r.returncode==0,"DATA_WRITER_LIST_UNKNOWN")
  ids=r.stdout.decode("ascii").splitlines()
  need(1<=len(ids)<=64 and len(ids)==len(set(ids))and cid in ids
   and all(hexval(x)for x in ids),"DATA_WRITER_LIST_BOUND_OR_UNKNOWN")
  selected_rw=False
  for other in ids:
   r=self.call(["inspect","--format","{{json .Mounts}}",other])
   need(r.returncode==0,"DATA_WRITER_MOUNTS_UNKNOWN");mounts=decode(r.stdout)
   need(type(mounts)is list and len(mounts)<=64 and all(type(x)is dict for x in mounts),"DATA_WRITER_MOUNTS_BOUND")
   matches=[x for x in mounts if x.get("Name")==data]
   need(matches and all(type(x.get("RW"))is bool for x in matches),"DATA_WRITER_MOUNTS_CHANGED")
   writes=any(x["RW"]for x in matches)
   need(not writes or other==cid,"OTHER_DATA_WRITER")
   if other==cid:selected_rw=writes
  need(selected_rw,"SELECTED_DATA_WRITER_NOT_OBSERVED")
 def helper(self,run,purpose,image,mounts,code,input=None,stdout=None,root=False):
  a=["run","--rm","--name","qf-backup-"+purpose+"-"+run,"--label","qf.backup.run_id="+run,
   "--label","qf.backup.purpose="+purpose,"--pull","never","--platform","linux/arm64","--network","none",
   "--read-only","--user","0:0"if root else"1000:1000","--cap-drop","ALL","--security-opt","no-new-privileges",
   "--memory","8192m","--cpus","1","--pids-limit","16"]
  if input is not None:
   need(purpose=="restore" and not root,"RESTORE_STDIN_SCOPE")
   if type(input)is bytes:
    need(0<len(input)<=LIMITS["archive"],"RESTORE_STDIN_SCOPE")
   else:
    st=os.fstat(input.fileno())
    need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=LIMITS["archive"] and input.tell()==0,"RESTORE_STDIN_SCOPE")
   # subprocess input feeds the CLI; Docker needs -i to forward binary stdin.
   # Never use a TTY, which would alter the archive byte stream.
   a+=["--interactive"]
  if root:a+=["--cap-add","CHOWN"]
  for m in mounts:a+=["--mount",m]
  a+=["--entrypoint","/usr/local/bin/python3.14",image,"-I","-B","-c",code]
  try:
   result=self.call(a,timeout=480 if purpose in("capture","restore")else 35,input=input,stdout=stdout)
  except Refusal as error:
   if self.phase_sink and error.diagnostic is not None:
    try:self.phase_sink(run,purpose,error.diagnostic)
    except Exception as e:raise Refusal("PHASE_DIAGNOSTIC_PERSISTENCE_UNKNOWN",True)from e
   raise
  if self.phase_sink:
   try:self.phase_sink(run,purpose,stderr_diagnostic(result.stderr,result.returncode))
   except Exception as e:raise Refusal("PHASE_DIAGNOSTIC_PERSISTENCE_UNKNOWN",True)from e
  return result
 def remove_volume(self,name,run):
  r=self.call(["volume","inspect",name]);need(r.returncode==0,"RESTORE_VOLUME_INSPECT")
  rows=decode(r.stdout);need(len(rows)==1 and rows[0]["Name"]==name and rows[0].get("Labels")=={
   "qf.backup.run_id":run,"qf.backup.purpose":"restore"},"RESTORE_VOLUME_OWNER")
  if self.call(["volume","rm",name]).returncode:raise Refusal("RESTORE_VOLUME_REMOVE_UNKNOWN",True)

def index_rows(raw):
 value=decode(raw)
 need(value.get("schema")==SCHEMA and type(value.get("history"))is list and 1<=len(value["history"])<=2,"INDEX_SHAPE")
 for row in value["history"]:
  need(hexval(row.get("run_id"),32) and row["archive"]==row["run_id"]+".tar.gz"
   and row["receipt"]==row["run_id"]+".verified.json" and type(row["bytes"]) is int
   and row["bytes"]>0 and hexval(row.get("sha256")),"MANAGED_ARCHIVE_SCOPE")
 return value

def verify_row(directory,row):
 need(archive_pin(directory/row["archive"])=={k:row[k] for k in ("bytes","sha256")},"PREVIOUS_VERIFIED_CHANGED")
 receipt=decode(read_file(directory/row["receipt"],524288))
 need(receipt.get("state")=="RESTORE_VERIFIED" and receipt.get("run_id")==row["run_id"]
  and receipt.get("archive_sha256")==row["sha256"],"PREVIOUS_VERIFIED_CHANGED")

def read_index(directory,name="LATEST_VERIFIED.json"):
 need(name in ("LATEST_VERIFIED.json","ROLLBACK_R22_INDEX.json"),"INDEX_SCOPE");p=directory/name
 if not p.exists():return None,dict(schema=SCHEMA,history=[])
 raw=read_file(p,524288);value=index_rows(raw)
 for row in value["history"]:verify_row(directory,row)
 return sha(raw),value

def rollback_row(directory,index,archive_size):
 path=directory/"ROLLBACK_R22_INDEX.json"
 old_pin=None
 if path.exists():
  raw=read_file(path,524288);old_pin=sha(raw);value=index_rows(raw)
  anchor=value["history"][0]
  need(len(value["history"])==1 and anchor["bytes"]<=LEGACY_ARCHIVE_LIMIT,"LEGACY_ROLLBACK_REQUIRED")
  if any(os.path.lexists(directory/anchor[key]) for key in ("archive","receipt")):
   verify_row(directory,anchor)
   return anchor
  # After a successful r22 rotation both old files are retired together.
  # A partial loss or a replacement with an oversized primary is not recovery.
  need(len(index["history"])==1 and index["history"][0]["bytes"]<=LEGACY_ARCHIVE_LIMIT
   and index["history"][0]["run_id"]!=anchor["run_id"],"LEGACY_ROLLBACK_REQUIRED")
 elif archive_size<=LEGACY_ARCHIVE_LIMIT:
  return None
 anchor=next((r for r in index["history"] if r["bytes"]<=LEGACY_ARCHIVE_LIMIT),None)
 need(anchor is not None,"LEGACY_ROLLBACK_REQUIRED");verify_row(directory,anchor)
 cas(path,wire(dict(index,history=[anchor])),old_pin)
 return anchor

def seed_reference(path):
 if path is None:return None
 v=decode(read_file(path,65536));need(v.get("state")=="CURRENT_MINI_DATA_BACKUP_AND_ISOLATED_RESTORE_PASS"
  and v.get("restore",{}).get("state")=="CURRENT_DATA_RESTORE_HASH_AND_NORMAL_CURSOR_READER_PASS","SEED_RECEIPT")
 pin=archive_pin(v["archive"]);need(v.get("archive_pin")==pin,"SEED_PIN")
 return dict(receipt=str(path),archive=v["archive"],sha256=pin["sha256"],verified_at=v.get("at"),external_protected_reference_only=True)

def check_space(directory,usage=None):
 s=os.statvfs(directory)if usage is None else usage
 need(s.f_bavail*s.f_frsize>=3*LIMITS["archive"],"MAC_SPACE_LOW")
 need(s.f_favail>=8,"MAC_INODES_LOW")

def promote(directory,state,proof,before,index_pin,index,seed=None,expected=None):
 run=state["run_id"];captured=directory/(run+".captured.tar.gz");final=directory/(run+".tar.gz")
 need(proof.get("state")=="RESTORE_VERIFIED","FULL_RESTORE_REQUIRED")
 with checked_file(captured,LIMITS["archive"]) as stream:
  pin=digest_archive(stream);need(pin==expected,"RESTORED_CAPTURE_CHANGED")
  stamp=ident(os.fstat(stream.fileno()))
  anchor=rollback_row(directory,index,pin["bytes"])
  receipt=dict(schema=SCHEMA,state="RESTORE_VERIFIED",run_id=run,archive_sha256=pin["sha256"],
   at_epoch=time.time(),instance=before,restore=proof)
  rn=run+".verified.json";exclusive(directory/rn,wire(receipt))
 need(not os.path.lexists(final),"FINAL_ALREADY_EXISTS")
 need(ident(captured.lstat())==stamp,"RESTORED_CAPTURE_CHANGED")
 os.rename(captured,final);fsync_dir(directory)
 final_stamp=ident(final.lstat())
 # rename may advance ctime. Verify the published name still denotes the
 # restored inode and its bytes before giving it to readers or retiring history.
 need(final_stamp[:4]==stamp[:4] and final_stamp[-1]==stamp[-1] and archive_pin(final)==pin,"RESTORED_CAPTURE_CHANGED")
 row=dict(run_id=run,archive=final.name,receipt=rn,**pin,at_epoch=receipt["at_epoch"])
 new=dict(schema=SCHEMA,history=[row])
 if seed or index.get("seed"):new["seed"]=seed or index["seed"]
 latest=directory/"LATEST_VERIFIED.json";previous=read_file(latest,524288) if latest.exists() else None
 need((sha(previous) if previous is not None else None)==index_pin,"CAS_CHANGED")
 retire=[]
 for old in index["history"]:
  if anchor and old["run_id"]==anchor["run_id"]:continue
  verify_row(directory,old)
  for name in (old["archive"],old["receipt"]):
   target=directory/name;retire.append((target,ident(target.lstat())))
 def same_final():
  try:return ident(final.lstat())==final_stamp
  except FileNotFoundError:return False
 need(same_final(),"RESTORED_CAPTURE_CHANGED")
 published=wire(new)
 cas(latest,published,index_pin)
 if not same_final():
  # The archive changed inside the pointer publication. Previous files are
  # still present; restore precisely the prior pointer if we still own it.
  if previous is not None:
   cas(latest,previous,sha(published))
  elif read_file(latest,524288)==published:
   latest.unlink();fsync_dir(directory)
  raise Refusal("RESTORED_CAPTURE_CHANGED",True)
 need(read_file(latest,524288)==published,"CAS_CHANGED")
 for target,stamp_before in retire:
  need(same_final() and ident(target.lstat())==stamp_before,"RETENTION_CHANGED")
  target.unlink();fsync_dir(directory)
 need(same_final(),"RESTORED_CAPTURE_CHANGED")
 return row

@contextlib.contextmanager
def backup_lock(directory):
 fd=os.open(directory/"backup.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and s.st_nlink==1
   and stat.S_IMODE(s.st_mode)==0o600,"BACKUP_LOCK");fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
 finally:os.close(fd)

def inspect_backup(plist,directory,runner=None):
 s=selector(plist);docker=Docker(s,runner);result=dict(state="INSPECTED_NO_WRITE",instance=docker.current(s),
  alarm_delivery="NOT_CONFIGURED",limits=LIMITS);directory=Path(directory)
 if directory.exists():
  physical(directory);_,result["verified"]=read_index(directory);p=directory/"RUN_STATE.json"
  if p.exists():
   state=decode(read_file(p,524288));result["run"]=state
   if state.get("state")not in("VERIFIED","FAILED","WAIT_BUSY","WAIT_DEPENDENCY"):
    result["state"]="INSPECT_REQUIRED";result["helpers"]=[]
    need(hexval(state.get("run_id"),32),"RUN_ID_SCOPE")
    for purpose in("capture","init","restore"):
     r=docker.call(["inspect","qf-backup-"+purpose+"-"+state["run_id"]])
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
  for phase in("capture","init","restore"):
   meta=directory/(phase+".stderr.json");raw=directory/(phase+".stderr.raw")
   if meta.exists():
    value=decode(read_file(meta,65536));body=read_file(raw,65536)
    result["phase_diagnostics"].append({k:value.get(k)for k in
     ("phase","run_id","returncode","partial","truncated","bytes","sha256","exception_type")})
    result["phase_diagnostics"][-1]["integrity"]=len(body)==value.get("bytes")and sha(body)==value.get("sha256")
 return result

def once(plist,directory,runner=None,seed_receipt=None):
 directory=private_dir(directory)
 with backup_lock(directory):
  statepath=directory/"RUN_STATE.json"
  if statepath.exists():
   prior=decode(read_file(statepath,524288))
   need(prior.get("state")in("VERIFIED","FAILED","WAIT_BUSY","WAIT_DEPENDENCY"),"PRIOR_UNKNOWN_INSPECT_ONLY")
  index_pin,index=read_index(directory);seed=index.get("seed")or seed_reference(seed_receipt);check_space(directory)
  selected=selector(plist);docker=Docker(selected,runner,lambda run,phase,d:phase_stderr(directory,run,phase,d))
  before=docker.current(selected);run=uuid.uuid4().hex
  state=dict(schema=SCHEMA,run_id=run,state="INTENT",instance=before,alarm_delivery="PENDING_DELIVERY",
   previous_verified_retained=bool(index["history"]or seed),last_verified=index["history"][0]if index["history"]else seed)
  cas(statepath,wire(state),sha(read_file(statepath,524288))if statepath.exists()else None)
  partial=directory/(run+".partial");captured=directory/(run+".captured.tar.gz")
  volume="qf-backup-restore-"+run;volume_known=False
  def status(name,reason=None):
   state.update(state=name,at_epoch=time.time())
   if reason:state["reason"]=reason
   cas(statepath,wire(state),sha(read_file(statepath,524288)));return state
  try:
   dm="type=volume,src="+before["data"]+",dst=/backup,readonly"
   cm="type=volume,src="+before["code"]+",dst=/code,readonly,volume-subpath=runtime"
   deps="type=volume,src="+before["deps"]+",dst=/deps,readonly"
   fd=os.open(partial,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
   with os.fdopen(fd,"wb")as out:
    r=docker.helper(run,"capture",before["image"],[dm,cm,deps],helper_source("capture"),stdout=out)
    out.flush();os.fsync(out.fileno());saved=ident(os.fstat(out.fileno()))
   if r.returncode:
    reason=r.stderr.strip().splitlines()[-1:]
    raise Refusal(reason[0].decode()if reason in([b"WAIT_BUSY"],[b"WAIT_DEPENDENCY"])else"CAPTURE_FAILED")
   with checked_file(partial,LIMITS["archive"]) as archive:
    need(ident(os.fstat(archive.fileno()))==saved,"FILE_CHANGED")
    meta=validate_archive(archive);pin=digest_archive(archive)
   need(docker.current(selector(plist))==before,"INSTANCE_CHANGED_CAPTURE")
   os.rename(partial,captured);fsync_dir(directory);status("CAPTURED")
   r=docker.call(["volume","inspect",volume])
   if r.returncode==0 or b"no such volume"not in r.stderr.lower():raise Refusal("RESTORE_VOLUME_UNKNOWN",True)
   r=docker.call(["volume","create","--label","qf.backup.run_id="+run,"--label","qf.backup.purpose=restore",volume])
   if r.returncode:raise Refusal("RESTORE_VOLUME_CREATE_UNKNOWN",True)
   volume_known=True
   # Explicit guards, including under -O; only this newly created, labeled empty volume is mounted.
   init=("from pathlib import Path;import os\np=Path('/restore')\n"
    "if list(p.iterdir()):raise SystemExit(2)\nos.chmod(p,0o700);os.chown(p,1000,1000)\n"
    "s=os.statvfs(p)\nif s.f_favail<%d or s.f_bavail*s.f_frsize<%d+%d*s.f_frsize:raise SystemExit(2)\n"
    %(len(meta["files"])+len(meta["directories"])+3,pin["bytes"]+meta["logical_bytes"],
      len(meta["files"])+len(meta["directories"])+3))
   r=docker.helper(run,"init",before["image"],["type=volume,src="+volume+",dst=/restore"],init,root=True)
   need(r.returncode==0,"VM_SPACE_OR_INIT_FAILED")
   with checked_file(captured,LIMITS["archive"]) as archive:
    r=docker.helper(run,"restore",before["image"],["type=volume,src="+volume+",dst=/restore",cm,deps],
     helper_source("restore",pin),input=archive)
   need(r.returncode==0,"ISOLATED_RESTORE_FAILED");proof=decode(r.stdout)
   need(proof.get("state")=="RESTORE_VERIFIED","FULL_RESTORE_REQUIRED")
   docker.remove_volume(volume,run);volume_known=False
   need(docker.current(selector(plist))==before,"INSTANCE_CHANGED_PROMOTE")
   state["last_verified"]=promote(directory,state,proof,before,index_pin,index,seed,expected=pin)
   return status("VERIFIED")
  except Exception as error:
   unknown=isinstance(error,Refusal)and error.unknown;code=error.code if isinstance(error,Refusal)else"BACKUP_FAILED"
   if(directory/(run+".verified.json")).exists():unknown=True
   if not unknown:
    if volume_known:
     try:docker.remove_volume(volume,run)
     except Exception:unknown=True
    if not unknown:
     for own in(partial,captured):
      if own.exists():
       with checked_file(own,LIMITS["archive"]):pass
       own.unlink();fsync_dir(directory)
   return status("INSPECT_REQUIRED"if unknown else code if code in("WAIT_BUSY","WAIT_DEPENDENCY")else"FAILED",code)

def record_failure(directory,code):
 """One bounded local failure slot; explicitly no claim of remote delivery."""
 directory=private_dir(directory)
 with backup_lock(directory):
  path=directory/"LAST_FAILURE.json"
  old=sha(read_file(path,65536))if path.exists()else None
  value=dict(state="FAILED",reason=code,at_epoch=time.time(),alarm_delivery="PENDING_DELIVERY")
  try:
   _,index=read_index(directory);value["last_verified"]=index["history"][0]if index["history"]else index.get("seed")
  except Exception:value["last_verified"]="UNKNOWN"
  cas(path,wire(value),old)

def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__);a=parser.add_mutually_exclusive_group(required=True)
 a.add_argument("--inspect",action="store_true");a.add_argument("--once",action="store_true")
 parser.add_argument("--agent-plist",required=True,type=Path);parser.add_argument("--backup-dir",required=True,type=Path)
 parser.add_argument("--seed-receipt",type=Path);args=parser.parse_args(argv)
 try:
  v=inspect_backup(args.agent_plist,args.backup_dir)if args.inspect else once(args.agent_plist,args.backup_dir,seed_receipt=args.seed_receipt)
  if args.once and v["state"]not in("VERIFIED","WAIT_BUSY","WAIT_DEPENDENCY"):
   record_failure(args.backup_dir,v.get("reason",v["state"]))
  print(json.dumps(v,sort_keys=True));return 0 if v["state"]in("INSPECTED_NO_WRITE","VERIFIED")else 2
 except Exception as e:
  code=e.code if isinstance(e,Refusal)else"BACKUP_REFUSED"
  if args.once:
   try:record_failure(args.backup_dir,code)
   except Exception:pass  # Printed failure remains nonzero; no false persistence/delivery claim.
  print(json.dumps(dict(state="INSPECT_REQUIRED",reason=code,
   alarm_delivery="NOT_CONFIGURED")));return 2

if __name__=="__main__":raise SystemExit(main())
