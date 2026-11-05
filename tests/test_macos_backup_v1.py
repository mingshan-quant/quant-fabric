"""Offline filesystem/Core combinations; no Docker, research, key or network."""
from pathlib import Path
import contextlib, copy, gzip, importlib.util, io, json, os, plistlib, stat
import subprocess, sys, tarfile, tempfile, unittest, zlib
import threading
from types import SimpleNamespace
from unittest.mock import patch

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"core/producer"),str(REPO/"producer"),str(REPO/"tests")]
from producer import macos_backup_v1 as B
import supply_core as S
import consume_feedback as F
import loop as L
from producer import closed_jobs_v1 as J
from test_r41_closed_jobs_v1 import job,proof,Files

def data_fixture(root,count=3,sharded=False,pending=False):
 runtime=root/"runtime"
 for n in B.RW:(runtime/n).mkdir(parents=True,exist_ok=True)
 with L.snapshot_writes(runtime):pass
 jobs=[job(i)for i in range(1,count+1)]
 state={"supply":{"version":S.VERSION,"jobs":jobs,"last_batch":"B1"},"unknown_root":{"preserve":True}}
 files=Files(runtime);files.atomic(runtime/"state/continuation.json",state)
 if sharded:J.save(runtime,J.load(runtime,(runtime/"state/continuation.json").read_bytes()),
  atomic=files.atomic,exclusive=files.exclusive,eligible=proof,compact_at=1)
 cursor=dict(schema_version=1,actor="research-01",handled_cursor=8,fetch_cursor=6,
  remote_ack_cursor=3,pending_ack={"event":"original-pending"}if pending else None)
 (runtime/"state/feedback_consumed.json").write_bytes(B.wire({"consumed":[],"transport":{"signed_cursor_v1":cursor}}))
 # Use the real current Core migration to construct its current physical layout,
 # before the snapshot. Restore must never rewrite a captured legacy control.
 if F.transport_cursor(runtime)!=cursor:raise AssertionError("fixture cursor")
 (runtime/"records/qfthin_research.jsonl").write_bytes(b"".join(B.wire({"trial":i})for i in range(count+1)))
 for i in range(count):
  (runtime/"outbox"/(str(i)+".result-queued")).write_bytes(B.wire(dict(item=str(i),result_sha256=str(i)*64)))
 return runtime,jobs,cursor

def selector_fixture(root,generation="a"):
 host=root/"host";host.mkdir();(host/"runtime-state").mkdir()
 source=host/"resident_host.py";source.write_bytes(b"# inert installed fixed Host; never imported\n")
 cid=generation*64;commit=generation*40;mp="b"*64;image=B.ENGINE_DIGEST
 mounts={"/qf/runtime/"+n:["data-vol",True]for n in B.RW}
 mounts.update({"/qf/runtime":["code-"+generation,False],"/qf/deps":["deps",False],
  "/qf/runtime/config":["public-config",False],"/qf/engineering":["engineering",False]})
 sub={"/qf/runtime/"+n:"runtime/"+n for n in B.RW}
 sub.update({"/qf/runtime":"runtime","/qf/deps":"","/qf/runtime/config":"","/qf/engineering":""})
 env={"QF_NATIVE_SOURCE_COMMIT":commit,"QF_NODE_SOURCE_MANIFEST_SHA256":mp}
 cfg=dict(schema_version=1,mode="TEST",live=False,label="com.quant-fabric.research01",
  docker="/inert/docker",container_name="fixed-"+generation,source_commit=commit,
  source_manifest_sha256=mp,host_tool_sha256=B.sha(source.read_bytes()),creation_commands_sha256="d"*64,
  mount_contract=mounts,mount_subpaths=sub,guest_env=env,host_key_path="/FORBIDDEN/PRIVATE")
 raw=B.wire(cfg);(host/"RESIDENT_FIXED.json").write_bytes(raw)
 (host/"ADOPTED_CONTAINER.json").write_bytes(B.wire(dict(container_id=cid,creation_commands_sha256="d"*64)))
 (host/"runtime-state/HOST_STATE.json").write_bytes(B.wire(dict(container_id=cid,state="ATTACH_EXISTING",at_epoch=1)))
 plist=root/"research01.plist";plist.write_bytes(plistlib.dumps(dict(Label=cfg["label"],
  ProgramArguments=["/inert/python","-I","-B",str(source),"run","--config-sha256",B.sha(raw)])))
 v=dict(Id=cid,Name="/"+cfg["container_name"],Image=image,
  State=dict(Running=True,Status="running",Paused=False,Restarting=False,Dead=False,Pid=9625,StartedAt="fixed-start"),
  Config=dict(User="1000:1000",Entrypoint=["/usr/local/bin/python3.14"],Cmd=B.NODE_CMD,
   Env=[k+"="+x for k,x in env.items()]),
  HostConfig=dict(NetworkMode="bridge",ReadonlyRootfs=True,Privileged=False,CapDrop=["ALL"],CapAdd=[],
   RestartPolicy=dict(Name="no",MaximumRetryCount=0),SecurityOpt=["no-new-privileges"],Memory=4*1024**3,
   NanoCpus=2000000000,PidsLimit=128,Mounts=[dict(Target=k,VolumeOptions={"Subpath":x})for k,x in sub.items()]),
  Mounts=[dict(Destination=k,Name=x[0],RW=x[1])for k,x in mounts.items()])
 return plist,cfg,v

