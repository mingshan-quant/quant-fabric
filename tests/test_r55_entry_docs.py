"""Current navigation counterexamples; no historical authority or business IO."""
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('entry_r55',ROOT/'tools/validate_current_entry.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)

class CurrentEntry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in E.CURRENT_DOCS:
            dst=self.root/name;dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/name,dst)
        for name in E.CURRENT_DOCS:
            for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',(ROOT/name).read_text()):
                u=urlsplit(target)
                if u.scheme or not u.path:continue
                src=((ROOT/name).parent/unquote(u.path)).resolve()
                dst=self.root/src.relative_to(ROOT)
                if src.is_dir():dst.mkdir(parents=True,exist_ok=True)
                else:
                    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
    def issues(self):return E.validate(self.root,check_record=False)['issues']
    def test_current_works_without_retired_api_or_authority_files(self):
        with patch.object(E,'source_file',wraps=E.source_file) as reader:
            self.assertFalse(self.issues())
        self.assertEqual([call.args[1] for call in reader.call_args_list],list(E.CURRENT_DOCS))
        # A standalone import without r53_sop_authority.py must work.
        script=self.root/'entry.py';shutil.copyfile(ROOT/'tools/validate_current_entry.py',script)
        p=subprocess.run([sys.executable,'-I','-B',str(script),'--root',str(self.root)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        value=json.loads(p.stdout);self.assertFalse(value['business_or_consumer_adoption'])
        self.assertNotIn('sha256',value['files'][0])
    def test_history_is_optional_but_its_links_must_exist(self):
        self.assertNotIn('docs/VERSION_RELATIONSHIP.md',E.CURRENT_DOCS)
        version=self.root/'docs/historical-result.json'
        # History links still require a target, but not an authority/state check.
        history=self.root/'docs/HISTORY.md'
        history.write_text(history.read_text()+'\n[历史结果](historical-result.json)\n')
        version.write_text('历史：Drive为规则源、Git为候选。\n')
        self.assertFalse(self.issues())
        version.unlink()
        self.assertTrue(any(x.startswith('local_link_target:docs/HISTORY.md:') for x in self.issues()))
        history=self.root/'docs/HISTORY.md'
        history.write_text(re.sub(r'\[[^\]]+\]\([^)]*historical-result\.json[^)]*\)', '历史原件',history.read_text()))
        self.assertFalse(self.issues())
    def test_history_cannot_reopen_old_execution_navigation(self):
        history=self.root/'docs/HISTORY.md';original=history.read_text()
        targets=(
            'https://github.com/aba415319ming/quant-fabric/blob/a5a8332e6f1e581c5822b92b2c5aa7f21b238e3c/docs/archive/entry-pre-r53-9a8a0d9e/AGENTS.md',
            'https://github.com/aba415319ming/quant-fabric/blob/main/docs/ENTRY_SOURCE_INDEX.json',
            'https://raw.githubusercontent.com/aba415319ming/quant-fabric/6959856e05ef37fe73bd5867a85218bdd028ccdd/SOP.md')
        for target in targets:
            with self.subTest(target=target):
                history.write_text(original+'\n[旧入口]('+target+')\n')
                self.assertIn('retired_entry_dependency:docs/HISTORY.md:'+target,self.issues())
        history.write_text(original+'\n[现役](https://github.com/aba415319ming/quant-fabric/blob/main/AGENTS.md)\n'
            '[候选规则原件](https://github.com/aba415319ming/quant-fabric/blob/3c4044cd1e4867ed6f8523c3bec1a86a145826d2/SOP.md)\n'
            '[旧源码](https://github.com/aba415319ming/quant-fabric/blob/6959856e05ef37fe73bd5867a85218bdd028ccdd/producer/contract_v1.py)\n')
        self.assertFalse(self.issues())
        self.assertFalse(E.validate(self.root)['online_link_readback_verified'])
    def test_missing_oversize_and_symlink_entry_fail(self):
        p=self.root/'SOP.md';raw=p.read_bytes();p.unlink()
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
        p.write_bytes(b'x'*(65537))
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
        readme=self.root/'README.md';readme.write_bytes(b'x'*4097)
        self.assertFalse(any(x.startswith('entry_read:README.md') for x in self.issues()))
        p.unlink();target=self.root/'original.md';target.write_bytes(raw);p.symlink_to(target)
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
    def test_readable_multiline_entry_keeps_navigation_checks(self):
        p=self.root/'SOP.md';p.write_text('# SOP\n## 总则\n'+('原文'*80)+'\nS1.合成条款。\n')
        self.assertFalse(self.issues())
        p=self.root/'SOP.md';p.write_text(p.read_text()+'\n- '+('文'*151)+'\n')
        self.assertFalse(self.issues())
        p=self.root/'AGENTS.md';p.write_text(p.read_text().replace('；','；\n'))
        self.assertGreater(len(p.read_text().splitlines()),5)
        self.assertFalse(self.issues())
        p.write_text(p.read_text()+'\n[原件](missing.md)\n')
        self.assertIn('local_link_target:AGENTS.md:missing.md',self.issues())
    def test_rebuild_navigation_is_checked_as_an_active_reader(self):
        p=self.root/'docs/REBUILD.md'
        p.write_text(p.read_text()+'\n[恢复原件](missing-backup.json)\n')
        self.assertIn('local_link_target:docs/REBUILD.md:missing-backup.json',self.issues())
    def test_local_links_same_file_anchors_and_escape(self):
        p=self.root/'README.md';original=p.read_text()
        for target,reason in [('missing.md','local_link_target:'),('#missing','local_link_anchor:'),
                              ('../outside.md','local_link_target:'),('ROLES_SCOREBOARD.md#missing','local_link_anchor:')]:
            with self.subTest(target=target):
                p.write_text(original+'\n[反例]('+target+')\n')
                self.assertTrue(any(x.startswith(reason) for x in self.issues()))
        p.write_text(original+'\n[本页](#quant-fabric)\n')
        self.assertFalse(self.issues())
    def test_stale_authority_and_retired_link_rejected_but_history_kept(self):
        p=self.root/'AGENTS.md';original=p.read_text()
        # Obsolete authority is rejected independently of prose length.
        p.write_text('Drive为规则源、Git为候选；[SOP](SOP.md)\n')
        self.assertIn('stale_active_state:AGENTS.md',self.issues())
        retired=self.root/'docs/ENTRY_SOURCE_INDEX.json';retired.write_text('{}')
        p.write_text('[退役索引](docs/ENTRY_SOURCE_INDEX.json)\n')
        self.assertIn('retired_entry_dependency:AGENTS.md',self.issues())
        p.write_text(original)
        h=self.root/'docs/HISTORY.md';h.write_text(h.read_text()+'\n历史引文：Drive为规则源、Git为候选。\n')
        self.assertFalse(self.issues())
    def test_practical_source_reader_keeps_input_and_path_boundaries(self):
        with self.assertRaises(ValueError):E.source_file(self.root,'../outside')
        with self.assertRaises(ValueError):E.source_file(self.root,'SOP.md',1)


QUEUE='https://github.com/aba415319ming/quant-fabric/issues/233'
# Stable wording that looks volatile but is not: the queue itself, rule numbers, ratios,
# window lengths, recurring clock times and the monthly schedule.
STABLE=('# 规则\n任务看[#233]('+QUEUE+')与#233顶部；按S24/S25、S11/S14与G1/O1/G2核，匹配<2/3即停，'
    '观察窗6/12小时；每3小时:39，JST 07:10前投递，避06:30—07:30，每月1日换卷，≥14天，研究实占核/18。\n'
    '未接受的建议照记，未接续的回原项，待建立的联系另列；GPT按本席正文，不写具体模型名。\n')

class RuleDocsVolatile(unittest.TestCase):
    """--strict: rule documents keep rules; state goes to #233, dated quotes to HISTORY."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in dict.fromkeys(E.CURRENT_DOCS+E.RULE_DOCS):
            dst=self.root/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_text(STABLE)
        # In-process checks run against an empty exception list unless a test passes its own.
        self.real_allow=dict(E.VOLATILE_ALLOW)
        p=patch.object(E,'VOLATILE_ALLOW',{});p.start();self.addCleanup(p.stop)
    def put(self,text,name='SOP.md'):(self.root/name).write_text(STABLE+text+'\n')
    def issues(self,allow=None):return E.validate_volatile(self.root,allow={} if allow is None else allow)['issues']
    def test_stable_wording_and_default_run_stay_clean(self):
        self.assertEqual(self.issues(),[])
        self.assertTrue(E.validate(self.root,strict=True)['ok'])
        # The default run neither reads the extra rule documents nor reports rule text.
        self.put('11/23已装；见#949。')
        with patch.object(E,'source_file',wraps=E.source_file) as reader:value=E.validate(self.root)
        self.assertEqual([call.args[1] for call in reader.call_args_list],list(E.CURRENT_DOCS))
        self.assertTrue(value['ok']);self.assertNotIn('volatile_counts',value);self.assertNotIn('fix',value)
        strict=E.validate(self.root,strict=True)
        self.assertFalse(strict['ok']);self.assertEqual(strict['volatile_counts'],{'SOP.md':{'volatile_date':1,'volatile_issue_ref':1}})
    def test_each_volatile_kind_has_its_own_code_line_and_fix(self):
        cases=[
            ('volatile_comment_link','[原话]('+QUEUE+'#issuecomment-7250658418)',['issuecomment-7250658418']),
            ('volatile_comment_link','单取 `/issues/comments/7111109122`',['/issues/comments/7111109122']),
            ('volatile_issue_ref','互督在#949，方案见PR #1027、#12345。',['#949','#1027','#12345']),
            ('volatile_issue_ref','[旧卷](https://github.com/aba415319ming/quant-fabric/issues/228)与'
                '[原PR](https://github.com/aba415319ming/quant-fabric/pull/723)',['/issues/228','/pull/723']),
            ('volatile_date','Owner11/06已授权；12/02 18:00验；“11-23 04:34”条；2026-12-03起；'
                '引擎2026.11；2025 Q4；12月为新卷；2026年11月决定；3月5日。',
                ['11/06','12/02 18:00','11-23 04:34','2026-12-03','2026.11','2025 Q4','12月','2026年11月','3月5日']),
            ('volatile_model_name','①用Opus档high，③用Sonnet档medium；GPT-6、gpt-5.5、Astra；xhigh与Ultra不等同。',
                ['Opus','档high','Sonnet','档medium','GPT-6','gpt-5.5','Astra','xhigh','Ultra']),
            ('volatile_build_state','未接前为待实现；当前无读者；#233已合未装；尚未装机；待建能力；尚未接线。',
                ['未接','待实现','当前无读者','已合未装','尚未装','待建']),
        ]
        for code,text,found in cases:
            with self.subTest(code=code,text=text):
                self.put(text);got=self.issues()
                self.assertEqual({x.split(':')[0] for x in got},{code})
                # STABLE is three lines, so the injected sentence is line 4.
                self.assertEqual([x.split(' → ')[0] for x in got],[code+':SOP.md:4:'+hit for hit in found])
                self.assertTrue(all(x.endswith('移到#233正文或docs/HISTORY.md') for x in got))
        self.assertIn('#233正文或docs/HISTORY.md',E.validate_volatile(self.root)['fix'])
        self.assertIn('VOLATILE_ALLOW',E.validate_volatile(self.root)['fix'])
    def test_scope_is_rule_documents_outside_code_fences(self):
        dated='11/23原话见#949，当时用Opus，待实现。\n'
        # HISTORY and the other navigation files keep dated material.
        for name in ('docs/HISTORY.md','docs/REBUILD.md','deploy/README.md'):(self.root/name).write_text(STABLE+dated)
        self.assertEqual(self.issues(),[])
        self.put('```text\n'+dated+'```\n后文12/03。',name='README.md')
        self.assertEqual([x.split(' → ')[0] for x in self.issues()],['volatile_date:README.md:7:12/03'])
        for name in E.RULE_DOCS:
            with self.subTest(name=name):
                self.put('');self.put(dated,name=name)
                self.assertEqual({x.split(':')[1] for x in self.issues()},{name})
                self.put('',name=name)
        (self.root/'docs/overview.md').unlink()
        self.assertEqual(self.issues(),['entry_read:docs/overview.md:FileNotFoundError'])
    def test_allowlist_is_exact_per_file_reasoned_and_cannot_go_stale(self):
        self.put('机器未出的写"未接"；组合能力未接。',name='docs/CLAUDE_AUDIT.md')
        allow={'docs/CLAUDE_AUDIT.md':{'写"未接"':'报表用词规则，不描述建设状态'}}
        # Only the excused sentence is kept; the same word elsewhere is still reported.
        self.assertEqual([x.split(' → ')[0] for x in self.issues(allow)],['volatile_build_state:docs/CLAUDE_AUDIT.md:4:未接'])
        self.put('机器未出的写"未接"。',name='docs/CLAUDE_AUDIT.md');self.assertEqual(self.issues(allow),[])
        # Another file's exception does not apply here.
        self.put('机器未出的写"未接"。');self.assertEqual(len(self.issues(allow)),1);self.put('')
        with patch.object(E,'VOLATILE_ALLOW',allow):self.assertTrue(E.validate(self.root,strict=True)['ok'])
        self.assertFalse(E.validate(self.root,strict=True)['ok'])
        self.put('该词已删。',name='docs/CLAUDE_AUDIT.md')
        self.assertTrue(self.issues(allow)[0].startswith('volatile_allow_unused:docs/CLAUDE_AUDIT.md:写"未接"'))
        self.put('写"未接"。',name='docs/CLAUDE_AUDIT.md')
        for reason in ('','  '):
            self.assertTrue(self.issues({'docs/CLAUDE_AUDIT.md':{'写"未接"':reason}})[0].startswith('volatile_allow_reason:'))
        self.assertTrue(self.issues({'docs/HISTORY.md':{'11/23':'历史'}})[0].startswith('volatile_allow_unused:docs/HISTORY.md'))
    def test_strict_is_opt_in_on_the_command_line(self):
        self.put('12/03 00:22 现场见#949。',name='PIPELINE.md')
        # The script itself loads the repository's real exceptions, so their sentences must exist here.
        for name,kept in self.real_allow.items():(self.root/name).write_text(STABLE+'\n'.join(kept)+'\n')
        base=[sys.executable,'-I','-B',str(ROOT/'tools/validate_current_entry.py'),'--root',str(self.root)]
        p=subprocess.run(base,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout);self.assertEqual(json.loads(p.stdout)['issues'],[])
        p=subprocess.run(base+['--strict'],capture_output=True,text=True)
        self.assertEqual(p.returncode,1,p.stderr+p.stdout);value=json.loads(p.stdout)
        self.assertEqual([x.split(' → ')[0] for x in value['issues']],
            ['volatile_issue_ref:PIPELINE.md:4:#949','volatile_date:PIPELINE.md:4:12/03 00:22'])
        self.assertEqual(value['volatile_counts'],{'PIPELINE.md':{'volatile_issue_ref':1,'volatile_date':1}})
    def test_repository_rule_documents_are_scanned_and_glossary_is_already_stable(self):
        # The rewrite of the other rule documents is still open, so only the shape is fixed here.
        value=E.validate_volatile(ROOT);codes={code for code,_,_ in E.VOLATILE_CHECKS}
        self.assertFalse([x for x in value['issues'] if x.split(':')[0] not in codes])
        self.assertEqual(sum(n for per in value['counts'].values() for n in per.values()),len(value['issues']))
        self.assertLessEqual(set(value['counts']),set(E.RULE_DOCS)-{'docs/GLOSSARY.md'})
        self.assertNotIn('docs/HISTORY.md',E.RULE_DOCS)


if __name__=='__main__':unittest.main()
