"""Current navigation counterexamples; no historical authority or business IO."""
import importlib.util
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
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
    def edit(self,path,old,new):
        p=self.root/path;s=p.read_text();self.assertIn(old,s);p.write_text(s.replace(old,new))
    def test_current_works_without_retired_api_or_authority_files(self):
        self.assertFalse(self.issues())
        # A standalone import without r53_sop_authority.py must work.
        script=self.root/'entry.py';shutil.copyfile(ROOT/'tools/validate_current_entry.py',script)
        p=subprocess.run([sys.executable,'-I','-B',str(script),'--root',str(self.root)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        value=json.loads(p.stdout);self.assertFalse(value['business_or_consumer_adoption'])
        self.assertEqual(value['authority_phase'],'GIT_ROOT_SOP')
    def test_execution_cap_and_version_history_not_current_prerequisite(self):
        # Non-diagnostic 2x execution must not fit the documented round cap.
        sop=(ROOT/'SOP.md').read_text()
        s25=next(line for line in sop.splitlines() if line.startswith('S25.'))
        self.assertIn('本轮全部执行1倍/单笔名义<=50USDT',s25)
        self.assertNotIn('docs/VERSION_RELATIONSHIP.md',E.CURRENT_DOCS)
        version=self.root/'docs/VERSION_RELATIONSHIP.md'
        # History links still require a target, but not an authority/state check.
        history=self.root/'docs/HISTORY.md'
        history.write_text(history.read_text()+'\n[历史](VERSION_RELATIONSHIP.md)\n')
        version.write_text('历史：Drive为规则源、Git为候选。\n')
        self.assertFalse(self.issues())
        version.unlink()
        self.assertTrue(any(x.startswith('local_link_target:docs/HISTORY.md:') for x in self.issues()))
        history=self.root/'docs/HISTORY.md'
        history.write_text(re.sub(r'\[[^\]]+\]\([^)]*VERSION_RELATIONSHIP\.md[^)]*\)', '历史原件',history.read_text()))
        self.assertFalse(self.issues())
    def test_write_record_cli_preserves_pin_index(self):
        # Write only the temporary fixture, then exercise the read CLI again.
        cmd=[sys.executable,'-I','-B',str(ROOT/'tools/validate_current_entry.py'),
             '--root',str(self.root)]
        result=subprocess.run(cmd+['--write-record'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        value=json.loads(result.stdout)
        record=json.loads((self.root/'docs/DOCS_ENTRY_VALIDATION.json').read_text())
        self.assertEqual(record,E.pin_index(value['files']))
        self.assertEqual(record['files_count'],len(E.CURRENT_DOCS))
        reread=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(reread.returncode,0,reread.stdout+reread.stderr)
    def test_missing_oversize_and_symlink_entry_fail(self):
        p=self.root/'SOP.md';raw=p.read_bytes();p.unlink()
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
        p.write_bytes(b'x'*10001)
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
        p.unlink();target=self.root/'original.md';target.write_bytes(raw);p.symlink_to(target)
        self.assertTrue(any(x.startswith('entry_read:SOP.md') for x in self.issues()))
    def test_owner_claude_sections_and_roles_byte_cap(self):
        text=(self.root/'ROLES_SCOREBOARD.md').read_text()
        for header,digest in (
          ('代码审查Claude','62ddd38c94459994f29aed56ed49096b6a7c0949324af6876b5be0a9bfa59965'),
          ('Claude·独立审计','7a75cabf6921afa1535e96aeae0715ecf9113d5d723638c103e52f8ba42b74a6')):
            section=text.split('## '+header+'\n',1)[1].split('\n## ',1)[0].strip()
            self.assertEqual(hashlib.sha256(section.encode()).hexdigest(),digest)
        self.assertLessEqual(len(text.encode()),5000)
        (self.root/'ROLES_SCOREBOARD.md').write_bytes(text.encode()+b' '*(5001-len(text.encode())))
        self.assertTrue(any(x.startswith('entry_read:ROLES_SCOREBOARD.md') for x in self.issues()))
    def test_clause_and_agents_line_caps(self):
        p=self.root/'SOP.md';p.write_text(p.read_text()+'\n- '+('文'*151)+'\n')
        self.assertIn('sop_clause_length',self.issues())
        p=self.root/'AGENTS.md';p.write_text(p.read_text()+'第六行\n')
        self.assertIn('agents_navigation',self.issues())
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
        p.write_text(original.replace('规则只读根','Drive为规则源、Git为候选；规则只读根'))
        self.assertIn('stale_active_state:AGENTS.md',self.issues())
        retired=self.root/'docs/ENTRY_SOURCE_INDEX.json';retired.write_text('{}')
        p.write_text(original.replace('[SOP](SOP.md)','[退役索引](docs/ENTRY_SOURCE_INDEX.json)'))
        self.assertIn('retired_entry_dependency:AGENTS.md',self.issues())
        p.write_text(original)
        h=self.root/'docs/HISTORY.md';h.write_text(h.read_text()+'\n历史引文：Drive为规则源、Git为候选。\n')
        self.assertFalse(self.issues())
    def test_fixed_current_id_and_readonly_routing(self):
        self.edit('docs/CURRENT_STATE.md',E.CURRENT_ID,'different-id')
        self.assertIn('current_fixed_id',self.issues())
        self.edit('AGENTS.md','代码审查不读Hub/Drive','代码审查可读Hub/Drive')
        self.assertIn('role_routing',self.issues())
    def test_current_record_optional_but_matching_schema_pins_checked(self):
        p=self.root/'docs/DOCS_ENTRY_VALIDATION.json'
        p.write_text(json.dumps({'schema':'historical','files':[]}))
        self.assertTrue(E.validate(self.root)['ok'])
        p.write_text(json.dumps({'schema':'qf.current-entry-validation.r55','files':[]}))
        self.assertIn('author_validation_pin_record_drift',E.validate(self.root)['issues'])
    def test_practical_source_and_projection_helpers_keep_boundaries(self):
        with self.assertRaises(ValueError):E.source_file(self.root,'../outside')
        with self.assertRaises(ValueError):E.source_file(self.root,'SOP.md',1)
        p={'kind':'static_tag','source_commit':'a'*40}
        self.assertEqual(E.projection_freshness(p,{})['status'],'STATIC_TAG_NOT_COMPARED_WITH_CURRENT_CLOCK')
        source={'authority_file_id':E.CURRENT_ID,'source_sha256':'b'*64,'source_observed_utc':'2020-01-01T03:00:00Z'}
        projection=dict(source,kind='dynamic_projection',source_observed_utc='2020-01-01T00:00:00Z')
        self.assertEqual(E.projection_freshness(projection,source)['status'],'ALERT_STALE_OVER_2H')

if __name__=='__main__':unittest.main()
