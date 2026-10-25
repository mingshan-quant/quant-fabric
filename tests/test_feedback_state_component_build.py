"""Fixed helper Git/ZIP boundaries; independent synthetic repositories only."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fixed_feedback_component_build',ROOT/'tools/build_engineering_delivery.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
SOURCE='producer/windows_runtime/producer/feedback_state.py'
TARGET='producer/feedback_state.py'


class Component(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name).resolve()/'repo';self.repo.mkdir()
        self.git('init','-q','--object-format=sha1')
        for key,value in (('user.name','Synthetic'),('user.email','synthetic@example.invalid'),
                          ('gc.auto','0'),('maintenance.auto','0')):
            self.git('config',key,value)
        self.marker=self.repo/'SOURCE_MUST_NOT_EXECUTE'
        self.raw=("from pathlib import Path\nPath("+repr(str(self.marker))+").write_text('executed')\n").encode()
        self.commit=self.commit_source(self.raw)

    def git(self,*args,input=None):
        return subprocess.check_output(['git',*args],cwd=self.repo,input=input,stderr=subprocess.PIPE).decode().strip()

    def commit_source(self,raw):
        path=self.repo/SOURCE;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        self.git('add','--',SOURCE);self.git('commit','-qm','synthetic helper')
        return self.git('rev-parse','HEAD')

    def build(self,commit=None):return builder.feedback_state_component(self.repo,commit or self.commit)

    def test_exact_two_members_manifest_bytes_hash_permissions_and_no_execution(self):
        result=self.build()
        self.assertIs(type(result),bytes);self.assertLessEqual(len(result),50000)
        self.assertEqual(builder.FEEDBACK_STATE_COMPONENT_ARTIFACT,'feedback_state_component_v1.zip')
        with zipfile.ZipFile(io.BytesIO(result))as archive:
            self.assertEqual(set(archive.namelist()),{TARGET,'COMPONENT_MANIFEST.json'})
            self.assertEqual(len(archive.infolist()),2)
            self.assertEqual(archive.read(TARGET),self.raw)
            manifest=json.loads(archive.read('COMPONENT_MANIFEST.json'))
            self.assertEqual(manifest,{'schema_version':1,'component_id':'feedback_state_v1',
                'artifact_name':'feedback_state_component_v1.zip','source_commit':self.commit,
                'stage':'FIXED_COMPONENT_NOT_FIELD_ADOPTION','files':{TARGET:{
                    'git_relative_path':SOURCE,'bytes':len(self.raw),'sha256':hashlib.sha256(self.raw).hexdigest()}}})
            for info in archive.infolist():
                self.assertEqual(info.date_time,(1980,1,1,0,0,0))
                self.assertEqual(info.create_system,3)
                self.assertEqual(info.external_attr>>16,0o100600)
                self.assertFalse(info.flag_bits&1)
                self.assertEqual(info.compress_type,zipfile.ZIP_DEFLATED)
        self.assertFalse(self.marker.exists())

    def test_repeated_build_ignores_dirty_worktree_head_and_symlink(self):
        first=self.build();self.commit_source(b'# another committed version\n')
        source=self.repo/SOURCE;source.unlink()
        other=self.repo/'local-secret.synthetic';other.write_bytes(b'SYNTHETIC_NOT_SOURCE')
        source.symlink_to(other)
        self.assertEqual(self.build(),first)
        self.assertFalse(self.marker.exists())

    def test_other_tracked_state_key_and_extra_code_never_enter_zip(self):
        for name in ('state/feedback_consumed.json','handoff/keys/producer.pem','producer/extra.py'):
            path=self.repo/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'SYNTHETIC_EXCLUDED')
        self.git('add','.');self.git('commit','-qm','unrelated tracked files')
        result=self.build(self.git('rev-parse','HEAD'))
        with zipfile.ZipFile(io.BytesIO(result))as archive:
            self.assertEqual(set(archive.namelist()),{TARGET,'COMPONENT_MANIFEST.json'})
            self.assertNotIn(b'SYNTHETIC_EXCLUDED',archive.read(TARGET))
        self.assertFalse(self.marker.exists())

    def test_executable_regular_blob_is_custody_only_and_zip_is_not_executable(self):
        self.git('update-index','--chmod=+x',SOURCE);self.git('commit','-qm','regular executable mode')
        with zipfile.ZipFile(io.BytesIO(self.build(self.git('rev-parse','HEAD'))))as archive:
            self.assertEqual(archive.read(TARGET),self.raw)
            self.assertEqual(archive.getinfo(TARGET).external_attr>>16,0o100600)
        self.assertFalse(self.marker.exists())

    def test_floating_short_uppercase_or_wrong_type_commit_never_calls_git(self):
        for commit in ('HEAD','main',self.commit[:12],self.commit.upper(),'',True,None,b'a'*40,123):
            with self.subTest(commit=commit),patch.object(builder.subprocess,'check_output')as command:
                with self.assertRaisesRegex(ValueError,'fixed_commit_required'):
                    builder.feedback_state_component(self.repo,commit)
                command.assert_not_called()

    def test_unknown_commit_refused_without_fallback(self):
        with self.assertRaises(subprocess.CalledProcessError):self.build('f'*40)

    def test_real_tree_blob_and_annotated_tag_are_not_commit_objects(self):
        self.git('tag','-a','synthetic','-m','synthetic tag')
        objects=(self.git('rev-parse',self.commit+'^{tree}'),self.git('rev-parse',self.commit+':'+SOURCE),
                 self.git('rev-parse','refs/tags/synthetic'))
        for oid in objects:
            with self.subTest(object=oid),self.assertRaisesRegex(ValueError,'commit_object_required'):self.build(oid)

    def test_replacement_refs_cannot_substitute_a_different_reviewed_tree(self):
        newer=self.commit_source(b'# replacement must not be used\n')
        self.git('replace',self.commit,newer)
        with zipfile.ZipFile(io.BytesIO(self.build()))as archive:self.assertEqual(archive.read(TARGET),self.raw)

    def test_source_50000_passes_and_50001_or_empty_refuse(self):
        raw=b'#'+b'x'*49998+b'\n';commit=self.commit_source(raw)
        with zipfile.ZipFile(io.BytesIO(self.build(commit)))as archive:self.assertEqual(archive.read(TARGET),raw)
        for raw in (b'x'*50001,b''):
            commit=self.commit_source(raw)
            with self.subTest(size=len(raw)),self.assertRaisesRegex(ValueError,'source_byte_limit'):self.build(commit)

    def test_incompressible_50000_source_cannot_exceed_zip_cap(self):
        raw=hashlib.shake_256(b'synthetic-incompressible-component').digest(50000)
        commit=self.commit_source(raw)
        with self.assertRaisesRegex(ValueError,'artifact_byte_limit'):self.build(commit)

    def test_missing_source_directory_symlink_and_gitlink_are_refused(self):
        source=self.repo/SOURCE;source.unlink();self.git('add','--',SOURCE);self.git('commit','-qm','missing helper')
        with self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(self.git('rev-parse','HEAD'))
        source.mkdir();(source/'nested.py').write_bytes(b'# not the fixed file\n')
        self.git('add','.');self.git('commit','-qm','directory instead')
        with self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(self.git('rev-parse','HEAD'))
        (source/'nested.py').unlink();source.rmdir();source.symlink_to('other.synthetic')
        self.git('add','.');self.git('commit','-qm','symlink instead')
        with self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(self.git('rev-parse','HEAD'))
        source.unlink();self.git('update-index','--add','--cacheinfo','160000,'+self.commit+','+SOURCE)
        self.git('commit','-qm','gitlink instead')
        with self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(self.git('rev-parse','HEAD'))

    def test_blob_length_or_oid_mismatch_cannot_be_manifested(self):
        original=builder.subprocess.check_output
        for corrupt in (lambda raw:raw+b'x',lambda raw:b'x'+raw[1:]):
            def changed(command,*args,**kw):
                raw=original(command,*args,**kw)
                return corrupt(raw)if command[2:4]==['cat-file','blob']else raw
            with patch.object(builder.subprocess,'check_output',changed),self.assertRaisesRegex(ValueError,'source_identity'):
                self.build()

    def test_fixture_auto_maintenance_is_explicitly_disabled(self):
        self.assertEqual(self.git('config','--get','gc.auto'),'0')
        self.assertEqual(self.git('config','--get','maintenance.auto'),'0')


if __name__=='__main__':unittest.main(verbosity=2)
