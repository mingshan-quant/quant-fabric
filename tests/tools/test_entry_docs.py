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

ROOT=next(path for path in Path(__file__).resolve().parents if (path/'AGENTS.md').is_file())

def committed(name):
    """Current-layout bytes. The CI compatibility view keeps old names on disk
    over the real commit, so a missing new name is read from that commit (#1220)."""
    path=ROOT/name
    if path.is_file():return path.read_bytes()
    return subprocess.run(['git','-C',str(ROOT),'show','HEAD:'+name],capture_output=True,check=True).stdout

def committed_dir(name):
    path=ROOT/name
    if path.exists():return path.is_dir()
    p=subprocess.run(['git','-C',str(ROOT),'cat-file','-t','HEAD:'+name],capture_output=True,text=True)
    return p.returncode==0 and p.stdout.strip()=='tree'

VALIDATOR='tools/repository_checks/validate_current_entry.py'
_loaded=tempfile.TemporaryDirectory()
(Path(_loaded.name)/'entry_r55.py').write_bytes(committed(VALIDATOR))
spec=importlib.util.spec_from_file_location('entry_r55',Path(_loaded.name)/'entry_r55.py')
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)

class CurrentEntry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in E.CURRENT_DOCS:
            dst=self.root/name;dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(committed(name))
        for name in E.CURRENT_DOCS:
            for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',committed(name).decode()):
                u=urlsplit(target)
                if u.scheme or not u.path:continue
                rel=((ROOT/name).parent/unquote(u.path)).resolve().relative_to(ROOT).as_posix()
                dst=self.root/rel
                if committed_dir(rel):dst.mkdir(parents=True,exist_ok=True)
                else:
                    dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(committed(rel))
    def issues(self):return E.validate(self.root,check_record=False)['issues']
    def test_current_works_without_retired_api_or_authority_files(self):
        with patch.object(E,'source_file',wraps=E.source_file) as reader:
            self.assertFalse(self.issues())
        self.assertEqual([call.args[1] for call in reader.call_args_list],list(E.CURRENT_DOCS))
        # A standalone import without r53_sop_authority.py must work.
        script=self.root/'entry.py';script.write_bytes(committed(VALIDATOR))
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
            'https://github.com/quant-fabric-labs/quant-fabric/blob/main/docs/ENTRY_SOURCE_INDEX.json',
            'https://raw.githubusercontent.com/quant-fabric-labs/quant-fabric/6959856e05ef37fe73bd5867a85218bdd028ccdd/SOP.md',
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


if __name__=='__main__':unittest.main()
