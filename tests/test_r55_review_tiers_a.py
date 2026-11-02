"""Tier A uses inert temporary Git/native-event fixtures; never an actual model."""
import ast,copy,importlib.util,json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gate',ROOT/'tools/r53_review_receipt_gate.py')
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
class NativeFixture:
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.repo=self.root/'repo';self.repo.mkdir()
  self.run_git('init','-q');self.run_git('config','user.email','fixture@example.invalid');self.run_git('config','user.name','Synthetic fixture')
  (self.repo/'app.py').write_text('v=1\n');(self.repo/'config.json').write_text('{"n":1}\n');self.base=self.commit()
  (self.repo/'app.py').write_text('v=2\n');self.reviewed=self.commit();self.directory='docs/reviews/r53/synthetic-case-01'
  self.m=g.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',['config.json']);self.pin=g.sha(Path(g.__file__).read_bytes())
 def run_git(self,*args):return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.DEVNULL).decode().strip()
 def commit(self):self.run_git('add','-A');self.run_git('commit','-qm','Synthetic fixture');return self.run_git('rev-parse','HEAD')
 def inputs(self,m=None,text=None,model=None,sandbox=False):
  m=m or self.m;mh=g.sha(g.canon(m));model=model or g.MODELS[m['risk']][0];effort=g.MODELS[m['risk']][1]
  text=text or('# Verdict: **GO**\n\n'+('Synthetic rationale checks the entire declared source change and all tracked configuration and current artifact hashes. '*4)+'\nINPUT_SOURCES.json SHA256: '+mh+'\nBlockers: 0\n')
  i={'type':'system','subtype':'init','session_id':'SYNTHETIC-NOT-ACTUAL-REVIEW','model':model,'tools':[],'mcp_servers':[],'permissionMode':'dontAsk','apiKeySource':'none','per_turn_effort_active':True,'fast_mode_state':'off'}
  r={'type':'result','subtype':'success','session_id':i['session_id'],'is_error':False,'terminal_reason':'completed','stop_reason':'end_turn','modelUsage':{model:{'provider':'firstParty','canonicalModel':model}},'fast_mode_state':'off','permission_denials':[],'result':text}
  auth=g.canon({'loggedIn':True,'authMethod':'claude.ai','apiProvider':'firstParty','subscriptionType':'pro'});(self.root/'auth.json').write_bytes(auth)
  prompt=b'SYNTHETIC INPUT\n'+g.rendered_input(self.repo,m);p={'capture_kind':'main-native-claude-readonly-stream-v1','exit_code':0,'session_id':i['session_id'],'argv':['claude']+g.fixed_cli(model,effort),'stdin_sha256':g.sha(prompt),'input_manifest_sha256':mh,'fast_mode_disabled':True,'api_fallback':False,'credential_copies':False,'auth_status_snapshot':g.auth_reference(auth)}
  if sandbox:
   profile=self.root/'sandbox-profile.sb';profile.write_bytes(b'(version 1)\n(deny default)\n; PRIVATE_PROFILE_SENTINEL\n')
   i['cwd']=str(self.root);p['argv']=['/usr/bin/sandbox-exec','-f',str(profile)]+p['argv'];p['sandbox_profile_sha256']=g.sha(profile.read_bytes())
  for n,b in [('subject.json',g.canon(m)),('process.json',g.canon(p)),('prompt.txt',prompt),('stream.jsonl',g.canon(i)+g.canon(r))]:
   (self.root/n).write_bytes(b)
  return p,i,r
 def extract(self,m=None,text=None,model=None,sandbox=False):
  self.inputs(m,text,model,sandbox);dest=self.repo/self.directory
  return g.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',dest,self.pin,auth_status=self.root/'auth.json')
 def verify(self,artifact=None):return g.verify(self.repo,self.directory,self.pin,artifact_root=artifact,expected_base=self.base)