class FakeDocker:
 """Only the external command boundary is fake; capture/restore and Core are real."""
 def __init__(self,data,value,fail=None):
  self.data,self.value,self.fail=data,value,fail;self.calls=[];self.volumes={};self.temp=[];self.shared={};self.restore_input_regular=[]
 def close(self):
  for t in self.temp:t.cleanup()
 def __call__(self,argv,**kw):
  self.calls.append((argv,kw));a=argv[3:]
  def result(code=0,out=b"",err=b""):return subprocess.CompletedProcess(argv,code,out,err)
  if a[0]=="ps":
   if self.fail=="writer-list":return result(1,err=b"writer metadata permission denied")
   ids=[self.value["Id"],*self.shared]
   if self.fail=="writer-bound":ids += [format(i,"064x")for i in range(65)]
   return result(out=("\n".join(ids)+"\n").encode())
  if a[:3]==["inspect","--format","{{json .Mounts}}"]:
   if self.fail=="writer-inspect":return result(1,err=b"mount inspect unavailable")
   return result(out=B.wire(self.value["Mounts"]if a[3]==self.value["Id"]else self.shared[a[3]]))
  if a[0]=="inspect":
   if a[1]==self.value["Id"]:return result(out=B.wire([self.value]))
   return result(1,err=b"No such object")
  if a[0]=="exec":
   if self.fail=="source":return result(2,err=b"SOURCE_MEMBER")
   return result(out=B.wire(dict(source=self.value["Config"]["Env"][0].split("=",1)[1],
    manifest=self.value["Config"]["Env"][1].split("=",1)[1],members=41)))
  if a[:2]==["volume","inspect"]:
   return result(out=B.wire([self.volumes[a[2]]]))if a[2]in self.volumes else result(1,err=b"no such volume")
  if a[:2]==["volume","create"]:
   name=a[-1];labels={a[i+1].split("=",1)[0]:a[i+1].split("=",1)[1]for i,x in enumerate(a)if x=="--label"}
   self.volumes[name]=dict(Name=name,Labels=labels);return result(out=(name+"\n").encode())
  if a[:2]==["volume","rm"]:
   del self.volumes[a[2]];return result(out=b"removed")
  if a[0]=="run":
   labels={a[i+1].split("=",1)[0]:a[i+1].split("=",1)[1]for i,x in enumerate(a)if x=="--label"}
   purpose=labels["qf.backup.purpose"]
   if self.fail==purpose+"-timeout":raise subprocess.TimeoutExpired(argv,kw["timeout"],stderr=b"timeout-partial-"+purpose.encode())
   if self.fail==purpose+"-large":return result(2,err=b"x"*70000)
   if self.fail==purpose:return result(2,err=b"known-failure")
   if purpose=="capture":
    with patch.object(B,"core_modules",return_value=(S,F)):B.capture_consistent(self.data,kw["stdout"])
    return result()
   if purpose=="init":return result()
   if purpose=="restore":
    t=tempfile.TemporaryDirectory();self.temp.append(t)
    # Model the actual Docker CLI boundary, not just subprocess.run(input=...).
    # Without interactive Docker leaves the container stdin at EOF.
    source=kw.get("stdin")
    if source is not None:
     fd=source if isinstance(source,int) else source.fileno()
     self.restore_input_regular.append(stat.S_ISREG(os.fstat(fd).st_mode))
    incoming=source if source is not None else io.BytesIO(kw.get("input") or b"")
    if "--interactive" not in a and "-i" not in a:incoming=io.BytesIO(b"")
    try:
     with contextlib.ExitStack() as managed:
      if isinstance(incoming,int):incoming=managed.enter_context(os.fdopen(os.dup(incoming),"rb"))
      proof=B.restore_stdin(incoming,Path(t.name).resolve(),modules=(S,F))
    except B.Refusal as error:return result(2,err=(error.code+"\n").encode())
    return result(out=B.wire(proof))
  raise AssertionError("unexpected command "+repr(a))

