"""Offline capacity, generated helpers and original Hub refusal identities."""
from pathlib import Path
import contextlib
import gzip
import io
import sys
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_macos_backup_v1 import B, S, F, data_fixture


class CapacityBudget(unittest.TestCase):
 def setUp(self):
  temporary = tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
  self.root = Path(temporary.name).resolve()

 def test_rebuildable_observation_exclusion_runs_in_exported_helper_and_keeps_originals(self):
  source=self.root/'source';source.mkdir();runtime,_,_=data_fixture(source)
  cache=runtime/'state/native_operational.sqlite3'
  sidecar=runtime/'state/native_operational.sqlite3-journal'
  for target in(cache,sidecar):
   with target.open('wb')as stream:stream.truncate(B.MINI_LIMITS['file']+1)
  snapshot=runtime/'state/native_operational_snapshot.json';snapshot.write_bytes(b'{}\n')
  adjacent=runtime/'state/native_operational.sqlite3.keep';adjacent.write_bytes(b'original')
  namespace={};definition,_=B.helper_source('capture').rsplit('\ntry:\n',1)
  exec(compile(definition,'exported-observation-cache-helper','exec'),namespace)
  out=io.BytesIO()
  meta=namespace['capture_tree'](source,out,before_second=lambda:cache.write_bytes(b'changed-cache'))
  self.assertNotIn('runtime/state/native_operational.sqlite3',meta['files'])
  self.assertNotIn('runtime/state/native_operational.sqlite3-journal',meta['files'])
  self.assertIn('runtime/state/native_operational_snapshot.json',meta['files'])
  self.assertIn('runtime/state/native_operational.sqlite3.keep',meta['files'])
  self.assertIn(B.JOURNAL,meta['files'])
  dest=self.root/'restore';dest.mkdir()
  proof=B.restore_tree(out.getvalue(),dest,modules=(S,F))
  self.assertEqual(proof['state'],'RESTORE_VERIFIED')
  self.assertEqual((dest/'runtime/state/native_operational_snapshot.json').read_bytes(),b'{}\n')
  self.assertFalse((dest/'runtime/state/native_operational.sqlite3').exists())

 def test_old_archive_with_observation_cache_is_still_restored_exactly(self):
  source=self.root/'source';source.mkdir();runtime,_,_=data_fixture(source)
  (runtime/'state/native_operational.sqlite3').write_bytes(b'old-cache')
  out=io.BytesIO()
  with patch.object(B,'rebuildable_observation_file',return_value=False):
   B.capture_tree(source,out)
  dest=self.root/'restore';dest.mkdir()
  self.assertEqual(B.restore_tree(out.getvalue(),dest,modules=(S,F))['state'],'RESTORE_VERIFIED')
  self.assertEqual((dest/'runtime/state/native_operational.sqlite3').read_bytes(),b'old-cache')

 def test_nearby_observation_names_and_other_databases_keep_original_file_bound(self):
  source=self.root/'source';source.mkdir();runtime,_,_=data_fixture(source)
  for relative in('state/native_operational.sqlite3.keep','state/other.sqlite3',
                   'state/native_operational_snapshot.json','records/native_operational.sqlite3'):
   target=runtime/relative
   with target.open('wb')as stream:stream.truncate(B.MINI_LIMITS['file']+1)
   with self.subTest(relative=relative),self.assertRaisesRegex(B.Refusal,'REGULAR_BOUND'):
    B.capture_tree(source,io.BytesIO())
   target.unlink()

 def test_local_capacity_changes_without_widening_remote_hub_budget(self):
  self.assertEqual(B.MINI_LIMITS, dict(file=16_000_000, manifest=224_000_000,
   data=32_000_000_000, files=680_000, gzip=35_000_000_000, archive=18_000_000_000))
  self.assertEqual(B.HUB_LIMITS, dict(file=16_000_000, manifest=128_000_000,
   data=8_000_000_000, files=500_000, gzip=10_000_000_000, archive=7_000_000_000))
  self.assertEqual(B.LIMITS, dict(B.HUB_LIMITS, data=18_000_000_000,
   gzip=20_000_000_000, archive=18_000_000_000))

 def test_guest_archive_compresses_after_releasing_the_research_fence(self):
  source=self.root/'source';source.mkdir();runtime,_,cursor=data_fixture(source,sharded=True)
  current=io.BytesIO();B.capture_consistent(source,current)
  stage=self.root/'guest-stage';stage.mkdir();archive=stage/'archive.tar.gz'
  original_gzip=gzip.GzipFile;observed=[]

  def observe_compression(*args,**kwargs):
   with S.snapshot_writes(runtime,wait=False):
    observed.append(True)
   return original_gzip(*args,**kwargs)

  capacity=sum(B.MINI_LIMITS[name] for name in ('archive','data','manifest','gzip'))
  with patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=capacity,f_frsize=1)), \
       patch.object(B.gzip,'GzipFile',side_effect=observe_compression):
   pin=B.capture_guest_archive(source,archive)
  self.assertEqual(observed,[True])
  self.assertEqual(list(stage.iterdir()),[archive])
  self.assertEqual(gzip.decompress(archive.read_bytes()),gzip.decompress(current.getvalue()))
  with archive.open('rb') as stream:
   dest=self.root/'restored';dest.mkdir()
   restored=B.restore_tree(stream,dest,modules=(S,F))
  self.assertEqual((restored['state'],restored['cursor']),('RESTORE_VERIFIED',cursor))
  self.assertEqual(pin,B.guest_archive_pin(archive))

 def test_guest_archive_without_staging_capacity_uses_the_original_stream(self):
  source=self.root/'source';source.mkdir();data_fixture(source)
  stage=self.root/'guest-stage';stage.mkdir();archive=stage/'archive.tar.gz'
  reserve=sum(B.MINI_LIMITS[name] for name in ('archive','data','manifest'))
  with patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=reserve,f_frsize=1)), \
       patch.object(B.tempfile,'TemporaryFile',side_effect=AssertionError('unexpected staging')):
   pin=B.capture_guest_archive(source,archive)
  self.assertEqual(pin,B.guest_archive_pin(archive))
  self.assertEqual(B.validate_archive(archive.read_bytes())['schema'],B.SCHEMA)

 def test_staging_rejects_an_oversized_compressed_archive_and_cleans_the_spool(self):
  source=self.root/'source';source.mkdir();data_fixture(source)
  stage=self.root/'guest-stage';stage.mkdir();archive=stage/'archive.tar.gz'
  limits=dict(B.MINI_LIMITS,archive=64)
  capacity=sum(limits[name] for name in ('archive','data','manifest','gzip'))
  with patch.object(B,'MINI_LIMITS',limits), \
       patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=capacity,f_frsize=1)), \
       self.assertRaisesRegex(B.Refusal,'COMPRESSED_BOUND'):
   B.capture_guest_archive(source,archive)
  self.assertEqual(list(stage.iterdir()),[archive])

 def test_generated_capture_and_restore_cross_scaled_old_data_bound(self):
  source=self.root/'source';source.mkdir();runtime,_,cursor=data_fixture(source)
  (runtime/'freeze/payload.json').write_bytes(b'x'*8192)
  total=sum(p.stat().st_size for p in source.rglob('*')if p.is_file())
  old=total-1;limits=dict(B.MINI_LIMITS, data=old, archive=1048576, gzip=2097152,
                        manifest=131072)
  with patch.object(B,'MINI_LIMITS',limits):
   namespace={};definition,body=B.helper_source('capture').rsplit('\ntry:\n',1)
   exec(compile(definition,'capacity-refusal-definitions','exec'),namespace)
   namespace['Path']=lambda value:source if str(value)=='/backup'else Path(value)
   namespace['core_modules']=lambda:(S,F)
   stderr=io.StringIO();output=io.BytesIO();text=io.TextIOWrapper(output)
   with contextlib.redirect_stdout(text),contextlib.redirect_stderr(stderr),self.assertRaises(SystemExit)as stopped:
    exec(compile('try:\n'+body,'capacity-refusal-body','exec'),namespace)
   text.detach();lines=stderr.getvalue().splitlines()
   self.assertEqual((stopped.exception.code,lines[-1]),(2,'DATA_BOUND'))
   diagnostic=B.decode(lines[0].encode())
   self.assertEqual(set(diagnostic),{'namespace','trigger_total','trigger_count','limits'})
   self.assertGreater(diagnostic['trigger_total'],old)
  limits['data']=old*12//8
  dest=self.root/'restored';dest.mkdir();raw=b''
  with patch.object(B,'MINI_LIMITS',limits):
   for action in ('capture','restore'):
    namespace={};definition,body=B.helper_source(action).rsplit('\ntry:\n',1)
    exec(compile(definition,'capacity-helper-definitions','exec'),namespace)
    self.assertEqual(namespace['LIMITS'],limits)
    namespace['Path']=lambda value:source if str(value)=='/backup'else dest if str(value)=='/restore'else Path(value)
    namespace['core_modules']=lambda:(S,F)
    output=io.BytesIO();text=io.TextIOWrapper(output,encoding='utf-8')
    with patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO(raw))),contextlib.redirect_stdout(text):
     exec(compile('try:\n'+body,'capacity-helper-body','exec'),namespace)
    text.flush();value=output.getvalue();text.detach()
    if action=='capture':raw=value;meta=B.validate_archive(raw)
    else:proof=B.decode(value)
  self.assertGreater(meta['logical_bytes'],old)
  self.assertEqual((proof['state'],proof['logical_bytes'],proof['cursor']),
                   ('RESTORE_VERIFIED',meta['logical_bytes'],cursor))
  self.assertEqual((dest/'runtime/freeze/payload.json').read_bytes(),b'x'*8192)

 def test_restore_logical_and_file_limits_refuse_before_extracting(self):
  source=self.root/'source';source.mkdir();data_fixture(source)
  archive=io.BytesIO();meta=B.capture_tree(source,archive)
  dest=self.root/'restore';dest.mkdir()
  for field,maximum,code in [('data',meta['logical_bytes']-1,'ARCHIVE_LOGICAL_BOUND'),
                             ('files',len(meta['files'])-1,'ARCHIVE_EXACT_SET')]:
   with self.subTest(field=field),self.assertRaisesRegex(B.Refusal,code):
    B.restore_tree(archive.getvalue(),dest,dict(B.MINI_LIMITS,**{field:maximum}),(S,F))
   self.assertEqual(list(dest.iterdir()),[])
  with tempfile.TemporaryFile(dir=self.root)as oversized:
   oversized.truncate(B.MINI_LIMITS['archive']+1)
   with self.assertRaisesRegex(B.Refusal,'COMPRESSED_BOUND'):
    B.restore_tree(oversized,dest,modules=(S,F))
   self.assertEqual(list(dest.iterdir()),[])
  proof=B.restore_tree(archive.getvalue(),dest,dict(B.MINI_LIMITS,
   data=meta['logical_bytes'],files=len(meta['files'])),(S,F))
  self.assertEqual(proof['state'],'RESTORE_VERIFIED')

 def test_original_file_gzip_archive_and_file_count_limits_still_refuse(self):
  source=self.root/'source';source.mkdir();data_fixture(source)
  target=source/'runtime/freeze/ordinary.json';target.write_bytes(b'x'*4097)
  with self.assertRaisesRegex(B.Refusal,'REGULAR_BOUND'):
   B.capture_tree(source,io.BytesIO(),dict(B.MINI_LIMITS,file=4096))
  out=io.BytesIO();B.capture_tree(source,out)
  for changes,code in (({'gzip':1},'GZIP_BOUND'),({'archive':1},'COMPRESSED_BOUND')):
   with self.subTest(changes=changes),self.assertRaisesRegex(B.Refusal,code):
    B.validate_archive(out.getvalue(),dict(B.MINI_LIMITS,**changes))
  with self.assertRaisesRegex(B.Refusal,'DATA_BOUND'):
   B.capture_tree(source,io.BytesIO(),dict(B.MINI_LIMITS,files=1))

 def diagnostic(self,call,total,count,namespace,limits):
  with self.assertRaisesRegex(B.Refusal,'DATA_BOUND')as error:call()
  self.assertEqual(error.exception.diagnostic,dict(namespace=namespace,
   trigger_total=total,trigger_count=count,limits={k:limits[k]for k in('data','files')}))

 def test_runtime_and_paper_diagnostics_are_bounded_metadata(self):
  source=self.root/'source';(source/'runtime/freeze').mkdir(parents=True)
  (source/'runtime/freeze/private-name.json').write_bytes(b'not-returned')
  limits=dict(B.MINI_LIMITS,data=1)
  self.diagnostic(lambda:B.file_snapshot(source,limits),12,1,'runtime/freeze',limits)
  papers=self.root/'papers';papers.mkdir();model=papers/'model';model.write_bytes(b'not-returned')
  name='papers/freqai/user_data/models/model';inventory=({name:model},{},{name:B.ident(model.lstat())},set())
  meta=dict(files={},directories={},logical_bytes=0)
  with patch.object(B,'paper_inventory',return_value=inventory),tarfile.open(fileobj=io.BytesIO(),mode='w')as archive:
   self.diagnostic(lambda:B.capture_papers(archive,papers,'fixture',meta,limits),
                   12,1,'papers/freqai',limits)
  limits=dict(B.MINI_LIMITS,data=20)
  def paper(*args,**kwargs):args[3]['logical_bytes']=12
  with patch.object(B,'capture_papers',side_effect=paper):
   self.diagnostic(lambda:B.capture_tree(source,io.BytesIO(),limits,paper_root=papers,paper_volume='fixture'),
                   24,1,'runtime+papers',limits)

 def test_hub_prepare_read_cleanup_ignore_mini_only_capacity_changes(self):
  expected=dict(schema=1,run_id='0'*32,bytes=123,sha256='a'*64)
  cases=[dict(run='0'*32,action='prepare'),
   dict(run='0'*32,action='read',expected=expected,offset=0,prefix=B.sha(b'')),
   dict(run='0'*32,action='cleanup',expected=expected)]
  for request in cases:
   with self.subTest(action=request['action']):
    text=B.hub_helper_source(request)
    old=dict(B.HUB_LIMITS,data=12000000000,gzip=16000000000,archive=10000000000)
    with patch.object(B,'MINI_LIMITS',old):self.assertEqual(B.hub_helper_source(request),text)
    definitions=text.split('\nREQUEST=',1)[0];namespace={}
    exec(compile(definitions,'readonly-helper-definitions','exec'),namespace)
    self.assertEqual(namespace['LIMITS'],B.HUB_LIMITS)

 def test_original_prearchive_refusal_reconnects_and_unknown_still_refuses(self):
  run='b'*32;text=B.hub_helper_source(dict(run=run,action='prepare'))
  sites=[('<module>',' result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)'),
   ('hub_remote_archive','     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe)'),
   ('hub_capture',"  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')"),
   ('need',' if not ok: raise Refusal(code, diagnostic=diagnostic)')]
  frames=[dict(file='<stdin>',line=text[:text.index(line)].count('\n')+1,function=name)for name,line in sites]
  raw=B.wire(dict(stage='status_check_begin'))+B.wire(dict(code='HUB_SELECTION_CHANGED',error_class='Refusal',frames=frames))
  prior=dict(run_id=run,state='INSPECT_REQUIRED',transfer_schema=1,reason='HUB_SELECTION_CHANGED')
  B.phase_stderr(self.root,prior['run_id'],'capture',B.stderr_diagnostic(raw,2))
  # A new helper without its original stdout/source evidence is not the old
  # r433 program. Keep refusing that legacy-only interpretation.
  self.assertIsNone(B.hub_source_refusal_retry(self.root,prior))
  meta=B.decode((self.root/'capture.stderr.json').read_bytes())
  meta.update(stdout_bytes=0,helper_sha256=B.sha(text.encode()),
              request=dict(run=run,action='prepare'))
  (self.root/'capture.stderr.json').write_bytes(B.wire(meta))
  proof=B.hub_source_refusal_retry(self.root,prior)
  self.assertEqual(proof['helper_sha256'],B.sha(text.encode()))
  self.assertEqual(proof['diagnostic_sha256'],B.sha(raw))
  meta=B.decode((self.root/'capture.stderr.json').read_bytes());meta['partial']=True
  (self.root/'capture.stderr.json').write_bytes(B.wire(meta))
  self.assertIsNone(B.hub_source_refusal_retry(self.root,prior))


if __name__=='__main__':unittest.main(verbosity=2)
