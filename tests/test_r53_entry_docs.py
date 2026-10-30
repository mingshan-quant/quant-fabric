"""R53 C1 offline source checks; never establishes Drive or field adoption."""
from pathlib import Path
import ast,importlib.util,json,shutil,tempfile,unittest,subprocess
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('r53_entry',ROOT/'tools/validate_current_entry.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)
FIXTURE_FILES=(*E.ACTIVE_DOCS,'tools/validate_current_entry.py','tests/test_entry_contract.py',
 'tests/test_r44_entry_contract.py','tests/test_r53_entry_docs.py','tools/pipeline_diagram.py',
 'tools/check_repository_budget.py','.github/workflows/entry-contract.yml',
 'docs/sop/R53_MERGE_DIFF.md',E.R53_DRIVE_MAP,E.R53_AUTHORITY_RECEIPT,E.R53_COLD_READ,E.R53_POINTER_RAW,E.R53_ARCHIVE+'/docs/ENTRY_SOURCE_INDEX.json',
 'producer/INTERFACE.md','docs/RELEASES/index.json','executor/USER_RUN.md',
 'core/release_template.json','tools/build_engineering_delivery.py','producer/node.example.json',
 'producer/node_installation_v1.json',E.R53_ARCHIVE+'/AGENTS.md')

def copy_fixture(root):
 for name in FIXTURE_FILES:
  target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
  shutil.copyfile(ROOT/name,target)
 for directory in E.R53_ENGINEERING_DIRS:(root/directory).mkdir(parents=True,exist_ok=True)
 # Metadata-only test repository. No product tree or hidden work is copied;
 # immutable published objects come from the actual checkout's object store.
 subprocess.run(['git','init','--quiet',str(root)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 objects=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','--path-format=absolute','--git-path','objects']).decode().strip()
 (root/'.git/objects/info/alternates').write_text(objects+'\n')
 (root/'.git/refs/tags'/E.R53_FIXED_TAG).write_text(subprocess.check_output(['git','-C',str(ROOT),'rev-parse','refs/tags/'+E.R53_FIXED_TAG]).decode())

class EntryR53(unittest.TestCase):
 def mutate(self,name,change):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root)
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
   text=p.read_text() if p.exists() else '';p.write_text(change(text));return E.validate(root,check_record=False)
 def test_mutations_exclude_untracked_work_and_cleanup_each_copy(self):
  with tempfile.TemporaryDirectory()as td:
   source=Path(td)/'source';copy_fixture(source)
   unrelated=source/'.work/dev-venv/unrelated.bin';unrelated.parent.mkdir(parents=True)
   with unrelated.open('wb')as stream:stream.truncate(2*1024*1024)
   seen=[];validate=E.validate
   def inspect(root,check_record):
    seen.append(root)
    self.assertFalse((root/'.work').exists())
    self.assertLess(sum(p.stat().st_size for p in root.rglob('*')if p.is_file()),500000)
    return validate(root,check_record=check_record)
   with patch.dict(globals(),{'ROOT':source}),patch.object(E,'validate',side_effect=inspect):
    result=self.mutate('AGENTS.md',lambda s:s+'第六行\n')
   self.assertIn('r53_agents_contract',result['issues']);self.assertEqual(len(seen),1)
   self.assertFalse(seen[0].exists())
 def test_effective_rule_authority_has_no_business_adoption_claim(self):
  r=E.validate(ROOT,check_record=False);self.assertTrue(r['ok'],r['issues'])
  self.assertEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE')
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
 def test_s25_s26_operating_boundaries_are_not_silently_optional(self):
  for number,clause in ((25,'UTC日界'),(25,'持续管理存量'),(26,'平仓不反向开仓'),(26,'限实际出口IP')):
   def remove(text):
    lines=text.splitlines(True);hits=[i for i,line in enumerate(lines)if line.startswith('S'+str(number)+'. ')]
    self.assertEqual(len(hits),1);self.assertIn(clause,lines[hits[0]])
    lines[hits[0]]=lines[hits[0]].replace(clause,'');return ''.join(lines)
   with self.subTest(number=number,clause=clause):
    self.assertIn('money_boundary:S'+str(number),self.mutate('SOP.md',remove)['issues'])
 def test_six_restored_old_git_clauses_have_explicit_preservation_checks(self):
  for number,clause in ((4,'实际能力、授权、采用和签名'),(6,'不复活旧一次性试验帽'),
     (11,'资金、账户、风控、订单写者、密钥及改变这些边界的规则走完整分证'),
     (27,'配置原文核收后纳入tools/cloud固定版本'),(32,'不迁214'),
     (34,'工具等待、平台中断和任务结束据日志分记且未知就写UNKNOWN')):
   with self.subTest(number=number):
    self.assertIn(clause,(ROOT/'SOP.md').read_text())
    self.assertIn('preserved_boundary:S'+str(number),self.mutate('SOP.md',lambda s:s.replace(clause,''))['issues'])
 def test_archived_legacy_tests_are_named_as_history_in_test_logs(self):
  for name in ('test_entry_contract.py','test_r44_entry_contract.py'):
   tree=ast.parse((ROOT/'tests'/name).read_text());header=ast.get_docstring(tree)
   self.assertIn('HISTORICAL R44',header);self.assertIn('not current acceptance',header)
   tests=[node.name for node in ast.walk(tree)if isinstance(node,ast.FunctionDef)and node.name.startswith('test_')]
   self.assertTrue(tests);self.assertTrue(all(name.startswith('test_legacy_')for name in tests))
   self.assertFalse(any(isinstance(node,ast.ClassDef)and node.name=='CurrentEntries'for node in ast.walk(tree)))
 def test_all_19_drive_rules_and_193_source_fragments_are_pinned(self):
  text=(ROOT/E.R53_DRIVE_MAP).read_text()
  value=json.loads(text)
  self.assertEqual([r['drive']for r in value['rules']],list(range(1,20)))
  self.assertEqual(sum(len(r['parts'])for r in value['rules']),193)
  self.assertIn('drive_subclause_source_changed',self.mutate(E.R53_DRIVE_MAP,lambda s:s.replace('UNKNOWN/HELD不清零','UNKNOWN不清零'))['issues'])
 def test_drive_reconciliation_rollback_and_terminal_boundaries_cannot_disappear(self):
  for clause,drive in (('对账异常停新开',16),('未知订单不换ID盲重下',16),
    ('失败只回退兼容代码与配置而保数据、账、去重和outbox且不倒账或成交',11),('终态且订单对平才算结果',7),
    ('UNKNOWN/HELD不清零',9),('输出白名单及敏感键递归屏蔽',13),
    ('页面、日报和02按as_of/window/revision对平',14),('source_at不随刷新变化',14)):
   with self.subTest(clause=clause):
    result=self.mutate('SOP.md',lambda s:s.replace(clause,''))
    self.assertTrue(any(x.startswith('drive_clause_missing:D'+str(drive)+':')for x in result['issues']),result['issues'])
 def test_each_preservation_check_refuses_its_deleted_target(self):
  text=(ROOT/E.R53_DRIVE_MAP).read_text()
  value=json.loads(text)
  rules=dict(E.rule_sentences((ROOT/'SOP.md').read_text()));roles=(ROOT/'ROLES_SCOREBOARD.md').read_text()
  for row in value['rules']:
   for part in row['parts']:
    target,needle=part['t'],part['n']
    with self.subTest(drive=row['drive'],target=target,needle=needle):
     changed=dict(rules);changed_roles=roles
     if target=='ROLES':changed_roles=roles.replace(needle,'')
     else:changed[int(target[1:])]=changed[int(target[1:])].replace(needle,'')
     self.assertIn('drive_clause_missing:D'+str(row['drive'])+':'+target,E.drive_subclause_issues(text,changed,changed_roles,(ROOT/'SOP.md').read_text()))
 def test_current_workflow_is_checked_separately_from_historical_fixture(self):
  self.assertIn('r53_current_ci_full_history',self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace('fetch-depth: 0','fetch-depth: 1'))['issues'])
  self.assertIn('r53_ci_pipeline_tests',self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace('python3 -I -B tests/test_pipeline_diagram.py -v','true'))['issues'])
 def test_active_display_spelling_does_not_scan_comparison_or_code(self):
  self.assertIn('r53_active_display_spelling:ROLES_SCOREBOARD.md',self.mutate('ROLES_SCOREBOARD.md',lambda s:s.replace('研究工蜂一号＋唯一Main','研究工峰＋唯一Main'))['issues'])
  self.assertNotIn('r53_active_display_spelling:PIPELINE.md',self.mutate('PIPELINE.md',lambda s:s.replace('勿写研究工蜂·一号','勿写研究工蜂·一号/研究工峰'))['issues'])
 def test_r5_specialist_corrections_refuse_real_deleted_or_softened_clauses(self):
  for number,clause in ((2,'先核最后调用、当前进程与版本'),(3,'沿固定包独写Windows现场'),(4,'模型四层、原证和能力日期按ROLES记录'),(6,'扫描既有batch只证取件'),(6,'调参或凑产量'),(7,'不假定为连续传输序号'),(7,'且不盲重算'),(10,'通信须沿'),(10,'一次性导出仅在受限工件传输不可用时'),(11,'独立写面PR和确定性CI'),(11,'单实例CAS'),(14,'无在途且无有效等待'),(15,'回测、'),(15,'TEST与经济分列'),(16,'一个交易账户只有一个下单写者'),(17,'Git仅存源码'),(17,'PID或机器路径'),(17,'不删首阻、UNKNOWN或源时刻'),(28,'满14完整日'),(28,'恢复资料独立保管'),(29,'00与检查器同批迁移'),(36,'获GO前不得发布或采用该降级')):
   with self.subTest(number=number,clause=clause):
    self.assertIn('r5_preserved_boundary:S'+str(number),self.mutate('SOP.md',lambda s:s.replace(clause,''))['issues'])
 def test_drive_preamble_and_tail_keep_effective_owner_fixed_id_and_pointers(self):
  for clause,target in (('01最新有效Owner原话优先','HEAD'),('原Drive固定ID不变','S29'),('producer/INTERFACE.md','TAIL'),('docs/HISTORY.md','TAIL')):
   with self.subTest(clause=clause):
    self.assertIn('drive_framing_missing:'+target,self.mutate('SOP.md',lambda s:s.replace(clause,''))['issues'])
 def test_mapping_cannot_claim_preserved_without_needle_or_with_blanket_evidence(self):
  text=(ROOT/E.R53_DRIVE_MAP).read_text()
  for before,after in (('"n":"G2看新任务采用后改善与单位成本"','"n":""'),('"s":"P","t":"S1"','"s":"P","e":"R53_NAVIGATION","t":"S1"')):
   with self.subTest(before=before):
    issues=self.mutate(E.R53_DRIVE_MAP,lambda s:s.replace(before,after,1))['issues']
    self.assertTrue(any(x.startswith('drive_clause_missing:')or x=='drive_subclause_map_invalid'for x in issues),issues)
 def test_current_ci_requires_gate_workflow_and_dashboard_tests(self):
  for command,reason in (('python3 -I -B -S tests/test_r53_review_workflow.py -v','r53_ci_review_workflow_tests'),('python3 -I -B tests/test_r40_windows_board.py -v','r53_ci_dashboard_tests'),('python3 -I -B -S tests/test_r53_review_receipt_gate.py -v','r53_ci_review_gate_tests')):
   with self.subTest(command=command):
    self.assertIn(reason,self.mutate('.github/workflows/entry-contract.yml',lambda s:s.replace(command,'true'))['issues'])
 def test_split_mapping_keeps_exact_original_json_bytes_and_all_193_fragments(self):
  raw=(ROOT/E.R53_DRIVE_MAP).read_bytes()
  self.assertEqual(E.hashlib.sha256(raw).hexdigest(),'b3e102ee3f68f59b9591d88478cf6ab34d22487569856c546ed3916664fe93de')
  self.assertIn('R53_DRIVE_SUBCLAUSE_MAP.json',(ROOT/'docs/sop/R53_MERGE_DIFF.md').read_text())
  self.assertNotIn('r53-drive-subclause-map:start',(ROOT/'docs/sop/R53_MERGE_DIFF.md').read_text())
  self.assertIn('drive_subclause_map_bytes_changed',self.mutate(E.R53_DRIVE_MAP,lambda s:s+'\n')['issues'])
 def test_r6_preserved_rating_recovery_and_retained_replacement_subclauses(self):
  clauses={2: ('再处理首断点', '更新原账与01/02并登记候选'),
   10: ('停领取同此限定',),
   17: ('不复制每次前像',),
   19: ('同因两小时无新证',),
   20: ('同一经济候选修订链',
        'L2及适用多重检验',
        '至少14天成本后为正的前向影子',
        '中枢模拟同向',
        'Owner依既有准入启用小额实盘',
        '启用、成交及经济结果另列',
        '诊断包不得晋级'),
   21: ('反馈真实改变决定并采用', '采用后可比窗改善', '每实测CPU小时合格候选数周环比提升', '改变、采用、改善分证', 'NO_CHANGE不升改变决定等级'),
   22: ('真实任务与覆盖记录',
        '24小时无人催续',
        '7天仅资金或方向需Owner介入',
        '观察按原起点收证且到时不自动通过',
        '故障与无证空档不靠重开时钟洗掉',
        '连续72小时零MacBook才退应急',
        '停工不算'),
   28: ('归档非秘密配置',),
   30: ('按已登记首次执行时刻计24小时且不重置', '真实隔离与准入', '包含修复的固定版keyless TEST', '与原事故、账和观察窗分别保留'),
   36: ('R53令立即吸收',)}
  for number,needles in clauses.items():
   for needle in needles:
    with self.subTest(number=number,needle=needle):
     def remove(text):
      lines=text.splitlines(True)
      for j,line in enumerate(lines):
       if line.startswith('S'+str(number)+'. '):
        self.assertIn(needle,line);lines[j]=line.replace(needle,'')
      return ''.join(lines)
     self.assertIn('r6_preserved_boundary:S'+str(number),self.mutate('SOP.md',remove)['issues'])
 def test_version_navigation_requires_actual_cutover_and_amendment_boundary(self):
  self.assertIn('r6_version_navigation_phase',self.mutate('docs/VERSION_RELATIONSHIP.md',lambda s:s.replace('1927切换回证','UNKNOWN'))['issues'])
 def test_main_reviewer_and_cloud_routes_cannot_revert_to_old_authority(self):
  for before in ('只读代码审查','云切片',E.R53_EVENT_FOLDER):
   with self.subTest(before=before):
    self.assertIn('r53_active_authority_and_role_routes',self.mutate('AGENTS.md',lambda s:s.replace(before,'UNKNOWN'))['issues'])
  self.assertIn('r53_active_authority_and_role_routes',self.mutate('AGENTS.md',lambda s:s+'Drive为规则源')['issues'])
 def test_original_effective_cutover_cannot_be_replaced_by_a_template(self):
  self.assertIn('r53_effective_authority_original_evidence',self.mutate(E.R53_AUTHORITY_RECEIPT,lambda s:s.replace('GIT_SOP_SINGLE_CANONICAL_AUTHORITY_EFFECTIVE','NOT_RUN'))['issues'])
 def test_one_character_sop_drift_is_unpublished_not_current(self):
  r=self.mutate('SOP.md',lambda s:s.replace('原Mission','原MissioN',1))
  self.assertIn('sop_unpublished_amendment_claimed_current',r['issues'])
  self.assertNotEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE')
 def test_main_fulltext_and_fixed_drive_id_preamble_are_not_replaceable(self):
  for old,new in (('生效切换须Main风险审查','生效切换须风险审查'),('Drive固定ID指针全文回读','Drive固定ID指针回读'),('Drive固定ID指针全文回读','同ID指针全文回读')):
   with self.subTest(old=old,new=new):
    self.assertIn('drive_framing_missing:HEAD',self.mutate('SOP.md',lambda s:s.replace(old,new,1))['issues'])
 def test_actual_tag_object_chain_is_required(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root)
   (root/'.git/refs/tags'/E.R53_FIXED_TAG).write_text(E.R53_FIXED_COMMIT+'\n')
   r=E.validate(root,check_record=False)
   self.assertIn('r53_effective_authority_original_evidence',r['issues'])
   self.assertNotEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE')
 def test_original_cold_pointer_and_review_subject_are_all_required(self):
  for name,change in ((E.R53_COLD_READ,lambda s:s+'\n'),(E.R53_POINTER_RAW,lambda s:s+'\n'),(E.R53_AUTHORITY_RECEIPT,lambda s:s.replace('7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110','0'*64))):
   with self.subTest(name=name):
    self.assertIn('r53_effective_authority_original_evidence',self.mutate(name,change)['issues'])
 def test_stale_authority_claims_refuse_but_legitimate_candidates_remain(self):
  for name in E.ACTIVE_DOCS:
   if name in ('SOP.md','docs/HISTORY.md'):continue
   for phrase in ('以Drive为准','Git为候选','切换全文回读前以Drive作为规则源'):
    with self.subTest(name=name,phrase=phrase):
     def inject(s):
      # PIPELINE is already within five bytes of its 3000B cap. Replace its
      # longer introductory sentence, so this tests authority rather than size.
      return s.replace('13键映射7生产/5管理。提交[工位:中文名]。Mini/Hub。',phrase)if name=='PIPELINE.md'else phrase+'\n'+s
     self.assertIn('stale_active_rule_authority:'+name,self.mutate(name,inject)['issues'])
  r=self.mutate('docs/ENGINEERING_CORE.md',lambda s:s+'\n未发布修订仅为候选，不作现役规则。\n')
  self.assertFalse(any(x.startswith('stale_active_rule_authority:')for x in r['issues']),r['issues'])
 def test_engineering_directories_and_recovery_links_are_real_targets(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td)/'repo';copy_fixture(root);shutil.rmtree(root/'core/runner')
   self.assertIn('engineering_directory_missing:core/runner',E.validate(root,check_record=False)['issues'])
  text=(ROOT/'docs/ENGINEERING_CORE.md').read_text()
  self.assertIn('(RELEASES/index.json)',text);self.assertIn('(../executor/USER_RUN.md)',text);self.assertIn('(HISTORY.md)',text)
  self.assertIn('S33',(ROOT/'AGENTS.md').read_text())
if __name__=='__main__':unittest.main(verbosity=2)
