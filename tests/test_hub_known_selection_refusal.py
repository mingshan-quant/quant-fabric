"""Known pre-archive conflict only; real private files/SQLite, no live channel."""
from pathlib import Path
import json, subprocess, sys, unittest
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from producer import macos_backup_v1 as B
import test_hub_backup_in_existing_entry as Existing


class KnownSelectionRefusalTests(unittest.TestCase):
 def setUp(self):
  self.f=Existing.HubBackupTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
 def refused(self,*,stdout=b'',legacy=False):
  def refuse(argv,**kw):
   request=self.f.request(kw);self.assertEqual(request['action'],'prepare')
   folder=B.private_dir(self.f.root/'08_backups'/('.qf-transfer-'+request['run']));B.exclusive(folder/'backup.lock',b'')
   text=B.hub_helper_source(request)
   sites=[('<module>',' result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)'),
    ('hub_remote_archive','     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe)'),
    ('hub_capture',"  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')"),
    ('need',' if not ok: raise Refusal(code)')]
   frames=[dict(file='<stdin>',line=text[:text.index(line)].count('\n')+1,function=name)for name,line in sites]
   raw=B.wire(dict(stage='status_check_begin',elapsed_seconds=1))+B.wire(dict(code='HUB_SELECTION_CHANGED',error_class='Refusal',sqlite_error=None,frames=frames))
   return subprocess.CompletedProcess(argv,2,stdout=stdout,stderr=raw)
  with self.assertRaisesRegex(B.Refusal,'HUB_SELECTION_CHANGED'):B.hub_once(self.f.directory,self.f.config,refuse)
  hub=self.f.directory/'hub';state=B.decode((hub/'RUN_STATE.json').read_bytes())
  if legacy:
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
 def test_legacy_complete_prearchive_program_is_explicit_not_fabricated_stdout_zero(self):
  hub,state=self.refused(legacy=True);meta=B.decode((hub/'capture.stderr.json').read_bytes());self.assertNotIn('stdout_bytes',meta)
  classified=B.hub_source_refusal_retry(hub,state)
  self.assertEqual(classified['stdout_evidence'],'PINNED_LEGACY_PRE_ARCHIVE_PROGRAM');self.assertNotIn('stdout_bytes',classified)
  runner=self.f.remote_runner();answer=B.hub_once(self.f.directory,self.f.config,runner)
  self.assertEqual(answer['archive'],state['run_id']+'.tar.gz');self.assertTrue(runner.calls[0]['empty_capture_only'])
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
 def test_legacy_wrong_stack_archive_stage_or_program_identity_refuses(self):
  hub,state=self.refused(legacy=True);raw=(hub/'capture.stderr.raw').read_bytes();rows=[B.decode(x)for x in raw.splitlines()]
  for changed in [rows[:-1]+[dict(stage='archive_begin')]+rows[-1:],rows[:-1]+[dict(rows[-1],frames=[dict(function='hub_capture')])],rows[:-1]+[[]]+rows[-1:]]:
   body=b''.join(B.wire(v)for v in changed);(hub/'capture.stderr.raw').write_bytes(body)
   meta=B.decode((hub/'capture.stderr.json').read_bytes());meta.update(bytes=len(body),observed_bytes=len(body),sha256=B.sha(body),observed_sha256=B.sha(body));(hub/'capture.stderr.json').write_bytes(B.wire(meta))
   self.unknown_stays_local(hub)
  (hub/'capture.stderr.raw').write_bytes(raw);meta.update(bytes=len(raw),observed_bytes=len(raw),sha256=B.sha(raw),observed_sha256=B.sha(raw));(hub/'capture.stderr.json').write_bytes(B.wire(meta))
  original=B.hub_helper_source
  with patch.object(B,'hub_helper_source',side_effect=lambda request:original(request)+'\n# different Root program\n'):self.unknown_stays_local(hub)

if __name__=='__main__':unittest.main()
