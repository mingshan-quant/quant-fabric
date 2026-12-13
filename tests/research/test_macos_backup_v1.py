"""Offline filesystem/Core combinations; no Docker, research, key or network."""
from pathlib import Path
import ast, contextlib, copy, errno, fcntl, gzip, importlib.util, io, json, os, plistlib, re, stat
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

_REAL_STATVFS = os.statvfs

def backup_fixture_statvfs(path):
 actual = _REAL_STATVFS(path)
 # The tiny SQLite/tar fixtures do not need the production free-space reserve.
 return SimpleNamespace(f_bavail=(128 * 1024**3) // actual.f_frsize,
                        f_frsize=actual.f_frsize, f_flag=actual.f_flag)

LOOP_STATUS_QUERY=['api','repos/aba415319ming/quant-fabric/issues?labels=loop-status&state=open&per_page=100',
 '--paginate','--slurp']

def channel_runner(send,issue=412):
 """Offline fixture: queue resolution is a GET, only sends reach the stub."""
 def run(argv,**kw):
  if argv[1:]==LOOP_STATUS_QUERY:
   return subprocess.CompletedProcess(argv,0,B.wire([[dict(number=issue)]]),b'')
  return send(argv,**kw)
 return run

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

def selector_fixture(root,generation="a",forward=False,science=False):
 host=root/"host";host.mkdir();(host/"runtime-state").mkdir()
 source=host/"resident_host.py";source.write_bytes(b"# inert installed fixed Host; never imported\n")
 cid=generation*64;commit=generation*40;mp="b"*64;image=B.ENGINE_DIGEST
 mounts={"/qf/runtime/"+n:["data-vol",True]for n in B.RW}
 mounts.update({"/qf/runtime":["code-"+generation,False],"/qf/deps":["deps",False],
  "/qf/runtime/config":["public-config",False],"/qf/engineering":["engineering",False]})
 sub={"/qf/runtime/"+n:"runtime/"+n for n in B.RW}
 sub.update({"/qf/runtime":"runtime","/qf/deps":"","/qf/runtime/config":"","/qf/engineering":""})
 if forward:
  mounts.update({'/papers':['paper-vol',False],'/opt/qf':['paper-code',False]})
  sub.update({'/papers':'','/opt/qf':''})
 if science:mounts['/deps']=[B.SCIENCE_DEPS,False];sub['/deps']=''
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
   NanoCpus=B.RESEARCH_CONTAINER_NANO_CPUS,PidsLimit=128,Mounts=[dict(Target=k,VolumeOptions={"Subpath":x})for k,x in sub.items()]),
  Mounts=[dict(Destination=k,Name=x[0],RW=x[1])for k,x in mounts.items()])
 if science:
  declared=next(m for m in v['HostConfig']['Mounts']if m['Target']=='/deps')
  declared.clear();declared.update(Type='volume',Source=B.SCIENCE_DEPS,Target='/deps',ReadOnly=True)
  next(m for m in v['Mounts']if m['Destination']=='/deps').update(Type='volume',Driver='local',Mode='z')
 return plist,cfg,v

def stopped_fixture(plist,value,budget_exhausted=False):
 host=Path(plistlib.loads(plist.read_bytes())["ProgramArguments"][3]).parent
 adopted=B.decode((host/"ADOPTED_CONTAINER.json").read_bytes())
 if not budget_exhausted:adopted["state"]="PREPARED_NOT_STARTED"
 (host/"ADOPTED_CONTAINER.json").write_bytes(B.wire(adopted))
 state=dict(container_id=value["Id"],state="BOUNDED_RESTART_PENDING",
  reason="known_container_exit_1_original_loop_recovery_required")
 if budget_exhausted:state.update(state="HOLD_INSPECT_NO_RESTART",
  reason=state["reason"]+":restart_budget_exhausted",failures=4)
 (host/"runtime-state/HOST_STATE.json").write_bytes(B.wire(state))
 value["State"].update(Running=False,Status="exited",Pid=0,ExitCode=1)
 return host

class FakeDocker:
 """Only the external command boundary is fake; capture/restore and Core are real."""
 def __init__(self,data,value,fail=None):
  self.data,self.value,self.fail=data,value,fail;self.calls=[];self.volumes={};self.temp=[];self.shared={}
  self.unsigned_journal=None
  self.data_created_at='original-volume-creation'
  self.created_init={}
 def close(self):
  for t in self.temp:t.cleanup()
 def __call__(self,argv,**kw):
  self.calls.append((argv,kw));a=argv[3:]
  def result(code=0,out=b"",err=b""):return subprocess.CompletedProcess(argv,code,out,err)
  if a[0]=="create":
   name=a[a.index("--name")+1]
   cid=B.sha(name.encode())
   volume=a[a.index("--mount")+1].split(",")[1].removeprefix("src=")
   labels={a[i+1].split("=",1)[0]:a[i+1].split("=",1)[1]for i,x in enumerate(a)if x=="--label"}
   self.created_init[name]=dict(Id=cid,Name="/"+name,Image=a[-5],
    Config=dict(Image=a[-5],Entrypoint=[a[a.index("--entrypoint")+1]],Cmd=a[-4:],User="0:0",Labels=labels),
    State=dict(Status="created",Running=False,Pid=0,StartedAt="0001-01-01T00:00:00Z"),
    HostConfig=dict(AutoRemove=True,Privileged=False,ReadonlyRootfs=True,NetworkMode="none",
     CapAdd=["CAP_CHOWN"],CapDrop=["ALL"],SecurityOpt=["no-new-privileges"],Binds=None,
     Mounts=[dict(Type="volume",Source=volume,Target="/restore")],Devices=[],DeviceRequests=None,
     Tmpfs=None,VolumesFrom=None,GroupAdd=None,PidMode="",IpcMode="private",UsernsMode="",
     PortBindings={},RestartPolicy=dict(Name="no",MaximumRetryCount=0),Runtime="runc",
     PublishAllPorts=False,CgroupnsMode="private",Memory=8192*1048576,NanoCpus=1000000000,PidsLimit=16))
   return result(out=(cid+"\n").encode())
  if a[0]=="start":
   name,=tuple(n for n,v in self.created_init.items()if v["Id"]==a[-1])
   del self.created_init[name]
   return result()
  if a[:3]==["inspect","--type","container"] and a[-1] in self.created_init:
   fields=re.findall(r'\{\{json (?:(\.[A-Za-z.]+)|\(index (\.[A-Za-z.]+) "([A-Za-z]+)"\))\}\}',a[-2])
   values=[]
   for literal,parent,leaf in fields:
    field=literal or parent+"."+leaf
    value=self.created_init[a[-1]]
    for key in field[1:].split("."):value=value[key]
    values.append(value)
   return result(out=B.wire(values))
  if a[:2]==["ps","-a"] and "label=qf.backup.run_id=" in " ".join(a):
   run=next(x.split("=",2)[-1]for x in a if x.startswith("label=qf.backup.run_id="))
   ids=[value["Id"] for value in self.created_init.values()if value["Config"]["Labels"]["qf.backup.run_id"]==run]
   return result(out="".join(cid+"\n"for cid in ids).encode())
  if a[0]=="ps":
   if self.fail=="writer-list":return result(1,err=b"writer metadata permission denied")
   ids=([self.value["Id"]]if self.value["State"]["Running"]else[])+list(self.shared)
   if self.fail=="writer-bound":ids += [format(i,"064x")for i in range(65)]
   return result(out=("\n".join(ids)+("\n"if ids else"")).encode())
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
   data=next(m['Name'] for m in self.value['Mounts'] if m['Destination']=='/qf/runtime/state')
   if a[2]=='--format' and a[-1]==data:
    return result(out=B.wire(dict(Name=data,Driver='local',CreatedAt=self.data_created_at)))
   if a[2]=="--format" and self.unsigned_journal and a[-1]==self.unsigned_journal[1]['volume']:
    identity=self.unsigned_journal[1]
    return result(out=B.wire(dict(Name=identity['volume'],Driver="local",CreatedAt=identity['created_at'])))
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
   if self.fail=="source"and purpose in("capture","restore")and "verify_source(Path('/code')"in a[-1]:
    return result(2,err=b"SOURCE_MEMBER")
   if purpose=="capture":
    if self.unsigned_journal:
     volume=self.unsigned_journal[1]['volume']
     if f"type=volume,src={volume},dst=/unsigned-source,readonly,volume-nocopy"not in a:
      raise AssertionError("unsigned trial journal mount must be read-only")
    with patch.object(B,"core_modules",return_value=(S,F)):
     B.capture_consistent(self.data,kw["stdout"],unsigned_journal=self.unsigned_journal)
    return result()
   if purpose=="init":return result()
   if purpose=="restore":
    t=tempfile.TemporaryDirectory();self.temp.append(t)
    # Model the actual Docker CLI boundary, not just subprocess.run(input=...).
    # Without interactive Docker leaves the container stdin at EOF.
    incoming=kw.get("stdin",kw.get("input"))if "--interactive"in a or "-i"in a else b""
    incoming=io.BytesIO(incoming)if isinstance(incoming,bytes)else incoming
    try:proof=B.restore_stream(incoming,Path(t.name).resolve(),modules=(S,F))
    except B.Refusal as error:return result(2,err=(error.code+"\n").encode())
    return result(out=B.wire(proof))
  raise AssertionError("unexpected command "+repr(a))

