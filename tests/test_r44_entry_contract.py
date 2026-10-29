"""HISTORICAL R44 entry fixtures on archived 9a8a0d9e bytes; not current acceptance."""
from pathlib import Path
import json,unittest,hashlib,subprocess,os,importlib.util
spec=importlib.util.spec_from_file_location('entry_test_fixture',Path(__file__).with_name('test_entry_contract.py'))
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F);E=F.E
class LegacyR44RootRules(F.Fixture):
 def test_legacy_complete_rule_sentence_in_current_entry_rejected(self):
  _,sentence=E.rule_sentences(self.text('SOP.md'))[0];self.assertGreaterEqual(len(sentence.rstrip('。')),20)
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n'+sentence+'\n');self.assertIn('copied_rule_sentence:AGENTS.md:S1',self.check()['issues'])
 def test_legacy_history_code_contract_and_test_literals_excluded(self):
  _,sentence=E.rule_sentences(self.text('SOP.md'))[0];self.write('docs/HISTORY.md',self.text('docs/HISTORY.md')+'\n'+sentence+'\n')
  (self.root/'fixture.json').write_text(json.dumps({'historical_quote':sentence}));self.write('README.md',self.text('README.md')+'\n```text\n'+sentence+'\n```\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_legacy_short_overlap_does_not_trigger_complete_rule_check(self):
  self.write('README.md',self.text('README.md')+'\n成本、状态和恢复均可追溯。\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_legacy_root_SOP_explicit16KiB_cap(self):
  self.write('SOP.md','x'*16385);self.assertFalse(self.check()['ok'])
 def test_legacy_claude_short_and_unique_exact_header(self):
  self.write('CLAUDE.md',self.text('CLAUDE.md')+'第三行\n第四行\n');self.assertIn('claude_not_short_navigation',self.check()['issues'])
  self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+'\n## Claude·独立审计\n');self.assertIn('claude_role_header',self.check()['issues'])
 def test_legacy_active_requires_receipt_and_no_second_candidate(self):
  v=self.index();v['authority']['phase']='GIT_ACTIVE';self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def receipt(self,v,commit):
  # Entirely synthetic originals. Offline validation never signs adoption.
  ref={'path':'https://drive.google.com/file/d/SYNTHETIC_RECEIPT_ONLY/view','bytes':100,'sha256':'c'*64}
  def document(fid,payload,attempt,readback):
   return {'status':'VERIFIED','before':{'file_id':fid,'sha256':'d'*64,'bytes':100,'version':'1','full_readback_verified':True},
    'payload':payload,'attempted_at':attempt,'readback_at':readback,
    'after':dict(payload,file_id=fid,version='2',full_readback_verified=True),'original':dict(ref)}
  pointer=('https://github.com/aba415319ming/quant-fabric/blob/'+commit+'/SOP.md\n').encode()
  payload={'bytes':len(pointer),'sha256':hashlib.sha256(pointer).hexdigest()}
  return {'event_id':'SYNTHETIC_CUTOVER_ONLY','source_commit':commit,'fixed_drive_id':E.SOP_ID,
   'full_readback_sha256':payload['sha256'],'consumer_readback':'VERIFIED',
   'consumer_scope':{'required_ids':['fixture-main','fixture-harness'],'original':dict(ref)},
   'consumer_receipts':[{'consumer_id':n,'reader_identity':'SYNTHETIC '+n,'source_commit':commit,'rules_sha256':v['rules']['sha256'],
    'read_at':'2020-01-02T00:00:00Z','content_readback':'VERIFIED','wiring_adoption':'VERIFIED','original':dict(ref)}for n in('fixture-main','fixture-harness')],
   'attempt':dict(ref),'started_at':'2020-01-03T00:00:00Z','observed_at':'2020-01-03T00:00:10Z','outcome':'COMPLETE','publication_order':['00_update','SOP_update'],
   '00_update':document(E.NAV_ID,{'bytes':100,'sha256':'e'*64},'2020-01-03T00:00:00Z','2020-01-03T00:00:01Z'),
   'SOP_update':document(E.SOP_ID,payload,'2020-01-03T00:00:02Z','2020-01-03T00:00:03Z'),
   'remote_atomic_CAS':'NOT_AVAILABLE_NOT_CLAIMED','legacy_publication_state_modified':False}
 def fixed(self,v,commit):
  return {'kind':'GIT_FIXED_RULES','path':'SOP.md','commit':commit,'bytes':len(self.text('SOP.md').encode()),'sha256':v['rules']['sha256'],'version':v['rules']['version']}
 def activate(self):
  subprocess.run(['git','init','-q',str(self.root)],check=True);subprocess.run(['git','-C',str(self.root),'add','SOP.md'],check=True)
  env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic entry test',GIT_AUTHOR_EMAIL='test@invalid',GIT_COMMITTER_NAME='Synthetic entry test',GIT_COMMITTER_EMAIL='test@invalid',GIT_AUTHOR_DATE='2020-01-01T00:00:00Z',GIT_COMMITTER_DATE='2020-01-01T00:00:00Z')
  subprocess.run(['git','-C',str(self.root),'commit','-q','--allow-empty','-m','Synthetic fixed rules C'],env=env,check=True)
  commit=subprocess.check_output(['git','-C',str(self.root),'rev-parse','HEAD'],text=True).strip();v=self.index()
  v['authority']={'phase':'GIT_ACTIVE','current':self.fixed(v,commit),'candidate':None,'cutover_receipt':self.receipt(v,commit),'order':'fixed_source_then_consumer_readback_then_Drive_fixed_ID_pointer_last'}
  self.index_write(v);return v
 def pending(self,kind):
  v=self.activate();a=v['authority'];c=a['current'];a['candidate']=c;a['current']={'kind':'DRIVE_FIXED_ID','file_id':E.SOP_ID};a['phase']='CUTOVER_PENDING_READBACK'
  r=a['cutover_receipt']
  if kind=='UNKNOWN':
   r['00_update'].update(status='OUTCOME_UNKNOWN',readback_at=None,after=None)
   r['SOP_update'].update(status='NOT_STARTED',attempted_at=None,readback_at=None,after=None)
  elif kind=='PARTIAL':r['SOP_update'].update(status='READBACK_UNKNOWN',readback_at=None,after=None)
  else:raise AssertionError(kind)
  r['outcome']=kind;r['full_readback_sha256']=None;self.index_write(v);return v
 def test_legacy_shallow_missing_fixed_blob_refuses_and_full_history_fetch_passes(self):
  v=self.activate();env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic entry test',GIT_AUTHOR_EMAIL='test@invalid',GIT_COMMITTER_NAME='Synthetic entry test',GIT_COMMITTER_EMAIL='test@invalid')
  subprocess.run(['git','-C',str(self.root),'add','.'],check=True);subprocess.run(['git','-C',str(self.root),'commit','-q','-m','Synthetic cutover receipt fixture'],env=env,check=True)
  shallow=self.root/'shallow-clone';subprocess.run(['git','clone','-q','--depth=1',self.root.as_uri(),str(shallow)],check=True)
  self.assertIn('active_rules_fixed_git_blob',E.validate_legacy(shallow,check_record=False)['issues'])
  subprocess.run(['git','-C',str(shallow),'fetch','-q','--unshallow','origin'],check=True)
  self.assertTrue(E.validate_legacy(shallow,check_record=False)['ok'],E.validate_legacy(shallow,check_record=False)['issues'])
  self.assertIn('fetch-depth: 0',self.text('.github/workflows/entry-contract.yml'))
 def test_legacy_synthetic_active_matches_real_local_fixed_blob(self):
  self.activate();self.assertTrue(self.check()['ok'],self.check()['issues']);self.assertFalse(self.check()['business_or_consumer_adoption'])
 def test_legacy_nonexistent_or_moving_source_cannot_count_fixed(self):
  v=self.activate();v['authority']['current']['commit']='main';self.index_write(v);self.assertFalse(self.check()['ok'])
  v['authority']['current']['commit']='f'*40;self.index_write(v);self.assertIn('active_rules_fixed_git_blob',self.check()['issues'])
 def test_legacy_changed_rules_with_new_declared_hash_still_match_old_git_blob(self):
  v=self.activate();s=self.text('SOP.md').replace('成本后净收益','成本后收益');self.write('SOP.md',s);h=hashlib.sha256(s.encode()).hexdigest();v['rules']['sha256']=h;v['authority']['current']['sha256']=h;self.index_write(v);self.assertIn('active_rules_fixed_git_blob',self.check()['issues'])
 def test_legacy_static_pointer_not_parallel_runtime_body(self):
  self.write('docs/CURRENT_STATE.md',self.text('docs/CURRENT_STATE.md')+'\nheartbeat_ok=true\n');self.assertIn('static_current_pointer',self.check()['issues'])
 def test_legacy_wrong_current_and_withdrawn_rule_promotion_rejected(self):
  v=self.index();v['navigation']['current_file_id']='wrong';v['history']['withdrawn_sop220']='ADOPTED';self.index_write(v);r=self.check()['issues'];self.assertIn('navigation_authority',r);self.assertIn('withdrawn_sop_promoted',r)
 def test_legacy_author_record_drift_not_a_new_pass(self):
  r=E.validate_legacy(self.root,check_record=False);(self.root/'docs/DOCS_ENTRY_VALIDATION.json').write_text(json.dumps(r));self.assertTrue(E.validate_legacy(self.root)['ok']);self.write('README.md',self.text('README.md')+'\nsource-only\n');self.assertIn('author_validation_pin_record_drift',E.validate_legacy(self.root)['issues'])
 def test_legacy_old_Drive_explicit_current_rejected_after_git_cutover_only(self):
  line='\n[现役规则正本](https://drive.google.com/file/d/'+E.SOP_ID+'/view)\n';self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+line)
  self.assertTrue(self.check()['ok'],self.check()['issues']);self.activate();self.assertTrue(any('parallel_active_authority'in i for i in self.check()['issues']))
 def test_legacy_historical_Drive_reference_allowed_after_cutover(self):
  self.activate();self.write('ROLES_SCOREBOARD.md',self.text('ROLES_SCOREBOARD.md')+'\n[历史SOP原件](https://drive.google.com/file/d/'+E.SOP_ID+'/view)\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
 def test_legacy_local_anchor_must_exist(self):
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[坏锚点](ROLES_SCOREBOARD.md#不存在的章节)\n');self.assertTrue(any('local_link_anchor'in i for i in self.check()['issues']))
 def test_legacy_moving_rule_authority_link_rejected_but_normal_navigation_allowed(self):
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[普通源码导航](https://github.com/aba415319ming/quant-fabric/blob/main/producer/INTERFACE.md)\n');self.assertTrue(self.check()['ok'],self.check()['issues'])
  self.write('AGENTS.md',self.text('AGENTS.md')+'\n[当前生效规则](https://github.com/aba415319ming/quant-fabric/blob/main/SOP.md)\n');self.assertTrue(any('rule_authority_fixed_reference'in i for i in self.check()['issues']))
 def test_legacy_reserved_invalid_external_host_is_not_validated(self):
  self.write('README.md',self.text('README.md')+'\n[无效](https://fixture.invalid/path)\n');self.assertTrue(any('external_link_unverified'in i for i in self.check()['issues']))
 def test_legacy_unknown_attempt_is_visible_not_not_executed(self):
  self.pending('UNKNOWN');r=self.check();self.assertTrue(r['ok'],r['issues']);self.assertEqual(r['authority_phase'],'CUTOVER_PENDING_READBACK');self.assertFalse(r['business_or_consumer_adoption'])
  v=self.index();v['authority']['cutover_receipt']='NOT_EXECUTED';self.index_write(v);self.assertIn('pending_authority_receipt',self.check()['issues'])
 def test_legacy_partial00_done_SOP_readback_unknown_not_active(self):
  self.pending('PARTIAL');r=self.check();self.assertTrue(r['ok'],r['issues'])
  v=self.index();v['authority']['phase']='GIT_ACTIVE';self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_verified_word_without_actual_original_pin_rejected(self):
  v=self.activate();v['authority']['cutover_receipt']['consumer_receipts'][0]['original']=None;self.index_write(v)
  self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_consumer_old_rule_pin_and_duplicate_id_rejected(self):
  for kind in('old','duplicate'):
   with self.subTest(kind=kind):
    v=self.activate();rows=v['authority']['cutover_receipt']['consumer_receipts']
    if kind=='old':rows[0]['rules_sha256']='f'*64
    else:rows[1]['consumer_id']=rows[0]['consumer_id']
    self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_disabled_or_paused_reader_is_not_verified(self):
  for status in('NOT_RUN_OWNER_PROHIBITED','PAUSED'):
   with self.subTest(status=status):
    v=self.activate();r=v['authority']['cutover_receipt'];row=r['consumer_receipts'][0]
    row.update(content_readback=status,wiring_adoption='UNKNOWN',original=None,read_at=None);r['consumer_readback']='PENDING';self.index_write(v)
    self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_original_location_unsafe_and_wrong_readback_refuse(self):
  for kind in('path','pointer','version'):
   with self.subTest(kind=kind):
    v=self.activate();r=v['authority']['cutover_receipt']
    if kind=='path':r['attempt']['path']='https://user:secret@github.com/path'
    elif kind=='pointer':r['SOP_update']['payload']['sha256']='0'*64
    else:r['00_update']['after']['version']='1'
    self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_future_and_second_write_before_first_readback_refuse(self):
  for kind in('future','order'):
   with self.subTest(kind=kind):
    v=self.activate();r=v['authority']['cutover_receipt']
    if kind=='future':r['observed_at']='2099-01-01T00:00:00Z'
    else:r['SOP_update']['attempted_at']='2020-01-03T00:00:00Z'
    self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_C_precedes_D_and_rules_do_not_need_D_self_hash(self):
  v=self.activate();c=v['authority']['current']['commit']
  env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic entry test',GIT_AUTHOR_EMAIL='test@invalid',GIT_COMMITTER_NAME='Synthetic entry test',GIT_COMMITTER_EMAIL='test@invalid')
  subprocess.run(['git','-C',str(self.root),'add','.'],check=True);subprocess.run(['git','-C',str(self.root),'commit','-q','-m','Synthetic receipt D after fixed C'],env=env,check=True)
  d=subprocess.check_output(['git','-C',str(self.root),'rev-parse','HEAD'],text=True).strip();self.assertNotEqual(c,d)
  self.assertEqual(self.index()['authority']['current']['commit'],c);self.assertIn(E.INDEX_LOCATOR,self.text('SOP.md'));self.assertTrue(self.check()['ok'],self.check()['issues'])
  v['authority']['cutover_receipt']['self_commit']=d;self.index_write(v);self.assertIn('active_authority_receipt',self.check()['issues'])
 def test_legacy_fixed_C_relative_historical_index_not_current_locator(self):
  self.write('SOP.md',self.text('SOP.md').replace(E.INDEX_LOCATOR,'docs/ENTRY_SOURCE_INDEX.json'))
  v=self.index();v['rules']['sha256']=hashlib.sha256(self.text('SOP.md').encode()).hexdigest();self.index_write(v)
  self.assertIn('rules_current_index_locator',self.check()['issues'])
 def test_legacy_transition_can_pin_published_C_without_claiming_cutover(self):
  v=self.activate();c=v['authority']['current'];v['authority'].update(phase='TRANSITION_READY',current={'kind':'DRIVE_FIXED_ID','file_id':E.SOP_ID},candidate=c,cutover_receipt='NOT_EXECUTED');self.index_write(v)
  self.assertTrue(self.check()['ok'],self.check()['issues'])
  v['authority']['candidate']['commit']='f'*40;self.index_write(v);self.assertIn('candidate_rules_fixed_git_blob',self.check()['issues'])
 def test_legacy_moving_index_or_current_projection_is_not_receipt_original(self):
  for path in(E.INDEX_LOCATOR,'https://drive.google.com/file/d/'+E.CURRENT_ID+'/view','https://github.com/aba415319ming/quant-fabric/blob/'+'a'*40+'/docs/ENTRY_SOURCE_INDEX.json'):
   with self.subTest(path=path):
    v=self.activate();v['authority']['cutover_receipt']['attempt']['path']=path;self.index_write(v)
    self.assertIn('active_authority_receipt',self.check()['issues'])
if __name__=='__main__':unittest.main(verbosity=2)
