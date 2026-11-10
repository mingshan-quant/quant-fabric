"""Real SQLite/WAL snapshots and cold readbacks; no Hub, credentials or orders."""
from pathlib import Path
import contextlib, io, json, os, sqlite3, subprocess, sys, tarfile, tempfile, unittest
from unittest.mock import patch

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
 def test_committed_wal_and_real_fts_memory_survive_cold_readback(self):
  c=sqlite3.connect(self.paths[-1]);self.addCleanup(c.close);c.execute('PRAGMA journal_mode=WAL')
  c.execute('INSERT INTO retained VALUES(?)',('committed WAL value',));c.commit()
  before=self.paths[-1].read_bytes();proof=B.hub_restore(self.archive(),self.directory)
  self.assertEqual(proof['files']['live_trades.sqlite3']['tables']['retained'],2)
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
 def test_archive_escape_and_corruption_never_verify(self):
  raw=self.archive()
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'../escape':b'bad'})),self.directory)
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'live_trades.sqlite3':b'not SQLite'})),self.directory)
  self.assertFalse((self.base/'escape').exists())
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
 def test_existing_cli_runs_hub_only_after_verified_mini_and_inspect_is_local(self):
  args=['--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),'--hub-ssh-config',str(self.config)]
  with patch.object(B,'notify_failure'),patch.object(B,'once',return_value={'state':'VERIFIED'}),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO()):
   self.assertEqual(B.main(['--once']+args),0);hub.assert_called_once_with(self.directory,self.config)
  with patch.object(B,'notify_failure'),patch.object(B,'once',return_value={'state':'WAIT_BUSY'}),patch.object(B,'hub_once')as hub,contextlib.redirect_stdout(io.StringIO()):
   self.assertEqual(B.main(['--once']+args),2);hub.assert_not_called()
  self.archive();B.hub_once(self.directory,self.config,self.runner(self.archive()))
  with patch.object(B,'inspect_backup',return_value={'state':'INSPECTED_NO_WRITE'}),patch.object(B,'hub_once')as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--inspect']+args),0);hub.assert_not_called()
  self.assertEqual(json.loads(out.getvalue())['hub']['RUN_STATE.json']['state'],'VERIFIED')
 def test_unknown_publication_keeps_both_and_does_not_recapture(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));real=B.cas;hub=self.directory/'hub'
  def unknown(path,body,expected):
   result=real(path,body,expected)
   if Path(path)==hub/'LATEST_VERIFIED.json':raise OSError('after atomic pointer replacement')
   return result
  with patch.object(B,'cas',side_effect=unknown),self.assertRaises(OSError):B.hub_once(self.directory,self.config,self.runner(raw))
  self.assertTrue((hub/one['archive']).exists());self.assertEqual(len(list(hub.glob('*.tar.gz'))),2)
  with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.directory,self.config,self.runner(raw))


if __name__=='__main__':unittest.main()