OLD_FCE_MAIN='609f8d491c640f5c2ae421b3a98b80f90300f7ed'
class TiersA(unittest.TestCase):
 run_git=NativeFixture.run_git;commit=NativeFixture.commit
 def setUp(self):
  NativeFixture.setUp(self);self.base=self.reviewed
  self.put('tools/validate_current_entry.py','v=1\n');self.base=self.commit()
  self.put('tools/validate_current_entry.py','v=2\n');self.reviewed=self.commit()
 def put(self,p,b):
  q=self.repo/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(b)
 def subject(self,risk='ordinary'):
  self.m=g.snapshot(self.repo,self.base,self.reviewed,self.directory,risk,['config.json'],render_format='v2',review_tiers=True);return self.m
 def prepare(self,m,model=None):
  NativeFixture.inputs(self,m=m,model=model);p=g.decode((self.root/'process.json').read_bytes());p.update(source_unchanged=True,reviewed_commit=m['reviewed_commit']);(self.root/'process.json').write_bytes(g.canon(p))
 def extract(self,checker=g,expected=None):
  return checker.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',self.repo/self.directory,expected or self.pin,auth_status=self.root/'auth.json')
 def publish(self,legacy=False):
  self.put(g.POINTER_PATH,g.canon({'receipt_dir':self.directory}).decode());self.reviewed=self.commit()
  self.m=g.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',['config.json'],render_format='v2',review_tiers=not legacy);self.prepare(self.m);self.extract();self.commit()
 def checked(self):return g.verify_tiers(self.repo,self.pin,'HEAD',self.base)
 def test_actual_three_tiers_default_high_and_live_navigation(self):
  for p,w in [('README.md','ci_only'),('tests/fixtures/data.json','ci_only'),('docs/HISTORY.md','ordinary'),('SOP.md','ordinary'),('core/producer/throughput.py','ordinary'),('core/dashboard/board.py','ordinary'),('tools/validate_current_entry.py','ordinary'),('tools/check_repository_budget.py','ordinary'),('tools/pairing_key_rotate.py','high'),('hub/x.py','high'),('setup.py','high'),('core/dashboard/new_identity.py','high'),('docs/rules/run.py','high'),('docs/AGENTS.md','high'),('.claude/skills/x/SKILL.md','high'),('requirements.txt','high')]:
   with self.subTest(path=p):self.assertEqual(g.path_tier(p),w)
  import re
  for entry in ('AGENTS.md','SOP.md'):
   for p in re.findall(r'\]\(([^)]+)\)',(ROOT/entry).read_text()):
    if '://'not in p:self.assertGreaterEqual(g.TIER_RANK[g.path_tier(p.split('#')[0])],1)
  ci=(ROOT/'.github/workflows/entry-contract.yml').read_text()
  self.assertIn("      - 'tests/test_r55_review_tiers_a.py'",ci)
  for flags in ('-I -B -S','-I -B -O -S'):self.assertIn('python3 '+flags+' tests/test_r55_review_tiers_a.py -v',ci)
  self.put('README.md','doc\n');self.put('executor/order.py','v=1\n');h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'high')
  # Tiny declaration-only fixture is an ordinary board source, not producer.
  self.put('core/dashboard/board.py','def spare():\n return 1\n');self.base=self.commit();(self.repo/'core/dashboard/board.py').unlink();h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['paths']['core/dashboard/board.py'],'ci_only')
  self.put('core/dashboard/board.py','def spare():\n return 1\n');self.put('dynamic.py',"from pathlib import Path\nfor p in Path('core/dashboard').glob ('*.py'):\n exec (p.read_text())\n");self.base=self.commit();(self.repo/'core/dashboard/board.py').unlink();h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['paths']['core/dashboard/board.py'],'ordinary')
 def test_existing_evidence_deletions_aliases_and_derived_pin_are_not_exempt(self):
  self.base=self.reviewed
  for path in ('docs/claude.md','docs/Agents.md','.Claude/skills/x/skill.md','.Claude/commands/x.md','agents.MD','sop.md','requirements/prod.txt','Constraints/base.txt','tests/fixtures/run.py','tests/source_fixtures/run.sh'):
   with self.subTest(path=path):self.assertEqual(g.path_tier(path),'high')
  for path in ('docs/archive/entry-pre-r53-9a8a0d9e/docs/ENTRY_SOURCE_INDEX.json','docs/reviews/r53/mini-loop-launch-ft10-20261031-opus-high-r1/final.md','tests/fixtures/x.json'):
   self.put(path,'original\n');self.base=self.commit();self.put(path,'changed\n');h=self.commit()
   self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'high')
   self.base=h;(self.repo/path).unlink();h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'high');self.base=h
   self.put(path,'original archive move\n');self.base=self.commit();raw=(self.repo/path).read_text();(self.repo/path).unlink();self.put('docs/archive/moved-'+Path(path).name,raw);h=self.commit()
   r=g.classify_changes(self.repo,self.base,h);self.assertEqual(r['risk'],'high');self.assertEqual(r['paths'][path],'high');self.assertEqual(r['paths']['docs/archive/moved-'+Path(path).name],'ci_only');self.base=h
  self.put('docs/reviews/new/final.md','new original\n');h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'ci_only');self.base=h
  self.put('docs/plain.md','preserved original\n');self.base=self.commit();raw=(self.repo/'docs/plain.md').read_text();(self.repo/'docs/plain.md').unlink();self.put('docs/archive/moved.md',raw);h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'ci_only');self.base=h
  self.put('docs/plain.md','unverified deletion\n');self.base=self.commit();(self.repo/'docs/plain.md').unlink();h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'ordinary');self.base=h
  pin='docs/DOCS_ENTRY_VALIDATION.json';self.put(pin,g.canon({'schema':'qf.current-entry-pin-index.v1','files_count':1,'files_sha256':'0'*64}).decode());h=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'ci_only');self.base=h
  # The real entry CI recomputes this inert data. Invalid schema is refused here.
  self.put(pin,'{}\n');h=self.commit()
  with self.assertRaisesRegex(g.Refused,'DERIVED_ENTRY_PIN_SCHEMA'):g.classify_changes(self.repo,self.base,h)
 def test_ci_only_actual_cli_needs_no_receipt_and_rejects_dirty_hidden_untracked(self):
  self.base=self.reviewed;self.put('README.md','doc\n');h=self.commit()
  argv=[sys.executable,'-I','-B','-S',g.__file__,'verify-tiers','--repo',str(self.repo),'--head',h,'--expected-base',self.base,'--trusted-checker-sha256',self.pin]
  p=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE);self.assertEqual(p.returncode,0,p.stderr);v=json.loads(p.stdout);self.assertEqual(v['state'],'CI_ONLY_VERIFIED');self.assertIsNone(v['model']);self.assertFalse((self.repo/self.directory).exists())
  self.put('README.md','dirty\n')
  with self.assertRaisesRegex(g.Refused,'DIRTY_TRACKED'):self.checked()
  self.put('README.md','doc\n');self.run_git('update-index','--assume-unchanged','README.md')
  with self.assertRaisesRegex(g.Refused,'HIDDEN_INDEX'):self.checked()
  self.run_git('update-index','--no-assume-unchanged','README.md');self.put('untracked.txt','new\n')
  with self.assertRaisesRegex(g.Refused,'UNTRACKED'):self.checked()
 def test_exact_tier_marker_explicit_high_and_capture_binding(self):
  self.assertEqual(self.subject()['risk'],'ordinary');self.assertEqual(self.subject('high')['risk'],'high')
  self.assertEqual(self.m['tier_policy'],g.TIER_POLICY)
  for value in (None,False,'unknown'):
   bad=dict(self.m,tier_policy=value)
   with self.assertRaises(g.Refused):g.subject_format(bad)
  with self.assertRaises(g.Refused):g.subject_format(dict(self.m,schema=g.SCHEMA))
  with self.assertRaises(g.Refused):g.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',review_tiers=True)
  self.prepare(self.m);p=g.decode((self.root/'process.json').read_bytes());p['source_unchanged']=False;(self.root/'process.json').write_bytes(g.canon(p))
  with self.assertRaisesRegex(g.Refused,'TIERS_CAPTURE_SOURCE_BINDING'):self.extract()
 def test_medium_sonnet_and_high_opus_are_real_native_constraints(self):
  for path,wanted in [('SOP.md','ordinary'),('tools/pairing_key_rotate.py','high')]:
   self.put(path,'inert=1\n');self.reviewed=self.commit();m=self.subject();self.assertEqual(m['risk'],wanted)
   self.prepare(m,model=g.MODELS['high'if wanted=='ordinary'else'ordinary'][0])
   with self.assertRaisesRegex(g.Refused,'MODEL_OR_EFFORT'):self.extract()
   if wanted=='ordinary':self.base=self.reviewed
  self.publish();self.assertEqual(self.checked()['model'],'claude-opus-5-5')
 def test_ci_rejects_legacy_medium_for_unknown_code_even_with_valid_six(self):
  NativeFixture.setUp(self);self.publish(legacy=True)
  self.assertEqual(self.m['risk'],'ordinary')
  # New CI never inherits an unmarked legacy risk assignment.
  with self.assertRaisesRegex(g.Refused,'NEW_CI_REQUIRES_TIER_MARKER'):self.checked()

 def test_medium_valid_six_and_explicit_high_both_accept(self):
  self.publish();self.assertEqual(self.checked()['model'],'claude-sonnet-5-5')
  # No new artifact format or candidate/B API is needed.
  self.assertEqual(set(p.name for p in (self.repo/self.directory).iterdir()),set(g.NAMES))
 def test_old_v2_fce_six_remain_compatible_but_cannot_claim_new_marker(self):
  NativeFixture.setUp(self)
  raw=g.git(ROOT,'show','--no-textconv',OLD_FCE_MAIN+':tools/r53_review_receipt_gate.py');self.assertEqual(g.sha(raw),g.LEGACY_V2_EXTRACTOR)
  p=self.root/'old_fce.py';p.write_bytes(raw);s=importlib.util.spec_from_file_location('old_fce',p);old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
  self.m=old.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',['config.json'],render_format='v2');self.prepare(self.m);self.extract(old,g.LEGACY_V2_EXTRACTOR);self.commit();self.assertEqual(g.verify(self.repo,self.directory,self.pin,expected_base=self.base)['model'],'claude-sonnet-5-5')
  NativeFixture.setUp(self);self.put('tools/validate_current_entry.py','v=2\n');self.reviewed=self.commit();self.subject();self.prepare(self.m)
  with self.assertRaisesRegex(old.Refused,'SUBJECT_MANIFEST_MISMATCH'):self.extract(old,g.LEGACY_V2_EXTRACTOR)
  self.extract();self.commit();receipt=g.decode((self.repo/self.directory/'review-receipt.json').read_bytes());receipt['extractor_sha256']=g.LEGACY_V2_EXTRACTOR;(self.repo/self.directory/'review-receipt.json').write_bytes(g.canon(receipt));self.commit()
  with self.assertRaisesRegex(g.Refused,'RECEIPT_FILE_BINDING'):g.verify(self.repo,self.directory,self.pin,expected_base=self.base)
 def test_deleted_or_bad_pointer_is_not_ci_only_and_index_not_auto_dependency(self):
  self.put(g.POINTER_PATH,g.canon({'receipt_dir':self.directory}).decode());self.base=self.commit();(self.repo/g.POINTER_PATH).unlink();h=self.commit();self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'high')
  self.put(g.POINTER_PATH,'{"receipt_dir":false}\n');h=self.commit()
  with self.assertRaises(g.Refused):g.classify_changes(self.repo,self.base,h)
  self.put(g.POINTER_PATH,g.canon({'receipt_dir':self.directory}).decode());self.put('docs/ENTRY_SOURCE_INDEX.json','{}\n');self.base=self.commit();self.put('tools/validate_current_entry.py','v=3\n');self.reviewed=self.commit();self.assertNotIn('docs/ENTRY_SOURCE_INDEX.json',self.subject()['dependencies'])
 def test_parser_resource_errors_are_refused_and_all_show_reads_disable_textconv(self):
  for n in ast.walk(ast.parse(Path(g.__file__).read_bytes())):
   if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='git'and len(n.args)>1 and isinstance(n.args[1],ast.Constant)and n.args[1].value=='show':self.assertEqual(n.args[2].value,'--no-textconv')
  self.put('core/dashboard/board.py','def spare():\n return 1\n');self.base=self.commit();(self.repo/'core/dashboard/board.py').unlink();h=self.commit()
  args=[g.__file__,'verify-tiers','--repo',str(self.repo),'--head',h,'--expected-base',self.base,'--trusted-checker-sha256',self.pin]
  for err in ('RecursionError','MemoryError'):
   code='import ast,runpy,sys\ndef fail(*a,**k):raise '+err+'("inert")\nast.parse=fail\nsys.argv='+repr(args)+'\nrunpy.run_path('+repr(g.__file__)+',run_name="__main__")\n';p=subprocess.run([sys.executable,'-I','-B','-S','-c',code],stdout=subprocess.PIPE,stderr=subprocess.PIPE);self.assertEqual(p.returncode,2);self.assertEqual(json.loads(p.stdout)['state'],'REFUSED');self.assertEqual(p.stderr,b'')

 def index_only_head(self,path):
  # No filesystem case-collision assumptions or skips: build real Git objects.
  p=subprocess.run(['git','-C',str(self.repo),'hash-object','-w','--stdin'],input=b'fixture\n',stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
  self.run_git('-c','core.ignorecase=false','update-index','--add','--cacheinfo','100644',p.stdout.decode().strip(),path)
  tree=self.run_git('write-tree');head=self.run_git('commit-tree',tree,'-p',self.run_git('rev-parse','HEAD'),'-m','Synthetic index-only collision')
  return head
 def test_casefold_prefix_aliases_and_full_head_collisions_are_refused(self):
  for path in ('Docs/Reviews/new/final.md','DOCS/archive/new.txt','Tests/Fixtures/x.json','.GitHub/workflows/new.md','Executor/new.md','Tools/new.txt','docs/OPS/new.md'):
   with self.subTest(path=path):self.assertEqual(g.path_tier(path),'high')
  # The original path is unchanged in delta, but still participates in head.
  for existing,added in (('docs/Report.md','docs/report.md'),('docs/Reports/first.md','docs/reports/second.md')):
   with self.subTest(existing=existing,added=added):
    self.put(existing,'original\n');self.base=self.commit();head=self.index_only_head(added)
    with self.assertRaisesRegex(g.Refused,'CASEFOLD_HEAD_PATH_COLLISION'):g.classify_changes(self.repo,self.base,head)
    self.run_git('reset','--mixed','HEAD')
 def test_high_declaration_deletions_never_use_ordinary_exemption(self):
  for path in ('producer/unused_decl.py','executor/unused_decl.py','tests/fixtures/unused_decl.py','docs/archive/unused_decl.py','.agents/unused_decl.py','tools/root_unused_decl.py'):
   with self.subTest(path=path):
    self.put(path,'def spare():\n return 1\n');self.base=self.commit();(self.repo/path).unlink();head=self.commit()
    r=g.classify_changes(self.repo,self.base,head);self.assertEqual(r['paths'][path],'high');self.base=head
  # Real repository is not the tiny no-consumer fixture and fails closed.
  head=g.commit(ROOT,'HEAD');oid=g.git(ROOT,'rev-parse',head+':core/dashboard/board.py').decode().strip()
  self.assertFalse(g.unused_python_deletion(ROOT,head,'core/dashboard/board.py',{'before':{'mode':'100644','git_blob':oid},'after':None}))
 def test_new_ci_requires_marker_and_old_recovery_still_accepts_legacy(self):
  self.publish(legacy=True)
  self.assertEqual(self.m['risk'],'high')
  self.assertEqual(g.verify(self.repo,self.directory,self.pin,expected_base=self.base)['model'],'claude-opus-5-5')
  with self.assertRaisesRegex(g.Refused,'NEW_CI_REQUIRES_TIER_MARKER'):self.checked()
  self.setUp();self.publish()
  self.assertEqual(self.checked()['model'],'claude-sonnet-5-5')
  (self.repo/self.directory/'process.json').write_bytes(b'{}\n');self.commit()
  with self.assertRaises(g.Refused):self.checked()
 def release_index(self):
  # Explicit inert fact schema, independent of any current/PR160 index fields.
  # No service, consumer, Root, Drive, real release or adoption is represented.
  index_url='https://github.com/aba415319ming/quant-fabric/blob/'+('d'*40)+'/docs/RELEASES/index.json'
  events='/var/lib/quant-fabric-r51-engineering/events/inert-test-only/'
  return {'schema':'qf.release-source-index.v1','scope':'INERT_FIXTURE_NOT_ACTUAL_ADOPTION',
   'historical_source_index':{'includes':['Inert-Historical'],'scope':'INERT_HISTORY_ONLY','url':index_url},
   'previous_adopted_release_index':index_url,
   'releases':[{'role':'INERT Mini research fact','release':'inert-release-v1','source_commit':'a'*40,
    'adoption_event':events+'ADOPT_RESULT.json','adoption_ledger_revision':1,
    'freqtrade_version':'2026.10','platform':'linux/arm64','manifest_digest':'sha256:'+('c'*64),
    'adoption_observed_at':'2026-11-02T03:00:00Z','scope':'INERT_NOT_EXECUTION'}],
   'prepared_not_adopted':[{'role':'INERT Hub prepare fact','release':'inert-prepare-v1','source_commit':'b'*40,
    'state':'SOURCE_STAGED_PAIRED_CONTROL_PREPARED_NOT_LOADED','prepare_event':events+'PREPARE_RESULT.json',
    'prepare_ledger_revision':1,'scope':'INERT_NOT_ADOPTED'}]}
 def put_index(self,value):self.put(g.FACTUAL_RELEASE_INDEX,json.dumps(value,indent=2)+'\n')
 def test_factual_index_actual_cli_is_ci_only_without_retired_review(self):
  self.base=self.reviewed;value=self.release_index();self.put_index(value);self.base=self.commit()
  value['scope']='Updated factual navigation only; no runtime or adoption permission.';self.put_index(value);head=self.commit()
  args=[sys.executable,'-I','-B','-S',g.__file__,'verify-tiers','--repo',str(self.repo),'--head',head,'--expected-base',self.base,'--trusted-checker-sha256',self.pin]
  process=subprocess.run(args,capture_output=True)
  self.assertEqual(process.returncode,0,process.stderr);result=json.loads(process.stdout)
  self.assertEqual(result['state'],'CI_ONLY_VERIFIED');self.assertEqual(result['paths'],{g.FACTUAL_RELEASE_INDEX:'ci_only'})
  self.assertFalse(result['native_review_required']);self.assertIsNone(result['model']);self.assertFalse((self.repo/g.POINTER_PATH).exists())
  self.assertTrue(result['ci_only_is_not_deployment_or_business_permission'])
 def test_release_json_runtime_specs_and_mixed_changes_remain_high(self):
  self.base=self.reviewed;self.put_index(self.release_index());head=self.commit()
  for path in('docs/RELEASES/r55-current-report-r2.json','docs/RELEASES/r53-native-view-recheck-spec.json','docs/RELEASES/arbitrary.json'):
   with self.subTest(path=path):
    self.assertEqual(g.path_tier(path),'high')
    self.put(path,'{"command":"must-not-run"}\n');head=self.commit()
    self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'high')
  self.base=head;value=self.release_index();value['scope']='Another factual observation.';self.put_index(value);self.put('executor/consumer.py','v=1\n');head=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['paths'][g.FACTUAL_RELEASE_INDEX],'ci_only')
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'high')
 def test_factual_index_does_not_lower_rules_or_dependency_changes(self):
  self.base=self.reviewed;self.put_index(self.release_index());self.put('SOP.md','Rule meaning changed.\n');head=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'ordinary')
  self.put('requirements.txt','inert-dependency==1\n');head=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'high')
 def test_factual_index_unknown_or_behavior_fields_and_wrong_shapes_refuse(self):
  original=self.release_index()
  mutations=[
   lambda x:x.update(command='run-anything'),
   lambda x:x['releases'][0].update(gate={'new_entries_allowed':True}),
   lambda x:x['releases'][0].update(consumer={'path':'executor/consumer.py'}),
   lambda x:x['historical_source_index'].update(permissions=['root']),
   lambda x:x['prepared_not_adopted'][0].update(adopt_once=True),
   lambda x:x.update(releases={}),lambda x:x.update(scope=True),
   lambda x:x['releases'][0].update(adoption_ledger_revision=True),
   lambda x:x['releases'][0].update(source_commit='a'*39),
   lambda x:x['releases'][0].update(manifest_digest='latest'),
   lambda x:x['releases'][0].update(platform={'value':'linux/arm64'}),
   lambda x:x['releases'][0].update(adoption_observed_at='2026-11-02T03:00:00'),
   lambda x:x['prepared_not_adopted'][0].update(state='ADOPTED'),
  ]
  for index,mutate in enumerate(mutations):
   with self.subTest(index=index):
    value=copy.deepcopy(original);mutate(value)
    with self.assertRaisesRegex(g.Refused,'FACTUAL_RELEASE_INDEX_SCHEMA'):g.factual_release_index(g.canon(value))
 def test_factual_index_path_url_traversal_and_control_strings_refuse(self):
  original=self.release_index()
  events=['/tmp/evidence.json','/var/lib/quant-fabric-r51-engineering/events/../private.json',
   '/var/lib/quant-fabric-r51-engineering/events/a//e.json','/var/lib/quant-fabric-r51-engineering/events/%2e%2e/e.json']
  for event in events:
   with self.subTest(event=event):
    value=copy.deepcopy(original);value['releases'][0]['adoption_event']=event
    with self.assertRaisesRegex(g.Refused,'FACTUAL_RELEASE_INDEX_SCHEMA'):g.factual_release_index(g.canon(value))
  for url in('https://example.invalid/commit/index.json','https://github.com/aba415319ming/quant-fabric/blob/main/docs/RELEASES/index.json','https://github.com@evil.invalid/aba415319ming/quant-fabric/blob/'+('a'*40)+'/docs/RELEASES/index.json'):
   value=copy.deepcopy(original);value['previous_adopted_release_index']=url
   with self.assertRaisesRegex(g.Refused,'FACTUAL_RELEASE_INDEX_SCHEMA'):g.factual_release_index(g.canon(value))
  value=copy.deepcopy(original);value['scope']='line1\nline2'
  with self.assertRaisesRegex(g.Refused,'FACTUAL_RELEASE_INDEX_SCHEMA'):g.factual_release_index(g.canon(value))
 def test_factual_index_duplicate_keys_bounds_binary_and_before_image_refuse(self):
  for raw in(b'{"schema":"one","schema":"two"}',b'\xef\xbb\xbf{}',b' '*16385):
   with self.assertRaises(g.Refused):g.factual_release_index(raw)
  with self.assertRaises(UnicodeError):g.factual_release_index(b'\xff')
  original=self.release_index();bad=copy.deepcopy(original);bad['command']='must-not-be-laundered'
  self.put_index(bad);self.base=self.commit();self.put_index(original);head=self.commit()
  with self.assertRaisesRegex(g.Refused,'FACTUAL_RELEASE_INDEX_SCHEMA'):g.classify_changes(self.repo,self.base,head)
 def test_factual_index_alias_delete_and_executable_are_not_ci_only(self):
  for path in('Docs/RELEASES/index.json','docs/releases/index.json','docs/RELEASES/Index.json'):
   self.assertEqual(g.path_tier(path),'high')
  self.put_index(self.release_index());self.base=self.commit();(self.repo/g.FACTUAL_RELEASE_INDEX).unlink();head=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'high')
  self.put_index(self.release_index());self.base=self.commit();self.run_git('update-index','--chmod=+x',g.FACTUAL_RELEASE_INDEX)
  self.run_git('commit','-qm','Synthetic index mode fixture');head=self.run_git('rev-parse','HEAD')
  self.assertEqual(g.classify_changes(self.repo,self.base,head)['risk'],'high')
 def test_factual_index_full_head_case_collision_refuses(self):
  self.put_index(self.release_index());self.base=self.commit();head=self.index_only_head('docs/releases/index.json')
  with self.assertRaisesRegex(g.Refused,'CASEFOLD_HEAD_PATH_COLLISION'):g.classify_changes(self.repo,self.base,head)
if __name__=='__main__':unittest.main()
