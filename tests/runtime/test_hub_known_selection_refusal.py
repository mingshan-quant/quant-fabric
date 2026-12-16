"""Known pre-archive conflict only; real private files/SQLite, no live channel."""
from pathlib import Path
import ast, contextlib, io, json, sqlite3, subprocess, sys, unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from qf.runtime.mini import backup_v1 as B
import test_hub_backup_in_existing_entry as Existing


class KnownSelectionRefusalTests(unittest.TestCase):
 def setUp(self):
  self.f=Existing.HubBackupTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
 def refused(self,*,stdout=b'',without_source_proof=False):
  def refuse(argv,**kw):
   request=self.f.request(kw);self.assertEqual(request['action'],'prepare')
   folder=B.private_dir(self.f.root/'08_backups'/('.qf-transfer-'+request['run']));B.exclusive(folder/'backup.lock',b'')
   text=B.hub_helper_source(request)
   sites=[('<module>',' result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)'),
    ('hub_remote_archive','     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe)'),
    ('hub_capture',"  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')"),
    ('need',' if not ok: raise Refusal(code, diagnostic=diagnostic)')]
   frames=[dict(file='<stdin>',line=text[:text.index(line)].count('\n')+1,function=name)for name,line in sites]
   raw=B.wire(dict(stage='status_check_begin',elapsed_seconds=1))+B.wire(dict(code='HUB_SELECTION_CHANGED',error_class='Refusal',sqlite_error=None,frames=frames))
   return subprocess.CompletedProcess(argv,2,stdout=stdout,stderr=raw)
  with self.assertRaisesRegex(B.Refusal,'HUB_SELECTION_CHANGED'):B.hub_once(self.f.directory,self.f.config,refuse)
  hub=self.f.directory/'hub';state=B.decode((hub/'RUN_STATE.json').read_bytes())
  if without_source_proof:
   meta=B.decode((hub/'capture.stderr.json').read_bytes())
   for key in ('stdout_bytes','helper_sha256','request'):meta.pop(key,None)
   B.cas(hub/'capture.stderr.json',B.wire(meta),B.sha((hub/'capture.stderr.json').read_bytes()))
  return hub,state
 def unknown_stays_local(self,hub):
  before=(hub/'RUN_STATE.json').read_bytes()
  with patch.object(B,'hub_remote_call',side_effect=AssertionError('unknown must not contact Root')):
   with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.f.directory,self.f.config)
  self.assertEqual((hub/'RUN_STATE.json').read_bytes(),before)
 def test_complete_new_receipt_reuses_same_run_and_preserves_original_proof(self):
  hub,state=self.refused();meta=B.decode((hub/'capture.stderr.json').read_bytes())
  self.assertEqual(meta['stdout_bytes'],0);self.assertEqual(meta['request'],dict(run=state['run_id'],action='prepare'))
  raw=(hub/'capture.stderr.raw').read_bytes();runner=self.f.remote_runner();answer=B.hub_once(self.f.directory,self.f.config,runner)
  self.assertEqual(runner.calls[0],dict(run=state['run_id'],action='prepare',empty_capture_only=True))
  self.assertEqual(answer['archive'],state['run_id']+'.tar.gz')
  proof=B.decode((hub/'RUN_STATE.json').read_bytes())['source_refusal_retry_of']
  self.assertEqual(proof['reason'],'HUB_SELECTION_CHANGED');self.assertEqual(proof['diagnostic_sha256'],B.sha(raw))
 def test_current_program_cannot_retry_without_original_source_proof(self):
  hub,state=self.refused(without_source_proof=True)
  meta=B.decode((hub/'capture.stderr.json').read_bytes())
  self.assertFalse({'stdout_bytes','helper_sha256','request'} & meta.keys())
  self.assertIsNone(B.hub_source_refusal_retry(hub,state))
  self.unknown_stays_local(hub)
 def test_partial_stdout_is_recorded_and_never_recaptured(self):
  hub,state=self.refused(stdout=b'{"schema":1')
  self.assertEqual(B.decode((hub/'capture.stderr.json').read_bytes())['stdout_bytes'],11)
  self.unknown_stays_local(hub)
 def test_incomplete_wrong_run_helper_and_other_unknown_receipts_refuse(self):
  hub,state=self.refused();original=B.decode((hub/'capture.stderr.json').read_bytes())
  edits=[dict(partial=True),dict(truncated=True),dict(returncode=None),dict(run_id='e'*32),dict(sha256='0'*64),
   dict(stdout_bytes=None),dict(stdout_bytes=True),dict(helper_sha256='0'*64),dict(request=dict(run='e'*32,action='prepare'))]
  for edit in edits:
   with self.subTest(edit=edit):
    B.cas(hub/'capture.stderr.json',B.wire(dict(original,**edit)),B.sha((hub/'capture.stderr.json').read_bytes()));self.unknown_stays_local(hub)
  B.cas(hub/'capture.stderr.json',B.wire(original),B.sha((hub/'capture.stderr.json').read_bytes()))
  incomplete=dict(original);incomplete.pop('helper_sha256');B.cas(hub/'capture.stderr.json',B.wire(incomplete),B.sha((hub/'capture.stderr.json').read_bytes()));self.unknown_stays_local(hub)
  B.cas(hub/'capture.stderr.json',B.wire(original),B.sha((hub/'capture.stderr.json').read_bytes()))
  current=(hub/'RUN_STATE.json').read_bytes();B.cas(hub/'RUN_STATE.json',B.wire(dict(state,reason='HUB_SOURCE_REGRESSED_INSPECT')),B.sha(current));self.unknown_stays_local(hub)
 def test_local_archive_partial_or_receipt_are_not_replaced(self):
  hub,state=self.refused()
  for suffix in ('.tar.gz','.partial','.verified.json'):
   p=hub/(state['run_id']+suffix);p.write_bytes(b'unknown original')
   self.unknown_stays_local(hub);self.assertEqual(p.read_bytes(),b'unknown original');p.unlink()
 def test_remote_archive_descriptor_or_partial_still_refuses(self):
  for name,code in [('archive.tar.gz','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.json','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.partial','HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT')]:
   with self.subTest(name=name):
    f=KnownSelectionRefusalTests();f.setUp()
    try:
     hub,state=f.refused();p=f.f.root/'08_backups'/('.qf-transfer-'+state['run_id'])/name;p.write_bytes(b'unknown remote original')
     with self.assertRaisesRegex(B.Refusal,code):B.hub_once(f.f.directory,f.f.config,f.f.remote_runner())
     self.assertEqual(p.read_bytes(),b'unknown remote original')
    finally:f.doCleanups()
 def test_current_receipt_with_altered_refusal_evidence_stays_local(self):
  hub,state=self.refused()
  self.assertIsNotNone(B.hub_source_refusal_retry(hub,state))
  raw=(hub/'capture.stderr.raw').read_bytes()
  rows=[B.decode(x)for x in raw.splitlines()]
  for changed in [rows[:-1]+[dict(stage='archive_begin')]+rows[-1:],rows[:-1]+[dict(rows[-1],frames=[dict(function='hub_capture')])],rows[:-1]+[[]]+rows[-1:]]:
   body=b''.join(B.wire(v)for v in changed);(hub/'capture.stderr.raw').write_bytes(body)
   meta=B.decode((hub/'capture.stderr.json').read_bytes());meta.update(bytes=len(body),observed_bytes=len(body),sha256=B.sha(body),observed_sha256=B.sha(body));(hub/'capture.stderr.json').write_bytes(B.wire(meta))
   self.unknown_stays_local(hub)
  (hub/'capture.stderr.raw').write_bytes(raw);meta.update(bytes=len(raw),observed_bytes=len(raw),sha256=B.sha(raw),observed_sha256=B.sha(raw));(hub/'capture.stderr.json').write_bytes(B.wire(meta))
  original=B.hub_helper_source
  with patch.object(B,'hub_helper_source',side_effect=lambda request:original(request)+'\n# different Root program\n'):self.unknown_stays_local(hub)

