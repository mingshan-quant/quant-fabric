"""Fixed history component custody; synthetic repos and signed in-process GETs."""
import asyncio
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fixed_history_component_build',ROOT/'tools/build_engineering_delivery.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
TARGETS=('producer/input_versions.py','producer/history_runtime.py','producer/historical_research_v1.py')
ARTIFACT='history_runtime_component_v1.zip'
OLD_INPUT_SHA='461d0ca75271c5551515269cf79202a5069872459510d3f17dcf100917580bc9'


class HistoryComponent(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name).resolve()/'repo';self.repo.mkdir()
        self.git('init','-q','--object-format=sha1')
        for key,value in (('user.name','Synthetic'),('user.email','synthetic@example.invalid'),
                          ('gc.auto','0'),('maintenance.auto','0')):
            self.git('config',key,value)
        self.marker=self.repo/'SOURCE_MUST_NOT_EXECUTE'
        self.raw={name:("# "+name+"\nfrom pathlib import Path\nPath("+repr(str(self.marker))+").write_text('executed')\n").encode() for name in TARGETS}
        for target,raw in self.raw.items():self.write(target,raw)
        self.commit=self.save('three synthetic sources')

    def git(self,*args,input=None):
        return subprocess.check_output(['git',*args],cwd=self.repo,input=input,stderr=subprocess.PIPE).decode().strip()

    def source(self,target):return 'producer/windows_runtime/'+target

    def write(self,target,raw):
        p=self.repo/self.source(target);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)

    def save(self,label):
        self.git('add','.');self.git('commit','-qm',label)
        return self.git('rev-parse','HEAD')

    def build(self,commit=None):return builder.history_runtime_component(self.repo,commit or self.commit)

    def test_exact_three_sources_and_manifest_fixed_cas_no_execution(self):
        data=self.build();self.assertLessEqual(len(data),50000)
        self.assertEqual(builder.HISTORY_RUNTIME_COMPONENT_ARTIFACT,ARTIFACT)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(set(z.namelist()),set(TARGETS)|{'COMPONENT_MANIFEST.json'})
            self.assertEqual(len(z.infolist()),4)
            m=json.loads(z.read('COMPONENT_MANIFEST.json'))
            self.assertEqual((m['component_id'],m['artifact_name'],m['source_commit'],m['stage']),
                ('history_runtime_v1',ARTIFACT,self.commit,'FIXED_COMPONENT_NOT_FIELD_ADOPTION'))
            self.assertEqual(set(m['files']),set(TARGETS))
            for name in TARGETS:
                raw=z.read(name);self.assertEqual(raw,self.raw[name])
                entry=m['files'][name]
                self.assertEqual(entry['git_relative_path'],self.source(name))
                self.assertEqual((entry['bytes'],entry['sha256']),(len(raw),hashlib.sha256(raw).hexdigest()))
                self.assertTrue(entry['allow_same_bytes'])
                if name==TARGETS[0]:
                    self.assertEqual((entry['operation'],entry['old_bytes'],entry['old_sha256']),('replace_cas',31527,OLD_INPUT_SHA))
                else:
                    self.assertEqual((entry['operation'],entry['old_bytes'],entry['old_sha256']),('create_if_absent',None,None))
            for info in z.infolist():
                self.assertEqual(info.date_time,(1980,1,1,0,0,0));self.assertEqual(info.create_system,3)
                self.assertEqual(info.external_attr>>16,0o100600);self.assertEqual(info.compress_type,zipfile.ZIP_DEFLATED)
        self.assertFalse(self.marker.exists())

    def test_fixed_commit_reproducible_ignores_dirty_head_symlink_and_unrelated_files(self):
        first=self.build()
        for name in ('state/continuation.json','handoff/keys/producer.pem','producer/arbitrary.py'):
            p=self.repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'SYNTHETIC_EXCLUDED')
        self.write(TARGETS[1],b'# new committed version\n');self.save('unrelated and newer source')
        p=self.repo/self.source(TARGETS[0]);p.unlink();p.symlink_to('missing.synthetic')
        self.assertEqual(self.build(),first)
        with zipfile.ZipFile(io.BytesIO(first)) as z:self.assertEqual(set(z.namelist()),set(TARGETS)|{'COMPONENT_MANIFEST.json'})
        self.assertFalse(self.marker.exists())

    def test_invalid_commit_types_never_call_git(self):
        for commit in ('main','HEAD',self.commit[:12],self.commit.upper(),'',True,None,3,b'a'*40):
            with self.subTest(commit=commit),patch.object(builder.subprocess,'check_output') as command:
                with self.assertRaisesRegex(ValueError,'fixed_commit_required'):
                    builder.history_runtime_component(self.repo,commit)
                command.assert_not_called()

    def test_unknown_object_tree_blob_and_tag_not_commit(self):
        with self.assertRaises(subprocess.CalledProcessError):self.build('f'*40)
        self.git('tag','-a','synthetic','-m','synthetic')
        for oid in (self.git('rev-parse',self.commit+'^{tree}'),self.git('rev-parse',self.commit+':'+self.source(TARGETS[0])),self.git('rev-parse','refs/tags/synthetic')):
            with self.subTest(oid=oid),self.assertRaisesRegex(ValueError,'commit_object_required'):self.build(oid)

    def test_replacement_refs_do_not_change_reviewed_sources(self):
        self.write(TARGETS[2],b'# substituted source forbidden\n');newer=self.save('replacement')
        self.git('replace',self.commit,newer)
        with zipfile.ZipFile(io.BytesIO(self.build())) as z:self.assertEqual(z.read(TARGETS[2]),self.raw[TARGETS[2]])

    def test_each_fixed_member_missing_directory_symlink_and_gitlink_refused(self):
        for target in TARGETS:
            source=self.repo/self.source(target);source.unlink();commit=self.save('missing')
            with self.subTest(target=target,mode='missing'),self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(commit)
            source.mkdir();(source/'nested.py').write_bytes(b'# directory instead\n');commit=self.save('directory')
            with self.subTest(target=target,mode='directory'),self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(commit)
            (source/'nested.py').unlink();source.rmdir();source.symlink_to('other.synthetic');commit=self.save('symlink')
            with self.subTest(target=target,mode='symlink'),self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(commit)
            source.unlink();self.git('update-index','--add','--cacheinfo','160000,'+self.commit+','+self.source(target))
            self.git('commit','-qm','gitlink');commit=self.git('rev-parse','HEAD')
            with self.subTest(target=target,mode='gitlink'),self.assertRaisesRegex(ValueError,'regular_blob_required'):self.build(commit)
            self.git('update-index','--force-remove',self.source(target));self.write(target,self.raw[target]);self.save('restore regular file')

    def test_regular_executable_git_mode_is_data_and_archive_not_executable(self):
        for target in TARGETS:self.git('update-index','--chmod=+x',self.source(target))
        self.git('commit','-qm','executable regular blobs')
        with zipfile.ZipFile(io.BytesIO(self.build(self.git('rev-parse','HEAD')))) as z:
            for target in TARGETS:self.assertEqual(z.getinfo(target).external_attr>>16,0o100600)
        self.assertFalse(self.marker.exists())

    def test_each_source_50000_allowed_50001_or_empty_refused(self):
        for target in TARGETS:
            self.write(target,b'#'+b'x'*49998+b'\n');commit=self.save('source at bound')
            self.assertLessEqual(len(self.build(commit)),50000)
            for raw in (b'x'*50001,b''):
                self.write(target,raw);commit=self.save('invalid source length')
                with self.subTest(target=target,size=len(raw)),self.assertRaisesRegex(ValueError,'source_byte_limit'):self.build(commit)
            self.write(target,self.raw[target]);self.save('restore source')

    def test_combined_raw_sources_bounded_individually_and_zip_cap_enforced(self):
        for target in TARGETS:self.write(target,b'#'+b'x'*39998+b'\n')
        self.assertLessEqual(len(self.build(self.save('three compressible sources'))),50000)
        self.write(TARGETS[0],hashlib.shake_256(b'synthetic-incompressible-history').digest(50000))
        with self.assertRaisesRegex(ValueError,'artifact_byte_limit'):self.build(self.save('incompressible cap'))

    def test_git_blob_size_or_hash_corruption_refused(self):
        original=builder.subprocess.check_output
        for corrupt in (lambda raw:raw+b'x',lambda raw:b'x'+raw[1:]):
            def changed(command,*args,**kw):
                raw=original(command,*args,**kw)
                return corrupt(raw) if command[2:4]==['cat-file','blob'] else raw
            with patch.object(builder.subprocess,'check_output',changed),self.assertRaisesRegex(ValueError,'source_identity'):
                self.build()


