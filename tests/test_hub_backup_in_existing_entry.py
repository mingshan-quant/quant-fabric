"""Real SQLite/WAL snapshots and cold readbacks; no Hub, credentials or orders."""
from pathlib import Path
import contextlib, io, json, os, sqlite3, subprocess, sys, tarfile, tempfile, unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import macos_backup_v1 as B


class HubBackupTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name).resolve()
  self.root=self.base/'hub';self.root.mkdir();(self.root/'08_backups').mkdir()
  self.ledger=self.base/'ledger.json';self.ledger.write_bytes(B.wire({'revision':486,'history':['preserve']}))
  self.run='live-synthetic';self.digest='a'*64
  self.paths=[self.root/p for p in ('14_ledgers/research_intake_v1/intake.sqlite3',
   '14_ledgers/research_live_consumer_v1/consumer.sqlite3','14_ledgers/research_consumer_v1/consumer.sqlite3',
   '09_configs/hermes/state.db','14_ledgers/research_live_consumer_v1/'+self.digest+'/state/trades.live.sqlite')]
  for p in self.paths:
   p.parent.mkdir(parents=True,exist_ok=True)
   with sqlite3.connect(p)as c:c.execute('CREATE TABLE retained(value TEXT)');c.execute('INSERT INTO retained VALUES(?)',('original',))
  with sqlite3.connect(self.paths[1])as c:
   c.execute('CREATE TABLE runs(run_id TEXT PRIMARY KEY,record BLOB)')
   c.execute('INSERT INTO runs VALUES(?,?)',(self.run,B.wire(dict(run_id=self.run,mode='LIVE',package_sha256=self.digest,credentials_file='/NEVER_READ'))))
  with sqlite3.connect(self.paths[3])as c:
   c.execute('CREATE VIRTUAL TABLE messages_search USING fts5(content)');c.execute('INSERT INTO messages_search VALUES(?)',('retained memory',))
  with sqlite3.connect(self.paths[-1])as c:
   for n in ('trades','orders'):c.execute('CREATE TABLE '+n+'(id INTEGER)');c.execute('INSERT INTO '+n+' VALUES(1)')
  home=self.root/'09_configs/hermes/memories';home.mkdir()
  (home/'MEMORY.md').write_text('retained long-term memory');(home/'USER.md').write_text('retained user memory')
  self.directory=self.base/'backups';self.directory.mkdir(mode=0o700)
  self.config=self.base/'ssh_config';self.config.write_text('synthetic only')
 def observe(self):return dict(run_id=self.run,engine='2026.10',phase='ON')
 def archive(self,observe=None):
  out=io.BytesIO();B.hub_capture(out,self.root,self.ledger,observe or self.observe);return out.getvalue()
 def runner(self,raw,code=0):
  def call(argv,**kw):
   self.assertEqual(argv[:3],['/usr/bin/ssh','-T','-F']);self.assertIn('StrictHostKeyChecking=yes',argv)
   self.assertIn('qf-hub-root',argv);self.assertNotIn('-tt',argv);compile(kw['input'].decode(),'<frozen-remote-helper>','exec')
   kw['stdout'].write(raw);return subprocess.CompletedProcess(argv,code,stderr=b'SYNTHETIC_CAPTURE_FAILURE'if code else b'')
  return call
 def rewrite(self,raw,change):
  with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz')as src:files={m.name:src.extractfile(m).read()for m in src}
  change(files);out=io.BytesIO()
  with tarfile.open(fileobj=out,mode='w:gz')as dst:
   for name,b in files.items():
    m=tarfile.TarInfo(name);m.size=len(b);dst.addfile(m,io.BytesIO(b))
  return out.getvalue()
 def test_archive_progress_counts_completed_writes_wait_and_original_failure(self):
  class Sink(io.BytesIO):
   short=False;failure=None
   def write(self,data):
    if self.failure:raise self.failure
    if not self.tell():B.time.sleep(.05)
    return super().write(data[:1]if self.short else data)
  sink=Sink();samples=[];payload=b'x'*(64*1048576)
  writer=B.BoundedWriter(sink,len(payload)+2,lambda size,wait:samples.append((size,wait)))
  cpu=B.time.process_time();self.assertEqual(writer.write(payload),len(payload));cpu=B.time.process_time()-cpu
  self.assertEqual(sink.getvalue(),payload);self.assertEqual(len(samples),1)
  self.assertEqual(samples[0][0],len(payload));self.assertGreater(samples[0][1]-cpu,.02)
  sink.short=True;self.assertEqual(writer.write(b'xy'),1)
  self.assertEqual(writer.total,len(payload)+1);self.assertEqual(sink.getvalue(),payload+b'x')
  before=(writer.total,writer.write_seconds,list(samples));sink.failure=OSError('original write failure')
  with self.assertRaises(OSError)as caught:writer.write(b'!')
  self.assertIs(caught.exception,sink.failure)
  self.assertEqual((writer.total,writer.write_seconds,samples),before)
 def test_committed_wal_and_real_fts_memory_survive_cold_readback(self):
  c=sqlite3.connect(self.paths[-1]);self.addCleanup(c.close);c.execute('PRAGMA journal_mode=WAL')
  c.execute('INSERT INTO retained VALUES(?)',('committed WAL value',));c.commit()
  before=self.paths[-1].read_bytes();proof=B.hub_restore(self.archive(),self.directory)
  self.assertEqual(proof['files']['live_trades.'+self.digest+'.sqlite3']['tables']['retained'],2)
  self.assertEqual(proof['files']['hermes.sqlite3']['tables']['messages_search'],1)
  self.assertEqual(proof['ledger_revision'],486);self.assertEqual(proof['run_id'],self.run)
  self.assertFalse(proof['global_atomic_snapshot']);self.assertTrue(proof['exchange_reconciliation_still_required'])
  self.assertEqual(self.paths[-1].read_bytes(),before)
 def test_missing_required_db_is_rejected_even_with_coherent_manifest(self):
  def remove(files):
   del files['hermes.sqlite3'];m=B.decode(files[B.HUB_MANIFEST]);del m['files']['hermes.sqlite3'];files[B.HUB_MANIFEST]=B.wire(m)
  with self.assertRaisesRegex(B.Refusal,'HUB_REQUIRED_DATABASES'):B.hub_restore(self.rewrite(self.archive(),remove),self.directory)
 def test_run_binding_rejects_wrong_live_namespace(self):
  with self.assertRaisesRegex(B.Refusal,'HUB_STATUS_UNKNOWN'):self.archive(lambda:{'phase':'ON'})
  with self.assertRaisesRegex(B.Refusal,'HUB_STATUS_UNKNOWN'):self.archive(lambda:{'phase':'UNKNOWN_OR_BLOCKED'})
  with sqlite3.connect(self.paths[1])as c:c.execute('UPDATE runs SET record=?',(B.wire(dict(run_id=self.run,mode='DRYRUN',package_sha256=self.digest)),))
  with self.assertRaisesRegex(B.Refusal,'HUB_RUN_BINDING'):self.archive()
 def test_changed_run_aborts_before_emitting_archive_or_touching_sources(self):
  values=iter([self.observe(),dict(run_id='different')]);out=io.BytesIO()
  with self.assertRaisesRegex(B.Refusal,'HUB_SELECTION_CHANGED'):B.hub_capture(out,self.root,self.ledger,lambda:next(values))
  self.assertEqual(out.getvalue(),b'');self.assertEqual(list((self.root/'08_backups').iterdir()),[])
 def advance_ledger_revision(self):
  original=self.ledger.read_bytes();value=B.decode(original)
  value.update(revision=value['revision']+1,history=value['history']+['legal concurrent append'])
  B.cas(self.ledger,B.wire(value),B.sha(original));return value['revision']
 def test_same_run_tail_status_can_append_ledger_without_changing_frozen_backup(self):
  original=self.ledger.read_bytes();calls=[]
  def observe():
   calls.append(True)
   if len(calls)==2:self.advance_ledger_revision()
   return self.observe()
  proof=B.hub_restore(self.archive(observe),self.directory)
  self.assertEqual(len(calls),2);self.assertEqual(B.decode(self.ledger.read_bytes())['revision'],487)
  self.assertEqual(proof['ledger_revision'],486)
  self.assertEqual(proof['files']['OPERATING_LEDGER.json']['sha256'],B.sha(original))
  self.assertEqual(proof['run_id'],self.run);self.assertFalse(proof['global_atomic_snapshot'])
 def test_same_run_ledger_append_during_sqlite_snapshot_keeps_original_revision(self):
  original=self.ledger.read_bytes();summary=B.hub_sql_summary;advanced=[]
  def summarize(path,deadline):
   result=summary(path,deadline)  # Real snapshot/integrity, then a real atomic ledger append.
   if path.name=='hermes.sqlite3'and not advanced:advanced.append(self.advance_ledger_revision())
   return result
  with patch.object(B,'hub_sql_summary',side_effect=summarize):raw=self.archive()
  proof=B.hub_restore(raw,self.directory)
  self.assertEqual(advanced,[487]);self.assertEqual(B.decode(self.ledger.read_bytes())['revision'],487)
  self.assertEqual(proof['ledger_revision'],486)
  self.assertEqual(proof['files']['OPERATING_LEDGER.json']['sha256'],B.sha(original))
  self.assertEqual(proof['run_id'],self.run);self.assertFalse(proof['global_atomic_snapshot'])
 def test_archive_escape_and_corruption_never_verify(self):
  raw=self.archive()
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'../escape':b'bad'})),self.directory)
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'live_trades.'+self.digest+'.sqlite3':b'not SQLite'})),self.directory)
  self.assertFalse((self.base/'escape').exists())
 def test_low_disk_and_stale_remote_snapshot_do_not_capture(self):
  with patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=B.LIMITS['data'],f_frsize=1)):
   with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_SPACE_LOW'):self.archive()
  (self.root/'08_backups/.qf-state-crashed').mkdir()
  with self.assertRaisesRegex(B.Refusal,'HUB_STALE_TEMP_INSPECT'):self.archive()
 def test_concurrent_wal_writer_commits_between_backup_steps_without_entering_snapshot(self):
  source=self.paths[3];real=sqlite3.connect;committed=[]
  with real(source)as c:
   c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE padding(value BLOB)')
   c.executemany('INSERT INTO padding VALUES(?)',[(b'x'*65536,)]*100)
  class Source:
   def __init__(self,c):self.c=c
   def execute(self,*a,**kw):return self.c.execute(*a,**kw)
   def close(self):self.c.close()
   def backup(self,dst,**kw):
    progress=kw['progress']
    def step(status,remaining,total):
     if remaining>0 and not committed:
      with real(source,timeout=.1)as writer:writer.execute('INSERT INTO retained VALUES(?)',('concurrent commit',))
      committed.append(True)
     return progress(status,remaining,total)
    kw['progress']=step;return self.c.backup(dst,**kw)
  def connect(*a,**kw):
   c=real(*a,**kw);return Source(c)if str(a[0])==source.as_uri()+'?mode=ro'else c
  with patch.object(B.sqlite3,'connect',side_effect=connect):proof=B.hub_restore(self.archive(),self.directory)
  self.assertEqual(committed,[True]);self.assertEqual(proof['files']['hermes.sqlite3']['tables']['retained'],1)
  with real(source)as c:self.assertEqual(c.execute('SELECT count(*) FROM retained').fetchone()[0],2)
 def test_regression_retains_old_and_rotation_keeps_old_trade_database_in_one_archive(self):
  one=B.hub_once(self.directory,self.config,self.runner(self.archive()));hub=self.directory/'hub';index=(hub/'LATEST_VERIFIED.json').read_bytes()
  self.ledger.write_bytes(B.wire({'revision':480}))
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.ledger.write_bytes(B.wire({'revision':487}));old=self.digest;self.digest='b'*64;self.run='live-next'
  p=self.root/'14_ledgers/research_live_consumer_v1'/self.digest/'state/trades.live.sqlite';p.parent.mkdir(parents=True)
  with sqlite3.connect(p)as c:
   c.execute('CREATE TABLE retained(value TEXT)')
   for n in ('trades','orders'):c.execute('CREATE TABLE '+n+'(id INTEGER)');c.execute('INSERT INTO '+n+' VALUES(1)')
  with sqlite3.connect(self.paths[1])as c:c.execute('INSERT INTO runs VALUES(?,?)',(self.run,B.wire(dict(run_id=self.run,mode='LIVE',package_sha256=self.digest))))
  two=B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertIn('live_trades.'+old+'.sqlite3',two['restore']['files']);self.assertIn('live_trades.'+self.digest+'.sqlite3',two['restore']['files'])
  self.assertFalse((hub/one['archive']).exists());index=(hub/'LATEST_VERIFIED.json').read_bytes()
  with sqlite3.connect(p)as c:c.execute('DELETE FROM trades')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  with sqlite3.connect(p)as c:c.execute('INSERT INTO trades VALUES(1)')
  with sqlite3.connect(self.paths[3])as c:c.execute('DROP TABLE retained')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
 def test_two_generations_replace_only_the_previous_verified_replica(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));two=B.hub_once(self.directory,self.config,self.runner(raw));hub=self.directory/'hub'
  self.assertEqual(two['state'],'VERIFIED');self.assertFalse((hub/one['archive']).exists());self.assertFalse((hub/one['receipt']).exists())
  self.assertEqual(B.decode((hub/'LATEST_VERIFIED.json').read_bytes())['archive'],two['archive'])
  self.assertEqual(len(list(hub.glob('*.tar.gz'))),1)
 def test_failed_read_keeps_previous_and_saves_the_actual_stderr(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));hub=self.directory/'hub';index=(hub/'LATEST_VERIFIED.json').read_bytes()
  with self.assertRaisesRegex(B.Refusal,'HUB_CAPTURE_FAILED'):B.hub_once(self.directory,self.config,self.runner(b'partial',2))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index);self.assertTrue((hub/one['archive']).is_file())
  self.assertEqual((hub/'capture.stderr.raw').read_bytes(),b'SYNTHETIC_CAPTURE_FAILURE')
  def timeout(*a,**kw):raise subprocess.TimeoutExpired(a[0],kw['timeout'],stderr=b'partial SSH diagnostic')
  with self.assertRaisesRegex(B.Refusal,'HUB_CAPTURE_TIMEOUT'):B.hub_once(self.directory,self.config,timeout)
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.assertEqual((hub/'capture.stderr.raw').read_bytes(),b'partial SSH diagnostic')
 def test_existing_cli_runs_sources_independently_and_inspect_is_local(self):
  args=['--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),'--hub-ssh-config',str(self.config)]
  for state in ('VERIFIED','WAIT_BUSY','WAIT_DEPENDENCY','FAILED','INSPECT_REQUIRED'):
   with self.subTest(state=state),patch.object(B,'notify_failure'),patch.object(B,'once',return_value={'state':state}),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
    self.assertEqual(B.main(['--once']+args),0 if state=='VERIFIED'else 2)
    hub.assert_called_once_with(self.directory,self.config)
    printed=json.loads(out.getvalue());self.assertEqual(printed['state'],state);self.assertEqual(printed['hub']['state'],'VERIFIED')
  with patch.object(B,'notify_failure'),patch.object(B,'once',side_effect=B.Refusal('MAC_SPACE_LOW')),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--once']+args),2);hub.assert_called_once_with(self.directory,self.config)
  self.assertEqual(json.loads(out.getvalue())['reason'],'MAC_SPACE_LOW')
  self.archive();B.hub_once(self.directory,self.config,self.runner(self.archive()))
  with patch.object(B,'inspect_backup',return_value={'state':'INSPECTED_NO_WRITE'}),patch.object(B,'hub_once')as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--inspect']+args),0);hub.assert_not_called()
  self.assertEqual(json.loads(out.getvalue())['hub']['RUN_STATE.json']['state'],'VERIFIED')
 def test_both_source_failures_keep_each_run_and_notify_before_next_capture(self):
  mini_run='a'*32;hub_run='b'*32;events=[];sent=[]
  def mini(*a,**kw):
   events.append('mini');B.phase_stderr(self.directory,mini_run,'capture',B.stderr_diagnostic(b'mini original',2))
   return dict(state='FAILED',reason='CAPTURE_FAILED',run_id=mini_run)
  def hub(*a):
   events.append('hub');folder=B.private_dir(self.directory/'hub')
   B.phase_stderr(folder,hub_run,'capture',B.stderr_diagnostic(b'hub original',2))
   error=B.Refusal('HUB_CAPTURE_FAILED');error.backup_run_id=hub_run;raise error
  def notify(*a,**kw):
   saved=B.decode((self.directory/'LAST_FAILURE.json').read_bytes());events.append('notify '+saved['source'])
   sent.append((saved,(self.directory/'LAST_FAILURE.stderr.raw').read_bytes()))
   number=len(sent);return subprocess.CompletedProcess([],0,B.wire(dict(id=number,html_url='https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-'+str(number))),b'')
  with patch.object(B,'once',side_effect=mini),patch.object(B,'hub_once',side_effect=hub),patch.object(B.subprocess,'run',side_effect=notify),contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--once','--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),'--hub-ssh-config',str(self.config),'--alert-gh','/existing/gh']),2)
  self.assertEqual(events,['mini','notify mini','hub','notify hub'])
  self.assertEqual([(x['source'],x['run_id'],raw)for x,raw in sent],[('mini',mini_run,b'mini original'),('hub',hub_run,b'hub original')])
  result=json.loads(out.getvalue());self.assertNotEqual(result['state'],'VERIFIED')
  for source,run,reason in [('mini',mini_run,'CAPTURE_FAILED'),('hub',hub_run,'HUB_CAPTURE_FAILED')]:
   self.assertEqual(result[source]['run_id'],run);self.assertEqual(result[source]['reason'],reason);self.assertEqual(result[source]['alarm_delivery'],'DELIVERED')
  self.assertEqual((self.directory/'capture.stderr.raw').read_bytes(),b'mini original')
  self.assertEqual((self.directory/'hub/capture.stderr.raw').read_bytes(),b'hub original')
 def test_unknown_publication_keeps_both_and_does_not_recapture(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));real=B.cas;hub=self.directory/'hub'
  def unknown(path,body,expected):
   result=real(path,body,expected)
   if Path(path)==hub/'LATEST_VERIFIED.json':raise OSError('after atomic pointer replacement')
   return result
  with patch.object(B,'cas',side_effect=unknown),self.assertRaises(OSError):B.hub_once(self.directory,self.config,self.runner(raw))
  self.assertTrue((hub/one['archive']).exists());self.assertEqual(len(list(hub.glob('*.tar.gz'))),2)
  with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.directory,self.config,self.runner(raw))

 def test_hub_failure_cli_reports_actual_alarm_receipt(self):
  args=['--once','--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),
        '--hub-ssh-config',str(self.config),'--alert-gh','/existing/gh']
  receipt=B.wire(dict(id=123,html_url='https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-123'))
  for delivered in (True,False):
   with self.subTest(delivered=delivered):
    failure=self.directory/'LAST_FAILURE.json'
    if failure.exists():failure.unlink()
    response=subprocess.CompletedProcess([],0 if delivered else 1,receipt if delivered else b'',b'')
    with patch.object(B,'once',return_value={'state':'VERIFIED'}),patch.object(B,'hub_once',side_effect=B.Refusal('HUB_CAPTURE_TIMEOUT')),patch.object(B.subprocess,'run',return_value=response)as send,contextlib.redirect_stdout(io.StringIO())as out:
     self.assertEqual(B.main(args),2)
    saved=B.decode(failure.read_bytes());printed=json.loads(out.getvalue())
    self.assertEqual(printed['reason'],'HUB_CAPTURE_TIMEOUT')
    self.assertEqual(printed['alarm_delivery'],saved['alarm_delivery'])
    self.assertEqual(printed['alarm_delivery'],'DELIVERED'if delivered else'UNKNOWN')
    self.assertEqual(send.call_count,1)
  with patch.object(B,'once',side_effect=B.Refusal('MAC_SPACE_LOW')),patch.object(B,'record_failure',side_effect=OSError('cannot persist')),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(args),2)
  hub.assert_called_once_with(self.directory,self.config)
  self.assertEqual(json.loads(out.getvalue())['alarm_delivery'],'UNKNOWN')


if __name__=='__main__':unittest.main()