class GeneratedSelectionRefusalTests(unittest.TestCase):
 """Use actual helper tracebacks, including bounded verbose diagnostics."""
 def setUp(self):
  self.f=Existing.HubBackupTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
  # These small fixtures test recovery, not deployment free-space reserves.
  reserve=patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=100_000_000_000,f_frsize=1))
  reserve.start();self.addCleanup(reserve.stop)
  self.changed=False;self.calls=[]
 def runner(self,argv,**kw):
  # Compile the original helper with unchanged source lines. Inject only the
  # private fixture paths/status; no SSH, qf-live, key or live state is used.
  text=kw['input'].decode();split=text.index('\nREQUEST=')+1;ns={}
  exec(compile(text[:split],'<stdin>','exec'),ns)
  values=iter([self.f.run,'live-changed']if self.changed else[self.f.run,self.f.run])
  ns['hub_remote_archive'].__kwdefaults__.update(root=self.f.root,ledger=self.f.ledger,
   observe=lambda:dict(run_id=next(values),engine='2026.10',phase='ON'))
  out=io.BytesIO()if kw['stdout']==subprocess.PIPE else kw['stdout'];err=io.StringIO()
  class Stdout:
   buffer=out
   def flush(self):self.buffer.flush()
  code=0
  with contextlib.redirect_stdout(Stdout()),contextlib.redirect_stderr(err):
   try:exec(compile('\n'*text[:split].count('\n')+text[split:],'<stdin>','exec'),ns)
   except SystemExit as error:code=error.code
  self.calls.append(ns['REQUEST'])
  return subprocess.CompletedProcess(argv,code,out.getvalue()if kw['stdout']==subprocess.PIPE else None,err.getvalue().encode())
 def refused(self,verbose=False,terminal=True):
  if verbose:
   with sqlite3.connect(self.f.paths[1])as c:
    for i in range(100):
     digest=f'{i:064x}';run=f'live-history-{i}'
     path=self.f.root/'14_ledgers/research_live_consumer_v1'/digest/'state/trades.live.sqlite';path.parent.mkdir(parents=True)
     with sqlite3.connect(path)as history:
      history.execute('CREATE TABLE trades(id INTEGER)');history.execute('CREATE TABLE orders(id INTEGER)')
     c.execute('INSERT INTO runs VALUES(?,?)',(run,B.wire(dict(run_id=run,mode='LIVE',package_sha256=digest))))
  self.assertEqual(B.hub_once(self.f.directory,self.f.config,self.runner)['state'],'VERIFIED')
  self.hub=self.f.directory/'hub';self.previous=(self.hub/'LATEST_VERIFIED.json').read_bytes()
  self.changed=True
  with self.assertRaisesRegex(B.Refusal,'HUB_SELECTION_CHANGED'):B.hub_once(self.f.directory,self.f.config,self.runner)
  self.changed=False
  state=B.decode((self.hub/'RUN_STATE.json').read_bytes());meta=B.decode((self.hub/'capture.stderr.json').read_bytes())
  self.assertEqual(meta['stdout_bytes'],0);self.assertEqual(meta['truncated'],verbose)
  self.assertEqual((self.hub/'LATEST_VERIFIED.json').read_bytes(),self.previous)
  if not terminal:
   meta.pop('terminal_refusal');(self.hub/'capture.stderr.json').write_bytes(B.wire(meta))
  return state,meta
 def assert_unknown(self,meta):
  (self.hub/'capture.stderr.json').write_bytes(B.wire(meta));before=len(self.calls)
  with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.f.directory,self.f.config,self.runner)
  self.assertEqual(len(self.calls),before);self.assertEqual((self.hub/'LATEST_VERIFIED.json').read_bytes(),self.previous)
 def assert_recovered(self,state):
  before=len(self.calls);answer=B.hub_once(self.f.directory,self.f.config,self.runner)
  self.assertEqual(self.calls[before],dict(run=state['run_id'],action='prepare',empty_capture_only=True))
  self.assertEqual(answer['state'],'VERIFIED');self.assertEqual(answer['archive'],state['run_id']+'.tar.gz')
 def test_generated_complete_selection_refusal_recovers_same_run(self):
  state,_=self.refused();self.assert_recovered(state)
 def test_generated_truncated_selection_refusal_recovers_same_run(self):
  state,meta=self.refused(verbose=True)
  self.assertGreater(meta['observed_bytes'],65536);self.assertIn('terminal_refusal',meta);self.assert_recovered(state)
 def test_generated_truncated_without_terminal_needs_all_pinned_evidence(self):
  state,meta=self.refused(verbose=True,terminal=False)
  incomplete=dict(meta);incomplete.pop('helper_sha256');self.assert_unknown(incomplete)
  self.assert_unknown(dict(meta,stdout_bytes=None));self.assert_unknown(dict(meta,helper_sha256='0'*64))
  (self.hub/'capture.stderr.json').write_bytes(B.wire(meta));self.assert_recovered(state)
 def test_generated_complete_tampered_identity_output_or_partial_remains_unknown(self):
  state,meta=self.refused()
  for edit in (dict(stdout_bytes=1),dict(helper_sha256='0'*64),dict(run_id='e'*32),dict(partial=True),
               dict(request=dict(run='e'*32,action='prepare'))):
   with self.subTest(edit=edit):self.assert_unknown(dict(meta,**edit))
  (self.hub/'capture.stderr.json').write_bytes(B.wire(meta))
  partial=self.hub/(state['run_id']+'.partial');partial.write_bytes(b'unknown original')
  self.assert_unknown(meta);self.assertEqual(partial.read_bytes(),b'unknown original')
 def test_generated_truncated_terminal_corruption_remains_unknown(self):
  _,meta=self.refused(verbose=True);terminal=dict(meta['terminal_refusal'],sha256='0'*64)
  self.assert_unknown(dict(meta,terminal_refusal=terminal))
 def test_generated_known_refusal_never_replaces_remote_partial(self):
  state,_=self.refused();remote=self.f.root/'08_backups'/('.qf-transfer-'+state['run_id'])/'archive.partial'
  remote.write_bytes(b'unknown remote original')
  with self.assertRaisesRegex(B.Refusal,'HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT'):B.hub_once(self.f.directory,self.f.config,self.runner)
  self.assertEqual(remote.read_bytes(),b'unknown remote original');self.assertEqual((self.hub/'LATEST_VERIFIED.json').read_bytes(),self.previous)
 def test_pinned_generated_program_has_one_selection_throw_before_archive_output(self):
  text=B.hub_helper_source(dict(run='0'*32,action='prepare'));tree=ast.parse(text)
  self.assertEqual(B.sha(text.encode()),'2f82437ad6f647b92303b30dea0ca7e5c5e4a74d999ba254c1aad412f7a46642')
  throws=[n for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='need'
   and len(n.args)>1 and isinstance(n.args[1],ast.Constant)and n.args[1].value=='HUB_SELECTION_CHANGED']
  self.assertEqual(len(throws),1)
  capture=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='hub_capture')
  self.assertIn(throws[0],list(ast.walk(capture)))
  writers=[n for n in ast.walk(capture)if isinstance(n,ast.Call)and
   (isinstance(n.func,ast.Name)and n.func.id=='BoundedWriter' or isinstance(n.func,ast.Attribute)and n.func.attr=='GzipFile')]
  self.assertTrue(writers);self.assertTrue(all(throws[0].lineno<n.lineno for n in writers))
  self.assertLess(throws[0].lineno,text[:text.index("stage('archive_begin')")].count('\n')+1)


if __name__=='__main__':unittest.main()
