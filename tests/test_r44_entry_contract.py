"""Synthetic source/receipt fixtures do not establish actual Drive or field adoption."""
from pathlib import Path
import json,unittest,hashlib,subprocess,os,importlib.util
spec=importlib.util.spec_from_file_location('entry_test_fixture',Path(__file__).with_name('test_entry_contract.py'))
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F);E=F.E
class RootRules(F.Fixture):
 def test_complete_rule_sentence_in_current_entry_rejected(self):
  _,sentence=E.rule_sentences(self.text('SOP.md'))[0];self.assertGreaterEqual(len(sentence.rstrip('。')),20)
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n'+sentence+'\n');self.assertIn('copied_rule_sentence:AGENTS.md:S1',self.check()['issues'])
 def test_history_code_contract_and_test_literals_excluded(self):
  _,sentence=E.rule_sentences(self.text('SOP.md'))[0];self.write('docs/HISTORY.md',self.text('docs/HISTORY.md')+'\n'+sentence+'\n')
  (self.root/'fixture.json').write_text(json.dumps({'historical_quote':sentence}));self.write('README.md',self.text('README.md')+'\n```text\n'+sentence+'\n```\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_short_overlap_does_not_trigger_complete_rule_check(self):
  self.write('README.md',self.text('README.md')+'\n成本、状态和恢复均可追溯。\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_root_SOP_explicit16KiB_cap(self):
  self.write('SOP.md','x'*16385);self.assertFalse(self.check()['ok'])
 def test_claude_short_and_unique_exact_header(self):
  self.write('CLAUDE.md',self.text('CLAUDE.md')+'第三行\n第四行\n');self.assertIn('claude_not_short_navigation',self.check()['issues'])
  self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+'\n## Claude·独立审计\n');self.assertIn('claude_role_header',self.check()['issues'])
 def test_active_requires_receipt_and_no_second_candidate(self):
  v=self.index();v['authority']['phase']='GIT_ACTIVE';self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def activate(self):
  subprocess.run(['git','init','-q',str(self.root)],check=True);subprocess.run(['git','-C',str(self.root),'add','SOP.md'],check=True)
  env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic entry test',GIT_AUTHOR_EMAIL='test@invalid',GIT_COMMITTER_NAME='Synthetic entry test',GIT_COMMITTER_EMAIL='test@invalid')
  subprocess.run(['git','-C',str(self.root),'commit','-q','-m','Synthetic fixed rules'],env=env,check=True);commit=subprocess.check_output(['git','-C',str(self.root),'rev-parse','HEAD'],text=True).strip();v=self.index()
  v['authority']={'phase':'GIT_ACTIVE','current':{'kind':'GIT_FIXED_RULES','path':'SOP.md','commit':commit,'sha256':v['rules']['sha256']},'candidate':None,'cutover_receipt':{'fixed_drive_id':E.SOP_ID,'full_readback_sha256':'b'*64,'consumer_readback':'VERIFIED'}};self.index_write(v);return v
 def test_shallow_missing_fixed_blob_refuses_and_full_history_fetch_passes(self):
  v=self.activate();env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic entry test',GIT_AUTHOR_EMAIL='test@invalid',GIT_COMMITTER_NAME='Synthetic entry test',GIT_COMMITTER_EMAIL='test@invalid')
  subprocess.run(['git','-C',str(self.root),'add','.'],check=True);subprocess.run(['git','-C',str(self.root),'commit','-q','-m','Synthetic cutover receipt fixture'],env=env,check=True)
  shallow=self.root/'shallow-clone';subprocess.run(['git','clone','-q','--depth=1',self.root.as_uri(),str(shallow)],check=True)
  self.assertIn('active_rules_fixed_git_blob',E.validate(shallow,check_record=False)['issues'])
  subprocess.run(['git','-C',str(shallow),'fetch','-q','--unshallow','origin'],check=True)
  self.assertTrue(E.validate(shallow,check_record=False)['ok'],E.validate(shallow,check_record=False)['issues'])
  self.assertIn('fetch-depth: 0',self.text('.github/workflows/entry-contract.yml'))
 def test_synthetic_active_matches_real_local_fixed_blob(self):
  self.activate();self.assertTrue(self.check()['ok'],self.check()['issues']);self.assertFalse(self.check()['business_or_consumer_adoption'])
 def test_nonexistent_or_moving_source_cannot_count_fixed(self):
  v=self.activate();v['authority']['current']['commit']='main';self.index_write(v);self.assertFalse(self.check()['ok'])
  v['authority']['current']['commit']='f'*40;self.index_write(v);self.assertIn('active_rules_fixed_git_blob',self.check()['issues'])
 def test_changed_rules_with_new_declared_hash_still_match_old_git_blob(self):
  v=self.activate();s=self.text('SOP.md').replace('成本后净收益','成本后收益');self.write('SOP.md',s);h=hashlib.sha256(s.encode()).hexdigest();v['rules']['sha256']=h;v['authority']['current']['sha256']=h;self.index_write(v);self.assertIn('active_rules_fixed_git_blob',self.check()['issues'])
 def test_static_pointer_not_parallel_runtime_body(self):
  self.write('docs/CURRENT_STATE.md',self.text('docs/CURRENT_STATE.md')+'\nheartbeat_ok=true\n');self.assertIn('static_current_pointer',self.check()['issues'])
 def test_wrong_current_and_withdrawn_rule_promotion_rejected(self):
  v=self.index();v['navigation']['current_file_id']='wrong';v['history']['withdrawn_sop220']='ADOPTED';self.index_write(v);r=self.check()['issues'];self.assertIn('navigation_authority',r);self.assertIn('withdrawn_sop_promoted',r)
 def test_author_record_drift_not_a_new_pass(self):
  r=E.validate(self.root,check_record=False);(self.root/'docs/DOCS_ENTRY_VALIDATION.json').write_text(json.dumps(r));self.assertTrue(E.validate(self.root)['ok']);self.write('README.md',self.text('README.md')+'\nsource-only\n');self.assertIn('author_validation_pin_record_drift',E.validate(self.root)['issues'])
 def test_old_Drive_explicit_current_rejected_after_git_cutover_only(self):
  line='\n[现役规则正本](https://drive.google.com/file/d/'+E.SOP_ID+'/view)\n';self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+line)
  self.assertTrue(self.check()['ok'],self.check()['issues']);self.activate();self.assertTrue(any('parallel_active_authority'in i for i in self.check()['issues']))
 def test_historical_Drive_reference_allowed_after_cutover(self):
  self.activate();self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+'\n[历史SOP原件](https://drive.google.com/file/d/'+E.SOP_ID+'/view)\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_local_anchor_must_exist(self):
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[坏锚点](ROLES_SCOREBOARD.md#不存在的章节)\n');self.assertTrue(any('local_link_anchor'in i for i in self.check()['issues']))
 def test_moving_rule_authority_link_rejected_but_normal_navigation_allowed(self):
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[普通源码导航](https://github.com/aba415319ming/quant-fabric/blob/main/producer/INTERFACE.md)\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[当前生效规则](https://github.com/aba415319ming/quant-fabric/blob/main/SOP.md)\n');self.assertTrue(any('rule_authority_fixed_reference'in i for i in self.check()['issues']))
 def test_reserved_invalid_external_host_is_not_validated(self):
  self.write('README.md',self.text('README.md')+'\n[无效](https://fixture.invalid/path)\n');self.assertTrue(any('external_link_unverified'in i for i in self.check()['issues']))
if __name__=='__main__':unittest.main(verbosity=2)
