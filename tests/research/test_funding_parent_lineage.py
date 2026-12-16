"""Synthetic archive parents; no original REST authority or live publication."""
import json,time,unittest
from pathlib import Path
from tests.test_typed_funding_events import TypedFunding
import input_versions as I
import supply_core as S
from qf.research import research_funding_clock as F

class FundingParentLineage(unittest.TestCase):
 def setUp(self):
  self.f=TypedFunding('test_aligned_single_regular_does_not_require_raw_replay');self.f.setUp();self.addCleanup(self.f.doCleanups)
  f=self.f;f.plan['identity']['funding_time_contract']='EXACT_MS_V1'
  self.outside=f.event(f.left-3600000,rate='0.010000000000000001',mark='100.000000000000001')
  self.inside=f.event(f.left+10,rate='0.010000000000000002',mark='100.000000000000002')
  page=S.canonical([self.outside,self.inside]);pd={'path':'archive/original.json','bytes':len(page),'sha256':S.digest(page)}
  index=S.canonical({'BTCUSDT':[{'path':'historical/original.json','bytes':len(page),'sha256':S.digest(page)}]})
  idesc={'path':'archive/index.json','bytes':len(index),'sha256':S.digest(index)}
  f.plan['identity']['funding_archive_index_sha256']=idesc['sha256']
  for pin,raw in ((pd,page),(idesc,index)):
   p=f.stage/pin['path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
  self.parent={'index':idesc,'page':pd,'start_ms':f.left,'end_ms':f.right}
 def capture(self,selected=None,parent=None):
  f=self.f;response=S.canonical([self.inside] if selected is None else selected)
  funding=I.complete_public_funding(f.root,f.plan,deadline=time.monotonic()+30,read=lambda _:response,
      archive_parents={f.name:self.parent if parent is None else parent})
  return funding
 def test_original_capture_parent_roundtrip_and_changed_parent_rejected(self):
  f=self.f;funding=self.capture();source=funding[f.name]
  raw=f.stage/'raw/futures'/f.name;raw.parent.mkdir(parents=True,exist_ok=True);raw.write_bytes((f.stage/'futures'/f.name).read_bytes())
  manifest={'identity':{'funding_archive_index_sha256':self.parent['index']['sha256']},'download_receipt':{'funding_completion':funding}};S.atomic(f.stage/'MANIFEST.json',manifest)
  self.assertTrue(I._complete_reviewed_funding(f.stage,{f.name:source},f.plan['download_timerange']))
  binding=F.make_binding(f.stage,manifest,[f.pair]);self.assertEqual(F.load_events(binding)[f.pair][0][0],f.left+10)
  original=f.stage/self.parent['page']['path'];original.write_bytes(original.read_bytes()+b' ')
  with self.assertRaises(ValueError):F.load_events(binding)
 def test_modified_decimal_missing_or_extra_event_rejected(self):
  for selected in ([],[dict(self.inside,fundingRate='0.010000000000000003')],
                   [dict(self.inside,markPrice='100.000000000000003')],[self.inside,self.outside]):
   with self.subTest(selected=selected),self.assertRaises(ValueError):self.capture(selected)
 def test_wrong_parent_index_or_window_rejected(self):
  for mode in ('index','window'):
   p=json.loads(json.dumps(self.parent))
   if mode=='index':p['index']['sha256']='0'*64
   else:p['start_ms']+=1
   with self.subTest(mode=mode),self.assertRaises(ValueError):self.capture(parent=p)
 def test_parent_index_must_match_frozen_plan_identity(self):
  self.f.plan['identity']['funding_archive_index_sha256']='f'*64
  with self.assertRaises(ValueError):self.capture()
 def test_multiple_pinned_pages_and_missing_or_conflicting_parent(self):
  f=self.f
  later=f.event(f.left+3600010,rate='0.02',mark='101')
  page=S.canonical([later]);pin={'path':'archive/later.json','bytes':len(page),'sha256':S.digest(page)}
  (f.stage/pin['path']).write_bytes(page)
  entries=[self.parent['page'],pin]
  index=S.canonical({'BTCUSDT':entries});idesc={'path':'archive/multi-index.json','bytes':len(index),'sha256':S.digest(index)}
  (f.stage/idesc['path']).write_bytes(index);f.plan['identity']['funding_archive_index_sha256']=idesc['sha256']
  parent={'index':idesc,'pages':entries,'start_ms':f.left,'end_ms':f.right}
  result=self.capture([self.inside,later],parent)
  self.assertEqual(result[f.name]['event_count'],2)
  from producer import funding_source_lineage_v1 as P
  with self.assertRaises(ValueError):P.verify(f.stage,dict(parent,pages=entries[:1]),'BTCUSDT',f.left,f.right,S.canonical([self.inside,later]))
  (f.stage/pin['path']).write_bytes(page+b' ')
  with self.assertRaises(ValueError):P.verify(f.stage,parent,'BTCUSDT',f.left,f.right,S.canonical([self.inside,later]))

class AnalysisDownloadParents(unittest.TestCase):
 def setUp(self):
  f=self.f=TypedFunding('test_aligned_single_regular_does_not_require_raw_replay')
  f.setUp();self.addCleanup(f.doCleanups)
  self.events=[f.event(f.left+10),f.event(f.left+3600010,rate='0.02')]
  self.pages=[]
  for event in self.events:
   raw=S.canonical([event]);pin=S.digest(raw)
   path=f.root/'freeze/fine-analysis-sources/funding-pages'/(pin+'.json')
   S.exclusive(path,raw);self.pages.append(path)
  # Archive paths on the originating machine are not local download paths.
  entries=[dict(path='/historical/host.json',bytes=p.stat().st_size,sha256=p.stem) for p in self.pages]
  raw=S.canonical({'BTCUSDT':entries});pin=S.digest(raw)
  rel='freeze/fine-analysis-sources/funding-index.json'
  self.index=f.root/rel;S.exclusive(self.index,raw)
  f.plan['identity'].update(analysis_only=True,analysis_publication_contract='MULTIPARENT_FUNDING_V1',
      sources={rel:pin},funding_archive_index_sha256=pin,funding_time_contract='EXACT_MS_V1')
  f.plan['identity']['research_configuration']['value'].update(
      research_expression_generic={'funding_index_path':rel},funding_archive_index_sha256=pin)

 def capture(self,events=None):
  return I.complete_public_funding(self.f.root,self.f.plan,deadline=time.monotonic()+30,
      verify_existing=True,read=lambda _:S.canonical(self.events if events is None else events))

 def test_child_default_binds_all_originals_and_rechecks_on_retry(self):
  f=self.f
  parent=self.capture()[f.name]['archive_parent']
  self.assertEqual([p['sha256'] for p in parent['pages']],[p.stem for p in self.pages])
  for pin in [parent['index'],*parent['pages']]:
   self.assertEqual(S.file_hash(f.stage/pin['path']),pin['sha256'])
  self.assertEqual(self.capture()[f.name]['archive_parent'],parent)
  self.pages[1].unlink()
  with self.assertRaises(ValueError):self.capture()

 def test_changed_or_missing_page_never_falls_back_to_public_only(self):
  p=self.pages[0];raw=p.read_bytes()
  p.write_bytes(raw.replace(b'0.01',b'0.02'))
  with self.assertRaises(ValueError):self.capture()
  p.unlink()
  with self.assertRaises(ValueError):self.capture()
  self.assertFalse((self.f.stage/'futures'/self.f.name).exists())

 def test_index_and_event_window_are_bound(self):
  with self.assertRaises(ValueError):self.capture([self.events[1]])
  with self.assertRaises(ValueError):self.capture([dict(self.events[0],fundingRate='0.03'),self.events[1]])
  with self.assertRaises(ValueError):self.capture([dict(self.events[0],fundingTime=self.f.left-1),self.events[1]])
  self.index.write_bytes(self.index.read_bytes()+b' ')
  with self.assertRaises(ValueError):self.capture()
