"""Entry candidate tests; policy units stub historical IO, integration uses real pins.

No current publication receipt exists. These fixtures cannot activate entry,
register a producer, invoke research, contact Drive or claim business adoption.
"""
from pathlib import Path
import ast,copy,hashlib,importlib.util,json,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('entry_current',ROOT/'tools/validate_current_entry.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)
EXTRA=('producer/INTERFACE.md','docs/RELEASES/index.json','executor/USER_RUN.md','core/release_template.json',
 'tools/build_engineering_delivery.py','producer/node.example.json','producer/node_installation_v1.json',
 'docs/ops/mini-local-n1.md','producer/runtime_context_v1.py',
 E.R53_ARCHIVE+'/AGENTS.md','docs/sop/R53_MERGE_DIFF.md')
FILES=tuple(dict.fromkeys((*E.ACTIVE_DOCS,*E.CURRENT_SUPPORT,*EXTRA)))
HISTORY=E.historical_authority(ROOT)

def copy_fixture(root,git=False):
 for name in FILES:
  p=root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)
 for name in ('core/producer','core/runner','core/dashboard','adapters/windows','producer','executor'):
  (root/name).mkdir(parents=True,exist_ok=True)
 if git:
  subprocess.run(['git','init','--quiet',str(root)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  objects=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','--path-format=absolute','--git-path','objects']).decode().strip()
  (root/'.git/objects/info/alternates').write_text(objects+'\n',encoding='utf-8')
  a=E._sop_api
  (root/'.git/refs/tags'/a.R53_FIXED_TAG).write_text(a.R53_FIXED_TAG_OBJECT+'\n',encoding='utf-8')

class EntryCurrent(unittest.TestCase):
 def mutate(self,name,change):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root);p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
   p.write_text(change(p.read_text(encoding='utf-8')if p.exists()else''),encoding='utf-8')
   with patch.object(E._sop_api,'inspect_historical',return_value=copy.deepcopy(HISTORY)):
    return E.validate(root,check_record=False)
 def test_current_candidate_uses_historical_rules_but_is_not_current_adoption(self):
  r=E.validate(ROOT,check_record=False);self.assertTrue(r['ok'],r['issues'])
  self.assertEqual(r['authority_phase'],'HEADER_PUBLICATION_PENDING')
  self.assertEqual(r['authority_evidence_basis'],'OFFLINE_HISTORICAL')
  self.assertEqual(r['historical_authority_binding']['fixed_commit'],E._sop_api.R53_FIXED_COMMIT)
  self.assertNotEqual(hashlib.sha256((ROOT/'SOP.md').read_bytes()).hexdigest(),E._sop_api.R53_FIXED_SOP_SHA)
  for key in ('current_version_readback_verified','entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified'):
   self.assertIs(r[key],False)
 def test_historical_active_phase_or_false_version_flags_cannot_activate_candidate(self):
  for field,value in (('authority_phase','GIT_SINGLE_CANONICAL_EFFECTIVE'),('entry_step0_complete',True),
      ('business_or_consumer_adoption',True),('online_link_readback_verified',True),('ok',1)):
   altered=copy.deepcopy(HISTORY);altered[field]=value
   with self.subTest(field=field),patch.object(E._sop_api,'inspect_historical',return_value=altered):r=E.validate(ROOT,check_record=False)
   self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED');self.assertFalse(r['entry_step0_complete'])
  for field,value in (('fixed_commit','0'*40),('fixed_sop_sha256','0'*64),('current_sop_sha256','0'*64),('current_change_review_verified',True)):
   altered=copy.deepcopy(HISTORY);altered['authority_binding'][field]=value
   with self.subTest(field=field),patch.object(E._sop_api,'inspect_historical',return_value=altered):r=E.validate(ROOT,check_record=False)
   self.assertFalse(r['ok']);self.assertFalse(r['current_version_readback_verified'])
 def test_actual_corrupt_historical_receipt_refuses_without_online_or_business_claim(self):
  for data in ('[]','null','{}'):
   with self.subTest(data=data),tempfile.TemporaryDirectory()as td:
    root=Path(td)/'repo';copy_fixture(root,git=True)
    (root/E._sop_api.R53_AUTHORITY_RECEIPT).write_text(data,encoding='utf-8')
    r=E.validate(root,check_record=False);self.assertFalse(r['ok']);self.assertFalse(r['entry_step0_complete'])
 def test_five_line_resume_requires_main_readonly_cloud_and_current_sources(self):
  for needle in ('按AGENTS.md续接quant-fabric','OPERATING_LEDGER.json',E.CURRENT_ID,E.EVENT_FOLDER,'代码审查不读Hub/Drive'):
   with self.subTest(needle=needle):self.assertIn('r53_agents_contract',self.mutate('AGENTS.md',lambda s:s.replace(needle,'UNKNOWN'))['issues'])
  self.assertIn('r53_agents_contract',self.mutate('AGENTS.md',lambda s:s+'第六行\n')['issues'])
  self.assertIn('r53_claude_navigation',self.mutate('CLAUDE.md',lambda s:s+'第二行\n')['issues'])
 def test_stale_drive_authority_variants_are_rejected_but_candidate_description_is_valid(self):
  for bad in ('Drive为规则源','Drive仍是唯一权威','固定Drive作为规则正本','Git仍是候选'):
   with self.subTest(bad=bad):self.assertIn('stale_authority:AGENTS.md',self.mutate('AGENTS.md',lambda s:s.replace('缺源UNKNOWN',bad))['issues'])
  self.assertFalse(E.stale_authority('现役旧Git规则与本修订候选；未发布不能称本版现役'))
 def test_02_is_only_current_and_daily_must_be_same_source(self):
  for needle in (E.CURRENT_ID,'同一状态','as_of/window/revision'):
   with self.subTest(needle=needle):self.assertIn('current_single_source',self.mutate('docs/CURRENT_STATE.md',lambda s:s.replace(needle,'UNKNOWN'))['issues'])
  self.assertIn('current_retired_index',self.mutate('docs/CURRENT_STATE.md',lambda s:s+'ENTRY_SOURCE_INDEX')['issues'])
 def test_old_index_cannot_return_as_active_entry(self):
  self.assertIn('active_entry_index_retired',self.mutate('docs/ENTRY_SOURCE_INDEX.json',lambda _:'{}')['issues'])
 def test_owner_audit_verbatim_and_counterexample_history_cannot_be_replaced(self):
  self.assertIn('r53_owner_claude_verbatim',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('不用max','可用max'))['issues'])
  self.assertIn('r53_counterexample_content',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('反馈32行截断','同数占位'))['issues'])
  roles=(ROOT/'ROLES_SCOREBOARD.md').read_text();rows=[line for line in roles.splitlines()if line.startswith(('|代码|','|指令|','|执行|'))]
  self.assertLessEqual(len(rows),30);self.assertGreaterEqual(len(rows),10)
  self.assertIn('UNKNOWN',roles);self.assertIn('非Host现场',roles)
 def test_permanent_money_and_recovery_limits_reject_relaxations(self):
  cases=((16,'真钱默认关闭','真钱默认开启'),(16,'一个交易账户只有一个下单写者','多个下单写者'),
   (23,'≤50USDT','≤500USDT'),(25,'≤500USDT','≤5000USDT'),(25,'≤40%','≤50%'),
   (25,'≤10%','≤20%'),(25,'≤3倍','≤5倍'),(25,'UTC日界/分母','UTC日界'),
   (26,'平仓不反向开仓','平仓反向开仓'),(26,'禁提现','可提现'),(26,'不换ID盲重下','换ID重下'),
   (11,'保数据/账/去重/outbox','保配置'),(12,'移动不算回收','移动算回收'),
   (28,'满14完整日','满1日'),(32,'满14完整日无回滚需才重置','立即重置'))
  for number,old,new in cases:
   with self.subTest(number=number,old=old):
    self.assertIn('policy_boundary:S'+str(number),self.mutate('SOP.md',lambda s:s.replace(old,new))['issues'])
 def test_feedback_identity_cursor_and_separate_application_obligations_are_preserved(self):
  for n,needle in ((2,'类型引用不冒首GET原件'),(7,'禁跨源等同sequence/trade_id或假定连续'),
    (7,'持久处置再ACK'),(7,'未确认留≥7天/提前告警'),(7,'有据无漏才进游标'),
    (21,'反馈接收/处置/资格等待/后继分账'),(21,'应用另计')):
   with self.subTest(n=n,needle=needle):self.assertIn('policy_boundary:S'+str(n),self.mutate('SOP.md',lambda s:s.replace(needle,''))['issues'])
 def test_old_duties_and_owner_corrections_are_not_lost_to_shortening(self):
  for n,old,new in ((9,'包/轻量结果分账','共账'),(9,'80%告警背压','告警'),
    (9,'≥七天预计净产量余量实测后','预计足够'),(9,'4096条','8192条'),(9,'8192传输','9999传输'),(9,'8000000B','9000000B'),(13,'告警/暂停/有界退避并实测','告警/重试'),
    (14,'无在途且无有效等待','无在途或无有效等待'),(27,'无密钥、无工程定时','无密钥'),
    (32,'有据历史不完整降级不阻新研','历史不完整降级不阻新研')):
   with self.subTest(n=n,old=old):self.assertIn('policy_boundary:S'+str(n),self.mutate('SOP.md',lambda s:s.replace(old,new))['issues'])
 def test_lookahead_recursive_and_no_fake_economic_promotion_stay_required(self):
  for n,needle in ((8,'正负零交易/失败都保已试/多重检验分母'),(8,'<30笔经济证据不足且不晋级'),
    (20,'诊断包不晋级'),(24,'同冻结输入lookahead/recursive实际PASS'),(24,'双倍成本仍正')):
   with self.subTest(n=n):self.assertIn('policy_boundary:S'+str(n),self.mutate('SOP.md',lambda s:s.replace(needle,''))['issues'])
 def test_numbered_rule_length_includes_id_and_bytes_are_hard_capped(self):
  sop=(ROOT/'SOP.md').read_text();self.assertLessEqual(len(sop.encode()),10000)
  self.assertEqual(len(E.rule_sentences(sop)),37)
  for line in sop.splitlines():
   if line.startswith('S')and'. 'in line:self.assertLessEqual(len(line),150)
  changed=sop.replace('S35. ','S35. '+'a'*151)
  self.assertIn('sop_size_or_rule_length',E.policy_issues(changed,(ROOT/'ROLES_SCOREBOARD.md').read_text())[1])
 def test_readme_has_only_five_links_and_pipeline_stale_text_refuses(self):
  self.assertIn('r53_readme_five_links',self.mutate('README.md',lambda s:s+'\n[额外](docs/HISTORY.md)\n')['issues'])
  self.assertIn('Mini/research-01',(ROOT/'PIPELINE.md').read_text())
  self.assertIn('r53_pipeline_stale',self.mutate('PIPELINE.md',lambda s:s.replace('Mini/research-01','Mini待接替'))['issues'])
 def test_local_paths_and_missing_or_wrong_anchor_are_rejected(self):
  for old,new in (('../core/producer','../core/no-such-adapter'),('ops/mini-local-n1.md','ops/no-mac-installer.md')):
   with self.subTest(old=old):self.assertTrue(any(v.startswith('local_link_target:docs/ENGINEERING_CORE.md:')for v in self.mutate('docs/ENGINEERING_CORE.md',lambda s:s.replace(old,new))['issues']))
  self.assertIn('local_link_anchor:CLAUDE.md',self.mutate('CLAUDE.md',lambda s:s.replace('#代码审查claude','#missing'))['issues'])
 def test_publication_order_and_historical_scope_cannot_be_removed(self):
  for needle in ('新修订候选','独立同版回证','不证明当前在线'):
   with self.subTest(needle=needle):self.assertIn('version_publication_boundary',self.mutate('docs/VERSION_RELATIONSHIP.md',lambda s:s.replace(needle,''))['issues'])
 def test_current_workflow_covers_docs_originals_fullhistory_and_relevant_checks(self):
  for old,new,issue in (('fetch-depth: 0','fetch-depth: 1','r53_current_ci_full_history'),("- 'docs/**'",'', 'r53_ci_source_receipts')):
   with self.subTest(old=old):self.assertIn(issue,self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace(old,new))['issues'])
  command='python3 -I -B -S tests/test_r53_review_receipt_gate.py -v'
  self.assertIn('r53_ci_command:'+command,self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace(command,'true'))['issues'])
 def test_history_suites_stay_explicitly_historical(self):
  for name in ('test_entry_contract.py','test_r44_entry_contract.py'):
   tree=ast.parse((ROOT/'tests'/name).read_text());self.assertIn('not current acceptance',ast.get_docstring(tree))
   names=[n.name for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name.startswith('test_')]
   self.assertTrue(names);self.assertTrue(all(n.startswith('test_legacy_')for n in names))
 def test_historical_193_fragment_map_stays_original_not_new_policy_proof(self):
  text=(ROOT/E.R53_DRIVE_MAP).read_text();self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),E.R53_DRIVE_MAP_SHA)
  value=json.loads(text);self.assertEqual(sum(len(r['parts'])for r in value['rules']),193)
  old=subprocess.check_output(['git','-C',str(ROOT),'show',E._sop_api.R53_FIXED_COMMIT+':SOP.md']).decode()
  roles=subprocess.check_output(['git','-C',str(ROOT),'show',E._sop_api.R53_FIXED_COMMIT+':ROLES_SCOREBOARD.md']).decode()
  rules=dict(E.rule_sentences(old));self.assertEqual(E.drive_subclause_issues(text,rules,roles,old),[])
  for row in value['rules']:
   for part in row['parts']:
    target,needle=part['t'],part['n'];changed=dict(rules);r=roles
    if target=='ROLES':r=r.replace(needle,'')
    else:changed[int(target[1:])]=changed[int(target[1:])].replace(needle,'')
    self.assertIn('drive_clause_missing:D'+str(row['drive'])+':'+target,E.drive_subclause_issues(text,changed,r,old))
 def test_compact_record_is_strict_schema_count_hash_not_an_authority(self):
  result=E.validate(ROOT,check_record=False);record=E.pin_index(result['files'])
  self.assertEqual(set(record),{'schema','files_count','files_sha256'})
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root)
   # Record pins are content-only: this fixture has the exact current documents.
   for value in ([],None,dict(record,files_count=True),dict(record,unknown=1),dict(record,files_sha256='0'*64)):
    (root/'docs/DOCS_ENTRY_VALIDATION.json').write_text(json.dumps(value))
    with patch.object(E._sop_api,'inspect_historical',return_value=copy.deepcopy(HISTORY)):r=E.validate(root)
    self.assertIn('author_validation_pin_record_drift',r['issues'])
 def test_quiet_is_full_report_index_with_all_errors_identical_phase_and_exit(self):
  for result in (E.validate(ROOT,check_record=False),self.mutate('AGENTS.md',lambda s:s+'extra\n')):
   raw=E.report_bytes(result);q=E.quiet_report(result)
   self.assertEqual(q['full_report_sha256'],hashlib.sha256(raw).hexdigest());self.assertEqual(q['full_report_bytes'],len(raw))
   self.assertEqual(q['issues'],result['issues']);self.assertEqual(q['ok'],result['ok'])
   self.assertEqual(q['authority_phase'],result['authority_phase']);self.assertFalse(q['entry_step0_complete'])
   self.assertEqual(q['file_pins'],E.pin_index(result['files']));self.assertNotIn('files',q)
 def test_no_untracked_work_is_copied_into_bounded_policy_fixtures(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root)
   self.assertFalse((root/'.work').exists());self.assertLess(sum(p.stat().st_size for p in root.rglob('*')if p.is_file()),600000)
 def test_actual_cli_quiet_preserves_complete_default_bytes_errors_phase_and_exit(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root,git=True)
   argv=[sys.executable,'-I','-B',str(ROOT/'tools/validate_current_entry.py'),'--root',str(root)]
   record=subprocess.run(argv+['--write-record'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   self.assertEqual(record.returncode,0,record.stderr)
   for bad in (False,True):
    if bad:
     p=root/'AGENTS.md';p.write_text(p.read_text().replace(E.CURRENT_ID,'UNKNOWN'))
    full=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    quiet=subprocess.run(argv+['--quiet'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    self.assertEqual(full.returncode,int(bad));self.assertEqual(quiet.returncode,full.returncode)
    value=json.loads(full.stdout);q=json.loads(quiet.stdout)
    self.assertEqual(q['full_report_sha256'],hashlib.sha256(full.stdout).hexdigest())
    self.assertEqual(q['full_report_bytes'],len(full.stdout));self.assertEqual(q['issues'],value['issues'])
    self.assertEqual(q['authority_phase'],value['authority_phase']);self.assertFalse(q['entry_step0_complete'])
if __name__=='__main__':unittest.main(verbosity=2)
