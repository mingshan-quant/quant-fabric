"""R53 C1 offline source checks; never establishes Drive or field adoption."""
from pathlib import Path
import importlib.util,json,shutil,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('r53_entry',ROOT/'tools/validate_current_entry.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)
class EntryR53(unittest.TestCase):
 def mutate(self,name,change):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name)/'repo'
  shutil.copytree(ROOT,root,ignore=shutil.ignore_patterns('.git','__pycache__'))
  p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
  text=p.read_text() if p.exists() else '';p.write_text(change(text));return E.validate(root,check_record=False)
 def test_candidate_has_no_adoption_claim(self):
  r=E.validate(ROOT,check_record=False);self.assertTrue(r['ok'],r['issues'])
  self.assertEqual(r['authority_phase'],'OFFLINE_R53_CANDIDATE_NOT_EFFECTIVE')
  self.assertFalse(r['business_or_consumer_adoption']);self.assertFalse(r['online_link_readback_verified'])
 def test_resume_phrase_ledger_and_fixed02_all_required(self):
  for value in ('按AGENTS.md续接quant-fabric','OPERATING_LEDGER.json',E.CURRENT_ID):
   with self.subTest(value=value):self.assertIn('r53_agents_contract',self.mutate('AGENTS.md',lambda s:s.replace(value,'UNKNOWN'))['issues'])
 def test_agents_five_lines_and_claude_one(self):
  self.assertIn('r53_agents_contract',self.mutate('AGENTS.md',lambda s:s+'第六行\n')['issues'])
  self.assertIn('r53_claude_navigation',self.mutate('CLAUDE.md',lambda s:s+'第二行\n')['issues'])
 def test_owner_verbatim_cannot_be_softened(self):
  self.assertIn('r53_owner_claude_verbatim',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('不用max','可用max'))['issues'])
 def test_counterexample_cannot_be_replaced_by_same_count(self):
  self.assertIn('r53_counterexample_content',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('|1|反馈32行截断|','|1|合成占位|'))['issues'])
 def test_old_index_cannot_return_as_active_entry(self):
  original=(ROOT/E.R53_ARCHIVE/'docs/ENTRY_SOURCE_INDEX.json').read_text()
  self.assertIn('active_entry_index_retired',self.mutate('docs/ENTRY_SOURCE_INDEX.json',lambda _:original)['issues'])
 def test_feedback_cross_source_assumption_and_money_relaxation_refuse(self):
  self.assertIn('feedback_identity_cross_source',self.mutate('SOP.md',lambda s:s.replace('sequence与trade_id不得跨源等同','sequence=trade_id'))['issues'])
  self.assertTrue(any(x.startswith('money_boundary:')for x in self.mutate('SOP.md',lambda s:s.replace('不超50USDT','不超500USDT'))['issues']))
 def test_readme_extra_navigation_refuse_and_pipeline_stale_refuse(self):
  self.assertIn('r53_readme_five_links',self.mutate('README.md',lambda s:s+'\n[额外](docs/HISTORY.md)\n')['issues'])
  self.assertIn('r53_pipeline_stale',self.mutate('PIPELINE.md',lambda s:s.replace('Mini/Hub。','Mini待接替'))['issues'])
 def test_permanent_money_protection_and_cloud_boundary_cannot_disappear(self):
  for text in ('杠杆不超3倍','单币不超40%','单笔不超10%'):
   with self.subTest(text=text):self.assertTrue(any(x.startswith('money_boundary:')for x in self.mutate('SOP.md',lambda s:s.replace(text,''))['issues']))
  for text in ('保护214','Google授权','受控在途恢复'):
   with self.subTest(text=text):self.assertTrue(any(x.startswith('preserved_boundary:')for x in self.mutate('SOP.md',lambda s:s.replace(text,''))['issues']))
 def test_current_workflow_is_checked_separately_from_historical_fixture(self):
  self.assertIn('r53_current_ci_full_history',self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace('fetch-depth: 0','fetch-depth: 1'))['issues'])
  self.assertIn('r53_ci_pipeline_tests',self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace('python3 -I -B tests/test_pipeline_diagram.py -v','true'))['issues'])
 def test_active_display_spelling_does_not_scan_comparison_or_code(self):
  self.assertIn('r53_active_display_spelling:ROLES_SCOREBOARD.md',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('研究工蜂一号＋唯一Main','研究工峰＋唯一Main'))['issues'])
  self.assertNotIn('r53_active_display_spelling:PIPELINE.md',self.mutate('PIPELINE.md',lambda s:s.replace('勿写研究工蜂·一号','勿写研究工蜂·一号/研究工峰'))['issues'])
if __name__=='__main__':unittest.main(verbosity=2)