class Backups(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
 def archive(self,root,**kw):
  out=io.BytesIO();meta=B.capture_tree(root,out,**kw);return out.getvalue(),meta
 def paired(self,count=3,pending=False):
  d=self.root/"data";d.mkdir();runtime,jobs,cursor=data_fixture(d,count,True,pending)
  plist,cfg,v=selector_fixture(self.root)
  fake=FakeDocker(d,v);self.addCleanup(fake.close)
  return d,runtime,jobs,cursor,plist,cfg,v,fake
 def test_import_and_help_no_actions(self):
  with patch("subprocess.run",side_effect=AssertionError("no process")),patch.object(B,"read_file",side_effect=AssertionError("no reads")):
   spec=importlib.util.spec_from_file_location("backup_import_only",B.__file__)
   m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
   with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit)as e:m.main(["--help"])
   self.assertEqual(e.exception.code,0)
  self.assertFalse(list(self.root.iterdir()))
 def test_two_generations_real_selector_and_13_mounts(self):
  for gen in("a","e"):
   folder=self.root/gen;folder.mkdir();plist,cfg,v=selector_fixture(folder,gen)
   selected=B.selector(plist);actual=B.container_contract(selected,v)
   self.assertEqual(actual["cid"],gen*64);self.assertEqual(len(actual["mounts"]),13)
   self.assertEqual(actual["subpaths"]["/qf/runtime"],"runtime")
   self.assertNotIn("host_key_path",repr(selected))
 def test_selector_hash_symlink_mode_and_mount_counterexamples(self):
  p,c,v=selector_fixture(self.root);s=B.selector(p)
  for target,change in(("Pid",0),("Running",False),("Paused",True)):
   x=copy.deepcopy(v);x["State"][target]=change
   with self.subTest(target=target),self.assertRaises(B.Refusal):B.container_contract(s,x)
  x=copy.deepcopy(v);x["HostConfig"]["Mounts"][0]["VolumeOptions"]["Subpath"]="runtime/wrong"
  with self.assertRaisesRegex(B.Refusal,"SUBPATH"):B.container_contract(s,x)
  x=copy.deepcopy(v);x["Mounts"].append(x["Mounts"][0])
  with self.assertRaises(B.Refusal):B.container_contract(s,x)
  host=Path(plistlib.loads(p.read_bytes())["ProgramArguments"][3]);host.chmod(0o666)
  with self.assertRaisesRegex(B.Refusal,"PROTECTED"):B.selector(p)
  host.chmod(0o644);host.write_bytes(b"changed")
  with self.assertRaisesRegex(B.Refusal,"HOST_PIN"):B.selector(p)

 def test_normal_host_restart_stable_state_is_healthy_but_other_states_refuse(self):
  # Host.run deliberately keeps START_SAME_PREPARED_CONTAINER after it starts
  # the same adopted CID; it does not rewrite this state into ATTACH_EXISTING.
  # This is the actual gen3/failures1 recovery contract, not a second producer.
  p,c,v=selector_fixture(self.root)
  host=Path(plistlib.loads(p.read_bytes())["ProgramArguments"][3]).parent
  statepath=host/"runtime-state/HOST_STATE.json"
  recovered=dict(container_id=v["Id"],state="START_SAME_PREPARED_CONTAINER",
   generation=3,failures=1,at_epoch=1)
  statepath.write_bytes(B.wire(recovered));fake=FakeDocker(self.root,v);self.addCleanup(fake.close)
  result=B.inspect_backup(p,self.root/"not-created-backup-dir",fake)
  self.assertEqual(result["state"],"INSPECTED_NO_WRITE")
  self.assertEqual(result["instance"]["cid"],v["Id"])
  self.assertEqual(json.loads(statepath.read_bytes()),recovered)
  self.assertFalse((self.root/"not-created-backup-dir").exists())
  self.assertFalse(any(a[3]in("run","start","stop","rm")for a,k in fake.calls))
  for bad in("HOLD_INSPECT_NO_RESTART","NOT_STARTED","BOUNDED_RESTART_PENDING",
             "EXISTING_COLIMA_START_REQUESTED","HOST_MONITOR_DETACHED_BUSINESS_STATE_UNKNOWN",
             "CONTAINER_EXITED_ZERO_BUSINESS_READBACK_REQUIRED","UNKNOWN",None):
   with self.subTest(state=bad):
    statepath.write_bytes(B.wire(dict(recovered,state=bad)))
    with self.assertRaisesRegex(B.Refusal,"ADOPTED_INSTANCE"):B.selector(p)
  statepath.write_bytes(B.wire(recovered));stopped=copy.deepcopy(v)
  stopped["State"].update(Running=False,Status="exited")
  with self.assertRaisesRegex(B.Refusal,"RUNNING_INSTANCE"):
   B.container_contract(B.selector(p),stopped)
  statepath.write_bytes(B.wire(dict(recovered,container_id="f"*64)))
  with self.assertRaisesRegex(B.Refusal,"ADOPTED_INSTANCE"):B.selector(p)
 def test_source41_exact_members_and_changed_member(self):
  root=self.root/"source";root.mkdir()
  files={}
  for name in["producer/p%d.py"%i for i in range(38)]+["producer/loop.py","runner/a.py","dashboard/a.py"]:
   path=root/name;path.parent.mkdir(exist_ok=True);path.write_bytes(name.encode())
   if name=="producer/loop.py":path.write_bytes(b"\ndef snapshot_writes(root):pass\n")
   files[name]=dict(bytes=path.stat().st_size,sha256=B.sha(path.read_bytes()),mode="100644",git_path=name)
  profile=dict(ccxt="4.5.90",config_digest="sha256:2db48eaa849310f0b5d274882b0aa53eeb5e72eee4ec97e9c10131bdd14cfcf4",
   executable="/usr/local/bin/python3.14",gid=1000,home="/home/ftuser",manifest_digest=B.ENGINE_DIGEST,
   numpy="2.5.4",pandas="3.0.6",platform="linux/arm64",psutil="7.2.2",python="3.14.10",uid=1000,version="2026.10")
  document=dict(source_commit="a"*40,engine_image="freqtradeorg/freqtrade@"+B.ENGINE_DIGEST,
   engine_profile=profile,files=files)
  raw=B.wire(document)
  (root/"NODE_SOURCE_MANIFEST.json").write_bytes(raw)
  proof=B.verify_source(root,B.sha(raw),"a"*40,B.ENGINE_DIGEST);self.assertEqual(proof["members"],41)
  for field,value in(("manifest_digest","sha256:"+"f"*64),("platform","linux/amd64"),
                     ("version","2026.9"),("python","3.12.0"),("uid",0)):
   with self.subTest(field=field):
    wrong=copy.deepcopy(document);wrong["engine_profile"][field]=value;bad=B.wire(wrong)
    (root/"NODE_SOURCE_MANIFEST.json").write_bytes(bad)
    with self.assertRaisesRegex(B.Refusal,"OFFICIAL_ARM_ENGINE_MAPPING"):
     B.verify_source(root,B.sha(bad),"a"*40,B.ENGINE_DIGEST)
  for value in(B.ENGINE_DIGEST,"untrusted.example/freqtrade@"+B.ENGINE_DIGEST,
               "freqtradeorg/freqtrade@sha256:"+"f"*64):
   wrong=copy.deepcopy(document);wrong["engine_image"]=value;bad=B.wire(wrong)
   (root/"NODE_SOURCE_MANIFEST.json").write_bytes(bad)
   with self.subTest(image=value),self.assertRaisesRegex(B.Refusal,"OFFICIAL_ARM_ENGINE_MAPPING"):
    B.verify_source(root,B.sha(bad),"a"*40,B.ENGINE_DIGEST)
  (root/"NODE_SOURCE_MANIFEST.json").write_bytes(raw)
  legacy=copy.deepcopy(document);body=b"# old producer without shared fence\n"
  legacy["files"]["producer/loop.py"].update(bytes=len(body),sha256=B.sha(body))
  (root/"producer/loop.py").write_bytes(body);legacy_raw=B.wire(legacy)
  (root/"NODE_SOURCE_MANIFEST.json").write_bytes(legacy_raw)
  with self.assertRaisesRegex(B.Refusal,"SNAPSHOT_PROTOCOL_REQUIRED"):
   B.verify_source(root,B.sha(legacy_raw),"a"*40,B.ENGINE_DIGEST)
  (root/"producer/loop.py").write_bytes(b"\ndef snapshot_writes(root):pass\n")
  (root/"NODE_SOURCE_MANIFEST.json").write_bytes(raw)
  (root/"producer/p0.py").write_bytes(b"drift")
  with self.assertRaisesRegex(B.Refusal,"SOURCE_MEMBER"):B.verify_source(root,B.sha(raw),"a"*40,B.ENGINE_DIGEST)

 def test_only_selected_running_container_can_write_data_other_readers_allowed(self):
  p,c,v=selector_fixture(self.root);selected=B.selector(p);fake=FakeDocker(self.root,v);self.addCleanup(fake.close)
  fake.shared["e"*64]=[dict(Name="data-vol",RW=False,Destination="/backup")]
  docker=B.Docker(selected,fake);self.assertEqual(docker.current(selected)["cid"],v["Id"])
  others=[a for a,k in fake.calls if a[-1]=="e"*64]
  self.assertEqual(len(others),1);self.assertEqual(others[0][3:6],["inspect","--format","{{json .Mounts}}"])
  self.assertFalse(any("Env"in x for a,k in fake.calls for x in a))
  fake.shared["e"*64][0]["RW"]=True
  with self.assertRaisesRegex(B.Refusal,"OTHER_DATA_WRITER"):docker.current(selected)

 def test_writer_queries_unknown_over_bound_or_changed_mounts_refuse(self):
  p,c,v=selector_fixture(self.root);selected=B.selector(p);fake=FakeDocker(self.root,v);self.addCleanup(fake.close)
  for failure,code in(("writer-list","LIST_UNKNOWN"),("writer-bound","LIST_BOUND"),("writer-inspect","MOUNTS_UNKNOWN")):
   fake.fail=failure
   with self.subTest(failure=failure),self.assertRaisesRegex(B.Refusal,code):B.Docker(selected,fake).current(selected)
  fake.fail=None;fake.shared["f"*64]=[]
  with self.assertRaisesRegex(B.Refusal,"MOUNTS_CHANGED"):B.Docker(selected,fake).current(selected)
 def test_real_capture_restore_core_inline_and_shards_dynamic_counts_pending(self):
  for count,shards in((2,False),(7,True)):
   source=self.root/str(count);source.mkdir();runtime,jobs,cursor=data_fixture(source,count,shards,True)
   before={str(p.relative_to(source)):p.read_bytes()for p in source.rglob("*")if p.is_file()}
   raw,meta=self.archive(source);destination=self.root/("restore"+str(count));destination.mkdir()
   proof=B.restore_tree(raw,destination,modules=(S,F))
   self.assertEqual(proof["jobs"],count);self.assertEqual(proof["results"],count)
   self.assertEqual(proof["journal_rows"],count+1);self.assertEqual(proof["cursor"],cursor)
   self.assertEqual(S.load(destination/"runtime/state/continuation.json")["supply"]["jobs"],jobs)
   self.assertEqual({n:(destination/n).read_bytes()for n in before},before)
   self.assertEqual({str(p.relative_to(source)):p.read_bytes()for p in source.rglob("*")if p.is_file()},before)
   if shards:self.assertLess(len(json.loads((runtime/"state/continuation.json").read_bytes())["supply"]["jobs"]),count)
 def test_snapshot_mutations_links_and_secret_rejected(self):
  for kind in("content","new","delete","mode"):
   with self.subTest(kind=kind):
    folder=self.root/kind;folder.mkdir();data_fixture(folder)
    f=folder/"runtime/records/qfthin_research.jsonl"
    def mutate():
     if kind=="content":f.write_bytes(b"changed")
     elif kind=="new":(folder/"runtime/records/new").write_bytes(b"x")
     elif kind=="delete":f.unlink()
     else:f.chmod(0o600)
    with self.assertRaises((B.Refusal,FileNotFoundError)):self.archive(folder,before_second=mutate)
  folder=self.root/"links";folder.mkdir();data_fixture(folder)
  p=folder/"runtime/items/link";p.symlink_to(folder/"runtime/state/continuation.json")
  with self.assertRaisesRegex(B.Refusal,"SYMLINK"):self.archive(folder)
  p.unlink();os.link(folder/"runtime/state/continuation.json",p)
  with self.assertRaisesRegex(B.Refusal,"REGULAR"):self.archive(folder)
  p.unlink();(folder/"runtime/items/secret.key").write_bytes(b"secret")
  with self.assertRaisesRegex(B.Refusal,"SECRET"):self.archive(folder)
 def rewrite_tar(self,raw,alter):
  rows=[]
  with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz")as tf:
   for m in tf.getmembers():rows.append((m,tf.extractfile(m).read()if m.isfile()else None))
  rows=alter(rows);out=io.BytesIO()
  with tarfile.open(fileobj=out,mode="w:gz")as tf:
   for m,b in rows:tf.addfile(m,io.BytesIO(b)if b is not None else None)
  return out.getvalue()
 def test_archive_path_duplicate_type_hash_and_tail_counterexamples(self):
  source=self.root/"src";source.mkdir();data_fixture(source);raw,_=self.archive(source)
  cases={}
  cases["duplicate"]=self.rewrite_tar(raw,lambda x:[*x,x[-1]])
  def rename(rows):rows[0][0].name="../escape";return rows
  cases["traversal"]=self.rewrite_tar(raw,rename)
  def link(rows):rows[0][0].type=tarfile.SYMTYPE;rows[0][0].linkname="/escape";return rows
  cases["link"]=self.rewrite_tar(raw,link)
  def corrupt(rows):
   for i,(m,b)in enumerate(rows):
    if b and m.name!=B.MANIFEST:rows[i]=(m,b"x"*len(b));break
   return rows
  cases["hash"]=self.rewrite_tar(raw,corrupt)
  cases["gzip-corrupt"]=raw[:-8]+b"corrupt!"
  cases["gzip-tail"]=raw+gzip.compress(b"hidden payload")
  for name,data in cases.items():
   with self.subTest(name=name),self.assertRaises((B.Refusal,OSError,EOFError,tarfile.TarError,zlib.error)):B.validate_archive(data)

 def long_real_path_archive(self):
  # Exact ordinary long directory shape observed in the verified seed's PAX
  # headers; contents here are inert, never the production research data.
  source=self.root/"long-path-source";source.mkdir();data_fixture(source,2,True,True)
  relative=("runtime/freeze/native_h9_inputs/"
   "39e821e3d1ee61e713f50d05eb7b0726a1200a8a65d8ffcb2e99667e1fc78460/data/futures")
  directory=source/relative;directory.mkdir(parents=True)
  data=directory/"BTC_USDT_USDT-1h-futures.json";data.write_bytes(b"[[0,1,1,1,1,0]]\n")
  raw,meta=self.archive(source)
  return raw,meta,relative,data.read_bytes()

 def test_real_long_directory_pax_suffix_capture_and_full_restore(self):
  raw,meta,relative,original=self.long_real_path_archive()
  with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz")as tf:
   directory=tf.getmember(relative)
   self.assertTrue(directory.isdir());self.assertEqual(directory.pax_headers,{"path":relative+"/"})
   self.assertNotEqual(directory.pax_headers["path"],directory.name)
   self.assertTrue(B.pax_path_matches(directory))
  self.assertEqual(B.validate_archive(raw),meta)
  destination=self.root/"restore-long";destination.mkdir()
  proof=B.restore_tree(raw,destination,modules=(S,F))
  self.assertEqual(proof["state"],"RESTORE_VERIFIED")
  self.assertEqual((destination/relative/"BTC_USDT_USDT-1h-futures.json").read_bytes(),original)

 def test_pax_suffix_is_one_directory_slash_only_no_extra_fields_links_or_escape(self):
  raw,meta,relative,original=self.long_real_path_archive()
  def altered(kind):
   def change(rows):
    for member,body in rows:
     if member.name!=relative:continue
     if kind=="double-slash":member.pax_headers["path"]=relative+"//"
     elif kind=="extra-field":member.pax_headers["comment"]="not part of the format"
     elif kind=="escape":member.pax_headers["path"]="../escape/"
     elif kind=="symlink":member.type=tarfile.SYMTYPE;member.linkname="/outside"
     elif kind=="file-slash":member.type=tarfile.REGTYPE;member.size=0
     return rows
    raise AssertionError("real long directory missing")
   return self.rewrite_tar(raw,change)
  for kind in("double-slash","extra-field","escape","symlink","file-slash"):
   with self.subTest(kind=kind),self.assertRaises((B.Refusal,tarfile.TarError)):
    B.validate_archive(altered(kind))
 def test_capacity_and_low_disk_boundaries(self):
  source=self.root/"src";source.mkdir();data_fixture(source);raw,_=self.archive(source)
  for field in("file","manifest","data","files","archive"):
   limits=dict(B.LIMITS);limits[field]=1
   with self.subTest(field=field),self.assertRaises(B.Refusal):self.archive(source,limits=limits)
  limits=dict(B.LIMITS,gzip=100)
  with self.assertRaisesRegex(B.Refusal,"GZIP_BOUND"):B.validate_archive(raw,limits)
  with self.assertRaisesRegex(B.Refusal,"SPACE"):B.check_space(self.root,SimpleNamespace(f_bavail=1,f_frsize=4096))

 def test_large_stream_with_short_pipe_reads_and_archive_failures(self):
  # Reject unbounded reads at the public stream boundary, even when a pipe
  # returns much less than requested. The journal/queue/cursor readers are real.
  import random
  class LimitedRead(io.BytesIO):
   def read(self,n=-1):
    if not 0<=n<=1024*1024:raise AssertionError("unbounded archive read: %r"%n)
    return super().read(n)
  class Pipe:
   def __init__(self,raw):self.f=io.BytesIO(raw)
   def read(self,n=-1):
    if not 0<=n<=1024*1024:raise AssertionError("unbounded pipe read: %r"%n)
    return self.f.read(min(n,7001))
  source=self.root/"source";source.mkdir();runtime,jobs,cursor=data_fixture(source,pending=True)
  payload=random.Random(47).randbytes(2*1024*1024+33)
  (runtime/"records/sample.bin").write_bytes(payload)
  raw,metadata=self.archive(source);self.assertGreater(len(raw),2*1024*1024)
  self.assertEqual(B.validate_archive(LimitedRead(raw)),metadata)
  dest=self.root/"restored";dest.mkdir()
  proof=B.restore_stdin(Pipe(raw),dest,modules=(S,F))
  self.assertEqual(proof["cursor"],cursor)
  self.assertEqual((dest/"runtime/records/sample.bin").read_bytes(),payload)
  limit=dict(B.LIMITS,gzip=len(gzip.decompress(raw))-1)
  def escape(rows):rows[0][0].name="../outside-restore";return rows
  for name,body,limits in [("truncated",raw[:-1],None),("second-empty-gzip",raw+gzip.compress(b""),None),
                           ("expanded",raw,limit),("escaped",self.rewrite_tar(raw,escape),None)]:
   bad=self.root/name;bad.mkdir()
   with self.subTest(name=name):
    with self.assertRaises((B.Refusal,OSError,EOFError,tarfile.TarError,zlib.error)):
     B.restore_stdin(Pipe(body),bad,limits=limits,modules=(S,F))
    self.assertFalse((bad/"runtime").exists());self.assertFalse((self.root/"outside-restore").exists())

 def test_restore_refuses_insufficient_blocks_or_inodes(self):
  source=self.root/"source";source.mkdir();data_fixture(source)
  raw,meta=self.archive(source);dest=self.root/"restore";dest.mkdir()
  for blocks,inodes in [(0,1000000),(10000000,1)]:
   with self.subTest(blocks=blocks,inodes=inodes),self.assertRaises(B.Refusal):
    B.check_restore_space(dest,len(raw),meta,usage=SimpleNamespace(
     f_frsize=4096,f_bsize=4096,f_bavail=blocks,f_files=1000000,f_ffree=inodes,f_favail=inodes))
  B.check_restore_space(dest,len(raw),meta,usage=SimpleNamespace(
   f_frsize=4096,f_bsize=4096,f_bavail=10000000,f_files=1000000,f_ffree=1000000,f_favail=1000000))
  self.assertEqual(list(dest.iterdir()),[])

 def test_manifest_has_separate_bound_from_each_data_file(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  for i in range(150):(runtime/"records"/(str(i)+".json")).write_bytes(b"{}\n")
  limits=dict(B.LIMITS,file=4096)
  raw,meta=self.archive(source,limits=limits)
  self.assertGreater(len(B.wire(meta)),limits["file"])
  self.assertEqual(B.validate_archive(raw,limits),meta)
  with self.assertRaisesRegex(B.Refusal,"MANIFEST_TYPE_BOUND"):
   B.validate_archive(raw,dict(limits,manifest=limits["file"]))

 def test_snapshot_waits_for_both_writers_and_blocks_new_cycle(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  entered=threading.Event();release=threading.Event();next_entered=threading.Event();errors=[]
  def backup():
   try:
    with B.snapshot_boundary(runtime,timeout=3):entered.set();release.wait(3)
   except Exception as e:errors.append(e)
  def next_writer():
   with L.snapshot_writes(runtime):next_entered.set()
  with contextlib.ExitStack()as writers:
   writers.enter_context(L.snapshot_writes(runtime));writers.enter_context(L.snapshot_writes(runtime))
   with self.assertRaisesRegex(B.Refusal,"WAIT_BUSY"):
    with B.snapshot_boundary(runtime,timeout=0):pass
   t=threading.Thread(target=backup);t.start()
   # Observe the actual gate rather than infer readiness from a sleep.
   import fcntl,time
   gate=(runtime/"state/.core-snapshot-gate.lock").open("rb")
   try:
    deadline=time.monotonic()+3
    while True:
     try:fcntl.flock(gate,fcntl.LOCK_SH|fcntl.LOCK_NB);fcntl.flock(gate,fcntl.LOCK_UN)
     except BlockingIOError:break
     if time.monotonic()>deadline:self.fail("backup did not acquire gate")
     time.sleep(.01)
    self.assertFalse(entered.is_set())
    nxt=threading.Thread(target=next_writer);nxt.start()
    self.assertFalse(next_entered.is_set())
   finally:gate.close()
  try:
   self.assertTrue(entered.wait(3));self.assertFalse(next_entered.is_set())
  finally:release.set();t.join(3);nxt.join(3)
  self.assertFalse(errors);self.assertTrue(next_entered.is_set())
  with patch.object(B,"core_modules",return_value=(S,F)):
   out=io.BytesIO();B.capture_consistent(source,out)
  self.assertEqual(B.validate_archive(out.getvalue())["schema"],B.SCHEMA)

 def test_native_transport_uses_the_same_snapshot_boundary(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  def transport(*args):
   with self.assertRaisesRegex(B.Refusal,"WAIT_BUSY"):
    with B.snapshot_boundary(runtime,timeout=0):self.fail("writer was not fenced")
   return "transport"
  with patch.object(L,"native_sidework",side_effect=transport):
   self.assertEqual(L.SideWork(runtime,native=True).tick(),"transport")

 def test_legacy_node_without_shared_fence_is_wait_not_false_backup(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  (runtime/"state/.core-snapshot-gate.lock").unlink()
  with self.assertRaisesRegex(B.Refusal,"WAIT_DEPENDENCY"):
   with B.snapshot_boundary(runtime,timeout=0):self.fail("legacy writer not coordinated")

 def test_journal_reader_streams_beyond_old_per_file_cap(self):
  p=self.root/"history.jsonl";raw=b"{}\n"*(B.LIMITS["file"]//3+1);p.write_bytes(raw+b"{}")
  self.assertEqual(B.journal_summary(p),dict(rows=raw.count(b"\n")+1,sha256=B.sha(raw+b"{}")))
 def test_quiescence_uses_actual_core(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  state=S.load(runtime/"state/continuation.json");state["supply"]["jobs"][0]["status"]="RESEARCHING"
  state.pop(J.CONTEXT,None);(runtime/"state/continuation.json").write_bytes(B.wire(state))
  with patch.object(B,"core_modules",return_value=(S,F)),self.assertRaisesRegex(B.Refusal,"WAIT_BUSY"):B.quiescent(runtime)
  state["supply"]["jobs"][0]["status"]="PACKAGED"
  state["native_test"]={"bo2_preheat":{"state":"DECLARED"}}
  (runtime/"state/continuation.json").write_bytes(B.wire(state))
  with patch.object(B,"core_modules",return_value=(S,F)),self.assertRaisesRegex(B.Refusal,"WAIT_BUSY"):B.quiescent(runtime)

 def test_cli_preflight_failure_persists_one_local_slot_without_alert_claim(self):
  directory=self.root/"backups"
  with patch.object(B,"once",side_effect=B.Refusal("MAC_SPACE_LOW")),contextlib.redirect_stdout(io.StringIO())as out:
   rc=B.main(["--once","--agent-plist",str(self.root/"absent.plist"),"--backup-dir",str(directory)])
  self.assertEqual(rc,2);self.assertEqual(json.loads(out.getvalue())["reason"],"MAC_SPACE_LOW")
  saved=json.loads((directory/"LAST_FAILURE.json").read_bytes())
  self.assertEqual(saved["alarm_delivery"],"PENDING_DELIVERY")
  self.assertFalse((directory/"LATEST_VERIFIED.json").exists())

 def test_cli_capture_failure_updates_existing_alarm_slot(self):
  directory=self.root/"backups"
  with patch.object(B,"once",return_value=dict(state="FAILED",reason="CAPTURE_FAILED")),contextlib.redirect_stdout(io.StringIO()):
   rc=B.main(["--once","--agent-plist",str(self.root/"unused.plist"),"--backup-dir",str(directory)])
  self.assertEqual(rc,2)
  saved=json.loads((directory/"LAST_FAILURE.json").read_bytes())
  self.assertEqual(saved["reason"],"CAPTURE_FAILED");self.assertEqual(saved["alarm_delivery"],"PENDING_DELIVERY")

 def test_post_rename_directory_failure_is_unknown_and_last_good_is_kept(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired()
  directory=self.root/"backups";self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  _,index=B.read_index(directory);old=directory/index["history"][0]["archive"]
  original=B.fsync_dir
  def barrier(path):
   finals=[p for p in directory.glob("*.tar.gz")if not p.name.endswith(".captured.tar.gz")]
   if Path(path)==directory and len(list(directory.glob("*.verified.json")))>=2 and len(finals)>1:
    raise OSError("injected publication durability unknown")
   return original(path)
  # A controlled failure after new receipt/final publication cannot trigger cleanup
  # or another run. Keep the preceding immutable archive regardless of pointer state.
  with patch.object(B,"fsync_dir",side_effect=barrier):
   with self.assertRaises(OSError):B.once(p,directory,fake)
  self.assertTrue(old.exists())
  state=json.loads((directory/"RUN_STATE.json").read_bytes())
  self.assertIn(state["state"],("CAPTURED","INSPECT_REQUIRED"))
  with self.assertRaisesRegex(B.Refusal,"PRIOR_UNKNOWN"):B.once(p,directory,fake)
 def test_once_real_algorithms_promote_and_bounded_retention_with_external_seed(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired(4,True)
  directory=self.root/"backups";directory.mkdir(mode=0o700)
  outside=self.root/"outside-verified.tar.gz";outside.write_bytes(b"external seed");outside.chmod(0o600)
  seed=self.root/"seed.json";seed.write_bytes(B.wire(dict(state="CURRENT_MINI_DATA_BACKUP_AND_ISOLATED_RESTORE_PASS",
   restore=dict(state="CURRENT_DATA_RESTORE_HASH_AND_NORMAL_CURSOR_READER_PASS"),
   archive=str(outside),archive_pin=dict(bytes=13,sha256=B.sha(outside.read_bytes())))))
  original={str(x.relative_to(d)):x.read_bytes()for x in d.rglob("*")if x.is_file()}
  for _ in range(3):
   result=B.once(p,directory,fake,seed);self.assertEqual(result["state"],"VERIFIED")
  _,index=B.read_index(directory);self.assertEqual(len(index["history"]),1)
  self.assertEqual(len(list(directory.glob("*.tar.gz"))),1);self.assertTrue(outside.exists())
  self.assertFalse(fake.volumes);self.assertEqual(index["seed"]["archive"],str(outside))
  self.assertEqual({str(x.relative_to(d)):x.read_bytes()for x in d.rglob("*")if x.is_file()},original)
  self.assertTrue(all("PRIVATE"not in json.dumps(B.decode(x.read_bytes()))for x in directory.glob("*.json")))
  for args,kw in fake.calls:
   if args[3]=="run":
    self.assertIn("--read-only",args);self.assertEqual(args[args.index("--network")+1],"none")
    self.assertEqual(args[args.index("--cap-drop")+1],"ALL")
    self.assertLessEqual(kw["timeout"],480 if any(x in args for x in("qf.backup.purpose=capture","qf.backup.purpose=restore"))else 35)
    mounts=[args[i+1]for i,x in enumerate(args)if x=="--mount"]
    self.assertFalse(any("dst=/backup"in x and not x.endswith(",readonly")for x in mounts))
    self.assertTrue(all("volume-subpath=runtime"in x for x in mounts if "dst=/code"in x))
    self.assertFalse(any("readonly"in x for x in mounts if "dst=/restore"in x))
 def test_crossing_old_size_limit_keeps_last_r22_archive_on_success_and_failure(self):
  import random
  data,runtime,jobs,cursor,plist,cfg,container,fake=self.paired(4,True)
  directory=self.root/"rolling"
  seed=self.root/"seed.tar.gz";seed.write_bytes(b"external verified seed fixture")
  receipt=self.root/"seed.json";receipt.write_bytes(B.wire(dict(
   state="CURRENT_MINI_DATA_BACKUP_AND_ISOLATED_RESTORE_PASS",
   restore=dict(state="CURRENT_DATA_RESTORE_HASH_AND_NORMAL_CURSOR_READER_PASS"),
   archive=str(seed),archive_pin=dict(bytes=seed.stat().st_size,sha256=B.sha(seed.read_bytes())))))
  self.assertEqual(B.once(plist,directory,fake,receipt)["state"],"VERIFIED")
  index=directory/"LATEST_VERIFIED.json";before=json.loads(index.read_bytes())
  prior=before["history"][0];compressed_limit=prior["bytes"]+4096
  original_read=B.read_file
  def small_file(path,*args,**kwargs):
   if str(path).endswith((".tar.gz",".partial")):
    raise AssertionError("archive was materialized through a whole-file reader")
   return original_read(path,*args,**kwargs)
  with patch.object(B,"LEGACY_ARCHIVE_LIMIT",compressed_limit),patch.object(B,"read_file",side_effect=small_file):
   last_big=None
   for n in (65536,131072):
    (runtime/"records/noise.bin").write_bytes(random.Random(n).randbytes(n))
    self.assertEqual(B.once(plist,directory,fake)["state"],"VERIFIED")
    current=json.loads(index.read_bytes())["history"][0]
    self.assertGreater(current["bytes"],compressed_limit)
    self.assertEqual(current["sha256"],B.sha((directory/current["archive"]).read_bytes()))
    if last_big:self.assertFalse((directory/last_big["archive"]).exists())
    last_big=current
   stable=index.read_bytes()
   rollback=json.loads((directory/"ROLLBACK_R22_INDEX.json").read_bytes())
   self.assertEqual(rollback["history"],[prior]);self.assertEqual(rollback.get("seed"),before["seed"])
   fake.fail="restore"
   self.assertEqual(B.once(plist,directory,fake)["state"],"FAILED")
   self.assertEqual(index.read_bytes(),stable)
   self.assertEqual(json.loads((directory/"ROLLBACK_R22_INDEX.json").read_bytes()),rollback)
   for generation in (prior,last_big):
    row=directory/generation["archive"]
    self.assertEqual(B.sha(row.read_bytes()),generation["sha256"])
    self.assertEqual(json.loads((directory/generation["receipt"]).read_text())["archive_sha256"],generation["sha256"])
    restored=self.root/generation["run_id"];restored.mkdir()
    with row.open("rb") as src:proof=B.restore_tree(src,restored,modules=(S,F))
    self.assertEqual((proof["jobs"],proof["results"],proof["cursor"]),(4,4,cursor))
   self.assertTrue(seed.is_file())

 def test_stale_r22_anchor_after_a_successful_legacy_rotation(self):
  import random,shutil
  _,runtime,_,cursor,plist,_,_,fake=self.paired(4,True)
  # Build two separately verified compatible generations. After rolling back,
  # r22 replaces its one-row pointer and removes the former row's two files.
  first=self.root/"first";rotated=self.root/"rotated"
  for directory in (first,rotated):
   self.assertEqual(B.once(plist,directory,fake)["state"],"VERIFIED")
  previous=B.read_index(first)[1];fresh=B.read_index(rotated)[1]
  old=previous["history"][0];new=fresh["history"][0]
  self.assertNotEqual(old["run_id"],new["run_id"])
  limit=max(old["bytes"],new["bytes"])+2048
  (runtime/"records/noise.bin").write_bytes(random.Random(4).randbytes(limit*3))
  with patch.object(B,"LEGACY_ARCHIVE_LIMIT",limit):
   for case in ("old-pair-gone","archive-only","receipt-only","corrupt-old-pair","corrupt-new-receipt"):
    with self.subTest(case=case):
     current=self.root/case;shutil.copytree(rotated,current)
     anchor=current/"ROLLBACK_R22_INDEX.json";anchor.write_bytes(B.wire(previous))
     if case in ("archive-only","corrupt-old-pair"):
      shutil.copy(first/old["archive"],current/old["archive"])
     if case in ("receipt-only","corrupt-old-pair"):
      shutil.copy(first/old["receipt"],current/old["receipt"])
     if case=="corrupt-old-pair":
      (current/old["archive"]).write_bytes(b"corrupt archive")
     if case=="corrupt-new-receipt":
      receipt=current/new["receipt"];changed=json.loads(receipt.read_bytes())
      changed["archive_sha256"]="0"*64;receipt.write_bytes(B.wire(changed))
     old_anchor=anchor.read_bytes();old_pointer=(current/"LATEST_VERIFIED.json").read_bytes()
     if case=="old-pair-gone":
      self.assertEqual(B.once(plist,current,fake)["state"],"VERIFIED")
      latest=B.read_index(current)[1]["history"][0]
      self.assertGreater(latest["bytes"],limit)
      self.assertEqual(B.read_index(current,"ROLLBACK_R22_INDEX.json")[1],fresh)
      shadow=self.root/"anchor-restore";shadow.mkdir()
      with (current/new["archive"]).open("rb") as src:
       proof=B.restore_tree(src,shadow,modules=(S,F))
      self.assertEqual(proof["cursor"],cursor);self.assertEqual(proof["jobs"],4)
     else:
      try:result=B.once(plist,current,fake)
      except B.Refusal:pass
      else:self.assertNotEqual(result["state"],"VERIFIED")
      self.assertEqual(anchor.read_bytes(),old_anchor)
      self.assertEqual((current/"LATEST_VERIFIED.json").read_bytes(),old_pointer)
      self.assertEqual(B.sha((current/new["archive"]).read_bytes()),new["sha256"])

 def test_replaced_final_during_retention_check_or_index_cas_restores_previous_pointer(self):
  _,runtime,_,cursor,plist,_,_,fake=self.paired(4,True)
  mark=runtime/"records/future.json"
  for phase in ("during-old-hash","before-cas-replace","after-cas-replace"):
   with self.subTest(phase=phase):
    mark.unlink(missing_ok=True);folder=self.root/phase
    self.assertEqual(B.once(plist,folder,fake)["state"],"VERIFIED")
    latest=folder/"LATEST_VERIFIED.json";previous=latest.read_bytes()
    old=json.loads(previous)["history"][0];old_archive=folder/old["archive"]
    mark.write_bytes(B.wire({"new":phase}));did=[]
    def swap(final):
     if did:return
     other=self.root/"replaced-final.tar.gz";other.write_bytes(old_archive.read_bytes());other.chmod(0o600)
     os.replace(other,final);did.append(final)
    real_pin=B.archive_pin;real_cas=B.cas
    def pin(path):
     digest=real_pin(path)
     if phase=="during-old-hash" and Path(path)==old_archive:
      finals=[f for f in folder.glob("*.tar.gz") if f!=old_archive and not f.name.endswith(".captured.tar.gz")]
      if finals:
       self.assertEqual(len(finals),1);swap(finals[0])
     return digest
    def publish(path,raw,expected):
     row=json.loads(raw)["history"][0] if path==latest else None
     forward=row is not None and row["run_id"]!=old["run_id"]
     if forward and phase=="before-cas-replace":swap(folder/row["archive"])
     result=real_cas(path,raw,expected)
     if forward and phase=="after-cas-replace":swap(folder/row["archive"])
     return result
    with patch.object(B,"archive_pin",side_effect=pin),patch.object(B,"cas",side_effect=publish):
     result=B.once(plist,folder,fake)
    self.assertEqual(len(did),1);self.assertEqual(result["state"],"INSPECT_REQUIRED")
    self.assertEqual(latest.read_bytes(),previous)
    self.assertEqual(B.read_index(folder)[1]["history"],[old])
    dest=self.root/("recovered-"+phase);dest.mkdir()
    with old_archive.open("rb") as src:proof=B.restore_tree(src,dest,modules=(S,F))
    self.assertEqual(proof["cursor"],cursor);self.assertFalse((dest/"runtime/records/future.json").exists())

 def test_replaced_capture_after_verified_receipt_cannot_be_published(self):
  data,runtime,jobs,cursor,plist,cfg,container,fake=self.paired(4,True)
  directory=self.root/"rolling"
  self.assertEqual(B.once(plist,directory,fake)["state"],"VERIFIED")
  pointer=directory/"LATEST_VERIFIED.json";previous=pointer.read_bytes()
  old=json.loads(previous)["history"][0]
  (runtime/"records/new.json").write_bytes(b'{"new":true}')
  hits=[];original=B.exclusive
  def swap_after_verified(path,raw):
   result=original(path,raw)
   path=Path(path)
   if path.parent==directory and path.name.endswith(".verified.json"):
    candidate=directory/(json.loads(raw)["run_id"]+".captured.tar.gz")
    self.assertTrue(candidate.is_file())
    replacement=self.root/"different-archive.gz"
    replacement.write_bytes((directory/old["archive"]).read_bytes());replacement.chmod(0o600)
    os.replace(replacement,candidate);hits.append(candidate.name)
   return result
  with patch.object(B,"exclusive",side_effect=swap_after_verified):
   state=B.once(plist,directory,fake)
  self.assertEqual(len(hits),1);self.assertEqual(state["state"],"INSPECT_REQUIRED")
  self.assertEqual(pointer.read_bytes(),previous)
  self.assertEqual(B.read_index(directory)[1]["history"],[old])
  restored=self.root/"old-restored";restored.mkdir()
  with (directory/old["archive"]).open("rb") as arch:
   proof=B.restore_tree(arch,restored,modules=(S,F))
  self.assertEqual(proof["cursor"],cursor);self.assertFalse((restored/"runtime/records/new.json").exists())

 def test_known_failure_and_unknown_timeout_preserve_last_good_no_second_run(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired()
  directory=self.root/"backups";good=B.once(p,directory,fake);self.assertEqual(good["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes()
  fake.fail="restore";failed=B.once(p,directory,fake);self.assertEqual(failed["state"],"FAILED")
  self.assertEqual((directory/"restore.stderr.raw").read_bytes(),b"known-failure")
  diagnostic=json.loads((directory/"restore.stderr.json").read_bytes())
  self.assertEqual(diagnostic["returncode"],2);self.assertEqual(diagnostic["sha256"],B.sha(b"known-failure"))
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old);self.assertFalse(fake.volumes)
  fake.fail="capture-timeout";n=len(fake.calls);failed=B.once(p,directory,fake)
  self.assertEqual(failed["state"],"INSPECT_REQUIRED");self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
  self.assertEqual((directory/"capture.stderr.raw").read_bytes(),b"timeout-partial-capture")
  diagnostic=json.loads((directory/"capture.stderr.json").read_bytes())
  self.assertIsNone(diagnostic["returncode"]);self.assertTrue(diagnostic["partial"])
  runs=[a for a,k in fake.calls[n:]if a[3]=="run"];self.assertEqual(len(runs),1)
  n=len(fake.calls)
  with self.assertRaisesRegex(B.Refusal,"PRIOR_UNKNOWN"):B.once(p,directory,fake)
  self.assertEqual(len(fake.calls),n)
  inspected=B.inspect_backup(p,directory,fake);self.assertEqual(inspected["state"],"INSPECT_REQUIRED")
  self.assertFalse(any(a[3]in("run","stop","rm")for a,k in fake.calls[n:]))

 def test_binary_restore_stdin_is_attached_without_tty_and_old_argv_reproduces_failure(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  good=B.once(p,directory,fake);self.assertEqual(good["state"],"VERIFIED")
  previous=(directory/"LATEST_VERIFIED.json").read_bytes()
  restores=[(a,k)for a,k in fake.calls if a[3]=="run"and "qf.backup.purpose=restore"in a]
  self.assertEqual(len(restores),1)
  argv,kwargs=restores[0];self.assertIn("--interactive",argv)
  self.assertNotIn("--tty",argv);self.assertNotIn("-t",argv)
  self.assertIsNone(kwargs.get("input"));self.assertEqual(fake.restore_input_regular,[True])
  for a,k in fake.calls:
   if a[3]=="run"and "qf.backup.purpose=restore"not in a:self.assertNotIn("--interactive",a)
  def old_stdin_boundary(argv,**kwargs):
   if "qf.backup.purpose=restore"in argv:argv=[x for x in argv if x!="--interactive"]
   return fake(argv,**kwargs)
  failed=B.once(p,directory,old_stdin_boundary)
  self.assertEqual(failed["state"],"FAILED");self.assertEqual(failed["reason"],"ISOLATED_RESTORE_FAILED")
  self.assertEqual((directory/"restore.stderr.raw").read_bytes(),b"COMPRESSED_BOUND\n")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
  forbidden=lambda *a,**k:self.fail("must reject before starting a child")
  with self.assertRaisesRegex(B.Refusal,"RESTORE_STDIN_SCOPE"):
   B.Docker({"docker":"/inert/docker"},forbidden).helper("a"*32,"capture",B.ENGINE_DIGEST,[],"inert",input=b"x")

 def test_real_exported_restore_helper_empty_stdin_matches_recorded_error(self):
  # Run the actual generated helper, no FakeDocker, no Docker, no filesystem
  # mapping needed: its exact archive-bound guard precedes /restore access.
  stdin=SimpleNamespace(buffer=io.BytesIO(b""))
  with patch.object(sys,"stdin",stdin),contextlib.redirect_stdout(io.StringIO())as out,\
       contextlib.redirect_stderr(io.StringIO())as err,self.assertRaises(SystemExit)as exit:
   exec(compile(B.helper_source("restore"),"exported-restore-helper","exec"),{})
  self.assertEqual(exit.exception.code,2);self.assertEqual(out.getvalue(),"")
  self.assertEqual(err.getvalue(),"COMPRESSED_BOUND\n")
  self.assertEqual(B.sha(err.getvalue().encode()),"ccb30c1b0e83cdf14f398455359b55d4c87a8c3cc9b9da809fe0c8376b123b4d")

 def test_host_output_limit_is_enforced_by_the_child_kernel(self):
  # Use the real subprocess boundary with a controlled stand-in executable.
  # It makes four writes, and marks EFBIG distinctly from other child failures.
  writer=self.root/"fixture-writer"
  writer.write_text("#!"+sys.executable+"\n"
   "import errno,os,signal,sys\n"
   "signal.signal(signal.SIGXFSZ,signal.SIG_IGN)\n"
   "try:\n"
   " for _ in range(4): os.write(1,b'x'*32768)\n"
   "except OSError as e:\n"
   " if e.errno!=errno.EFBIG: raise\n"
   " print('EFBIG',file=sys.stderr); sys.exit(17)\n")
  writer.chmod(0o700);output=self.root/"capture.partial"
  with patch.dict(B.LIMITS,archive=65536),output.open("xb") as dest:
   completed=B.Docker({"docker":str(writer)}).call(["fixture"],stdout=dest)
  self.assertEqual(completed.returncode,17);self.assertEqual(completed.stderr,b"EFBIG\n")
  self.assertEqual(output.stat().st_size,65536)

 def test_phase_stderr_is_three_bounded_slots_and_large_stderr_is_explicit(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  previous=(directory/"LATEST_VERIFIED.json").read_bytes();fake.fail="capture-large"
  failed=B.once(p,directory,fake);self.assertEqual(failed["state"],"FAILED")
  raw=(directory/"capture.stderr.raw").read_bytes();meta=json.loads((directory/"capture.stderr.json").read_bytes())
  self.assertEqual(len(raw),65536);self.assertTrue(meta["truncated"]);self.assertEqual(meta["observed_bytes"],70000)
  self.assertEqual(meta["observed_sha256"],B.sha(b"x"*70000));self.assertEqual(meta["returncode"],2)
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
  fake.fail="init";self.assertEqual(B.once(p,directory,fake)["state"],"FAILED")
  self.assertEqual((directory/"init.stderr.raw").read_bytes(),b"known-failure")
  self.assertEqual(len(list(directory.glob("*.stderr.raw"))),3)
  self.assertEqual(len(list(directory.glob("*.stderr.json"))),3)
  with patch.object(B,"phase_stderr",side_effect=OSError("diagnostic write unknown")):
   result=B.once(p,directory,fake)
  self.assertEqual(result["state"],"INSPECT_REQUIRED")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
 def test_generation_change_before_promotion_keeps_previous(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired()
  directory=self.root/"backups";self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes();original=fake.__call__;count=[0]
  def changed(argv,**kw):
   r=original(argv,**kw)
   if argv[3:5]==["inspect",v["Id"]]:
    count[0]+=1
    if count[0]>=2:
     value=copy.deepcopy(v);value["State"]["StartedAt"]="new-start";r.stdout=B.wire([value])
   return r
  result=B.once(p,directory,changed)
  self.assertEqual(result["state"],"FAILED");self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
 def test_atomic_cas_fsync_and_unknown_publication(self):
  directory=self.root/"backups";directory.mkdir(mode=0o700);path=directory/"pointer.json"
  with patch.object(B.os,"fsync",wraps=os.fsync)as fs:B.cas(path,B.wire(dict(old=True)),None)
  self.assertGreaterEqual(fs.call_count,3)
  old=path.read_bytes()
  with self.assertRaisesRegex(B.Refusal,"CAS_CHANGED"):B.cas(path,b"new","0"*64)
  self.assertEqual(path.read_bytes(),old)
  temp=path.with_name(path.name+".tmp");temp.write_bytes(b"unresolved")
  with self.assertRaises(FileExistsError):B.cas(path,b"new",B.sha(old))
  self.assertEqual(temp.read_bytes(),b"unresolved");temp.unlink()
  with patch.object(B,"fsync_dir",side_effect=[None,OSError("post-rename")]):
   with self.assertRaises(OSError):B.cas(path,B.wire(dict(new=True)),B.sha(old))
  self.assertEqual(json.loads(path.read_bytes()),dict(new=True))
 def test_helper_source_compiles_and_unknown_volume_owner_not_removed(self):
  for action,expected in (("source",("a"*64,"b"*40,"sha256:"+"c"*64)),("capture",None),
                           ("restore",{"sha256":"c"*64,"bytes":100})):
   code=B.helper_source(action,expected)
   compile(code,"helper","exec");self.assertNotIn("assert ",code)
  selected=dict(docker="/inert/docker")
  def wrong(argv,**kw):
   self.assertEqual(argv[3:5],["volume","inspect"])
   return subprocess.CompletedProcess(argv,0,B.wire([dict(Name="qf-own",Labels={"wrong":"owner"})]),b"")
  with self.assertRaisesRegex(B.Refusal,"OWNER"):B.Docker(selected,wrong).remove_volume("qf-own","a"*32)

if __name__=="__main__":unittest.main()