sys.path.insert(0,str(ROOT/'tests'))
import test_read_projection_v1 as read_fixture


@unittest.skipUnless(read_fixture.FastAPI is not None and read_fixture.Ed25519PrivateKey is not None,
                     'FastAPI/cryptography unavailable: actual signed GET UNVERIFIED')
class HistoryComponentReadRoutes(read_fixture.Fixtures,unittest.TestCase):
    def setUp(self):self.setup_fixture()
    def tearDown(self):self.tmp.cleanup()

    def test_actual_attach_signed_fixed_get_401_unknown_name_and_byte_bound(self):
        from producer.contract_v1 import ContractError
        from executor.read_projection_v1 import ARTIFACT_NAMES,ARTIFACT_PATH,attach_read_routes
        self.assertIn(ARTIFACT,ARTIFACT_NAMES)
        path=self.root/ARTIFACT;path.write_bytes(b'SYNTHETIC-FIXED-HISTORY-COMPONENT')
        app=read_fixture.FastAPI()
        attach_read_routes(app,self.db,producer_id=read_fixture.PRODUCER,
            artifact_files={ARTIFACT:path},source_commit=read_fixture.COMMIT,clock=lambda:read_fixture.NOW)
        url=f'{ARTIFACT_PATH}/{read_fixture.COMMIT}/{ARTIFACT}'
        self.assertEqual(asyncio.run(read_fixture.http(app,url))[0],401)
        code,body,_=asyncio.run(read_fixture.http(app,url,envelope=self.envelope(path=url)))
        self.assertEqual((code,body),(200,path.read_bytes()))
        path.write_bytes(b'CHANGED-AFTER-ATTACH')
        self.assertEqual(asyncio.run(read_fixture.http(app,url,envelope=self.envelope(path=url)))[1],body)
        with self.assertRaisesRegex(ContractError,'artifact_allowlist'):
            attach_read_routes(read_fixture.FastAPI(),self.db,producer_id=read_fixture.PRODUCER,
                artifact_files={'history_arbitrary_component.zip':path},source_commit=read_fixture.COMMIT,clock=lambda:read_fixture.NOW)
        path.write_bytes(b'x'*50001)
        with self.assertRaisesRegex(ContractError,'file_boundary'):
            attach_read_routes(read_fixture.FastAPI(),self.db,producer_id=read_fixture.PRODUCER,
                artifact_files={ARTIFACT:path},source_commit=read_fixture.COMMIT,clock=lambda:read_fixture.NOW)

    def test_original_api_attachment_exposes_only_fixed_component_when_file_exists(self):
        import executor.api_v1 as api
        import executor.read_projection_v1 as reads
        from datetime import datetime
        fixed_producer='local-01-qfthin'
        ledger=self.root/'14_ledgers/research_intake_v1';ledger.mkdir(parents=True)
        db=ledger/'intake.sqlite3';self.db.rename(db)
        with sqlite3.connect(db) as con:con.execute('UPDATE producers SET producer=?',(fixed_producer,))
        release=self.root/'fixed-release';release.mkdir()
        component=release/ARTIFACT;raw=b'SYNTHETIC-FIXED-HISTORY-ONLY';component.write_bytes(raw)
        original_snapshot=reads._file_snapshot
        def snapshot(path):
            return original_snapshot(path) if Path(path).name==ARTIFACT else b'SYNTHETIC unrelated fixed artifact'
        app=read_fixture.FastAPI()
        with patch.object(api,'__file__',str(release/'executor/api_v1.py')), \
             patch.dict(os.environ,{'QF_RESEARCH_READ_V1':'1','QF_PRODUCER_CORE_DELIVERY_V1':'1',
                 'QF_RESEARCH_READ_SOURCE_COMMIT':read_fixture.COMMIT}), \
             patch.object(reads,'_file_snapshot',side_effect=snapshot),patch.object(reads,'datetime') as dt:
            dt.now.return_value=read_fixture.NOW;dt.fromisoformat=datetime.fromisoformat
            api.attach(app,self.root)
            self.assertEqual(app.state.research_read_status,'READY')
            url=f'{reads.ARTIFACT_PATH}/{read_fixture.COMMIT}/{ARTIFACT}'
            code,body,_=asyncio.run(read_fixture.http(app,url,envelope=self.envelope(path=url,producer_id=fixed_producer)))
        self.assertEqual((code,body),(200,raw))


if __name__=='__main__':unittest.main(verbosity=2)