class Backups(unittest.TestCase):
 def test_retired_paper_wal_snapshot_preserves_rows_and_refuses_sidecar(self):
  path=self.root/'trades.dryrun.sqlite'
  with contextlib.closing(B.sqlite3.connect(path)) as db:
   self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone(),('wal',))
   db.execute('CREATE TABLE trades (id INTEGER PRIMARY KEY)')
   db.execute('INSERT INTO trades VALUES (191)')
   db.commit()
  raw=path.read_bytes()
  self.assertEqual(B.closed_paper_wal_snapshot(path,8192*4),raw)
  sidecar=path.with_name(path.name+'-wal')
  sidecar.symlink_to(self.root/'absent')
  with self.assertRaisesRegex(B.Refusal,'PAPER_DATABASE_SIDECAR'):
   B.closed_paper_wal_snapshot(path,8192*4)
  self.assertEqual(path.read_bytes(),raw)

 def test_inventory_uses_only_validated_manifest_and_keeps_bounded_totals(self):
  entries={'runtime/items/a':dict(bytes=30),'runtime/state/b':dict(bytes=7),
   'papers/freqai/c':dict(bytes=11)}
  for i in range(80):entries['runtime/ns%03d/a'%i]=dict(bytes=i+1)
  meta=dict(files=entries,logical_bytes=sum(v['bytes']for v in entries.values()))
  before=copy.deepcopy(meta)
  with patch.object(Path,'rglob',side_effect=AssertionError('extra scan')), \
       patch.object(Path,'read_bytes',side_effect=AssertionError('extra read')):
   value=B.captured_inventory(meta)
  self.assertEqual(meta,before)
  self.assertEqual(sum(v['files']for v in value['namespaces'].values()),len(entries))
  self.assertEqual(sum(v['logical_bytes']for v in value['namespaces'].values()),meta['logical_bytes'])
  self.assertLessEqual(len(value['namespaces']),65)
  self.assertTrue(value['namespace_overflow'])
  self.assertEqual(value['largest_files'][0],dict(path='runtime/ns079/a',bytes=80))
  self.assertEqual(len(value['largest_files']),20)

 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
  self.enterContext(patch.object(B.os,'statvfs',side_effect=backup_fixture_statvfs))
 def archive(self,root,**kw):
  out=io.BytesIO();meta=B.capture_tree(root,out,**kw);return out.getvalue(),meta
 def paired(self,count=3,pending=False,forward=False,science=False):
  d=self.root/"data";d.mkdir();runtime,jobs,cursor=data_fixture(d,count,True,pending)
  plist,cfg,v=selector_fixture(self.root,forward=forward,science=science)
  fake=FakeDocker(d,v);self.addCleanup(fake.close)
  return d,runtime,jobs,cursor,plist,cfg,v,fake
 def test_import_and_help_no_actions(self):
  with patch("subprocess.run",side_effect=AssertionError("no process")),patch.object(B,"read_file",side_effect=AssertionError("no reads")):
   spec=importlib.util.spec_from_file_location("backup_import_only",B.__file__)
   m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
   with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit)as e:m.main(["--help"])
   self.assertEqual(e.exception.code,0)
 def test_shared_host_lock_waits_without_changing_previous_or_capturing(self):
  directory=self.root/"backups";directory.mkdir(mode=0o700)
  old={n:b"existing original"for n in("RUN_STATE.json","LAST_FAILURE.json","LATEST_VERIFIED.json")}
  for name,raw in old.items():(directory/name).write_bytes(raw)
  with B.backup_lock(directory),patch.object(B,"notify_failure"),\
       patch.object(B,"selector",side_effect=AssertionError("capture must not start")),\
       patch.object(B,"record_failure")as failure,contextlib.redirect_stdout(io.StringIO())as out:
   rc=B.main(["--once","--agent-plist",str(self.root/"unused.plist"),"--backup-dir",str(directory)])
  self.assertEqual(rc,2);self.assertEqual(json.loads(out.getvalue())["state"],"WAIT_BUSY")
  self.assertEqual(json.loads(out.getvalue())["reason"],"BACKUP_LOCK_BUSY");failure.assert_not_called()
  for name,raw in old.items():self.assertEqual((directory/name).read_bytes(),raw)
 def test_unrelated_blocking_io_and_other_writer_remain_failures(self):
  for problem in(BlockingIOError("unrelated I/O"),dict(state="FAILED",reason="OTHER_DATA_WRITER",run_id="a"*32)):
   with patch.object(B,"once",side_effect=problem if isinstance(problem,Exception)else None,
         return_value=problem),patch.object(B,"notify_failure"),patch.object(B,"record_failure")as failure,\
        contextlib.redirect_stdout(io.StringIO())as out:
    rc=B.main(["--once","--agent-plist",str(self.root/"unused"),"--backup-dir",str(self.root/"backups")])
   self.assertEqual(rc,2);self.assertIn(json.loads(out.getvalue())["state"],("FAILED","INSPECT_REQUIRED"))
   failure.assert_called_once()
 def test_startup_alarm_conflict_does_not_block_sources_or_replace_backup_result(self):
  directory=B.private_dir(self.root/'backups');B.private_dir(directory/'hub')
  originals={'LAST_FAILURE.json':B.wire(dict(source='hub',reason='OLD_HUB',alarm_delivery='UNKNOWN')),
   'hub/LAST_FAILURE.json':B.wire(dict(source='hub',reason='OTHER_HUB',alarm_delivery='PENDING_DELIVERY')),
   'LAST_FAILURE.stderr.raw':b'old diagnostic','RUN_STATE.json':b'old backup state'}
  for name,raw in originals.items():(directory/name).write_bytes(raw)
  for state in('VERIFIED','FAILED'):
   mini=dict(state=state,run_id='a'*32)
   if state=='FAILED':mini['reason']='CAPTURE_FAILED'
   with self.subTest(state=state),patch.object(B,'notify_failure',side_effect=B.Refusal('FAILURE_SLOT_MIGRATION_CONFLICT')),\
        patch.object(B,'once',return_value=mini)as once,patch.object(B,'hub_once',return_value=dict(state='VERIFIED'))as hub,\
        patch.object(B,'record_failure',wraps=B.record_failure)as failure,contextlib.redirect_stdout(io.StringIO())as output:
    rc=B.main(['--once','--agent-plist',str(self.root/'unused'),'--backup-dir',str(directory),
     '--hub-ssh-config',str(self.root/'unused-ssh'),'--alert-gh','/existing/gh'])
   value=B.decode(output.getvalue());once.assert_called_once();hub.assert_called_once()
   self.assertEqual(value['state'],state);self.assertEqual(value['hub']['state'],'VERIFIED')
   self.assertEqual(rc,0 if state=='VERIFIED'else 2);self.assertEqual(failure.call_count,0 if state=='VERIFIED'else 1)
   self.assertEqual(value['startup_alarm'],dict(alarm_delivery='UNKNOWN',reason='FAILURE_SLOT_MIGRATION_CONFLICT'))
   if state=='FAILED':self.assertEqual(value['reason'],'CAPTURE_FAILED')
   for name,raw in originals.items():self.assertEqual((directory/name).read_bytes(),raw)
 def test_busy_stale_uses_existing_channel_once_and_keeps_backup_state(self):
  directory=B.private_dir(self.root/"backups");now=[20000];calls=[]
  old={"RUN_STATE.json":b"original in-flight state","LAST_FAILURE.json":b"original failure",
   "LATEST_VERIFIED.json":B.wire(dict(schema=B.SCHEMA,history=[dict(run_id="a"*32,at_epoch=10000)]))}
  for name,raw in old.items():(directory/name).write_bytes(raw)
  def sent(argv,**kw):
   calls.append((argv,json.loads(kw['input'])))
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=123,
    html_url="https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-123")),b'')
  args=['--once','--agent-plist',str(self.root/'unused'),'--backup-dir',str(directory),'--alert-gh','/existing/gh']
  with B.backup_lock(directory),patch.object(B.time,'time',side_effect=lambda:now[0]),\
       patch.object(B.subprocess,'run',side_effect=channel_runner(sent)),patch.object(B,'once',wraps=B.once)as capture:
   for timestamp,expected in [(20000,'FRESH'),(20800,'STALE'),(25000,'STALE')]:
    now[0]=timestamp
    with contextlib.redirect_stdout(io.StringIO())as out:rc=B.main(args)
    value=json.loads(out.getvalue());self.assertEqual(rc,2);self.assertEqual(value['state'],'WAIT_BUSY')
    self.assertEqual(value['stale_backup']['state'],expected)
    self.assertEqual(len(calls),0 if expected=='FRESH'else 1)
   self.assertEqual(capture.call_count,3)  # Each original attempt independently observes the busy lock.
  for name,raw in old.items():self.assertEqual((directory/name).read_bytes(),raw)
  self.assertEqual(calls[0][0],['/existing/gh','api','--method','POST',
   'repos/aba415319ming/quant-fabric/issues/412/comments','--input','-'])
  self.assertIn('WAIT_BUSY',calls[0][1]['body']);self.assertIn('10800',calls[0][1]['body'])
  alert=B.decode((directory/'WAIT_BUSY_ALERT.json').read_bytes())
  self.assertEqual(alert['state'],'WAIT_BUSY');self.assertEqual(alert['alarm_delivery'],'DELIVERED')

 def test_busy_without_verified_uses_original_clock_and_unknown_send_is_not_retried(self):
  directory=B.private_dir(self.root/'backups');calls=[]
  with B.backup_lock(directory):pass
  os.utime(directory/'backup.lock',(1000,1000))
  def timeout(argv,**kw):calls.append(argv);raise subprocess.TimeoutExpired(argv,kw['timeout'])
  for now in (11000,11800,15000):
   # A newer attempted run is not the beginning of the no-backup interval.
   (directory/'RUN_STATE.json').write_bytes(B.wire(dict(state='WAIT_BUSY',at_epoch=now)))
   with B.backup_lock(directory),patch.object(B.time,'time',return_value=now):
    value=B.notify_stale_busy(directory,Path('/existing/gh'),10800,runner=channel_runner(timeout))
   self.assertEqual(value['state'],'WITHIN_GRACE'if now==11000 else'STALE')
  self.assertEqual(len(calls),1);self.assertEqual(value['alarm_delivery'],'UNKNOWN')
  alert=B.decode((directory/'WAIT_BUSY_ALERT.json').read_bytes())
  self.assertEqual(alert['reference'],dict(no_verified_since_epoch=1000))
  self.assertNotIn('alarm_receipt',alert);self.assertFalse((directory/'LAST_FAILURE.json').exists())
  self.assertFalse((directory/'LATEST_VERIFIED.json').exists())

 def test_busy_new_verified_resolves_age_and_each_source_uses_its_own_pointer(self):
  directory=B.private_dir(self.root/'backups');B.private_dir(directory/'hub');calls=[]
  def sent(argv,**kw):
   calls.append(json.loads(kw['input']));n=len(calls)
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=n,
    html_url='https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-'+str(n))),b'')
  for hub in (False,True):
   source=directory/'hub'if hub else directory
   for since,now,expected in [(1000,20000,'STALE'),(19500,20000,'FRESH'),(19500,31000,'STALE')]:
    row=dict(source_at_epoch=since)if hub else dict(schema=B.SCHEMA,history=[dict(at_epoch=since)])
    (source/'LATEST_VERIFIED.json').write_bytes(B.wire(row))
    with B.backup_lock(source),patch.object(B.time,'time',return_value=now):
     value=B.notify_stale_busy(directory,Path('/existing/gh'),10800,hub=hub,runner=channel_runner(sent))
    self.assertEqual(value['state'],expected)
   alert=B.decode((source/'WAIT_BUSY_ALERT.json').read_bytes())
   self.assertEqual(alert['source'],'hub'if hub else'mini')
  self.assertEqual(len(calls),4)

 def test_hub_host_lock_busy_is_wait_not_mini_success_or_failure(self):
  with patch.object(B,"once",return_value=dict(state="VERIFIED",run_id="a"*32)),\
       patch.object(B,"hub_once",side_effect=B.Refusal("BACKUP_LOCK_BUSY")),\
       patch.object(B,"notify_failure"),patch.object(B,"record_failure")as failure,\
       contextlib.redirect_stdout(io.StringIO())as out:
   rc=B.main(["--once","--agent-plist",str(self.root/"unused"),"--backup-dir",str(self.root/"backups"),
    "--hub-ssh-config",str(self.root/"unused-ssh")])
  value=json.loads(out.getvalue());self.assertEqual(rc,2);self.assertEqual(value["state"],"WAIT_BUSY")
  self.assertEqual(value["mini"]["state"],"VERIFIED");failure.assert_not_called()
  self.assertFalse(list(self.root.iterdir()))
 def test_real_selector_retains_original_optional_papers_and_exact_science_mount(self):
  for gen,forward,science in(("a",False,False),("e",True,False),("b",False,True),("c",True,True)):
   folder=self.root/gen;folder.mkdir();plist,cfg,v=selector_fixture(folder,gen,forward,science)
   selected=B.selector(plist);actual=B.container_contract(selected,v)
   self.assertEqual(actual["cid"],gen*64);self.assertEqual(len(actual["mounts"]),13+2*forward+science)
   self.assertEqual(actual["subpaths"]["/qf/runtime"],"runtime")
   self.assertEqual(actual['deps'],'deps')
   if science:self.assertEqual(actual['mounts']['/deps'],[B.SCIENCE_DEPS,False])
   self.assertNotIn("host_key_path",repr(selected))
 def test_configured_budget_uses_pinned_selector_and_keeps_exact_readback(self):
  p,c,v=selector_fixture(self.root)
  budget=dict(memory_bytes=8*1024**3,nano_cpus=4_500_000_000)
  c['guest_env']['QF_RESEARCH_RESOURCES']=json.dumps(budget)
  agent=plistlib.loads(p.read_bytes());host=Path(agent['ProgramArguments'][3]).parent
  raw=B.wire(c);(host/'RESIDENT_FIXED.json').write_bytes(raw)
  agent['ProgramArguments'][-1]=B.sha(raw);p.write_bytes(plistlib.dumps(agent))
  v['Config']['Env'].append('QF_RESEARCH_RESOURCES='+c['guest_env']['QF_RESEARCH_RESOURCES'])
  v['HostConfig'].update(Memory=budget['memory_bytes'],NanoCpus=budget['nano_cpus'])
  selected=B.selector(p);self.assertEqual(B.container_contract(selected,v)['cid'],v['Id'])
  for field in ('Memory','NanoCpus'):
   changed=copy.deepcopy(v);changed['HostConfig'][field]-=1
   with self.subTest(field=field),self.assertRaisesRegex(B.Refusal,'NODE_ISOLATION'):
    B.container_contract(selected,changed)
  changed=copy.deepcopy(v);changed['Config']['Env']=[x for x in changed['Config']['Env']if not x.startswith('QF_RESEARCH_RESOURCES=')]
  with self.assertRaisesRegex(B.Refusal,'SOURCE_ENV'):B.container_contract(selected,changed)
  c['guest_env']['QF_RESEARCH_RESOURCES']='{"memory_bytes":4294967296,"memory_bytes":8589934592,"nano_cpus":4500000000}'
  raw=B.wire(c);(host/'RESIDENT_FIXED.json').write_bytes(raw)
  agent['ProgramArguments'][-1]=B.sha(raw);p.write_bytes(plistlib.dumps(agent))
  with self.assertRaisesRegex(B.Refusal,'DUPLICATE_JSON_KEY'):B.selector(p)
  c['guest_env']['QF_RESEARCH_RESOURCES']=budget
  raw=B.wire(c);(host/'RESIDENT_FIXED.json').write_bytes(raw)
  agent['ProgramArguments'][-1]=B.sha(raw);p.write_bytes(plistlib.dumps(agent))
  with self.assertRaisesRegex(B.Refusal,'NODE_RESOURCE_CONFIG'):B.selector(p)

 def test_science_mount_refuses_wrong_source_rw_subpath_and_unknown_declaration(self):
  p,c,v=selector_fixture(self.root,forward=True,science=True);selected=B.selector(p)
  for mode in('source','rw','subpath','type','driver','host-source','host-rw','unknown','helper-alias','data-alias'):
   bad=copy.deepcopy(v);s=copy.deepcopy(selected)
   actual=next(m for m in bad['Mounts']if m['Destination']=='/deps')
   declared=next(m for m in bad['HostConfig']['Mounts']if m['Target']=='/deps')
   if mode=='source':actual['Name']='other-deps';s['mounts']['/deps'][0]='other-deps';declared['Source']='other-deps'
   elif mode=='rw':actual['RW']=True;s['mounts']['/deps'][1]=True;declared['ReadOnly']=False
   elif mode=='subpath':declared['VolumeOptions']={'Subpath':'other'};s['subpaths']['/deps']='other'
   elif mode=='type':actual['Type']='bind';declared['Type']='bind'
   elif mode=='driver':actual['Driver']='unknown'
   elif mode=='host-source':declared['Source']='other-deps'
   elif mode=='host-rw':declared['ReadOnly']=False
   elif mode in('helper-alias','data-alias'):
    targets=['/qf/deps']if mode=='helper-alias'else['/qf/runtime/'+n for n in B.RW]
    for target in targets:
     s['mounts'][target][0]=B.SCIENCE_DEPS
     next(m for m in bad['Mounts']if m['Destination']==target)['Name']=B.SCIENCE_DEPS
   else:declared['UnknownOption']=True
   with self.subTest(mode=mode),self.assertRaises(B.Refusal):B.container_contract(s,bad)
 def test_science_mount_does_not_enter_data_archive_or_replace_restore_signing_dependency(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired(4,True,True,True)
  before=copy.deepcopy(v);directory=self.root/'backups'
  result=B.once(p,directory,fake)
  self.assertEqual(result['state'],'VERIFIED');self.assertEqual(result['instance']['deps'],'deps')
  self.assertEqual(result['instance']['mounts']['/deps'],[B.SCIENCE_DEPS,False])
  index=B.read_index(directory)[1];receipt=B.decode((directory/index['history'][0]['receipt']).read_bytes())
  self.assertEqual(receipt['restore']['cursor'],cursor);self.assertEqual(receipt['restore']['jobs'],4)
  for args,kw in fake.calls:
   if args[3]=='run':
    mounts=[args[i+1]for i,x in enumerate(args)if x=='--mount']
    self.assertFalse(any(B.SCIENCE_DEPS in x for x in mounts))
    if any(x in args for x in('qf.backup.purpose=capture','qf.backup.purpose=restore')):
     self.assertIn('type=volume,src=deps,dst=/deps,readonly',mounts)
  with B.archive_reader(directory/index['history'][0]['archive'])as source:meta=B.validate_archive(source)
  self.assertFalse(any(n.startswith('deps/')for n in meta['files']))
  self.assertEqual(v,before)
 def test_forward_mounts_are_exact_readonly_and_only_papers_may_share_paper_volume(self):
  p,c,v=selector_fixture(self.root,forward=True);s=B.selector(p)
  instance=B.container_contract(s,v)
  metadata=dict(Name='paper-vol',Driver='local',CreatedAt='fixed-original')
  docker=B.Docker(s,lambda a,**kw:subprocess.CompletedProcess(a,0,B.wire(metadata),b''))
  self.assertEqual(docker.paper_source('paper-vol',instance),metadata)
  for name in ('/papers','/opt/qf'):
   bad=copy.deepcopy(v);declared=copy.deepcopy(s);declared['mounts'][name][1]=True
   next(m for m in bad['Mounts']if m['Destination']==name)['RW']=True
   with self.subTest(writable=name),self.assertRaises(B.Refusal):B.container_contract(declared,bad)
  for declared_extra in (False,True):
   bad=copy.deepcopy(v);declared=copy.deepcopy(s)
   bad['Mounts'].append(dict(Destination='/unexpected',Name='paper-vol',RW=False))
   if declared_extra:declared['mounts']['/unexpected']=['paper-vol',False]
   with self.subTest(declared_extra=declared_extra),self.assertRaises(B.Refusal):B.container_contract(declared,bad)
  bad=copy.deepcopy(v);bad['HostConfig']['Mounts'][-1]['VolumeOptions']['Subpath']='wrong'
  with self.assertRaisesRegex(B.Refusal,'SUBPATHS'):B.container_contract(s,bad)
  for name in ('/qf/runtime/state','/qf/runtime','/qf/deps','/qf/runtime/config','/qf/engineering','/opt/qf'):
   with self.subTest(shared=name),self.assertRaisesRegex(B.Refusal,'PAPER_SEPARATE_VOLUME_REQUIRED'):
    docker.paper_source(instance['mounts'][name][0],instance)
  for name,writable in (('/papers',True),('/unexpected',False),('/qf/runtime/state',True)):
   bad=copy.deepcopy(instance);bad['mounts'][name]=['paper-vol',writable]
   with self.subTest(paper_alias=name),self.assertRaisesRegex(B.Refusal,'PAPER_SEPARATE_VOLUME_REQUIRED'):
    docker.paper_source('paper-vol',bad)
 def test_nested_signer_paper_mount_matches_capture_cohort_and_preserves_native_root(self):
  p,config,inspected=selector_fixture(self.root,forward=True)
  target='/papers/r1314'
  config['mount_contract'][target]=['prospective-vol',False]
  config['mount_subpaths'][target]='r1314'
  plist=plistlib.loads(p.read_bytes())
  raw=B.wire(config)
  fixed=Path(plist['ProgramArguments'][3]).with_name('RESIDENT_FIXED.json')
  fixed.write_bytes(raw)
  plist['ProgramArguments'][6]=B.sha(raw)
  p.write_bytes(plistlib.dumps(plist))
  selected=B.selector(p)
  inspected['Mounts'].append(dict(Destination=target,Name='prospective-vol',RW=False,Type='volume',Driver='local'))
  inspected['HostConfig']['Mounts'].append(dict(Target=target,Source='prospective-vol',ReadOnly=True,Type='volume',
   VolumeOptions=dict(Subpath='r1314',NoCopy=True)))
  instance=B.container_contract(selected,inspected)
  calls=[]
  def runner(argv,**kwargs):
   volume=argv[-1]
   calls.append(volume)
   return subprocess.CompletedProcess(argv,0,B.wire(dict(Name=volume,Driver='local',CreatedAt='fixed')),b'')
  docker=B.Docker(selected,runner)
  self.assertEqual(docker.paper_source('paper-vol',instance)['Name'],'paper-vol')
  self.assertEqual(docker.paper_source('prospective-vol',instance,'r1314')['Name'],'prospective-vol')
  for volume,cohort in (('paper-vol','r1314'),('prospective-vol',None),('unmounted','r1314'),
                       ('prospective-vol','different')):
   with self.subTest(volume=volume,cohort=cohort),self.assertRaisesRegex(B.Refusal,'PAPER_SEPARATE_VOLUME_REQUIRED'):
    docker.paper_source(volume,instance,cohort)
  self.assertEqual(calls,['paper-vol','prospective-vol'])

  directory=self.root/'no-capture'
  scopes=({},dict(paper_volume='paper-vol'),dict(paper_prospective=('prospective-vol','r1314')))
  with patch.object(B.Docker,'current',return_value=instance),patch.object(B.Docker,'helper')as helper:
   for options in scopes:
    for entry in (B.inspect_backup,B.once):
     with self.subTest(options=options,entry=entry.__name__),self.assertRaisesRegex(B.Refusal,'PAPER_MOUNT_CAPTURE_SCOPE_REQUIRED'):
      entry(p,directory,**options)
   helper.assert_not_called()
  self.assertFalse((directory/'RUN_STATE.json').exists())

  for change,expected in (('wrong_subpath','SUBPATHS'),('inspect_rw','NAMED_MOUNTS'),
   ('host_rw','PAPER_MOUNT_IDENTITY'),('host_wrong_volume','PAPER_MOUNT_IDENTITY'),
   ('missing_nocopy','PAPER_MOUNT_IDENTITY'),('archive_shadow','NAMED_MOUNTS'),('alias','PAPER_MOUNT_ALIAS')):
   bad=copy.deepcopy(inspected);pin=copy.deepcopy(selected)
   mount=bad['Mounts'][-1];host=bad['HostConfig']['Mounts'][-1]
   if change=='wrong_subpath':
    host['VolumeOptions']['Subpath']=pin['subpaths']['/papers/r1314']='other'
   elif change=='inspect_rw':
    mount['RW']=pin['mounts']['/papers/r1314'][1]=True
   elif change=='host_rw':
    host['ReadOnly']=False
   elif change=='host_wrong_volume':
    host['Source']='unrelated'
   elif change=='missing_nocopy':
    del host['VolumeOptions']['NoCopy']
   elif change=='archive_shadow':
    reserved='/papers/native_frozen_rounds'
    pin['mounts'][reserved]=pin['mounts'].pop(target)
    pin['subpaths'][reserved]='native_frozen_rounds'
    del pin['subpaths'][target]
    mount['Destination']=host['Target']=reserved
    host['VolumeOptions']['Subpath']='native_frozen_rounds'
   elif change=='alias':
    mount['Name']=host['Source']=pin['mounts'][target][0]='paper-vol'
   with self.subTest(change=change),self.assertRaisesRegex(B.Refusal,expected):
    B.container_contract(pin,bad)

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
 def test_backup_accepts_only_exact_original_model_source_mount(self):
  plist,_,observed=selector_fixture(self.root,forward=True,science=True)
  selected=B.selector(plist)
  for target,volume,subpath in (('/papers/r1314','cohort-vol','r1314'),
    (B.PAPER_MODEL_SOURCE,'model-code-vol','runtime')):
   selected['mounts'][target]=[volume,False]
   selected['subpaths'][target]=subpath
   observed['Mounts'].append(dict(Destination=target,Name=volume,RW=False,Type='volume',Driver='local'))
   observed['HostConfig']['Mounts'].append(dict(Target=target,Source=volume,ReadOnly=True,Type='volume',
    VolumeOptions=dict(Subpath=subpath,NoCopy=True)))
  target=B.PAPER_MODEL_SOURCE
  self.assertEqual(B.container_contract(selected,observed)['subpaths'][target],'runtime')
  for case,error in (('wrong_root','SUBPATHS'),('alias','PAPER_MOUNT_ALIAS'),
    ('host_writable','PAPER_MOUNT_IDENTITY'),('missing_nocopy','PAPER_MOUNT_IDENTITY'),
    ('no_paper_cohort','PAPER_MODEL_SOURCE_SCOPE'),('unknown_target','NAMED_MOUNTS')):
   with self.subTest(case=case):
    pin,value=copy.deepcopy((selected,observed))
    original=value['Mounts'][-1];spec=value['HostConfig']['Mounts'][-1]
    if case=='wrong_root':spec['VolumeOptions']['Subpath']=pin['subpaths'][target]=''
    if case=='alias':original['Name']=spec['Source']=pin['mounts'][target][0]='paper-code'
    if case=='host_writable':spec['ReadOnly']=False
    if case=='missing_nocopy':del spec['VolumeOptions']['NoCopy']
    if case=='no_paper_cohort':
     del pin['mounts']['/papers/r1314'];del pin['subpaths']['/papers/r1314']
     del value['Mounts'][-2];del value['HostConfig']['Mounts'][-2]
    if case=='unknown_target':
     original['Destination']=spec['Target']='/opt/other'
     pin['mounts']['/opt/other']=pin['mounts'].pop(target)
     pin['subpaths']['/opt/other']=pin['subpaths'].pop(target)
    with self.assertRaisesRegex(B.Refusal,error):B.container_contract(pin,value)

 def test_model_source_is_bound_by_exported_backup_and_restore_helpers(self):
  pin=dict(source='a'*40,manifest='b'*64,tag='r55-mini-test',members=41)
  for action in ('capture','restore'):
   for drift in (False,True):
    with self.subTest(action=action,drift=drift):
     namespace={}
     code,body=B.helper_source(action,model_source_root='/paper-model-source',
      model_source_manifest=pin['manifest']).rsplit('\ntry:\n',1)
     exec(compile(code,'helper', 'exec'),namespace)
     probes=[]
     def check(path,manifest):
      self.assertEqual(path,Path('/paper-model-source'));self.assertEqual(manifest,pin['manifest']);probes.append(path)
      return dict(pin,manifest='c'*64)if drift and len(probes)>1 else pin
     def capture(_,out,*,paper_model_source):
      self.assertEqual(paper_model_source,pin)
     namespace.update(paper_model_binding=check,capture_consistent=capture,
      restore_stream=lambda *_:dict(state='RESTORE_VERIFIED',paper_model_source=pin))
     raw=io.BytesIO();out=io.TextIOWrapper(raw)
     with patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO())),\
          contextlib.redirect_stdout(out),contextlib.redirect_stderr(io.StringIO())as stderr:
      if drift:
       with self.assertRaises(SystemExit):exec(compile('try:\n'+body,'helper-body','exec'),namespace)
       self.assertEqual(stderr.getvalue(),'PAPER_MODEL_SOURCE_CHANGED\n')
      else:exec(compile('try:\n'+body,'helper-body','exec'),namespace)
     out.flush()
     if action=='restore'and not drift:self.assertEqual(B.decode(raw.getvalue())['paper_model_source'],pin)
     self.assertEqual(len(probes),2)
     out.detach()
  namespace={}
  code,body=B.helper_source('restore').rsplit('\ntry:\n',1)
  exec(compile(code,'helper','exec'),namespace)
  namespace['restore_stream']=lambda *_:dict(state='RESTORE_VERIFIED',paper_model_source=pin)
  with patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO())),\
       contextlib.redirect_stdout(io.StringIO())as out,contextlib.redirect_stderr(io.StringIO())as err:
   with self.assertRaises(SystemExit):exec(compile('try:\n'+body,'helper-body','exec'),namespace)
   self.assertEqual((out.getvalue(),err.getvalue()),('','PAPER_MODEL_SOURCE_RESTORE_SCOPE\n'))

 def test_source_manifest_exact_members_after_retirement_and_changed_member(self):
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

  for i in range(29,38):
   name="producer/p%d.py"%i;(root/name).unlink();del files[name]
  raw=B.wire(document);(root/"NODE_SOURCE_MANIFEST.json").write_bytes(raw)
  proof=B.verify_source(root,B.sha(raw),"a"*40,B.ENGINE_DIGEST);self.assertEqual(proof["members"],32)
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
  next_image=next(image for image,version in B.ENGINE_VERSIONS.items() if version=="2026.11")
  upgraded=dict(document,engine_image="freqtradeorg/freqtrade@"+next_image,
   engine_profile=dict(profile,manifest_digest=next_image,version="2026.11"))
  newer=B.wire(upgraded);(root/"NODE_SOURCE_MANIFEST.json").write_bytes(newer)
  self.assertEqual(B.verify_source(root,B.sha(newer),"a"*40,next_image),dict(proof,manifest=B.sha(newer)))
  with self.assertRaisesRegex(B.Refusal,"OFFICIAL_ARM_ENGINE_MAPPING"):
   B.verify_source(root,B.sha(newer),"a"*40,B.ENGINE_DIGEST)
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

 def test_ft11_source_verifier_accepts_exact_installer_executor_support_on_pinned_code_root(self):
  from producer import node_runtime_v1 as installer
  image=installer.LOCAL_ENGINE_11['manifest_digest']
  root=self.root/'ft11-source';root.mkdir()
  files={}
  for git_path in installer.SOURCE_FILES+installer.LOCAL_EXTRAS:
   filename=installer.installed_source_name(git_path);installed=root/filename
   src=Path(__file__).resolve().parents[1]/git_path
   installed.parent.mkdir(parents=True,exist_ok=True);body=src.read_bytes();installed.write_bytes(body)
   installed.chmod(src.stat().st_mode & 0o777)
   files[filename]=dict(git_path=git_path,bytes=len(body),sha256=B.sha(body),mode='100755' if installed.stat().st_mode&0o111 else '100644')
  executor={n for n in files if n.startswith('executor/')}
  self.assertEqual(executor,{'executor/__init__.py','executor/account_native_client.py','executor/daily_probe_ctl.py','executor/position_policy.py'})
  profile=installer.LOCAL_ENGINE_11
  def manifest(members,engine):
   raw=B.wire(dict(source_commit='a'*40,files=members,engine_image='freqtradeorg/freqtrade@'+engine['manifest_digest'],engine_profile=engine))
   (root/'NODE_SOURCE_MANIFEST.json').write_bytes(raw)
   return B.sha(raw)
  actual_pin=manifest(files,profile)
  # Run the very source verifier serialized into the resident, capture and restore probes.
  source,_=B.helper_source('source',(actual_pin,'a'*40,image)).rsplit('\ntry:\n',1)
  namespace={};exec(compile(source,'isolated-backup-helper','exec'),namespace)
  self.assertEqual(namespace['verify_source'](root,actual_pin,'a'*40,image)['members'],len(files))
  for engine,changes,reason in ((installer.LOCAL_ENGINE,{},'SOURCE_SCOPE'),
     (profile,{'executor/unknown.py':files['executor/position_policy.py']},'SOURCE_SCOPE'),
     (profile,{'core/producer/unknown.py':files['core/producer/development_funnel.py']},'SOURCE_SCOPE'),
     (profile,{'tools/unknown.py':files['tools/research_batch.py']},'SOURCE_SCOPE')):
   pin=manifest(dict(files,**changes),engine)
   with self.assertRaisesRegex(B.Refusal,reason):B.verify_source(root,pin,'a'*40,engine['manifest_digest'])
  pin=manifest(files,profile)
  surprise=root/'executor/unlisted.py';surprise.write_text('unlisted')
  with self.assertRaisesRegex(B.Refusal,'SOURCE_EXACT_SET'):B.verify_source(root,pin,'a'*40,image)
  surprise.unlink()
  surprise=root/'tools/unlisted.py';surprise.write_text('unlisted')
  with self.assertRaisesRegex(B.Refusal,'SOURCE_EXACT_SET'):B.verify_source(root,pin,'a'*40,image)
  surprise.unlink()
  chosen='executor/daily_probe_ctl.py'
  reduced=dict(files);del reduced[chosen];pin=manifest(reduced,profile)
  (root/chosen).unlink()
  with self.assertRaisesRegex(B.Refusal,'SOURCE_SCOPE'):B.verify_source(root,pin,'a'*40,image)
  pin=manifest(files,profile);original=(Path(__file__).resolve().parents[1]/chosen).read_bytes()
  (root/chosen).write_bytes(original+b' ')
  with self.assertRaisesRegex(B.Refusal,'SOURCE_MEMBER'):B.verify_source(root,pin,'a'*40,image)
  (root/chosen).write_bytes(original);(root/chosen).chmod(0o600 if files[chosen]['mode']=='100755' else 0o700)
  with self.assertRaisesRegex(B.Refusal,'SOURCE_MEMBER'):B.verify_source(root,pin,'a'*40,image)

 def test_stopped_bound_source_uses_existing_capture_restore_without_start_or_key(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired(4,True);host=stopped_fixture(p,v)
  host_before={n:(host/n).read_bytes()for n in("ADOPTED_CONTAINER.json","runtime-state/HOST_STATE.json")}
  directory=self.root/"backups";result=B.once(p,directory,fake)
  self.assertEqual(result["state"],"VERIFIED")
  receipt=B.decode((directory/result["last_verified"]["receipt"]).read_bytes())
  self.assertEqual(receipt["instance"]["capture_mode"],"OFFLINE_NO_WRITERS")
  self.assertEqual(receipt["instance"]["pid"],0);self.assertEqual(receipt["restore"]["jobs"],4)
  self.assertEqual(receipt["restore"]["cursor"],cursor)
  self.assertEqual({n:(host/n).read_bytes()for n in host_before},host_before)
  self.assertFalse(any(a[3]in("exec","start","stop","restart")for a,k in fake.calls))
  helpers=[a for a,k in fake.calls if a[3]=="run"]
  self.assertEqual(len(helpers),3)
  for args in (a for a in helpers if "qf.backup.purpose=init"not in a):
   self.assertIn("src="+receipt["instance"]["code"]+",dst=/code,readonly,volume-subpath=runtime"," ".join(args))
   self.assertNotIn("/FORBIDDEN/PRIVATE"," ".join(args))

 def test_budget_exhausted_started_host_uses_offline_restore_without_rewriting_hold(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired(4,True,True);host=stopped_fixture(p,v,True)
  originals={x:x.read_bytes()for base in(d,host)for x in base.rglob('*')if x.is_file()}
  self.assertNotIn('state',B.decode((host/'ADOPTED_CONTAINER.json').read_bytes()))
  result=B.once(p,self.root/'backups',fake)
  self.assertEqual(result['state'],'VERIFIED')
  receipt=B.decode((self.root/'backups'/result['last_verified']['receipt']).read_bytes())
  self.assertEqual(receipt['instance']['capture_mode'],'OFFLINE_NO_WRITERS')
  self.assertEqual(receipt['restore']['jobs'],4);self.assertEqual(receipt['restore']['cursor'],cursor)
  self.assertEqual({x:x.read_bytes()for x in originals},originals)
  self.assertFalse(any(a[3]in('exec','start','stop','restart')for a,k in fake.calls))

 def test_budget_exhausted_hold_rejects_other_states_writers_and_exit_mismatch(self):
  p,c,v=selector_fixture(self.root);host=stopped_fixture(p,v,True)
  statepath=host/'runtime-state/HOST_STATE.json';adoptedpath=host/'ADOPTED_CONTAINER.json'
  state,adopted=statepath.read_bytes(),adoptedpath.read_bytes()
  for change in({'state':'BOUNDED_RESTART_PENDING'},{'reason':'unknown'},
    {'reason':'known_container_exit_2_original_loop_recovery_required:restart_budget_exhausted'},
    {'failures':3},{'failures':5},{'failures':True},{'failures':'4'}):
   statepath.write_bytes(B.wire(dict(B.decode(state),**change)))
   with self.subTest(change=change),self.assertRaisesRegex(B.Refusal,'ADOPTED_INSTANCE'):
    B.selector(p,allow_stopped=True)
  statepath.write_bytes(state)
  for extra in({'state':'PREPARED_NOT_STARTED'},{'unknown':'unbound'}):
   adoptedpath.write_bytes(B.wire(dict(B.decode(adopted),**extra)))
   with self.subTest(extra=extra),self.assertRaisesRegex(B.Refusal,'ADOPTED_INSTANCE'):
    B.selector(p,allow_stopped=True)
  adoptedpath.write_bytes(adopted)
  with self.assertRaisesRegex(B.Refusal,'ADOPTED_INSTANCE'):B.selector(p)
  selected=B.selector(p,allow_stopped=True)
  for change in({'Status':'created'},{'Running':True,'Status':'running','Pid':123},
    {'Pid':1},{'ExitCode':2},{'Restarting':True}):
   bad=copy.deepcopy(v);bad['State'].update(change)
   with self.subTest(change=change),self.assertRaisesRegex(B.Refusal,'STOPPED_INSTANCE'):
    B.container_contract(selected,bad)
  fake=FakeDocker(self.root,v);self.addCleanup(fake.close)
  fake.shared['f'*64]=[dict(Name='data-vol',Destination='/other',RW=True)]
  with self.assertRaisesRegex(B.Refusal,'OTHER_DATA_WRITER'):B.Docker(selected,fake).current(selected)

 def test_budget_exhausted_host_change_during_capture_retains_previous_verified(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();host=stopped_fixture(p,v,True)
  directory=self.root/'backups';self.assertEqual(B.once(p,directory,fake)['state'],'VERIFIED')
  previous=(directory/'LATEST_VERIFIED.json').read_bytes()
  def changed(argv,**kw):
   result=fake(argv,**kw)
   if 'qf.backup.purpose=capture'in argv:
    path=host/'runtime-state/HOST_STATE.json';state=B.decode(path.read_bytes());state['at_epoch']=2
    path.write_bytes(B.wire(state))
   return result
  self.assertEqual(B.once(p,directory,changed)['reason'],'INSTANCE_CHANGED_CAPTURE')
  self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),previous)
  self.assertFalse(fake.volumes)

 def test_inspect_stopped_bound_source_is_read_only_but_created_and_unknown_refuse(self):
  p,c,v=selector_fixture(self.root);host=stopped_fixture(p,v)
  fake=FakeDocker(self.root,v);self.addCleanup(fake.close);directory=self.root/'not-created-backups'
  before={x:x.read_bytes()for x in self.root.rglob('*')if x.is_file()}
  result=B.inspect_backup(p,directory,fake)
  self.assertEqual(result['state'],'INSPECTED_NO_WRITE')
  self.assertEqual(result['instance']['capture_mode'],'OFFLINE_NO_WRITERS')
  self.assertEqual(result['instance']['pid'],0);self.assertFalse(directory.exists())
  self.assertEqual({x:x.read_bytes()for x in self.root.rglob('*')if x.is_file()},before)
  self.assertTrue(fake.calls);self.assertTrue(all(a[3]in('inspect','ps')for a,k in fake.calls))
  v['State']['Status']='created'
  with self.assertRaisesRegex(B.Refusal,'STOPPED_INSTANCE'):B.inspect_backup(p,directory,fake)
  v['State']['Status']='exited';statepath=host/'runtime-state/HOST_STATE.json'
  state=B.decode(statepath.read_bytes());state['reason']='unexplained failure';statepath.write_bytes(B.wire(state))
  calls=len(fake.calls)
  with self.assertRaisesRegex(B.Refusal,'ADOPTED_INSTANCE'):B.inspect_backup(p,directory,fake)
  self.assertEqual(len(fake.calls),calls);self.assertFalse(directory.exists())
  self.assertTrue(all(a[3]in('inspect','ps')for a,k in fake.calls))

 def test_stopped_exported_helpers_reject_source_drift_before_and_after_real_work(self):
  data=self.root/"data";data.mkdir();data_fixture(data);archive,_=self.archive(data)
  pins=("a"*64,"b"*40,B.ENGINE_DIGEST)
  for action in("capture","restore"):
   for fail_at in(None,1,2):
    with self.subTest(action=action,fail_at=fail_at):
     calls=[];namespace={};definition,body=B.helper_source(action,pins).rsplit("\ntry:\n",1)
     exec(compile(definition,"frozen-helper-definitions","exec"),namespace)
     def source(path,*expected):
      calls.append("source");self.assertEqual(path,Path('/code'));self.assertEqual(expected,pins)
      if fail_at==calls.count("source"):raise B.Refusal("SOURCE_DRIFT")
     def capture(_,out):
      calls.append("capture")
      with patch.object(B,"core_modules",return_value=(S,F)):return B.capture_consistent(data,out)
     destination=self.root/(action+str(fail_at));destination.mkdir()
     def restore(raw,_):
      calls.append("restore");return B.restore_stream(raw,destination,modules=(S,F))
     namespace.update(verify_source=source,capture_consistent=capture,restore_stream=restore)
     output=io.BytesIO();stream=io.TextIOWrapper(output,encoding="utf-8");err=io.StringIO()
     with patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(archive))),\
          contextlib.redirect_stdout(stream),contextlib.redirect_stderr(err):
      if fail_at:
       with self.assertRaises(SystemExit)as stopped:exec(compile("try:\n"+body,"exported-helper-body","exec"),namespace)
       self.assertEqual(stopped.exception.code,2)
      else:exec(compile("try:\n"+body,"exported-helper-body","exec"),namespace)
     stream.flush()
     self.assertEqual(calls,["source"]if fail_at==1 else["source",action,"source"])
     self.assertEqual(err.getvalue(),"SOURCE_DRIFT\n"if fail_at else"")
     if fail_at==1:self.assertEqual(output.getvalue(),b"")
     elif action=="capture":self.assertEqual(B.validate_archive(output.getvalue())["schema"],B.SCHEMA)
     else:self.assertEqual(B.decode(output.getvalue())["state"],"RESTORE_VERIFIED")
     stream.detach()

 def test_stopped_selector_does_not_accept_unknown_created_or_any_running_writer(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();host=stopped_fixture(p,v)
  with self.assertRaisesRegex(B.Refusal,"ADOPTED_INSTANCE"):B.selector(p)
  selected=B.selector(p,allow_stopped=True)
  for change in ({"Status":"created"},{"Running":True,"Status":"running","Pid":123},
                 {"Restarting":True},{"ExitCode":2},{"Dead":True}):
   bad=copy.deepcopy(v);bad["State"].update(change)
   with self.subTest(change=change),self.assertRaisesRegex(B.Refusal,"STOPPED_INSTANCE"):
    B.container_contract(selected,bad)
  original=(host/"runtime-state/HOST_STATE.json").read_bytes()
  state=B.decode(original);state["reason"]="unexplained failure"
  (host/"runtime-state/HOST_STATE.json").write_bytes(B.wire(state))
  with self.assertRaisesRegex(B.Refusal,"ADOPTED_INSTANCE"):B.selector(p,allow_stopped=True)
  (host/"runtime-state/HOST_STATE.json").write_bytes(original)
  fake.shared["f"*64]=[dict(Name="data-vol",Destination="/read-only",RW=False)]
  self.assertEqual(B.Docker(selected,fake).current(selected)["capture_mode"],"OFFLINE_NO_WRITERS")
  fake.shared["f"*64][0]["RW"]=True
  with self.assertRaisesRegex(B.Refusal,"OTHER_DATA_WRITER"):B.once(p,self.root/"backups",fake)
  self.assertFalse((self.root/"backups/RUN_STATE.json").exists())
  fake.shared.clear();fake.fail="writer-list"
  with self.assertRaisesRegex(B.Refusal,"DATA_WRITER_LIST_UNKNOWN"):B.once(p,self.root/"backups",fake)

 def test_stopped_source_or_selector_change_never_promotes_over_previous(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  previous=(directory/"LATEST_VERIFIED.json").read_bytes();host=stopped_fixture(p,v)
  fake.fail="source";result=B.once(p,directory,fake)
  self.assertEqual(result["reason"],"CAPTURE_FAILED")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
  self.assertEqual((directory/"capture.stderr.raw").read_bytes(),b"SOURCE_MEMBER")
  fake.fail=None
  def changed(argv,**kw):
   result=fake(argv,**kw)
   if "qf.backup.purpose=capture"in argv:
    state=B.decode((host/"runtime-state/HOST_STATE.json").read_bytes());state["at_epoch"]=2
    (host/"runtime-state/HOST_STATE.json").write_bytes(B.wire(state))
   return result
  result=B.once(p,directory,changed)
  self.assertEqual(result["reason"],"INSTANCE_CHANGED_CAPTURE")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
  self.assertFalse(fake.volumes)

 def test_stopped_new_writer_after_restore_preserves_previous_without_promotion(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  previous=(directory/"LATEST_VERIFIED.json").read_bytes();stopped_fixture(p,v)
  def replaced(argv,**kw):
   result=fake(argv,**kw)
   if "qf.backup.purpose=restore"in argv:
    fake.shared["e"*64]=[dict(Name="data-vol",Destination="/qf/runtime/state",RW=True)]
   return result
  result=B.once(p,directory,replaced)
  self.assertEqual(result["reason"],"OTHER_DATA_WRITER")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),previous)
  self.assertFalse(fake.volumes)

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

 def test_restore_flushes_final_file_modes_once_and_all_directories_before_proof(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  (runtime/"records/qfthin_research.jsonl").chmod(0o444)
  raw,meta=self.archive(source);dest=self.root/"restored";dest.mkdir()
  syncs={};original=os.fsync
  def synced(fd):
   st=os.fstat(fd);key=(st.st_dev,st.st_ino)
   syncs[key]=syncs.get(key,0)+1;return original(fd)
  with patch.object(B.os,"fsync",side_effect=synced):
   proof=B.restore_tree(raw,dest,modules=(S,F))
  self.assertEqual(proof["state"],"RESTORE_VERIFIED")
  for name,pin in meta["files"].items():
   st=(dest/name).stat();self.assertEqual(stat.S_IMODE(st.st_mode),pin["mode"])
   self.assertEqual(syncs[(st.st_dev,st.st_ino)],1,name)
  for name in [*meta["directories"],"."]:
   st=(dest/name).stat();self.assertGreaterEqual(syncs.get((st.st_dev,st.st_ino),0),1,name)

 def test_restore_directory_flush_failure_does_not_return_a_verified_proof(self):
  source=self.root/"src";source.mkdir();data_fixture(source)
  raw,_=self.archive(source);dest=self.root/"restored";dest.mkdir();original=B.fsync_dir
  def failed(path):
   if Path(path)==dest/"runtime/records":raise OSError("directory durability unknown")
   return original(path)
  with patch.object(B,"fsync_dir",side_effect=failed),self.assertRaisesRegex(OSError,"durability"):
   B.restore_tree(raw,dest,modules=(S,F))

 def test_capture_stream_does_not_get_a_second_docker_log_copy(self):
  with tempfile.TemporaryFile()as archive:
   def runner(argv,**kwargs):
    if kwargs["stdout"] is archive:archive.write(b"controlled archive")
    return subprocess.CompletedProcess(argv,0,b"",b"controlled stderr")
   phases={}
   docker=B.Docker({"docker":"docker"},runner,lambda _,phase,diagnostic:phases.update({phase:diagnostic}))
   capture=docker.helper("a"*32,"capture","image",[],"code",stdout=archive).args
   restore=docker.helper("a"*32,"restore","image",[],"code",input=b"controlled archive").args
   archive.seek(0)
   self.assertEqual(archive.read(),b"controlled archive")
   self.assertEqual(phases["capture"]["raw"],b"controlled stderr")
  self.assertIn("--log-driver",capture)
  self.assertEqual(capture[capture.index("--log-driver")+1],"none")
  self.assertNotIn("--log-driver",restore)

 def test_only_guest_archive_transfer_uses_colima_after_daemon_identity_check(self):
  colima=self.root/'colima';colima.touch();colima.chmod(0o700)
  host=[str(self.root/'docker'),'--context','colima-quant-fabric']
  guest=[str(colima),'ssh','--profile','quant-fabric','--','/usr/bin/docker']
  check=['info','--format','{{.ID}}'];run='a'*32
  mount='type=volume,src=qf-backup-restore-'+run+',dst=/restore,readonly,volume-nocopy'
  for same in (False,True):
   with self.subTest(same_daemon=same),tempfile.TemporaryFile() as out:
    calls=[]
    def runner(argv,**kwargs):
     calls.append((argv,kwargs))
     identity=b'same-engine\n' if same or argv==host+check else b'other-engine\n'
     return subprocess.CompletedProcess(argv,0,identity if argv[-3:]==check else b'',b'')
    docker=B.Docker({'docker':host[0]},runner)
    def transfer():
     return docker.helper(run,'transfer',B.ENGINE_DIGEST,[mount],'fixed transfer',stdout=out)
    if not same:
     with self.assertRaisesRegex(B.Refusal,'GUEST_TRANSFER_DAEMON_MISMATCH'):transfer()
     self.assertEqual([argv for argv,_ in calls],[host+check,guest+check])
     continue
    with patch.dict(os.environ,{'PATH':'/usr/bin:/bin'}):
     transfer();transfer()
    docker.helper(run,'capture',B.ENGINE_DIGEST,[],'fixed capture')
    self.assertEqual([argv for argv,_ in calls[:2]],[host+check,guest+check])
    for argv,kwargs in calls[2:4]:
     self.assertEqual(argv[:len(guest)+1],guest+['run'])
     self.assertEqual(argv[argv.index('--mount')+1],mount)
     self.assertEqual(argv[argv.index('--user')+1],'1000:1000')
     self.assertEqual(argv[argv.index('--network')+1],'none')
     self.assertIs(kwargs['stdout'],out)
     self.assertEqual(kwargs['env']['PATH'],str(self.root)+os.pathsep+'/usr/bin:/bin')
    self.assertEqual(len(calls),5)
    self.assertEqual(calls[-1][0][:4],host+['run'])

 def test_staged_transfer_retries_unknown_daemon_identity_but_preserves_real_mismatch(self):
  # Tiny real archives keep this transport regression independent of host free space.
  for side,mode in [('host','nonzero'),('guest','nonzero'),('host','empty'),('guest','empty'),
                    ('host','timeout'),('guest','timeout'),('guest','mismatch')]:
   with self.subTest(side=side,mode=mode),tempfile.TemporaryDirectory(dir=self.root)as temporary, \
        patch.object(B,'LIMITS',dict(B.LIMITS,archive=2_000_000)), \
        patch.object(B,'MINI_LIMITS',dict(B.MINI_LIMITS,archive=2_000_000,data=2_000_000,manifest=2_000_000)):
    root=Path(temporary);source=root/'data';source.mkdir();data_fixture(source)
    plist,_,value=selector_fixture(root);fake=FakeDocker(source,value)
    self.addCleanup(fake.close)
    directory=root/'backups';first=B.once(plist,directory,fake)
    self.assertEqual(first['state'],'VERIFIED')
    old=(directory/'LATEST_VERIFIED.json').read_bytes()
    raw=(directory/(first['run_id']+'.tar.gz')).read_bytes()
    archive=root/'archive.tar.gz';archive.write_bytes(raw);archive.chmod(0o400)
    pin=B.guest_archive_pin(archive)
    with patch.object(B,'core_modules',return_value=(S,F)):
     proof=B.restore_guest_archive(archive,pin,root/'restored')
    run='c'*32;volume='qf-backup-restore-'+run
    fake.volumes[volume]=dict(Name=volume,Labels={'qf.backup.run_id':run,'qf.backup.purpose':'restore'})
    partial=directory/(run+'.partial');B.exclusive(partial,raw[:512])
    stage=dict(first,run_id=run,state='GUEST_TRANSFERRING',guest_stage=True,
     guest_archive=pin,guest_restore=proof,received_bytes=512,received_sha256=B.sha(raw[:512]),
     transfer_stalls=0,previous_verified_retained=True,
     data_storage=dict(Name='data-vol',Driver='local',CreatedAt=fake.data_created_at))
    statepath=directory/'RUN_STATE.json';B.cas(statepath,B.wire(stage),B.sha(statepath.read_bytes()))
    colima=root/'colima';colima.touch();colima.chmod(0o700)
    selected=B.selector(plist);selected['docker']=str(root/'docker')
    host=[selected['docker'],'--context','colima-quant-fabric']
    guest=[str(colima),'ssh','--profile','quant-fabric','--','/usr/bin/docker']
    identity=['info','--format','{{.ID}}'];available=False;offsets=[];checks=[]
    def runner(argv,**kwargs):
     is_guest=argv[:len(guest)]==guest;args=argv[len(guest):]if is_guest else argv[3:]
     def reply(code=0,out=b'',err=b''):return subprocess.CompletedProcess(argv,code,out,err)
     if args==identity:
      target='guest'if is_guest else'host';checks.append((target,available))
      if not available and target==side:
       if mode=='timeout':raise subprocess.TimeoutExpired(argv,kwargs['timeout'],stderr=b'identity unavailable')
       if mode=='nonzero':return reply(1,err=b'identity unavailable')
       if mode=='empty':return reply(out=b' \n')
       if mode=='mismatch':return reply(out=b'another-engine\n')
      return reply(out=b'same-engine\n')
     if args[:4]==['volume','inspect','--format','{{.Name}}']:
      return reply(out=volume.encode()+b'\n')
     if 'qf.backup.purpose=transfer'in argv:
      self.assertTrue(available,'identity failure must not launch a transfer helper')
      self.assertTrue(is_guest)
      line=next(line.strip()for line in args[-1].splitlines()
        if line.strip().startswith('guest_archive_range(Path('))
      parsed=ast.parse(line).body[0].value.args
      bound,offset=(ast.literal_eval(arg)for arg in parsed[1:3]);offsets.append(offset)
      B.guest_archive_range(archive,bound,offset,kwargs['stdout'])
      return reply()
     self.assertNotIn('qf.backup.purpose=capture',argv)
     self.assertNotIn('qf.backup.purpose=restore',argv)
     return fake(host+args,**kwargs)
    with patch.object(B,'selector',return_value=selected),patch.object(B,'MINI_TRANSFER_CHUNK',512):
     waiting=B.once(plist,directory,runner,guest_stage=True)
     self.assertEqual(waiting['run_id'],run)
     self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),old)
     self.assertEqual(partial.read_bytes(),raw[:512]);self.assertEqual(offsets,[])
     saved=B.decode(statepath.read_bytes())
     self.assertEqual((saved['received_bytes'],saved['received_sha256']),(512,B.sha(raw[:512])))
     if mode=='mismatch':
      self.assertEqual((waiting['state'],waiting['reason']),('INSPECT_REQUIRED','GUEST_TRANSFER_DAEMON_MISMATCH'))
      self.assertEqual(checks,[('host',False),('guest',False)])
      continue
     self.assertEqual(waiting['state'],'TRANSFER_PENDING')
     self.assertEqual(saved['state'],'GUEST_TRANSFERRING')
     delayed=B.once(plist,directory,runner,guest_stage=True)
     self.assertEqual((delayed['state'],delayed['run_id']),('TRANSFER_DELAYED',run))
     self.assertEqual(B.decode(statepath.read_bytes())['state'],'GUEST_TRANSFERRING')
     self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),old)
     self.assertEqual(partial.read_bytes(),raw[:512]);self.assertEqual(offsets,[])
     available=True
     done=B.once(plist,directory,runner,guest_stage=True)
    self.assertEqual((done['state'],done['run_id']),('VERIFIED',run))
    self.assertEqual(offsets[0],512)
    self.assertEqual(checks[-2:],[('host',True),('guest',True)])
    self.assertEqual((directory/(run+'.tar.gz')).read_bytes(),raw)
    self.assertNotEqual((directory/'LATEST_VERIFIED.json').read_bytes(),old)

 def test_unknown_helper_inspection_does_not_misread_same_named_volume_as_container(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  self.assertEqual(B.once(p,directory,fake)["state"],"VERIFIED")
  fake.fail="restore-timeout";failed=B.once(p,directory,fake);run=failed["run_id"]
  name="qf-backup-restore-"+run
  def ambiguous(argv,**kw):
   if argv[3:]==["inspect",name]:
    return subprocess.CompletedProcess(argv,0,B.wire([fake.volumes[name]]),b"")
   return fake(argv,**kw)
  result=B.inspect_backup(p,directory,ambiguous)
  self.assertEqual(result["helpers"],[])
  self.assertTrue(result["restore_volume"]["matches_run_labels"])
 def test_capture_reads_each_payload_once_with_original_identity(self):
  source=self.root/"once";source.mkdir();data_fixture(source)
  ordinary=source/"runtime/items/fixture.bin";ordinary.write_bytes(b'payload')
  with patch.object(B,"journal_reader",wraps=B.journal_reader)as journal_reader:
   raw,meta=self.archive(source)
  captured=[call for call in journal_reader.call_args_list if call.args[0]==ordinary]
  self.assertEqual(len(captured),1)
  self.assertEqual(captured[0].kwargs['expected'],B.ident(ordinary.stat()))
  self.assertEqual(sum(call.args[0]==source/B.JOURNAL for call in journal_reader.call_args_list),1)
  self.assertEqual(B.validate_archive(raw),meta)
  self.assertEqual(meta['files']['runtime/items/fixture.bin']['sha256'],B.sha(b'payload'))
  ordinary.write_bytes(b'prefix PRIVATE KEY----- contents')
  with self.assertRaisesRegex(B.Refusal,'PRIVATE_KEY_CONTENT'):self.archive(source)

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
   for streamed in(False,True):
    with self.subTest(name=name,streamed=streamed),self.assertRaises((B.Refusal,OSError,EOFError,tarfile.TarError,zlib.error)):
     B.validate_archive(io.BytesIO(data)if streamed else data)

 def test_actual_exported_restore_spools_bounded_stream_and_preserves_logical_proof(self):
  source=self.root/'source';source.mkdir();data_fixture(source,3,True,True);raw,meta=self.archive(source)
  dest=self.root/'stream-restore';dest.mkdir();namespace={}
  class BoundedInput(io.BytesIO):
   def read(self,size=-1):
    if not 0<=size<=1048576:raise AssertionError('whole archive read')
    return super().read(size)
  definition,body=B.helper_source('restore').rsplit('\ntry:\n',1)
  exec(compile(definition,'stream-helper-definitions','exec'),namespace)
  namespace['Path']=lambda value:dest if str(value)=='/restore'else Path(value)
  namespace['core_modules']=lambda:(S,F)
  with patch.object(sys,'stdin',SimpleNamespace(buffer=BoundedInput(raw))),contextlib.redirect_stdout(io.StringIO())as output:
   exec(compile('try:\n'+body,'stream-helper-body','exec'),namespace)
  proof=B.decode(output.getvalue());self.assertEqual(proof['state'],'RESTORE_VERIFIED')
  self.assertEqual(proof['logical_bytes'],meta['logical_bytes']);self.assertEqual(proof['jobs'],3)
  self.assertEqual(proof['cursor']['pending_ack'],{'event':'original-pending'})
  self.assertFalse(any(x.name.startswith('tmp')for x in dest.iterdir()))
  archive=self.root/'input.tar.gz';archive.write_bytes(raw);archive.chmod(0o600)
  with archive.open('rb')as f:self.assertEqual(B.validate_archive(f),meta)

 def test_restore_spool_failure_or_insufficient_space_leaves_empty_destination(self):
  source=self.root/'source';source.mkdir();data_fixture(source);raw,_=self.archive(source)
  class Interrupted(io.BytesIO):
   def read(self,size=-1):
    if self.tell():raise OSError('interrupted pipe')
    return super().read(size)
  dest=self.root/'restore';dest.mkdir()
  with self.assertRaisesRegex(OSError,'interrupted pipe'):B.restore_stream(Interrupted(raw),dest,modules=(S,F))
  self.assertEqual(list(dest.iterdir()),[])
  with patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=1,f_frsize=4096)),\
       self.assertRaisesRegex(B.Refusal,'VM_SPACE_OR_INIT_FAILED'):
   B.restore_stream(io.BytesIO(raw),dest,modules=(S,F))
  self.assertEqual(list(dest.iterdir()),[])
  for altered in(raw[:-9],raw+gzip.compress(b'hidden payload')):
   with self.assertRaises((B.Refusal,OSError,EOFError,tarfile.TarError,zlib.error)):
    B.restore_stream(io.BytesIO(altered),dest,modules=(S,F))
   self.assertEqual(list(dest.iterdir()),[])

 def test_archive_descriptor_replacement_and_restore_mutation_keep_previous_verified(self):
  archive=self.root/'archive';archive.write_bytes(b'original');archive.chmod(0o600)
  with self.assertRaisesRegex(B.Refusal,'FILE_CHANGED'),B.archive_reader(archive)as stream:
   self.assertEqual(stream.read(1),b'o');archive.write_bytes(b'changed')
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/'backups'
  self.assertEqual(B.once(p,directory,fake)['state'],'VERIFIED');previous=(directory/'LATEST_VERIFIED.json').read_bytes()
  def mutate_after_restore(argv,**kw):
   result=fake(argv,**kw)
   if argv[3]=='run'and 'qf.backup.purpose=restore'in argv:next(directory.glob('*.captured.tar.gz')).write_bytes(b'changed')
   return result
  result=B.once(p,directory,mutate_after_restore)
  self.assertEqual((result['state'],result['reason']),('FAILED','FILE_CHANGED'))
  self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),previous)

 def test_unsigned_trials_restore_as_distinct_source_and_retain_on_identity_change(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired()
  unsigned=self.root/'unsigned'
  unsigned.mkdir()
  unsigned_runtime,_,_=data_fixture(unsigned)
  leaf=unsigned/B.JOURNAL
  trial=B.wire(dict(trial='different-owner',failure='ORIGINAL_FAILED',padding='x'*650))
  raw=trial*25000
  self.assertGreater(len(raw),B.MINI_LIMITS['file'])
  leaf.write_bytes(raw)
  (unsigned_runtime/'records'/'unrelated.txt').write_bytes(b'outside selected ledger')
  identity=dict(volume='unsigned-vol',created_at='stable-created-time')
  fake.unsigned_journal=(unsigned,identity)
  directory=self.root/'backups'
  actual=B.once(p,directory,fake,unsigned_journal_volume='unsigned-vol')
  self.assertEqual(actual['state'],'VERIFIED')
  index=(directory/'LATEST_VERIFIED.json').read_bytes()
  ref=B.decode(index)['history'][0]
  receipt=B.decode((directory/ref['receipt']).read_bytes())
  self.assertEqual(receipt['restore']['unsigned_journal'],
                   dict(source=identity,rows=25000,sha256=B.sha(raw)))
  with B.archive_reader(directory/ref['archive'])as archive:
   manifest=B.validate_archive(archive)
  self.assertEqual({n for n in manifest['files']if n.startswith(B.UNSIGNED_DIR+'/')},{B.UNSIGNED_JOURNAL})
  self.assertEqual(manifest['files'][B.JOURNAL]['sha256'],B.sha((d/B.JOURNAL).read_bytes()))
  self.assertEqual(manifest['files'][B.UNSIGNED_JOURNAL]['bytes'],len(raw))
  self.assertEqual(leaf.read_bytes(),raw)
  compile(B.helper_source('capture',unsigned_journal_source=identity),'fixture_capture','exec')
  compile(B.helper_source('restore'),'fixture_restore','exec')
  def run_exported_capture(argv,**options):
   if 'qf.backup.purpose=capture' not in argv:return fake(argv,**options)
   source=argv[-1].replace("'/unsigned-source'",repr(str(unsigned)))
   # Exercise the helper's terminal refusal without waiting the production budget.
   wait="snapshot_boundary(Path(root)/'runtime',stage='unsigned_snapshot')"
   self.assertEqual(source.count(wait),1)
   source=source.replace(wait,"snapshot_boundary(Path(root)/'runtime',timeout=0,stage='unsigned_snapshot')")
   return subprocess.run([sys.executable,'-I','-B','-c',source],stdout=options['stdout'],
                         stderr=subprocess.PIPE,timeout=10)
  with (unsigned_runtime/'state/.core-snapshot-gate.lock').open('rb')as lock:
   import fcntl
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
   boundary=B.snapshot_boundary
   with patch.object(B,'snapshot_boundary',side_effect=lambda root,*,stage:boundary(root,timeout=0,stage=stage)):
    with self.assertRaisesRegex(B.Refusal,'WAIT_BUSY'):
     self.archive(d,unsigned_journal=(unsigned,identity))
   busy=B.once(p,directory,run_exported_capture,unsigned_journal_volume='unsigned-vol')
  self.assertEqual((busy['state'],busy['reason']),('WAIT_BUSY','WAIT_BUSY'))
  report=(directory/'capture.stderr.raw').read_bytes()
  detail,reason=report.splitlines()
  self.assertEqual(json.loads(detail),dict(stage='unsigned_snapshot',fence='.core-snapshot-gate.lock'))
  self.assertEqual(reason,b'WAIT_BUSY')
  receipt=json.loads((directory/'capture.stderr.json').read_bytes())
  self.assertEqual((receipt['run_id'],receipt['returncode'],receipt['sha256']),
                   (busy['run_id'],2,B.sha(report)))
  self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),index)
  self.assertEqual(B.inspect_backup(p,directory,fake,unsigned_journal_volume='unsigned-vol')['unsigned_journal_source'],identity)
  with self.assertRaisesRegex(B.Refusal,'UNSIGNED_JOURNAL_SOURCE_ALIAS'):
   B.once(p,directory,fake,unsigned_journal_volume='data-vol')
  observed=0
  def changed(argv,**options):
   nonlocal observed
   if argv[3:6]==['volume','inspect','--format'] and argv[-1]=='unsigned-vol':
    observed+=1
    if observed==3:return subprocess.CompletedProcess(argv,0,
      B.wire(dict(Name='unsigned-vol',Driver='local',CreatedAt='replacement-time')),b'')
   return fake(argv,**options)
  refused=B.once(p,directory,changed,unsigned_journal_volume='unsigned-vol')
  self.assertEqual(refused['reason'],'UNSIGNED_JOURNAL_VOLUME_CHANGED')
  self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),index)

 def test_full_once_and_retention_never_read_archives_as_bytes(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/'backups';original=B.read_file
  def small_file_only(path,*args,**kw):
   if str(path).endswith(('.tar.gz','.partial')):raise AssertionError('whole archive read')
   return original(path,*args,**kw)
  with patch.object(B,'read_file',side_effect=small_file_only):
   self.assertEqual(B.once(p,directory,fake)['state'],'VERIFIED')
   self.assertEqual(B.once(p,directory,fake)['state'],'VERIFIED')
   previous=(directory/'LATEST_VERIFIED.json').read_bytes();fake.fail='restore'
   self.assertEqual(B.once(p,directory,fake)['state'],'FAILED')
   self.assertEqual((directory/'LATEST_VERIFIED.json').read_bytes(),previous)
  self.assertEqual(len(list(directory.glob('*.tar.gz'))),1)
  self.assertFalse(list(directory.glob('*.partial')))

 def test_storage_reclaim_uses_fixed_profile_mount_and_bounded_single_command(self):
  colima=self.root/'colima';colima.write_text('inert');colima.chmod(0o700);calls=[]
  def run(argv,**kwargs):
   calls.append((argv,kwargs));return subprocess.CompletedProcess(argv,0,b'trim reported bytes',b'')
  result=B.reclaim_storage({'docker':str(self.root/'docker')},run)
  self.assertEqual(result['state'],'COMMAND_SUCCEEDED');self.assertEqual(len(calls),1)
  self.assertEqual(calls[0][0],[str(colima),'ssh','--profile','quant-fabric','--','sudo','-n','fstrim','-v','/var/lib/docker'])
  self.assertEqual(calls[0][1]['timeout'],60);self.assertEqual(result['physical_reclaimed_bytes'],'UNKNOWN_NOT_MEASURED')

 def test_storage_reclaim_missing_tool_failure_and_timeout_are_pending_without_retry(self):
  selected={'docker':str(self.root/'docker')};run=lambda *a,**k:self.fail('missing tool must not run')
  self.assertEqual(B.reclaim_storage(selected,run),dict(state='PENDING',reason='COLIMA_UNAVAILABLE'))
  colima=self.root/'colima';colima.write_text('inert');colima.chmod(0o700)
  for outcome in(subprocess.CompletedProcess([],1,b'',b'discard unsupported'),subprocess.TimeoutExpired('fixed command',60)):
   calls=[]
   def failed(*args,**kwargs):
    calls.append(args)
    if isinstance(outcome,Exception):raise outcome
    return outcome
   self.assertEqual(B.reclaim_storage(selected,failed)['state'],'PENDING');self.assertEqual(len(calls),1)

 def test_storage_reclaim_real_child_finds_sibling_lima_with_launchd_path(self):
  colima=self.root/'colima';lima=self.root/'limactl'
  colima.write_text('#!/bin/sh\ncommand -v limactl || exit 69\nexec limactl "$QF_RECLAIM_TEST_ENV" "$PATH"\n')
  lima.write_text('#!/bin/sh\nprintf "%s\\n%s\\n" "$1" "$2"\n')
  colima.chmod(0o700);lima.chmod(0o700)
  for path in('/usr/bin:/bin',None,''):
   with self.subTest(path=path):
    env={'QF_RECLAIM_TEST_ENV':'retained'}
    if path is not None:env['PATH']=path
    with patch.dict(os.environ,env,clear=True):
     result=B.reclaim_storage({'docker':str(self.root/'docker')})
     self.assertEqual(dict(os.environ),env)
    self.assertEqual(result['state'],'COMMAND_SUCCEEDED')
    self.assertEqual(result['stdout'].splitlines(),[str(lima),'retained',str(self.root)+os.pathsep+(path or os.defpath)])

 def test_storage_reclaim_only_after_verified_promotion_and_restore_volume_removed(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/'backups';calls=[]
  def cleanup(selected,runner):
   calls.append(selected);self.assertFalse(fake.volumes)
   self.assertEqual(B.decode((directory/'RUN_STATE.json').read_bytes())['state'],'VERIFIED')
   self.assertEqual(len(B.read_index(directory)[1]['history']),1)
   return dict(state='PENDING',reason='TimeoutExpired')
  with patch.object(B,'reclaim_storage',side_effect=cleanup):
   result=B.once(p,directory,fake);self.assertEqual(result['state'],'VERIFIED')
   self.assertEqual(result['storage_reclaim']['state'],'PENDING');self.assertEqual(len(calls),1)
   fake.fail='restore';self.assertEqual(B.once(p,directory,fake)['state'],'FAILED')
   self.assertEqual(len(calls),1)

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
  archived=io.BytesIO()
  meta=dict(files={},directories={},logical_bytes=0)
  scope=dict(volume='unsigned-vol',created_at='stable-created-time')
  def backup():
   try:
    with tarfile.open(fileobj=archived,mode='w')as archive:
     addfile=archive.addfile
     def capture_line(info,body=None):
      if info.name==B.UNSIGNED_JOURNAL:
       entered.set()
       self.assertTrue(release.wait(3))
      return addfile(info,body)
     with patch.object(archive,'addfile',side_effect=capture_line):
      B.capture_unsigned_journal(archive,source,scope,meta,B.MINI_LIMITS)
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
    with (source/B.JOURNAL).open('ab')as writer:
     writer.write(B.wire(dict(fixture='current_iteration_finished')))
    nxt=threading.Thread(target=next_writer);nxt.start()
    self.assertFalse(next_entered.is_set())
   finally:gate.close()
  try:
   self.assertTrue(entered.wait(3));self.assertFalse(next_entered.is_set())
  finally:release.set();t.join(3);nxt.join(3)
  self.assertFalse(errors);self.assertTrue(next_entered.is_set())
  journal=(source/B.JOURNAL).read_bytes()
  with tarfile.open(fileobj=io.BytesIO(archived.getvalue()),mode='r:')as archive:
   self.assertEqual(archive.extractfile(B.UNSIGNED_JOURNAL).read(),journal)
  self.assertEqual(meta['files'][B.UNSIGNED_JOURNAL]['sha256'],B.sha(journal))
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

 def test_fine_sources_stream_through_generated_helpers_and_restore_pins(self):
  source=self.root/'source';source.mkdir();_,jobs,cursor=data_fixture(source,3,True,True)
  names=('runtime/freeze/fine-analysis-sources/coarse/blocks.jsonl',
         'runtime/freeze/fine-analysis-sources/pit/manifest.json')
  pins={}
  for name in names:
   path=source/name;path.parent.mkdir(parents=True);h=B.hashlib.sha256()
   with path.open('wb')as out:
    block=b' '*65536
    for _ in range(B.MINI_LIMITS['file']//len(block)+1):out.write(block);h.update(block)
    out.write(b'{}\n');h.update(b'{}\n')
   path.chmod(0o640);pins[name]=dict(mode=0o640,bytes=path.stat().st_size,sha256=h.hexdigest())
  def generated(action):
   ns={};exec(B.helper_source(action).rsplit('\ntry:\n',1)[0],ns);return ns
  buf=io.BytesIO();meta=generated('capture')['capture_tree'](source,buf)
  self.assertEqual({n:meta['files'][n] for n in names},pins)
  self.assertEqual(B.validate_archive(buf.getvalue()),meta)
  dest=self.root/'restored';dest.mkdir()
  proof=generated('restore')['restore_tree'](buf.getvalue(),dest,modules=(S,F))
  self.assertEqual((proof['jobs'],proof['cursor']),(len(jobs),cursor))
  for name,pin in pins.items():
   path=dest/name
   self.assertEqual(dict(B.data_file_pin(path,name,B.MINI_LIMITS),mode=stat.S_IMODE(path.stat().st_mode)),pin)

 def test_fine_sources_keep_siblings_and_total_bounded(self):
  source=self.root/'source';source.mkdir();runtime,_,_=data_fixture(source)
  folder=runtime/'freeze/fine-analysis-sources';limits=dict(B.MINI_LIMITS,file=4096)
  for suffix in ('coarse/blocks.jsonl.tmp','pit/blocks.jsonl','coarse/manifest.json','other/pit/manifest.json'):
   path=folder/suffix;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'x'*4097)
   with self.subTest(suffix=suffix),self.assertRaisesRegex(B.Refusal,'REGULAR_BOUND'):self.archive(source,limits=limits)
   raw,_=self.archive(source)
   with self.assertRaisesRegex(B.Refusal,'ARCHIVE_FILE_TYPE_BOUND'):B.validate_archive(raw,limits)
   path.unlink()
  for suffix in ('coarse/blocks.jsonl','pit/manifest.json'):(folder/suffix).write_bytes(b'x'*8192)
  raw,meta=self.archive(source,limits=limits)
  small=dict(limits,data=meta['logical_bytes']-1)
  with self.assertRaisesRegex(B.Refusal,'DATA_BOUND'):self.archive(source,limits=small)
  with self.assertRaisesRegex(B.Refusal,'ARCHIVE_LOGICAL_BOUND'):B.validate_archive(raw,small)

 def test_fine_source_split_secret_and_snapshot_change(self):
  source=self.root/'source';source.mkdir();runtime,_,_=data_fixture(source)
  path=runtime/'freeze/fine-analysis-sources/pit/manifest.json';path.parent.mkdir(parents=True)
  limits=dict(B.MINI_LIMITS,file=4096)
  path.write_bytes(b'x'*(16384-7)+b'PRIVATE KEY-----')
  with self.assertRaisesRegex(B.Refusal,'PRIVATE_KEY_CONTENT'):self.archive(source,limits=limits)
  path.write_bytes(b'x'*16384)
  with self.assertRaisesRegex(B.Refusal,'SNAPSHOT_CHANGED'):
   self.archive(source,limits=limits,before_second=lambda:path.write_bytes(b'x'*16385))

 def test_journal_reader_streams_beyond_old_per_file_cap(self):
  source=self.root/'source';source.mkdir();runtime,_,cursor=data_fixture(source,3,True,True)
  journal=source/B.JOURNAL;block=b'{}\n'*32768;h=B.hashlib.sha256();rows=0
  with journal.open('wb')as f:
   for _ in range(B.LIMITS['file']//len(block)+1):
    f.write(block);h.update(block);rows+=block.count(b'\n')
   f.write(b'{}');h.update(b'{}');rows+=1
  self.assertGreater(journal.stat().st_size,16000000)
  dest=self.root/'restored';dest.mkdir();raw=None;sizes=[]
  class BoundedInput(io.BytesIO):
   def read(self,size=-1):
    if not 0<=size<=1048576:raise AssertionError('whole archive read')
    return super().read(size)
  for action in('capture','restore'):
   namespace={};definition,body=B.helper_source(action).rsplit('\ntry:\n',1)
   exec(compile(definition,'journal-helper-definitions','exec'),namespace)
   namespace['Path']=lambda value:source if str(value)=='/backup'else dest if str(value)=='/restore'else Path(value)
   namespace['core_modules']=lambda:(S,F)
   original=namespace['read_file']
   def small_file(path,*args,**kwargs):
    if str(path).endswith('/'+B.JOURNAL):raise AssertionError('whole journal read')
    return original(path,*args,**kwargs)
   namespace['read_file']=small_file;read=namespace['JournalReader'].read
   def bounded(reader,size=1048576):sizes.append(size);return read(reader,size)
   namespace['JournalReader'].read=bounded
   output=io.BytesIO();text=io.TextIOWrapper(output,encoding='utf-8')
   with patch.object(sys,'stdin',SimpleNamespace(buffer=BoundedInput(raw or b''))),contextlib.redirect_stdout(text):
    exec(compile('try:\n'+body,'journal-helper-body','exec'),namespace)
   text.flush();value=output.getvalue();text.detach()
   if action=='capture':raw=value
   else:proof=B.decode(value)
  self.assertEqual(proof['state'],'RESTORE_VERIFIED');self.assertEqual(proof['cursor'],cursor)
  self.assertEqual((proof['journal_rows'],proof['journal_sha256']),(rows,h.hexdigest()))
  self.assertEqual(B.journal_summary(dest/B.JOURNAL),dict(rows=rows,sha256=h.hexdigest()))
  self.assertEqual((dest/B.JOURNAL).stat().st_size,journal.stat().st_size)
  self.assertLessEqual(max(sizes),1048576);self.assertIn(16384,sizes)

 def test_journal_secret_marker_spans_capture_and_archive_blocks(self):
  source=self.root/'source';source.mkdir();data_fixture(source);journal=source/B.JOURNAL
  marker=b'PRIVATE KEY-----';bad=b'x'*(1048576-7)+marker+b'end'
  journal.write_bytes(bad)
  with self.assertRaisesRegex(B.Refusal,'PRIVATE_KEY_CONTENT'):self.archive(source)
  journal.write_bytes(b'x'*len(bad));raw,_=self.archive(source)
  def secret(rows):
   for m,body in rows:
    if m.name==B.JOURNAL:body=bad
    elif m.name==B.MANIFEST:
     meta=B.decode(body);meta['files'][B.JOURNAL]['sha256']=B.sha(bad);body=B.wire(meta);m.size=len(body)
    yield m,body
  with self.assertRaisesRegex(B.Refusal,'ARCHIVE_SECRET'):B.validate_archive(self.rewrite_tar(raw,secret))
  for size in(16384,1048576):
   body=b'x'*(size-7)+marker;reader=B.JournalReader(io.BytesIO(body),len(body),'SECRET')
   with self.subTest(size=size),self.assertRaisesRegex(B.Refusal,'SECRET'):
    while reader.read(size):pass

 def test_only_exact_journal_uses_data_capacity_and_reader_cannot_change_it(self):
  source=self.root/'source';source.mkdir();data_fixture(source);journal=source/B.JOURNAL
  journal.write_bytes(b'{}\n'*2000);limits=dict(B.LIMITS,file=4096)
  raw,meta=self.archive(source,limits=limits);self.assertEqual(B.validate_archive(raw,limits),meta)
  with self.assertRaisesRegex(B.Refusal,'DATA_BOUND'):self.archive(source,limits=dict(limits,data=journal.stat().st_size-1))
  with self.assertRaisesRegex(B.Refusal,'ARCHIVE_FILE_TYPE_BOUND'):
   B.validate_archive(raw,dict(limits,data=journal.stat().st_size-1))
  for name in('runtime/records/other.jsonl','runtime/items/qfthin_research.jsonl'):
   p=source/name;p.write_bytes(b'x'*4097)
   with self.subTest(name=name),self.assertRaisesRegex(B.Refusal,'REGULAR_BOUND'):self.archive(source,limits=limits)
   other,_=self.archive(source)
   with self.assertRaisesRegex(B.Refusal,'ARCHIVE_FILE_TYPE_BOUND'):B.validate_archive(other,limits)
   p.unlink()
  dest=self.root/'restored';dest.mkdir();original=B.logical_summary
  def changed(*args):
   proof=original(*args)
   with (dest/B.JOURNAL).open('ab')as f:f.write(b'{}\n')
   return proof
  with patch.object(B,'logical_summary',side_effect=changed),self.assertRaisesRegex(B.Refusal,'READER_CHANGED_ORIGINAL'):
   B.restore_tree(raw,dest,limits,modules=(S,F))
 def test_quiescence_uses_actual_core(self):
  source=self.root/"src";source.mkdir();runtime,_,_=data_fixture(source)
  state=S.load(runtime/"state/continuation.json");state["supply"]["jobs"][0]["status"]="RESEARCHING"
  state.pop(J.CONTEXT,None);(runtime/"state/continuation.json").write_bytes(B.wire(state))
  with patch.object(B,"core_modules",return_value=(S,F)),self.assertRaisesRegex(B.Refusal,"WAIT_BUSY")as busy:
   B.quiescent(runtime)
  self.assertEqual(busy.exception.diagnostic,dict(stage='resident_quiescence',condition='research_jobs'))
  state["supply"]["jobs"][0]["status"]="PACKAGED"
  state["native_test"]={"bo2_preheat":{"state":"DECLARED"}}
  (runtime/"state/continuation.json").write_bytes(B.wire(state))
  with patch.object(B,"core_modules",return_value=(S,F)),self.assertRaisesRegex(B.Refusal,"WAIT_BUSY")as busy:
   B.quiescent(runtime)
  self.assertEqual(busy.exception.diagnostic,dict(stage='resident_quiescence',condition='bo2_preheat'))

 def test_cli_preflight_failure_persists_one_local_slot_without_alert_claim(self):
  directory=self.root/"backups"
  with patch.object(B,"once",side_effect=B.Refusal("MAC_SPACE_LOW")),contextlib.redirect_stdout(io.StringIO())as out:
   rc=B.main(["--once","--agent-plist",str(self.root/"absent.plist"),"--backup-dir",str(directory)])
  self.assertEqual(rc,2);self.assertEqual(json.loads(out.getvalue())["reason"],"MAC_SPACE_LOW")
  saved=json.loads((directory/"LAST_FAILURE.json").read_bytes())
  self.assertEqual(saved["alarm_delivery"],"PENDING_DELIVERY")
  self.assertFalse((directory/"LATEST_VERIFIED.json").exists())

 def test_cli_capture_failure_updates_existing_alarm_slot(self):
  directory=B.private_dir(self.root/"backups");run="a"*32;error=b"capture-original\xff\n"
  B.phase_stderr(directory,run,"init",B.stderr_diagnostic(b"",0))
  B.phase_stderr(directory,run,"capture",B.stderr_diagnostic(error,2))
  with patch.object(B,"once",return_value=dict(state="FAILED",reason="CAPTURE_FAILED",run_id=run)),contextlib.redirect_stdout(io.StringIO()):
   rc=B.main(["--once","--agent-plist",str(self.root/"unused.plist"),"--backup-dir",str(directory)])
  self.assertEqual(rc,2)
  original=(directory/"LAST_FAILURE.json").read_bytes();saved=json.loads(original)
  self.assertEqual(saved["reason"],"CAPTURE_FAILED");self.assertEqual(saved["alarm_delivery"],"PENDING_DELIVERY")
  self.assertEqual(saved["run_id"],run);self.assertEqual(saved["diagnostic"]["sha256"],B.sha(error))
  self.assertEqual(saved["diagnostic"]["returncode"],2)
  B.phase_stderr(directory,"b"*32,"capture",B.stderr_diagnostic(b"",0))
  self.assertEqual((directory/"capture.stderr.raw").read_bytes(),b"")
  self.assertEqual((directory/"LAST_FAILURE.json").read_bytes(),original)
  self.assertEqual((directory/saved["diagnostic"]["path"]).read_bytes(),error)

 def test_failure_without_this_runs_diagnostic_never_borrows_previous_slot(self):
  directory=B.private_dir(self.root/"backups")
  B.phase_stderr(directory,"a"*32,"capture",B.stderr_diagnostic(b"previous-error",2))
  (directory/"RUN_STATE.json").write_bytes(B.wire(dict(run_id="a"*32,state="FAILED")))
  for run in(None,"b"*32):
   B.record_failure(directory,"CAPTURE_FAILED",run)
   saved=json.loads((directory/"LAST_FAILURE.json").read_bytes())
   self.assertEqual(saved["run_id"],run or"UNKNOWN")
   self.assertEqual(saved["diagnostic"]["state"],"UNKNOWN")
   self.assertNotIn("path",saved["diagnostic"])
  self.assertFalse((directory/"LAST_FAILURE.stderr.raw").exists())

 def test_hub_exception_binds_own_run_even_without_hub_reason_prefix(self):
  directory=B.private_dir(self.root/"backups");ssh=self.root/"ssh";ssh.write_bytes(b"inert")
  B.phase_stderr(directory,"a"*32,"capture",B.stderr_diagnostic(b"mini-old",2))
  original=B.hub_once
  def captured(argv,**kw):
   run=json.loads((directory/'hub/RUN_STATE.json').read_bytes())['run_id']
   if kw['stdout']==subprocess.PIPE:
    raw=B.wire(dict(schema=1,run_id=run,bytes=1,sha256=B.sha(b'x')))
   else:kw['stdout'].write(b'x');raw=b''
   return subprocess.CompletedProcess(argv,0,raw,b"hub-original")
  with patch.object(B,"once",return_value=dict(state="VERIFIED",run_id="a"*32)),\
       patch.object(B,"hub_once",side_effect=lambda d,c:original(d,c,captured)),\
       patch.object(B,"check_space"),patch.object(B,"hub_restore",side_effect=OSError("archive unreadable")),\
       contextlib.redirect_stdout(io.StringIO()):
   rc=B.main(["--once","--agent-plist",str(ssh),"--backup-dir",str(directory),"--hub-ssh-config",str(ssh)])
  saved=json.loads((directory/"hub/LAST_FAILURE.json").read_bytes())
  self.assertEqual(rc,2);self.assertEqual(saved["reason"],"BACKUP_REFUSED");self.assertEqual(saved["source"],"hub")
  self.assertEqual(saved["run_id"],json.loads((directory/"hub/RUN_STATE.json").read_bytes())["run_id"])
  self.assertEqual((directory/'hub'/saved["diagnostic"]["path"]).read_bytes(),b"hub-original")

 def test_failure_alert_uses_existing_issue_once_and_preserves_original(self):
  directory=self.root/"backups";B.record_failure(directory,"DATA_BOUND")
  called=[]
  def sent(argv,**kw):
   called.append((argv,json.loads(kw["input"])))
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=123,
    html_url="https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-123")),b"")
  B.notify_failure(directory,Path("/existing/gh"),channel_runner(sent))
  B.record_failure(directory,"DATA_BOUND");B.notify_failure(directory,Path("/existing/gh"),channel_runner(sent))
  v=json.loads((directory/"LAST_FAILURE.json").read_bytes())
  self.assertEqual(len(called),1);self.assertEqual(v["alarm_delivery"],"DELIVERED")
  self.assertEqual(v["alarm_receipt"]["id"],123);self.assertEqual(v["reason"],"DATA_BOUND")
  self.assertIn("issues/412/comments",called[0][0][-3])
  self.assertIn("DATA_BOUND",called[0][1]["body"])

 def test_unknown_alert_is_not_blindly_resent_and_has_no_success_receipt(self):
  directory=self.root/"backups";B.record_failure(directory,"DATA_BOUND");calls=[]
  def timeout(argv,**kw):
   calls.append(argv);raise subprocess.TimeoutExpired(argv,kw["timeout"])
  B.notify_failure(directory,Path("/existing/gh"),channel_runner(timeout))
  B.record_failure(directory,"DATA_BOUND");B.notify_failure(directory,Path("/existing/gh"),channel_runner(timeout))
  v=json.loads((directory/"LAST_FAILURE.json").read_bytes())
  self.assertEqual(len(calls),1);self.assertEqual(v["alarm_delivery"],"UNKNOWN")
  self.assertNotIn("alarm_receipt",v)

 def test_failure_alert_sources_do_not_share_delivery_and_legacy_source_deduplicates(self):
  directory=self.root/"backups";calls=[]
  def sent(argv,**kw):
   calls.append(json.loads(kw["input"]));number=len(calls)
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=number,
    html_url="https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-"+str(number))),b"")
  def report(code,hub=False):
   B.record_failure(directory,code,hub=hub);B.notify_failure(directory,Path("/existing/gh"),channel_runner(sent))
  def legacy(hub=False):
   path=B.failure_path(directory,hub);raw=path.read_bytes();value=json.loads(raw)
   value.pop("source");B.cas(path,B.wire(value),B.sha(raw))
  report("BACKUP_REFUSED");legacy();report("BACKUP_REFUSED")
  self.assertEqual(len(calls),1)  # The old source-less generic failure is Mini.
  report("BACKUP_REFUSED",hub=True);report("BACKUP_REFUSED",hub=True)
  self.assertEqual(len(calls),2)  # First Hub failure is sent; its repeat is not.
  saved=json.loads((directory/"hub/LAST_FAILURE.json").read_bytes())
  self.assertEqual(saved["last_verified"],None);self.assertEqual(saved["alarm_receipt"]["id"],2)
  report("HUB_CAPTURE_FAILED",hub=True);legacy(True);report("HUB_CAPTURE_FAILED",hub=True)
  self.assertEqual(len(calls),3)  # Legacy HUB_ records retain same-source deduplication.

 def test_source_slots_preserve_unknown_or_delivered_and_original_diagnostics(self):
  for mini_delivery,hub_delivery in(('UNKNOWN','DELIVERED'),('DELIVERED','UNKNOWN')):
   directory=self.root/mini_delivery;hub=B.private_dir(B.private_dir(directory)/'hub');calls=[]
   def sent(argv,**kw):
    body=json.loads(kw['input'])['body'];is_hub='HUB_CAPTURE_FAILED'in body;calls.append(body)
    if (hub_delivery if is_hub else mini_delivery)=='UNKNOWN':raise subprocess.TimeoutExpired(argv,kw['timeout'])
    return subprocess.CompletedProcess(argv,0,B.wire(dict(id=17,
     html_url='https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-17')),b'')
   for source,run,code,raw in((False,'a'*32,'CAPTURE_FAILED',b'mini original'),(True,'b'*32,'HUB_CAPTURE_FAILED',b'hub original')):
    folder=hub if source else directory;B.phase_stderr(folder,run,'capture',B.stderr_diagnostic(raw,2))
    B.record_failure(directory,code,run,hub=source);B.notify_failure(directory,Path('/existing/gh'),channel_runner(sent),hub=source)
    if not source:mini=(directory/'LAST_FAILURE.json').read_bytes()
   self.assertEqual((directory/'LAST_FAILURE.json').read_bytes(),mini);self.assertEqual(len(calls),2)
   for source,delivery,code,raw in((False,mini_delivery,'CAPTURE_FAILED',b'mini original'),(True,hub_delivery,'HUB_CAPTURE_FAILED',b'hub original')):
    path=B.failure_path(directory,source);before=B.decode(path.read_bytes())
    self.assertEqual(before['alarm_delivery'],delivery);self.assertEqual((path.parent/before['diagnostic']['path']).read_bytes(),raw)
    B.record_failure(directory,code,hub=source);after=B.decode(path.read_bytes())
    for key in('alarm_delivery','alarm_target','alarm_body_sha256','alarm_attempt_at_epoch','first_failure_at_epoch','alarm_receipt'):
     self.assertEqual(after.get(key),before.get(key))
   B.notify_failure(directory,Path('/existing/gh'),runner=lambda *a,**kw:self.fail('source delivery repeated'))

 def test_legacy_global_hub_slot_migrates_without_resending_or_losing_identity(self):
  for delivery in('UNKNOWN','DELIVERED'):
   directory=B.private_dir(self.root/delivery);hub=B.private_dir(directory/'hub');run='b'*32
   code='HUB_CAPTURE_FAILED'if delivery=='UNKNOWN'else'BACKUP_REFUSED'
   B.phase_stderr(hub,run,'capture',B.stderr_diagnostic(b'legacy hub original',2))
   B.record_failure(directory,code,run,hub=True);path=B.failure_path(directory,True)
   value=B.decode(path.read_bytes());value.update(alarm_delivery=delivery,first_failure_at_epoch=1,
    alarm_target=dict(repository='aba415319ming/quant-fabric',issue_number=228),alarm_body_sha256='c'*64,alarm_attempt_at_epoch=2)
   if delivery=='DELIVERED':value['alarm_receipt']=dict(id=7,url='original receipt',at_epoch=3)
   else:value.pop('source')  # Original source-less HUB_ records are also Hub.
   legacy=B.wire(value);(directory/'LAST_FAILURE.json').write_bytes(legacy);path.unlink()
   (hub/'LAST_FAILURE.stderr.raw').replace(directory/'LAST_FAILURE.stderr.raw')
   forbidden=lambda *a,**kw:self.fail('migration must not query or send')
   B.notify_failure(directory,Path('/existing/gh'),forbidden,hub=True)
   self.assertEqual(path.read_bytes(),legacy);self.assertFalse((directory/'LAST_FAILURE.json').exists())
   self.assertEqual((hub/'LAST_FAILURE.stderr.raw').read_bytes(),b'legacy hub original')
   # Interrupted retirement may leave the same old slot; migration is idempotent.
   (directory/'LAST_FAILURE.json').write_bytes(legacy)
   B.record_failure(directory,'CAPTURE_FAILED','a'*32)
   self.assertEqual(path.read_bytes(),legacy);mini=(directory/'LAST_FAILURE.json').read_bytes()
   B.record_failure(directory,code,run,hub=True);B.notify_failure(directory,Path('/existing/gh'),forbidden,hub=True)
   self.assertEqual((directory/'LAST_FAILURE.json').read_bytes(),mini)
   after=B.decode(path.read_bytes())
   for key in('alarm_delivery','alarm_target','alarm_body_sha256','alarm_attempt_at_epoch','first_failure_at_epoch','alarm_receipt'):
    self.assertEqual(after.get(key),value.get(key))

 def test_legacy_hub_migration_busy_or_conflicting_destination_keeps_both_originals(self):
  directory=B.private_dir(self.root/'backups');hub=B.private_dir(directory/'hub')
  path=directory/'LAST_FAILURE.json';original=B.wire(dict(source='hub',reason='BACKUP_REFUSED',alarm_delivery='UNKNOWN'))
  path.write_bytes(original)
  with B.backup_lock(hub),self.assertRaisesRegex(B.Refusal,'BACKUP_LOCK_BUSY'):B.record_failure(directory,'CAPTURE_FAILED')
  self.assertEqual(path.read_bytes(),original);self.assertFalse((hub/'LAST_FAILURE.json').exists())
  (hub/'LAST_FAILURE.json').write_bytes(original)  # Copy exists, retirement was interrupted.
  synced=B.fsync_dir
  def failed_sync(folder):
   if Path(folder)==hub:raise OSError('migration durability unknown')
   return synced(folder)
  with patch.object(B,'fsync_dir',side_effect=failed_sync),self.assertRaisesRegex(OSError,'durability unknown'):
   B.record_failure(directory,'CAPTURE_FAILED')
  self.assertEqual(path.read_bytes(),original);self.assertEqual((hub/'LAST_FAILURE.json').read_bytes(),original)
  other=B.wire(dict(source='hub',reason='DIFFERENT',alarm_delivery='DELIVERED'));(hub/'LAST_FAILURE.json').write_bytes(other)
  with self.assertRaisesRegex(B.Refusal,'FAILURE_SLOT_MIGRATION_CONFLICT'):B.record_failure(directory,'CAPTURE_FAILED')
  self.assertEqual(path.read_bytes(),original);self.assertEqual((hub/'LAST_FAILURE.json').read_bytes(),other)

 def test_alert_pins_target_and_unknown_send_survives_rotation(self):
  directory=B.private_dir(self.root/'backups');B.record_failure(directory,'DATA_BOUND');calls=[]
  path=directory/'LAST_FAILURE.json';queue=[412]
  def run(argv,**kw):
   calls.append(argv)
   if argv[1:]==LOOP_STATUS_QUERY:
    return channel_runner(None,queue[0])(argv,**kw)
   # A response from another issue cannot certify this send.
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=17,
    html_url='https://github.com/aba415319ming/quant-fabric/issues/531#issuecomment-17')),b'')
  B.notify_failure(directory,Path('/existing/gh'),run)
  first=B.decode(path.read_bytes());self.assertEqual(first['alarm_delivery'],'UNKNOWN')
  self.assertEqual(first['alarm_target'],dict(repository='aba415319ming/quant-fabric',issue_number=412))
  self.assertNotIn('alarm_receipt',first);self.assertEqual(len(calls),2)
  queue[0]=531;B.record_failure(directory,'DATA_BOUND');B.notify_failure(directory,Path('/existing/gh'),run)
  saved=B.decode(path.read_bytes());self.assertEqual(len(calls),2)
  for key in('alarm_target','alarm_body_sha256','alarm_attempt_at_epoch','first_failure_at_epoch'):
   self.assertEqual(saved[key],first[key])
  self.assertEqual(saved['alarm_delivery'],'UNKNOWN')

 def test_new_failure_or_stale_reference_preserves_the_displaced_unknown_in_its_source(self):
  directory=B.private_dir(self.root/'backups');B.private_dir(directory/'hub');sent=[];original_bodies=[]
  def timeout(argv,**kw):
   sent.append(argv[-3]);original_bodies.append(B.decode(kw['input'])['body']);raise subprocess.TimeoutExpired(argv,kw['timeout'])
  def delivered(argv,**kw):
   sent.append(argv[-3]);return subprocess.CompletedProcess(argv,0,B.wire(dict(id=7,
    html_url='https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7')),b'')
  for hub in (False,True):
   source=directory/'hub' if hub else directory
   for kind in ('LAST_FAILURE','WAIT_BUSY_ALERT'):
    path=source/(kind+'.json')
    def event(index,channel):
     if kind=='LAST_FAILURE':
      B.record_failure(directory,('DATA_BOUND','CAPTURE_FAILED')[index],hub=hub)
      B.notify_failure(directory,Path('/existing/gh'),channel,hub=hub)
     else:
      row=dict(source_at_epoch=1000+index) if hub else dict(schema=B.SCHEMA,history=[dict(at_epoch=1000+index)])
      (source/'LATEST_VERIFIED.json').write_bytes(B.wire(row))
      with patch.object(B.time,'time',return_value=30000):
       B.notify_stale_busy(directory,Path('/existing/gh'),10800,hub=hub,runner=channel)
    event(0,channel_runner(timeout,228));prior=B.decode(path.read_bytes())
    self.assertEqual(prior['alarm_delivery'],'UNKNOWN')
    event(1,channel_runner(delivered,949));event(1,channel_runner(delivered,949))
    self.assertEqual(B.decode(path.read_bytes())['alarm_target']['issue_number'],949)
    records=list(source.glob(kind+'.unknown-*.json'));self.assertEqual(len(records),1)
    kept=B.decode(records[0].read_bytes())
    self.assertEqual(kept['alarm_body_sha256'],B.sha(original_bodies[-1].encode()))
    for key in ('alarm_delivery','alarm_target','alarm_attempt_at_epoch','alarm_body_sha256','reason'):
     self.assertEqual(kept[key],prior[key])
  self.assertEqual(len(sent),8);self.assertEqual(sum('/228/' in route for route in sent),4)

 def test_alert_queue_failure_keeps_pending_then_uses_new_current_issue(self):
  directory=B.private_dir(self.root/'backups');B.record_failure(directory,'DATA_BOUND');path=directory/'LAST_FAILURE.json'
  original=B.decode(path.read_bytes());queries=[];posts=[]
  def missing(argv,**kw):queries.append(argv);raise subprocess.TimeoutExpired(argv,kw['timeout'])
  B.notify_failure(directory,Path('/existing/gh'),missing);pending=B.decode(path.read_bytes())
  self.assertEqual(pending['alarm_delivery'],'PENDING_DELIVERY');self.assertNotIn('alarm_target',pending)
  self.assertEqual(pending['first_failure_at_epoch'],original['first_failure_at_epoch'])
  self.assertEqual(queries[0],['/existing/gh',*LOOP_STATUS_QUERY])
  def sent(argv,**kw):
   posts.append(argv)
   return subprocess.CompletedProcess(argv,0,B.wire(dict(id=19,
    html_url='https://github.com/aba415319ming/quant-fabric/issues/531#issuecomment-19')),b'')
  B.notify_failure(directory,Path('/existing/gh'),channel_runner(sent,531));saved=B.decode(path.read_bytes())
  self.assertEqual(saved['alarm_delivery'],'DELIVERED');self.assertEqual(saved['alarm_target']['issue_number'],531)
  self.assertIn('issues/531/comments',posts[0][-3]);self.assertEqual(len(posts),1)
  B.notify_failure(directory,Path('/existing/gh'),missing);self.assertEqual(len(queries),1)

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
  proof=B.decode((directory/index["history"][0]["receipt"]).read_bytes())["restore"]
  inventory=result["captured_inventory"]
  self.assertEqual(inventory["files"],proof["files"])
  self.assertEqual(inventory["logical_bytes"],proof["logical_bytes"])
  self.assertEqual(sum(x["logical_bytes"]for x in inventory["namespaces"].values()),proof["logical_bytes"])
  self.assertEqual(len(list(directory.glob("*.tar.gz"))),1);self.assertTrue(outside.exists())
  self.assertFalse(fake.volumes);self.assertEqual(index["seed"]["archive"],str(outside))
  self.assertEqual({str(x.relative_to(d)):x.read_bytes()for x in d.rglob("*")if x.is_file()},original)
  self.assertTrue(all("PRIVATE"not in json.dumps(B.decode(x.read_bytes()))for x in directory.glob("*.json")))
  for args,kw in fake.calls:
   if args[3]=="run":
    self.assertIn("--read-only",args);self.assertEqual(args[args.index("--network")+1],"none")
    self.assertEqual(args[args.index("--cap-drop")+1],"ALL")
    self.assertEqual(kw["timeout"],1200 if "qf.backup.purpose=restore"in args else 840 if "qf.backup.purpose=capture"in args else 35)
    mounts=[args[i+1]for i,x in enumerate(args)if x=="--mount"]
    self.assertFalse(any("dst=/backup"in x and not x.endswith(",readonly")for x in mounts))
    self.assertTrue(all("volume-subpath=runtime"in x for x in mounts if "dst=/code"in x))
    self.assertFalse(any("readonly"in x for x in mounts if "dst=/restore"in x))
 def test_capture_deadline_releases_lock_while_output_is_blocked(self):
  lock=self.root/"capture.lock";lock.touch()
  with patch.dict(B.MINI_PHASE_TIMEOUT,capture=16):
   prefix,separator,suffix=B.helper_source("capture").rpartition("\ntry:\n capture_consistent(")
  self.assertTrue(separator)
  fixture=(
   f"\ndef capture_consistent(root,out):\n with open({str(lock)!r},'rb') as lease:\n"
   "  fcntl.flock(lease,fcntl.LOCK_EX)\n"
   "  out.write(b'x'*4194304)\n"
  )
  with subprocess.Popen([sys.executable,"-I","-B","-c",prefix+fixture+separator+suffix],
                        stdout=subprocess.PIPE)as child:
   try:
    self.assertEqual(child.wait(timeout=8),B.MINI_CAPTURE_TIMEOUT_EXIT)
   finally:
    if child.poll() is None:child.kill();child.wait(timeout=3)
   partial=child.stdout.read()
  self.assertTrue(0<len(partial)<4194304)
  with lock.open("rb")as lease:
   fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)

 def test_capture_deadline_retains_partial_and_previous_verified_backup(self):
  _,_,_,_,plist,_,_,fake=self.paired();directory=self.root/"backups"
  self.assertEqual(B.once(plist,directory,fake)["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes()
  def stopped(argv,**kwargs):
   if "qf.backup.purpose=capture" in argv:
    kwargs["stdout"].write(b"partial")
    return subprocess.CompletedProcess(argv,B.MINI_CAPTURE_TIMEOUT_EXIT,b"",b"")
   return fake(argv,**kwargs)
  outcome=B.once(plist,directory,stopped)
  self.assertEqual((outcome["state"],outcome["reason"]),("INSPECT_REQUIRED","MINI_CAPTURE_DEADLINE"))
  self.assertEqual((directory/(outcome["run_id"]+".partial")).read_bytes(),b"partial")
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)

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

 def test_explicit_resume_proves_old_capture_absent_and_restores_a_new_run(self):
  _,_,_,_,plist,_,_,fake=self.paired();directory=self.root/"backups"
  first=B.once(plist,directory,fake);self.assertEqual(first["state"],"VERIFIED")
  fake.fail="capture-timeout";old=B.once(plist,directory,fake);run=old["run_id"]
  partial=directory/(run+".partial");partial.write_bytes(b"original partial")
  old_diag=(directory/"capture.stderr.json").read_bytes()
  index=(directory/"LATEST_VERIFIED.json").read_bytes()
  fake.fail=None;fault=None;attempts=[]
  def runner(argv,**kwargs):
   args=argv[3:];name=args[-1]
   def response(code,stdout=b"",stderr=b""):
    return subprocess.CompletedProcess(argv,code,stdout,stderr)
   if args[:3]==["inspect","--type","container"]:
    if fault=="helper" and name=="qf-backup-capture-"+run:return response(0,b"c"*64)
    if fault=="partial" and name=="qf-backup-capture-"+run:partial.write_bytes(b"changed partial")
    return response(1,stderr=("Error response from daemon: No such container: "+name+"\n").encode())
   if args[:2]==["ps","-a"]:
    return response(0,b"d"*64 if fault=="renamed" else b"")
   if args[:2]==["volume","inspect"] and name=="qf-backup-restore-"+run:
    if fault=="restore":return response(0,name.encode())
    return response(1,stderr=("Error response from daemon: get "+name+": no such volume\n").encode())
   if args[0]=="run":
    attempts.append(args)
    if "qf.backup.purpose=restore" in args:
     self.assertTrue((directory/(first["run_id"]+".tar.gz")).is_file())
     self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),index)
   return fake(argv,**kwargs)
  for fault,reason in (("helper","CAPTURE_RESUME_HELPER_UNKNOWN"),
                        ("renamed","CAPTURE_RESUME_HELPER_UNKNOWN"),("restore","CAPTURE_RESUME_RESTORE_UNKNOWN"),
                        ("partial","FILE_CHANGED")):
   with self.subTest(fault=fault),self.assertRaisesRegex(B.Refusal,reason):
    B.once(plist,directory,runner,resume_capture=run)
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),index)
   self.assertEqual(B.decode((directory/"RUN_STATE.json").read_bytes()),old)
  self.assertEqual(attempts,[])
  partial.write_bytes(b"original partial")
  fault=None;outcome=B.once(plist,directory,runner,resume_capture=run)
  self.assertEqual(outcome["state"],"VERIFIED")
  self.assertNotEqual(outcome["run_id"],run)
  ref=outcome["resumed_capture"];receipt=(directory/ref["receipt"]).read_bytes()
  self.assertEqual((ref["run_id"],ref["sha256"]),(run,B.sha(receipt)))
  preserved=B.decode(receipt)
  self.assertEqual(preserved["original"],old)
  self.assertEqual(preserved["diagnostic"],B.decode(old_diag))
  self.assertEqual(preserved["partial_pin"],dict(bytes=16,sha256=B.sha(b"original partial")))
  self.assertEqual(partial.read_bytes(),b"original partial")
  verified=B.decode((directory/"LATEST_VERIFIED.json").read_bytes())
  self.assertEqual(verified["history"][0]["run_id"],outcome["run_id"])

 def test_guest_restore_then_transfer_resumes_same_archive_after_interruption(self):
  self.exercise_guest_transfer_late_source_check("WAIT_DEPENDENCY")

 def test_guest_transfer_keeps_verified_stage_when_a_second_data_writer_appears(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER")

 def test_adoption_refusal_reuses_only_the_complete_verified_guest_archive(self):
  self.exercise_guest_transfer_late_source_check("WAIT_DEPENDENCY",retained_complete=True)

 def test_backup_yields_until_a_brief_research_writer_exits(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="brief")

 def test_backup_yield_rechecks_selector_and_keeps_identity_refusal(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="identity")

 def test_backup_yield_stops_at_another_refusal(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="other")

 def test_backup_yield_budget_is_shared_by_both_checks_then_restart_finishes(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="rejoin")

 def test_backup_yield_oversleep_keeps_conflict_pending_then_original_run_finishes(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="oversleep")

 def test_backup_yield_waking_exactly_at_deadline_keeps_conflict(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="expire")

 def test_backup_yield_interrupt_leaves_no_lock_and_original_run_resumes(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="interrupt")

 def test_unsigned_journal_identity_changed_during_last_yield_is_refused(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="unsigned-swap")

 def test_unsigned_journal_identity_kept_during_last_yield_promotes(self):
  self.exercise_guest_transfer_late_source_check("OTHER_DATA_WRITER",writer="unsigned-keep")

 def exercise_guest_transfer_late_source_check(self,source_conflict,*,retained_complete=False,writer=None):
  source,runtime,_,cursor,plist,_,_,fake=self.paired()
  if writer in ("unsigned-swap","unsigned-keep"):
   # --guest-stage together with --unsigned-journal-volume, as run on the Mini.
   data_fixture(self.root/"unsigned")
   fake.unsigned_journal=(self.root/"unsigned",dict(volume="unsigned-vol",created_at="stable-created-time"))
   real_once=B.once
   self.enterContext(patch.object(B,"once",lambda *a,**k:real_once(*a,unsigned_journal_volume="unsigned-vol",**k)))
  directory=self.root/"backups";stage=self.root/"staged";stage.mkdir()
  archive=stage/"archive.tar.gz"
  first=B.once(plist,directory,fake)
  self.assertEqual(first["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes()
  lifecycle=[];offsets=[];interrupted=False;volume_unavailable=False
  fail_last_inspect=False;transfer_finished=False
  attempts=[]
  clock=[0.0];naps=[];plain_rename=os.rename
  # Frozen contract, written independently of the module: 1s pauses, at most 15 tries within 15s.
  yield_pause,yield_attempts,yield_seconds=1,15,15
  other_writer=[dict(Name="data-vol",Destination="/qf/runtime/state",RW=True)]
  def nap(seconds):
   naps.append(seconds);clock[0]+=seconds
   if writer=="interrupt":raise KeyboardInterrupt
   if writer in ("oversleep","expire"):
    # The first pause wakes exactly at (expire) or past (oversleep) the shared deadline
    # just as the research writer exits.
    clock[0]+=yield_seconds-seconds+(writer=="oversleep");fake.shared.clear();return
   if writer and len(naps)==2:
    # The research writer exits; optionally the source or another check changes.
    fake.shared.clear()
    if writer=="identity":fake.data_created_at="different_volume"
    if writer=="other":fake.fail="writer-list"
   if writer in ("unsigned-swap","unsigned-keep") and len(naps)==3:
    # The writer that rejoined after capture leaves during the promotion pause;
    # the unsigned volume keeps its name and may still be replaced (A to B).
    fake.shared.clear()
    if writer=="unsigned-swap":fake.unsigned_journal[1]["created_at"]="replacement-time"
  def rejoin(source,target):
   plain_rename(source,target)
   if writer in ("rejoin","unsigned-swap","unsigned-keep") and target==directory/(run+".captured.tar.gz"):fake.shared["e"*64]=other_writer
  def simulated():
   stack=contextlib.ExitStack()
   stack.enter_context(patch.object(B.time,"monotonic",lambda:clock[0]))
   stack.enter_context(patch.object(B.time,"sleep",nap))
   stack.enter_context(patch.object(B.os,"rename",side_effect=rejoin))
   return stack
  def runner(argv,**kwargs):
   nonlocal interrupted,fail_last_inspect,transfer_finished
   code=argv[-1]
   def okay(value=None):
    return subprocess.CompletedProcess(argv,0,B.wire(value)if value is not None else b"",b"")
   if argv[3:5]==["start","--attach"]:
    attempts.append(argv[-1])
    if len(attempts)==1:raise subprocess.TimeoutExpired(argv,kwargs["timeout"])
   if transfer_finished and fail_last_inspect:
    if source_conflict=="WAIT_DEPENDENCY" and argv[3]=="inspect":
     fail_last_inspect=False
     return subprocess.CompletedProcess(argv,1,b"",b"daemon temporarily unavailable")
    if source_conflict=="OTHER_DATA_WRITER" and argv[3:5]==["ps","--no-trunc"]:
     fail_last_inspect=False
     fake.shared["e"*64]=[dict(Name="data-vol",Destination="/qf/runtime/state",RW=True)]
   if argv[3:6]==["inspect","--type","container"] and code.startswith("qf-backup-") and code not in fake.created_init:
    return subprocess.CompletedProcess(argv,1,b"",("No such container: "+code).encode())
   if argv[3:7]==["volume","inspect","--format","{{.Name}}"]:
    if volume_unavailable:return subprocess.CompletedProcess(argv,1,b"",b"daemon temporarily unavailable")
    if code in fake.volumes:return subprocess.CompletedProcess(argv,0,code.encode()+b"\n",b"")
    return subprocess.CompletedProcess(argv,1,b"",("Error response from daemon: get "+code+": no such volume").encode())
   if "qf.backup.purpose=capture" in argv and "proof=capture_guest_archive" in code:
    lifecycle.append("capture")
    with patch.object(B,"core_modules",return_value=(S,F)):
     return okay(B.capture_guest_archive(source,archive,**({"unsigned_journal":fake.unsigned_journal}if fake.unsigned_journal else{})))
   if "qf.backup.purpose=restore" in argv and "proof=restore_guest_archive" in code:
    lifecycle.append("restore")
    self.assertNotIn("--interactive",argv)
    with patch.object(B,"core_modules",return_value=(S,F)):
     return okay(B.restore_guest_archive(archive,B.guest_archive_pin(archive),stage/"restored"))
   if "qf.backup.purpose=transfer" in argv:
    self.assertEqual(lifecycle,["capture","restore"])
    mounts=[argv[i+1]for i,arg in enumerate(argv)if arg=="--mount"]
    self.assertEqual(len(mounts),1)
    self.assertTrue(mounts[0].endswith(",dst=/restore,readonly,volume-nocopy"))
    line=next(line.strip()for line in code.splitlines()
      if line.strip().startswith("guest_archive_range(Path("))
    args=ast.parse(line).body[0].value.args
    pin,offset=(ast.literal_eval(arg)for arg in args[1:3]);offsets.append(offset)
    if len(offsets)==2 and not interrupted:
     interrupted=True;kwargs["stdout"].write(b"unknown short transfer")
     raise subprocess.TimeoutExpired(argv,kwargs["timeout"])
    B.guest_archive_range(archive,pin,offset,kwargs["stdout"])
    transfer_finished=offset+512>=pin['bytes']
    return okay()
   return fake(argv,**kwargs)
  with patch.object(B,"MINI_TRANSFER_CHUNK",512):
   failed=B.once(plist,directory,runner,guest_stage=True)
   self.assertEqual((failed["state"],failed["reason"]),("INSPECT_REQUIRED","DOCKER_RESULT_UNKNOWN"))
   self.assertEqual(lifecycle,[])
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
   pending=B.once(plist,directory,runner,guest_stage=True,resume_capture=failed["run_id"])
   run=pending["run_id"]
   self.assertEqual(run,failed["run_id"])
   self.assertEqual(attempts,[attempts[0],attempts[0]])
   saved=B.decode((directory/(run+".interrupted-init.json")).read_bytes())
   self.assertEqual(saved["original"]["run_id"],run)
   self.assertEqual(saved["diagnostic"]["phase"],"init")
   self.assertEqual((pending["state"],pending["received_bytes"]),("TRANSFER_PENDING",512))
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
   prefix=(directory/(run+".partial")).read_bytes()
   self.assertEqual(prefix,archive.read_bytes()[:512])
   capture_identity=B.decode((directory/'RUN_STATE.json').read_bytes())['instance']
   generation=self.root/'next-release';generation.mkdir()
   next_plist,_,fake.value=selector_fixture(generation,generation='b')
   plist.write_bytes(next_plist.read_bytes())
   self.assertNotEqual(B.selector(plist)['source'],capture_identity['source'])
   volume_unavailable=True
   waiting=B.once(plist,directory,runner,guest_stage=True)
   self.assertEqual((waiting["state"],waiting["run_id"],waiting["received_bytes"]),("TRANSFER_PENDING",run,512))
   volume_unavailable=False
   # A crash can leave a tail that was fsynced but not yet checkpointed.
   with (directory/(run+".partial")).open("ab") as out:out.write(b"uncommitted tail")
   with B.snapshot_boundary(runtime,timeout=0):pass
   if source_conflict=="OTHER_DATA_WRITER":
    # Before the late promotion checks the existing refusal stays immediate.
    fake.shared["e"*64]=other_writer
    unchanged=(directory/"RUN_STATE.json").read_bytes()
    with simulated(),self.assertRaisesRegex(B.Refusal,"OTHER_DATA_WRITER"):
     B.once(plist,directory,runner,guest_stage=True)
    self.assertEqual((naps,(directory/"RUN_STATE.json").read_bytes()),([],unchanged))
    fake.shared.clear()
   fail_last_inspect=True
   with simulated(),(self.assertRaises(KeyboardInterrupt)if writer=="interrupt"else contextlib.nullcontext()):
    waiting=B.once(plist,directory,runner,guest_stage=True)
   if writer=="interrupt":
    # An interrupt mid-yield leaves no boundary lock and the original run resumes.
    self.assertEqual(B.decode((directory/"RUN_STATE.json").read_bytes())["run_id"],run)
    with B.snapshot_boundary(runtime,timeout=0):pass
    fake.shared.clear()
    waiting=B.once(plist,directory,runner,guest_stage=True)
   kept=B.decode((directory/"RUN_STATE.json").read_bytes())
   self.assertEqual((kept["run_id"],[key for key in kept if "yield" in key]),(run,[]))
   pause=[yield_pause]*2
   if writer in ("unsigned-swap","unsigned-keep"):
    self.assertEqual(naps,[yield_pause]*3)
    if writer=="unsigned-keep":
     self.assertEqual((waiting["state"],waiting["run_id"]),("VERIFIED",run))
     self.assertEqual((directory/(run+".tar.gz")).read_bytes(),archive.read_bytes())
     return
    # Same name, new identity: refuse and keep the original index, run and verified archive.
    self.assertEqual((waiting["state"],waiting.get("reason"),waiting["run_id"]),
     ("INSPECT_REQUIRED","UNSIGNED_JOURNAL_VOLUME_CHANGED",run))
    self.assertEqual((directory/(run+".captured.tar.gz")).read_bytes(),archive.read_bytes())
    self.assertFalse((directory/(run+".tar.gz")).exists())
    self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
    return
   if writer in ("brief","interrupt"):
    self.assertEqual((waiting["state"],waiting["run_id"],naps),("VERIFIED",run,pause if writer=="brief" else [yield_pause]))
    self.assertEqual((directory/(run+".tar.gz")).read_bytes(),archive.read_bytes())
    return
   if writer in ("identity","other"):
    self.assertEqual(naps,pause)
    self.assertEqual((waiting["state"],waiting.get("reason" if writer=="identity" else "blocked_by")),
     ("INSPECT_REQUIRED","DATA_VOLUME_CHANGED") if writer=="identity" else ("TRANSFER_PENDING","DATA_WRITER_LIST_UNKNOWN"))
    self.assertEqual((directory/(run+".partial")).read_bytes(),archive.read_bytes())
    self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
    return
   if source_conflict=="OTHER_DATA_WRITER":
    self.assertTrue(len(naps)<=yield_attempts and sum(naps)<=yield_seconds)
    self.assertGreater(len(naps),2 if writer=="rejoin" else 0)
   else:self.assertEqual(naps,[])
   if writer in ("rejoin","oversleep","expire"):
    self.assertEqual((waiting["state"],waiting["run_id"],waiting.get("blocked_by")),("TRANSFER_PENDING",run,"OTHER_DATA_WRITER"))
    if writer=="rejoin":self.assertTrue((directory/(run+".captured.tar.gz")).is_file())
    else:
     # Waking at or past the deadline neither retries nor promotes although the writer left.
     self.assertEqual((naps,(directory/(run+".partial")).read_bytes()),([yield_pause],archive.read_bytes()))
    self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
    fake.shared.clear()
    restarted=B.once(plist,directory,runner,guest_stage=True)
    self.assertEqual((restarted["state"],restarted["run_id"]),("VERIFIED",run))
    self.assertEqual((directory/(run+".tar.gz")).read_bytes(),archive.read_bytes())
    return
   self.assertEqual((waiting['state'],waiting.get('reason'),waiting.get('blocked_by'),waiting['received_bytes']),
                    ('TRANSFER_PENDING',None,source_conflict,archive.stat().st_size))
   fake.shared.clear()
   self.assertEqual(B.decode((directory/"RUN_STATE.json").read_bytes())["run_id"],run)
   self.assertEqual((directory/(run+".partial")).read_bytes(),archive.read_bytes())
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
   if retained_complete:
    statepath=directory/"RUN_STATE.json"
    current=statepath.read_bytes()
    stranded=B.decode(current)
    stranded.update(state="INSPECT_REQUIRED",reason="ADOPTED_INSTANCE")
    original=B.wire(stranded)
    B.cas(statepath,original,B.sha(current))
    retained=directory/(run+".interrupted-guest.json")
    partial=directory/(run+".partial")
    data=partial.read_bytes()
    partial.write_bytes(b"incorrect"+data[9:])
    with self.assertRaisesRegex(B.Refusal,"GUEST_TRANSFER_HASH"):
     B.once(plist,directory,runner,guest_stage=True)
    self.assertEqual(statepath.read_bytes(),original)
    self.assertFalse(retained.exists())
    partial.write_bytes(data)
    fake.data_created_at="different_volume"
    with self.assertRaisesRegex(B.Refusal,"GUEST_TRANSFER_SOURCE_CHANGED"):
     B.once(plist,directory,runner,guest_stage=True)
    self.assertEqual(statepath.read_bytes(),original)
    self.assertFalse(retained.exists())
    fake.data_created_at="original-volume-creation"
   original_rename=os.rename
   def fail_before_final(source,target):
    if target==directory/(run+'.tar.gz'):raise OSError(errno.EIO,'rename unavailable')
    return original_rename(source,target)
   with patch.object(B.os,'rename',side_effect=fail_before_final):
    waiting=B.once(plist,directory,runner,guest_stage=True)
   self.assertEqual((waiting['state'],waiting['blocked_by']),('TRANSFER_PENDING','OSError'))
   if retained_complete:self.assertEqual(retained.read_bytes(),original)
   receipt=(directory/(run+'.verified.json')).read_bytes()
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
   original_replace=os.replace
   def fail_before_index(source,target):
    if target.name=='LATEST_VERIFIED.json':raise OSError(errno.EIO,'index unavailable')
    return original_replace(source,target)
   with patch.object(B.os,'replace',side_effect=fail_before_index):
    delayed=B.once(plist,directory,runner,guest_stage=True)
   self.assertEqual((delayed['state'],delayed['reason']),('TRANSFER_DELAYED','GUEST_TRANSFER_STALLED'))
   self.assertTrue((directory/(run+'.tar.gz')).is_file())
   self.assertTrue((directory/'LATEST_VERIFIED.json.tmp').is_file())
   self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
   prior_offsets=offsets[:]
   complete=B.once(plist,directory,runner,guest_stage=True)
  self.assertEqual(lifecycle,["capture","restore"])
  self.assertIn(512,offsets[2:])
  self.assertEqual(offsets,prior_offsets)
  self.assertEqual((complete["state"],complete["run_id"]),("VERIFIED",run))
  self.assertEqual((directory/(run+".tar.gz")).read_bytes(),archive.read_bytes())
  self.assertEqual((directory/(run+".verified.json")).read_bytes(),receipt)
  self.assertEqual(B.decode(receipt)["restore"]["cursor"],cursor)
  self.assertEqual(B.decode(receipt)['instance'],capture_identity)
  self.assertFalse((directory/'LATEST_VERIFIED.json.tmp').exists())
  self.assertFalse(fake.volumes)

 def test_transfer_rechecks_same_daemon_once_after_colima_profile_error(self):
  archive=self.root/"synthetic.tar.gz"
  archive.write_bytes(b"same archive bytes")
  archive.chmod(0o400)
  expected=B.guest_archive_pin(archive)
  root=self.root/"docker-cli";root.mkdir()
  (root/"colima").touch();(root/"colima").chmod(0o700)
  reason=b'time="2026-11-28T04:47:29+09:00" level=fatal msg="colima [profile=quant-fabric] not running"\n'
  cases=(("recover",2,4),("repeat",2,4),("partial",1,2),("different_daemon",1,4),
         ("both_daemons_changed",1,4),("near_deadline",1,2),("route_missing",1,2))
  for behavior,tries,identities in cases:
   (root/"colima").touch();(root/"colima").chmod(0o700)
   with self.subTest(behavior=behavior):
    checks=[];offsets=[];saved=[]
    dest=self.root/("scratch-"+behavior+".partial")
    B.exclusive(dest,b"same")
    def runner(argv,**kwargs):
     if argv[-3:]==["info","--format","{{.ID}}"]:
      checks.append(argv)
      changed=(behavior=="different_daemon" and len(checks)==4
               or behavior=="both_daemons_changed" and len(checks)>=3)
      identity=b"other-daemon" if changed else b"same-daemon"
      return subprocess.CompletedProcess(argv,0,identity,b"")
     self.assertTrue("/usr/bin/docker" in argv,"retry fell back to the host CLI")
     code=argv[-1]
     line=next(x.strip() for x in code.splitlines() if x.strip().startswith("guest_archive_range(Path("))
     offset=ast.literal_eval(ast.parse(line).body[0].value.args[2]);offsets.append(offset)
     if len(offsets)==1 or behavior=="repeat":
      if behavior=="partial":kwargs["stdout"].write(b"unknown bytes")
      if behavior=="route_missing":(root/"colima").unlink()
      return subprocess.CompletedProcess(argv,1,None,reason)
     B.guest_archive_range(archive,expected,offset,kwargs["stdout"])
     return subprocess.CompletedProcess(argv,0,None,b"")
    docker=B.Docker({"docker":str(root/"docker")},runner)
    def transfer():
     return B.receive_guest_archive(docker,"a"*32,B.ENGINE_DIGEST,"synthetic",dest,expected,
          4,B.sha(b"same"),lambda *value:saved.append(value))
    if behavior in ("different_daemon","both_daemons_changed"):
     with self.assertRaisesRegex(B.Refusal,"GUEST_TRANSFER_DAEMON_MISMATCH"):transfer()
    elif behavior=="near_deadline":
     # There is time for a normal chunk, but not for the daemon probes too.
     with patch.object(B.time,"monotonic",side_effect=(0,0,B.MINI_TRANSFER_SECONDS-100)):
      self.assertEqual(transfer(),4)
    else:self.assertEqual(transfer(),expected["bytes"] if behavior=="recover" else 4)
    self.assertEqual(len(checks),identities)
    self.assertEqual(offsets,[4]*tries)
    self.assertEqual(saved,[(expected["bytes"],expected["sha256"])] if behavior=="recover" else [])
    self.assertEqual(dest.read_bytes(),archive.read_bytes() if behavior=="recover" else b"same")

 def test_guest_promotion_rejects_same_archive_receipt_with_wrong_scope(self):
  run='c'*32; directory=self.root/'backups';directory.mkdir(mode=0o700)
  final=directory/(run+'.tar.gz');B.exclusive(final,b'full archive')
  proof=dict(state='RESTORE_VERIFIED');before=dict(data='current')
  receipt=dict(schema=B.SCHEMA,state='RESTORE_VERIFIED',run_id=run,archive_sha256=B.sha(b'full archive'),
               at_epoch=B.time.time(),instance=dict(data='different'),restore=proof)
  B.exclusive(directory/(run+'.verified.json'),B.wire(receipt))
  with self.assertRaisesRegex(B.Refusal,'GUEST_PROMOTION_CHANGED'):
   B.promote(directory,dict(run_id=run,guest_stage=True),proof,before,None,dict(history=[]))
  self.assertFalse((directory/'LATEST_VERIFIED.json').exists())

 def test_staged_init_refuses_other_mounts_and_started_helper(self):
  _,_,_,_,_,_,_,fake=self.paired()
  run='d'*32;volume='qf-backup-restore-'+run
  docker=B.Docker(dict(docker='/inert/docker'),fake)
  docker.call(["volume","create","--label","qf.backup.run_id="+run,"--label","qf.backup.purpose=restore",volume])
  for field in ("mount","started"):
   with self.subTest(field=field):
    def changed(argv,**kwargs):
     result=fake(argv,**kwargs)
     if argv[3]=="create":
      init=fake.created_init["qf-backup-init-"+run]
      if field=="mount":
       init["HostConfig"]["Mounts"].append(dict(Type="bind",Source="/etc",Target="/different"))
      else:init["State"]["StartedAt"]="2026-01-01T00:00:00Z"
     return result
    reviewed=B.Docker(dict(docker='/inert/docker'),changed)
    with self.assertRaisesRegex(B.Refusal,"GUEST_INIT_IDENTITY"):
     reviewed.helper(run,"init",B.ENGINE_DIGEST,["type=volume,src="+volume+",dst=/restore"],"fixture",
                     root=True,init_mode="create")
    self.assertFalse(any(a[3]=="start" for a,k in fake.calls))

 def test_staged_capture_failure_after_successful_init_still_retires_old_stage(self):
  _,_,_,_,plist,_,_,fake=self.paired()
  directory=self.root/"backups"
  self.assertEqual(B.once(plist,directory,fake)["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes()
  captures=[]
  def runner(argv,**kwargs):
   args=argv[3:];name=args[-1]
   if args[:4]==["volume","inspect","--format","{{.Name}}"] and name in fake.volumes:
    return subprocess.CompletedProcess(argv,0,(name+"\n").encode(),b"")
   if args[:3]==["inspect","--type","container"] and name not in fake.created_init:
    return subprocess.CompletedProcess(argv,1,b"",("Error: No such container: "+name).encode())
   if "qf.backup.purpose=capture" in args:
    captures.append(next(x.split("=",2)[-1]for x in args if x.startswith("qf.backup.run_id=")))
    raise subprocess.TimeoutExpired(argv,kwargs["timeout"])
   return fake(argv,**kwargs)
  failed=B.once(plist,directory,runner,guest_stage=True)
  self.assertEqual((failed["state"],failed["reason"]),("INSPECT_REQUIRED","DOCKER_RESULT_UNKNOWN"))
  first=failed["run_id"]
  self.assertEqual(B.decode((directory/"init.stderr.json").read_bytes())["returncode"],0)
  resumed=B.once(plist,directory,runner,guest_stage=True,resume_capture=first)
  self.assertEqual(resumed["resumed_capture"]["run_id"],first)
  self.assertNotEqual(resumed["run_id"],first)
  self.assertEqual(captures,[first,resumed["run_id"]])
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)

 def test_guest_can_cross_running_boundary_only_with_the_restored_model_identity(self):
  model=dict(manifest='b'*64,members=41)
  mounted=dict(image=B.ENGINE_DIGEST,data='data-vol',deps='deps',
    mounts={B.PAPER_MODEL_SOURCE:['model-source',False]},subpaths={B.PAPER_MODEL_SOURCE:'runtime'})
  offline=dict(mounted,capture_mode='OFFLINE_NO_WRITERS')
  running=dict(mounted,paper_model_source=model)
  self.assertTrue(B.same_guest_data_scope(offline,running,model))
  self.assertTrue(B.same_guest_data_scope(running,offline,model))
  self.assertFalse(B.same_guest_data_scope(offline,running,None))
  self.assertFalse(B.same_guest_data_scope(offline,running,dict(model,members=42)))
  self.assertFalse(B.same_guest_data_scope(offline,mounted,model))
  for key,value in [('image','new-image'),('deps','new-deps'),('subpaths',{})]:
   with self.subTest(field=key):
    self.assertFalse(B.same_guest_data_scope(running,dict(running,**{key:value}),model))

 def test_guest_transfer_preserves_wrong_committed_prefix_and_rejects_resume(self):
  partial=self.root/"bad.partial"
  partial.write_bytes(b"changed committed bytes and an unfinished tail")
  original=partial.read_bytes()
  with self.assertRaisesRegex(B.Refusal,"GUEST_TRANSFER_LOCAL_CHANGED"):
   B.transfer_prefix(partial,23,B.sha(b"correct committed bytes"))
  self.assertEqual(partial.read_bytes(),original)

 def test_idle_staged_transfer_reports_stall_and_can_retire_only_its_own_stage(self):
  _,_,_,_,plist,_,_,fake=self.paired()
  directory=self.root/"backups";first=B.once(plist,directory,fake)
  self.assertEqual(first["state"],"VERIFIED")
  old=(directory/"LATEST_VERIFIED.json").read_bytes()
  run="c"*32;statepath=directory/"RUN_STATE.json"
  stage=dict(first,run_id=run,state="GUEST_TRANSFERRING",guest_stage=True,
    guest_archive=dict(bytes=16,sha256="b"*64),guest_restore=dict(state="RESTORE_VERIFIED"),
    received_bytes=0,received_sha256=B.sha(b""),transfer_stalls=0,
    data_storage=dict(Name='data-vol',Driver='local',CreatedAt=fake.data_created_at))
  B.cas(statepath,B.wire(stage),B.sha(statepath.read_bytes()))
  unavailable=True
  def runner(argv,**kwargs):
   args=argv[3:];name=args[-1]
   if args[:4]==["volume","inspect","--format","{{.Name}}"]:
    stderr=b"docker unavailable" if unavailable else ("Error response from daemon: get "+name+": no such volume").encode()
    return subprocess.CompletedProcess(argv,1,b"",stderr)
   if args[:3]==["inspect","--type","container"]:
    return subprocess.CompletedProcess(argv,1,b"",("Error: No such container: "+name).encode())
   if args[:2]==["ps","-a"]:
    return subprocess.CompletedProcess(argv,0,b"",b"")
   self.assertNotEqual(args[0],"run")
   return fake(argv,**kwargs)
  wait=B.once(plist,directory,runner,guest_stage=True)
  self.assertEqual((wait["state"],wait["blocked_by"],wait["run_id"]),("TRANSFER_PENDING","GUEST_VOLUME_UNAVAILABLE",run))
  failed=B.once(plist,directory,runner,guest_stage=True)
  self.assertEqual((failed["state"],failed["reason"]),("TRANSFER_DELAYED","GUEST_TRANSFER_STALLED"))
  stored=B.decode(statepath.read_bytes())
  self.assertEqual(stored["state"],"GUEST_TRANSFERRING")
  unavailable=False
  kept=B.retain_interrupted_guest(directory,stored,run,B.Docker({"docker":"docker"},runner))
  receipt=(directory/kept["receipt"]).read_bytes()
  self.assertEqual(B.decode(receipt),stored)
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)
  fake.data_created_at='recreated-storage-same-name'
  refused=B.once(plist,directory,runner,guest_stage=True)
  self.assertEqual((refused['state'],refused['reason']),('INSPECT_REQUIRED','GUEST_TRANSFER_SOURCE_CHANGED'))
  self.assertEqual((directory/"LATEST_VERIFIED.json").read_bytes(),old)

 def test_binary_restore_stdin_is_attached_without_tty_and_old_argv_reproduces_failure(self):
  d,runtime,jobs,cursor,p,c,v,fake=self.paired();directory=self.root/"backups"
  good=B.once(p,directory,fake);self.assertEqual(good["state"],"VERIFIED")
  previous=(directory/"LATEST_VERIFIED.json").read_bytes()
  restores=[(a,k)for a,k in fake.calls if a[3]=="run"and "qf.backup.purpose=restore"in a]
  self.assertEqual(len(restores),1)
  argv,kwargs=restores[0];self.assertIn("--interactive",argv)
  self.assertNotIn("--tty",argv);self.assertNotIn("-t",argv)
  self.assertNotIn('input',kwargs);self.assertTrue(hasattr(kwargs['stdin'],'fileno'))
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
  for action in("source","capture","restore"):
   code=B.helper_source(action,("a"*64,"b"*40,"sha256:"+"c"*64))
   compile(code,"helper","exec");self.assertNotIn("assert ",code)
  selected=dict(docker="/inert/docker")
  def wrong(argv,**kw):
   self.assertEqual(argv[3:5],["volume","inspect"])
   return subprocess.CompletedProcess(argv,0,B.wire([dict(Name="qf-own",Labels={"wrong":"owner"})]),b"")
  with self.assertRaisesRegex(B.Refusal,"OWNER"):B.Docker(selected,wrong).remove_volume("qf-own","a"*32)

if __name__=="__main__":unittest.main()
