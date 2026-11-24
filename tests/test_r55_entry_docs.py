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
    def test_fullwidth_closed_link_is_rejected(self):
        p=self.root/'docs/GPT_REVIEW.md';original=p.read_text()
        cases=[
            # PR651 a485cbcf: the only pointer to the handoff zone ended in '）' (never closes).
            ('[交班区](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7111109122）。区内留两行。','link_unclosed'),
            # GPT 6029661170 (2): leading space, full-width end; plain text in GFM.
            ('[交班]( https://example.org/handoff）','link_unclosed'),
        ]
        for line,reason in cases:
            with self.subTest(line=line):
                p.write_text(original+'\n'+line+'\n')
                self.assertIn(reason+':docs/GPT_REVIEW.md',self.issues())
        for line in (
            # GPT 6029661170 (1): balanced full-width parens inside the URL are legal.
            '[记录](https://example.org/报告（上）)',
            # Main 7114971803: inline code, an escaped bracket and a URL whose
            # last character is '）' are not broken links.
            'Markdown 的链接写成 `[说明](路径`。',
            '\\[说明](只是示例）',
            '[取原件](https://example.org/2024-11）)',
            # Main 7116497380 / 7119851630: closed GFM links whose target holds
            # '）' plus punctuation or prose, and an escaped quote in a title.
            '[原件](https://example.org/报告（上）。)',
            '[章节](https://example.org/报告（上）。正文)',
            '[章节](https://example.org/reference "含 \\"双引\\" 的标题")',
            '（见[交班区](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7111109122)）。',
        ):
            with self.subTest(line=line):
                p.write_text(original+'\n'+line+'\n')
                self.assertEqual(self.issues(),[])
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


if __name__=='__main__':unittest.main()
