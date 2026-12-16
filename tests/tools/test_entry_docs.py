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
# The projected test belongs to tests/ and consumes that view's actual files.
# Only this test's temporary fixture reconstructs the published Markdown paths.
PROJECTED = Path(__file__).resolve().parent == ROOT / 'tests'
SOURCES = {}
if PROJECTED:
    rules = json.loads((ROOT / 'deploy/layout_map.json').read_bytes())['rules']
    SOURCES = {rule['to']: rule['from'] for rule in rules}
    for name in (*SOURCES, *SOURCES.values()):
        if Path(name).is_absolute() or '..' in Path(name).parts or name.endswith('/'):
            raise ValueError('expected a relative file name')
        (ROOT / name).resolve().relative_to(ROOT)
    if len(SOURCES) != len(rules) or len(set(SOURCES.values())) != len(rules):
        raise ValueError('ambiguous layout rules')
SCRIPT = ROOT / ('tools/validate_current_entry.py' if PROJECTED else
                 'tools/repository_checks/validate_current_entry.py')
spec=importlib.util.spec_from_file_location('entry_r55',SCRIPT)
E=importlib.util.module_from_spec(spec);spec.loader.exec_module(E)
SOP = 'docs/operations/SOP.md'

class CurrentEntry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in E.CURRENT_DOCS:
            dst=self.root/name;dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT / SOURCES.get(name, name), dst)
        for name in E.CURRENT_DOCS:
            for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',(self.root / name).read_text(encoding='utf-8')):
                u=urlsplit(target)
                if u.scheme or not u.path:continue
                logical = ((ROOT / name).parent / unquote(u.path)).resolve().relative_to(ROOT).as_posix()
                # Directory links need real children, even when the projection split a directory.
                children = [path for path in SOURCES if path.startswith(logical + '/')]
                for path in children or [logical]:
                    src = ROOT / SOURCES.get(path, path)
                    dst = self.root / path
                    if src.is_dir() and not children:
                        dst.mkdir(parents=True, exist_ok=True)
                    else:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(src, dst)
    def issues(self):return E.validate(self.root,check_record=False)['issues']
    def test_current_works_without_retired_api_or_authority_files(self):
        with patch.object(E,'source_file',wraps=E.source_file) as reader:
            self.assertFalse(self.issues())
        self.assertEqual([call.args[1] for call in reader.call_args_list],list(E.CURRENT_DOCS))
        # A standalone import without r53_sop_authority.py must work.
        script=self.root/'entry.py';shutil.copyfile(SCRIPT,script)
        p=subprocess.run([sys.executable,'-I','-B',str(script),'--root',str(self.root)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        value=json.loads(p.stdout);self.assertFalse(value['business_or_consumer_adoption'])
        self.assertNotIn('sha256',value['files'][0])
    def test_default_root_uses_the_script_location_in_both_layouts(self):
        for location in ('tools/validate_current_entry.py', 'tools/repository_checks/validate_current_entry.py'):
            with self.subTest(location=location):
                script = self.root / location
                script.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SCRIPT, script)
                result = subprocess.run([sys.executable, '-I', '-B', str(script)], cwd=self.root / 'docs',
                                        capture_output=True, text=True)
                script.unlink()
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual([item['path'] for item in json.loads(result.stdout)['files']], list(E.CURRENT_DOCS))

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
    def test_hermes_release_reads_one_role_from_the_operations_page(self):
        name = 'docs/operations/ROLES_SCOREBOARD.md'
        roles = (self.root / name).read_text(encoding='utf-8').splitlines()
        rows = [line for line in roles if line.startswith('|Hermes|')]
        self.assertEqual(len(rows), 1)
        profile = self.root / 'deploy/hermes'
        soul = (profile / 'SOUL.md').read_text(encoding='utf-8')
        marker = '{{HERMES_ROLE_FROM_ROLES_SCOREBOARD}}'
        self.assertEqual(soul.count(marker), 1)
        self.assertIn(name, soul)
        self.assertEqual(soul.replace(marker, rows[0]).count(rows[0]), 1)
        skill = (profile / 'cron-hub-operations/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('https://github.com/quant-fabric-labs/quant-fabric/blob/main/' + name, skill)
        self.assertNotIn('/blob/main/ROLES_SCOREBOARD.md', skill)

    def test_operations_pages_are_required_even_if_old_root_copies_exist(self):
        for old in ('GOALS.md', 'PIPELINE.md', 'ROLES_SCOREBOARD.md', 'SOP.md'):
            with self.subTest(page=old):
                name = 'docs/operations/' + old
                self.assertIn(name, E.CURRENT_DOCS)
                self.assertNotIn(old, E.CURRENT_DOCS)
                page = self.root / name
                page.rename(self.root / old)
                self.assertIn('entry_read:' + name + ':FileNotFoundError', self.issues())
                (self.root / old).rename(page)

    def test_missing_oversize_and_symlink_entry_fail(self):
        p=self.root/SOP;raw=p.read_bytes();p.unlink()
        self.assertTrue(any(x.startswith('entry_read:'+SOP+':') for x in self.issues()))
        p.write_bytes(b'x'*(65537))
        self.assertTrue(any(x.startswith('entry_read:'+SOP+':') for x in self.issues()))
        readme=self.root/'README.md';readme.write_bytes(b'x'*4097)
        self.assertFalse(any(x.startswith('entry_read:README.md') for x in self.issues()))
        p.unlink();target=self.root/'original.md';target.write_bytes(raw);p.symlink_to(target)
        self.assertTrue(any(x.startswith('entry_read:'+SOP+':') for x in self.issues()))
    def test_readable_multiline_entry_keeps_navigation_checks(self):
        p=self.root/SOP;p.write_text('# SOP\n## 总则\n'+('原文'*80)+'\nS1.合成条款。\n')
        self.assertFalse(self.issues())
        p.write_text(p.read_text()+'\n- '+('文'*151)+'\n')
        self.assertFalse(self.issues())
        p=self.root/'AGENTS.md';p.write_text(p.read_text().replace('；','；\n'))
        self.assertGreater(len(p.read_text().splitlines()),5)
        self.assertFalse(self.issues())
        p.write_text(p.read_text()+'\n[原件](missing.md)\n')
        self.assertIn('local_link_target:AGENTS.md:missing.md',self.issues())
    def test_seat_handoff_is_an_active_reader(self):
        name = 'docs/operations/SEAT_HANDOFF.md'
        self.assertIn(name, E.CURRENT_DOCS)
        self.assertNotIn('agents/OPERATIONS.md', E.CURRENT_DOCS)
        page = self.root / name
        original = page.read_text(encoding='utf-8')
        self.assertIn('旧目标追踪和小时补漏保持暂停', original.split('<details>', 1)[0])
        page.write_text(original + '\n[broken](absent-handoff.md)\n', encoding='utf-8')
        self.assertIn('local_link_target:' + name + ':absent-handoff.md', self.issues())

    def test_rebuild_navigation_is_checked_as_an_active_reader(self):
        p=self.root/'docs/REBUILD.md'
        p.write_text(p.read_text()+'\n[恢复原件](missing-backup.json)\n')
        self.assertIn('local_link_target:docs/REBUILD.md:missing-backup.json',self.issues())
    def test_local_links_same_file_anchors_and_escape(self):
        p=self.root/'README.md';original=p.read_text()
        for target,reason in [('missing.md','local_link_target:'),('#missing','local_link_anchor:'),
                              ('../outside.md','local_link_target:'),('docs/operations/ROLES_SCOREBOARD.md#missing','local_link_anchor:')]:
            with self.subTest(target=target):
                p.write_text(original+'\n[反例]('+target+')\n')
                self.assertTrue(any(x.startswith(reason) for x in self.issues()))
        p.write_text(original+'\n[本页](#quant-fabric)\n')
        self.assertFalse(self.issues())
    def test_stale_authority_and_retired_link_rejected_but_history_kept(self):
        p=self.root/'AGENTS.md';original=p.read_text()
        # Obsolete authority is rejected independently of prose length.
        p.write_text(f'Drive为规则源、Git为候选；[SOP]({SOP})\n')
        self.assertIn('stale_active_state:AGENTS.md',self.issues())
        retired=self.root/'docs/ENTRY_SOURCE_INDEX.json';retired.write_text('{}')
        p.write_text('[退役索引](docs/ENTRY_SOURCE_INDEX.json)\n')
        self.assertIn('retired_entry_dependency:AGENTS.md',self.issues())
        p.write_text(original)
        h=self.root/'docs/HISTORY.md';h.write_text(h.read_text()+'\n历史引文：Drive为规则源、Git为候选。\n')
        self.assertFalse(self.issues())
    def test_practical_source_reader_keeps_input_and_path_boundaries(self):
        with self.assertRaises(ValueError):E.source_file(self.root,'../outside')
        with self.assertRaises(ValueError):E.source_file(self.root,SOP,1)


if __name__=='__main__':unittest.main()
