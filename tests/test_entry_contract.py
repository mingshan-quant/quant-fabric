"""HISTORICAL R44 entry fixtures on archived 9a8a0d9e bytes; not current acceptance."""
from pathlib import Path
from datetime import datetime,timezone
import importlib.util,json,shutil,tempfile,unittest,subprocess,os,hashlib
ROOT=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('current_entry',ROOT/'tools/validate_current_entry.py');E=importlib.util.module_from_spec(s);s.loader.exec_module(E)
class Fixture(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  for n in (*E.ACTIVE_DOCS,*E.SUPPORT,'producer/INTERFACE.md','executor/USER_RUN.md','tools/build_engineering_delivery.py','docs/RELEASES/index.json',('core/release_template.json'if(ROOT/'core').is_dir()else'producer/windows_runtime/release_template.json'),'producer/node.example.json','producer/node_installation_v1.json'):
   p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/'docs/archive/entry-pre-r53-9a8a0d9e'/n,p)
 def check(self):return E.validate_legacy(self.root,check_record=False)
 def text(self,n):return (self.root/n).read_text()
 def write(self,n,text):return (self.root/n).write_text(text)
 def index(self):return json.loads(self.text('docs/ENTRY_SOURCE_INDEX.json'))
 def index_write(self,v):self.write('docs/ENTRY_SOURCE_INDEX.json',json.dumps(v))
class LegacyR44Entries(Fixture):
 def test_legacy_current_candidate_reads_all_current_links(self):
  x=self.check();self.assertTrue(x['ok'],x['issues']);self.assertEqual(x['rules'],37);self.assertIn(x['authority_phase'],('TRANSITION_READY','GIT_ACTIVE'));self.assertFalse(x['business_or_consumer_adoption'])
 def test_legacy_root_rules_keep_original19_ids_and_one_sentence(self):
  rules=E.rule_sentences(self.text('SOP.md'));self.assertEqual([n for n,_ in rules],list(range(1,38)))
  for _,sentence in rules:self.assertEqual(sentence.count('。'),1)
 def test_legacy_current_entries_do_not_repeat_root_rules(self):
  self.assertFalse(any(i.startswith('copied_rule_sentence')for i in self.check()['issues']))
 def test_legacy_missing_current_rule_file_fails(self):
  (self.root/'SOP.md').unlink();self.assertFalse(self.check()['ok'])
 def test_legacy_old_fixed_drive_stays_only_active_until_switch(self):
  v=self.index();v['authority']['current']={'kind':'GIT_FIXED_RULES','path':'SOP.md','commit':'a'*40};self.index_write(v)
  self.assertIn('transition_authority',self.check()['issues'])
 def test_legacy_changed_rule_bytes_or_version_reject(self):
  self.write('SOP.md',self.text('SOP.md').replace('R44-root-v2','R44-root-v3'));self.assertIn('rules_version_or_hash',self.check()['issues'])
 def test_legacy_hash_drift_cannot_be_refreshed_by_collection_time(self):
  v=self.index();v['rules']['sha256']='a'*64;v['collected_at']='2099-01-01T00:00:00Z';self.index_write(v);self.assertIn('rules_version_or_hash',self.check()['issues'])
 def test_legacy_duplicate_rule_id_or_over40_reject(self):
  for text in ('S1. 一个足够明确的规则句。\nS1. 第二个有冲突的规则句。\n','\n'.join(f'S{i}. 这是合成的候选规则句。'for i in range(1,42))):
   with self.subTest(text=text[:30]),self.assertRaises(ValueError):E.rule_sentences(text)
 def test_legacy_one_rule_line_cannot_hide_two_sentences(self):
  with self.assertRaisesRegex(ValueError,'one_plain_sentence'):E.rule_sentences('S1. 第一条。另起一句。')
 def test_legacy_local_missing_link_fails(self):
  self.write('AGENTS.md',self.text('AGENTS.md')+'[坏链接](missing.md)\n');self.assertTrue(any('local_link_target' in i for i in self.check()['issues']))
 def test_legacy_rule_symlink_even_inside_root_is_rejected(self):
  p=self.root/'SOP.md';p.rename(self.root/'actual.md');p.symlink_to(self.root/'actual.md');self.assertFalse(self.check()['ok'])
 def test_legacy_reader_rejects_traversal_backslash_symlink_and_bound(self):
  (self.root/'plain').write_bytes(b'public');(self.root/'link').symlink_to(self.root/'plain')
  for n,cap in (('../outside',100),('a\\b',100),('link',100),('plain',2)):
   with self.subTest(n=n),self.assertRaises((ValueError,OSError)):E.source_file(self.root,n,cap)
 def test_legacy_external_scheme_rejects_javascript_and_http(self):
  for url in ('javascript:alert','http://example.invalid'):
   self.write('README.md','[unsafe]('+url+')\n');self.assertTrue(any(i.startswith('external_link_scheme')for i in self.check()['issues']))
 def test_legacy_old_SOP220_cannot_be_promoted(self):
  self.write('README.md','[正式SOP](https://github.com/aba415319ming/quant-fabric/blob/'+'a'*40+'/docs/sop/SOP-2.20-CORE-CANDIDATE.md)\n')
  self.assertTrue(any(i.startswith('withdrawn_sop_promoted')for i in self.check()['issues']))
 def dynamic(self,when):return {'kind':'dynamic_projection','authority_file_id':E.CURRENT_ID,'source_sha256':'a'*64,'source_observed_utc':when}
 def test_legacy_original_dynamic_and_static_freshness_semantics_preserved(self):
  p=self.dynamic('2026-10-26T00:00:00Z');c=self.dynamic('2026-10-26T02:00:00Z');self.assertEqual(E.projection_freshness(p,c)['status'],'WITHIN_2H')
  c['source_observed_utc']='2026-10-26T02:00:01Z';self.assertEqual(E.projection_freshness(p,c)['status'],'ALERT_STALE_OVER_2H')
  self.assertEqual(E.projection_freshness({'kind':'static_tag','source_commit':'a'*40},{})['status'],'STATIC_TAG_NOT_COMPARED_WITH_CURRENT_CLOCK')
 def test_legacy_other_authority_or_future_projection_rejected(self):
  p=self.dynamic('2026-10-26T01:00:00Z');c=self.dynamic('2026-10-26T00:00:00Z')
  with self.assertRaises(ValueError):E.projection_freshness(p,c)
  c['authority_file_id']='wrong'
  with self.assertRaises(ValueError):E.projection_freshness(p,c)
if __name__=='__main__':unittest.main(verbosity=2)
