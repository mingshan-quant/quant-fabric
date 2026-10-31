"""Fresh-process fixed-source tests; synthetic temp ledgers, no actual Root."""
from datetime import timedelta
import ast
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import test_r41_capacity as F
from producer import contract_v1 as C
from tools.build_input_support import consumer_source

WORK=Path(__file__).resolve().parents[1]
ENTRY=WORK/'tools/root_ops/research_executor/future_reader_entry_v1.py'
SUPPORT_MANIFEST=WORK/'tests/fixtures/r41_future_reader/SUPPORT_MANIFEST.json'
FROZEN_RETENTION=Path('tests/source_fixtures/r41/rejected_retention_f5830a84.py')
FROZEN_CONSUMER=Path('tests/source_fixtures/r41/freqtrade_consumer_f5830a84.py')
FROZEN_INTAKE=Path('tests/source_fixtures/r41/intake_v1_f5830a84.py')
FROZEN_RESULT=Path('tests/source_fixtures/r41/research_result_v1_f5830a84.py')
FROZEN_PROFILE=Path('tests/source_fixtures/r41/native_prepare_profile_f5830a84.py')
# B57's protected 2026.10 profile is a current-source dependency, not a
# replacement for the f583 library's exact ten-module closure below.
PROFILE='executor/native_prepare_profile.py'
B57_PROFILE_SHA256='0f0b07a32014eff5b30995f2acdd7900c37f211835b82ec9d32d0dd9b0612e9c'
FROZEN_SOURCES={'executor/rejected_retention_v1.py':FROZEN_RETENTION,
                'executor/intake_v1.py':FROZEN_INTAKE,
                'executor/research_result_v1.py':FROZEN_RESULT,
                PROFILE:FROZEN_PROFILE}
MANIFEST='92ad049da7167b79e52f0e22e6b4ffe187fa5d7fd8d304a8c9045961a4db1b0c'


def support_fixture(repo,destination):
    """Committed same-hash sources only; no private archive or git-history IO."""
    raw=SUPPORT_MANIFEST.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=MANIFEST:
        raise ValueError('fixture_manifest_pin_changed')
    doc=json.loads(raw);pins=doc['files']
    if len(pins)!=10:
        raise ValueError('fixture_exact_ten_modules_required')
    verified={}
    for name,pin in pins.items():
        relative=Path(name)
        # This fixture deliberately tests the deployed f583 reader closure.
        # Keep its exact original module when the current scanner advances;
        # never relabel HEAD bytes as that already audited fixed release.
        if name=='executor/freqtrade_consumer.py':
            consumer_source(repo)  # Current-source guard; the closure remains frozen f583.
            source=repo/FROZEN_CONSUMER
        elif name==PROFILE:
            current=repo/relative
            if current.is_symlink()or current.resolve()!=current:
                raise ValueError('fixture_source_path')
            current_sha=hashlib.sha256(current.read_bytes()).hexdigest()
            if current_sha not in (pin['sha256'],B57_PROFILE_SHA256):
                raise ValueError('fixture_current_profile_source_pin_changed')
            source=repo/FROZEN_PROFILE
        else:
            source=repo/FROZEN_SOURCES.get(name,relative)
        if relative.is_absolute()or'..'in relative.parts or source.is_symlink()or source.resolve()!=source:
            raise ValueError('fixture_source_path')
        data=source.read_bytes()
        if len(data)!=pin['bytes']or hashlib.sha256(data).hexdigest()!=pin['sha256']:
            raise ValueError('fixture_committed_source_pin_changed:'+name)
        imports=set()
        for node in ast.walk(ast.parse(data)):
            if isinstance(node,ast.ImportFrom)and node.level==0 and node.module and node.module.startswith(('executor.','producer.')):
                imports.add(node.module)
            elif isinstance(node,ast.Import):
                imports.update(x.name for x in node.names if x.name.startswith(('executor.','producer.')))
        expected=set(doc['static_project_import_closure'].get(name,[]))
        if imports!=expected or any(mod.replace('.','/')+'.py'not in pins for mod in imports):
            raise ValueError('fixture_project_import_closure_changed')
        verified[name]=data
    # Validate ALL original pins/closure before materializing the temp fixture.
    destination.mkdir(mode=0o700)
    for name,data in verified.items():
        path=destination/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data);path.chmod(0o600)
    path=destination/'SUPPORT_MANIFEST.json';path.write_bytes(raw);path.chmod(0o600)

RUNNER=r'''
import importlib.util,json,sys,types
from pathlib import Path
p=json.loads(sys.argv[1]);spec=importlib.util.spec_from_file_location('entry_fixture',p['entry'])
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
m.PROJECT_ROOT=Path(p['project']);m.SUPPORT_ROOT=Path(p['support']);m.PRIVATE_ROOT=Path(p['private'])
# Only this synthetic child fixture replaces Root presence, never production.
if not p.get('require_real_root'):m._fr_require_root=lambda:None
calls=[]
def parent():
 calls.append('parent')
 return p.get('parent_result',True)
def identity():
 calls.append('identity')
 return False if p.get('deny_identity') else p.get('identity_result',True)
if p.get('old_module'):
 old=types.ModuleType('executor');old.__file__='/old/frozen/executor/__init__.py';sys.modules['executor']=old
try:
 result=m.run(p['mode'],p['digest'],expected_manifest_sha256=p['manifest'],
    parent_check=parent,identity_check=identity,original_prepared_at=p.get('original_prepared_at'))
 print(json.dumps({'ok':True,'result':result,'guards':calls}))
except BaseException as exc:
 print(json.dumps({'ok':False,'error_type':type(exc).__name__,'error':str(exc),'guards':calls}))
'''


class Past:
    setUp=F.Capacity.setUp
    tearDown=F.Capacity.tearDown
    configure=F.Capacity.configure
    fill=F.Capacity.fill
    def make(self,*args,**kw):
        actual=self.now;self.now-=timedelta(days=2)
        try:return F.Capacity.make(self,*args,**kw)
        finally:self.now=actual


class Entry(unittest.TestCase):
    def setUp(self):self.fixture=None
    def tearDown(self):
        if self.fixture:self.fixture.tearDown()

    def ready(self,expired=False):
        self.fixture=Past()if expired else F.Capacity()
        # Original fixture simulates the real valid historical acceptance time.
        # It is not a current admission or a production ledger edit.
        validate=C.validate_manifest
        override=lambda m:validate(m,now=C.utc(m['generated_at']))
        with patch('executor.intake_v1.validate_manifest',side_effect=override):
            self.fixture.setUp();self.fixture.configure();self.fixture.fill()
            self.fixture.store.package(self.fixture.make('next'))
        root=self.fixture.root
        self.project=root/'project';ledgers=self.project/'14_ledgers';ledgers.mkdir(parents=True)
        shutil.copytree(self.fixture.store.directory,ledgers/'research_intake_v1')
        shutil.copytree(self.fixture.consumer.directory,ledgers/'research_consumer_v1')
        self.db=ledgers/'research_consumer_v1/consumer.sqlite3'
        self.support=root/'fixed-support';support_fixture(WORK,self.support)
        self.private=root/'private';self.private.mkdir(mode=0o700)

    def call(self,mode='READ_RETIRED',**changes):
        args={'entry':str(ENTRY),'project':str(self.project),'support':str(self.support),
            'private':str(self.private),'mode':mode,'digest':self.fixture.digest,'manifest':MANIFEST,**changes}
        process=subprocess.run([sys.executable,'-I','-B','-c',RUNNER,json.dumps(args)],
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
        self.assertEqual(process.returncode,0,process.stderr.decode())
        return json.loads(process.stdout)

    def production_hashes(self):
        return {str(p.relative_to(self.project)):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.project.rglob('*')if p.is_file()}

    def historical_row(self):
        import sqlite3
        prepared=(C.utc(self.fixture.manifest['generated_at'])+timedelta(hours=1)).isoformat().replace('+00:00','Z')
        digest=self.fixture.digest
        run='dry-'+C.sha256((digest+':freqtrade2026.9:v1').encode())[:32]
        record=C.canonical({'run_id':run,'package_sha256':digest,'receipt_id':'package-'+digest,
                            'mode':'DRYRUN','producer_id':F.R.PRODUCER})
        with sqlite3.connect(self.db)as c:c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                                                 (digest,run,'STOPPED',prepared,record))
        return prepared

    def test_read_uses_original_receipt_signature_and_no_production_or_private_writes(self):
        self.ready();before=self.production_hashes();reply=self.call()
        self.assertTrue(reply['ok'],reply)
        result=reply['result'];self.assertEqual(result['original_receipt_id'],'package-'+self.fixture.digest)
        self.assertEqual(result['archive_sha256'],C.sha256(self.fixture.raw))
        self.assertEqual(result['original_signature_and_files'],'VERIFIED')
        self.assertFalse(result['live']);self.assertEqual(reply['guards'],['parent','identity'])
        self.assertEqual(self.production_hashes(),before);self.assertEqual(list(self.private.iterdir()),[])

    def test_intake_exclusive_does_not_keep_consumer_while_waiting(self):
        import sqlite3,time
        self.ready();intake=self.project/'14_ledgers/research_intake_v1/intake.sqlite3'
        with sqlite3.connect(intake,timeout=0,isolation_level=None)as writer:
            writer.execute('BEGIN EXCLUSIVE');started=time.monotonic();reply=self.call('PRIVATE_PREPARE')
            self.assertLess(time.monotonic()-started,3)  # old intake wait was 5s, excludes fixed startup cost
            self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'future_reader_busy_retry')
            with sqlite3.connect(self.db,timeout=.25,isolation_level=None)as observer:
                observer.execute('BEGIN IMMEDIATE');observer.rollback()
            writer.rollback()
        self.assertEqual(list(self.private.iterdir()),[])

    def test_consumer_busy_is_transient_and_does_not_create_private_case(self):
        import sqlite3,time
        self.ready()
        with sqlite3.connect(self.db,timeout=0,isolation_level=None)as writer:
            writer.execute('BEGIN IMMEDIATE');started=time.monotonic();reply=self.call('PRIVATE_PREPARE')
            self.assertLess(time.monotonic()-started,3)
            self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'future_reader_busy_retry')
            writer.rollback()
        self.assertEqual(list(self.private.iterdir()),[])

    def test_private_prepare_unexpired_only_copies_minimal_original_and_public_registration(self):
        self.ready();before=self.production_hashes();reply=self.call('PRIVATE_PREPARE')
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result']['current_prepare']['status'],'PREPARED_PRIVATE_ONLY')
        self.assertEqual(self.production_hashes(),before)
        import sqlite3
        db=Path(reply['result']['private_case_path'])/'current/intake/intake.sqlite3'
        with sqlite3.connect(db)as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM producers').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)
        again=self.call('PRIVATE_PREPARE')
        self.assertFalse(again['ok']);self.assertEqual(again['error'],'private_case_exists_reconcile_no_retry')

    def test_expired_original_current_rejects_and_only_real_prepared_at_can_prove_history(self):
        self.ready(expired=True);prepared=self.historical_row();before=self.production_hashes()
        reply=self.call('PRIVATE_PREPARE',original_prepared_at=prepared)
        self.assertTrue(reply['ok'],reply);result=reply['result']
        self.assertTrue(result['current_expired'])
        self.assertEqual(result['current_prepare'],{'status':'REJECTED_PRIVATE_ONLY','reason':'manifest_expired_or_future'})
        self.assertEqual(result['historical_prepare']['status'],'PREPARED_PRIVATE_ONLY')
        self.assertFalse(result['historical_prepare']['current_admission_granted'])
        self.assertEqual(result['protected_run_count'],1)
        self.assertEqual(self.production_hashes(),before)

    def test_fake_historical_time_does_not_create_private_case(self):
        self.ready(expired=True);self.historical_row()
        reply=self.call('PRIVATE_PREPARE',original_prepared_at=self.fixture.manifest['generated_at'])
        self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'historical_time_not_original_production_prepared_at')
        self.assertEqual(list(self.private.iterdir()),[])

    def test_expired_without_real_history_stays_rejected_not_generated_time_substitution(self):
        self.ready(expired=True);reply=self.call('PRIVATE_PREPARE')
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result']['current_prepare']['status'],'REJECTED_PRIVATE_ONLY')
        self.assertEqual(reply['result']['historical_prepare']['status'],'NOT_REQUESTED_NO_HISTORICAL_TIME_SUBSTITUTION')

    def test_old_loaded_project_module_is_not_replaced(self):
        self.ready();reply=self.call(old_module=True)
        self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'old_project_module_already_loaded')
        self.assertEqual(list(self.private.iterdir()),[])

    def test_tampered_manifest_or_source_fails_before_private_writes(self):
        self.ready();reply=self.call('PRIVATE_PREPARE',manifest='0'*64)
        self.assertEqual(reply['error'],'manifest_pin_not_authorized')
        p=self.support/'executor/freqtrade_consumer.py';p.write_bytes(p.read_bytes()+b'\n')
        reply=self.call('PRIVATE_PREPARE');self.assertEqual(reply['error'],'support_source_hash')
        self.assertEqual(list(self.private.iterdir()),[])

    def test_unknown_mode_and_altered_archive_are_rejected(self):
        self.ready();reply=self.call(mode='START_BOT')
        self.assertEqual(reply['error'],'finite_mode_required')
        path=next((self.project/'14_ledgers/research_intake_v1/rejected_payload_recovery').glob('*.zip'))
        path.write_bytes(b'bad')
        reply=self.call('PRIVATE_PREPARE');self.assertFalse(reply['ok'])
        self.assertEqual(list(self.private.iterdir()),[])

    def test_original_guard_rejection_has_no_private_writes(self):
        self.ready();before=self.production_hashes();reply=self.call('PRIVATE_PREPARE',deny_identity=True)
        self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'original_root_guard_rejected')
        self.assertEqual(list(self.private.iterdir()),[]);self.assertEqual(self.production_hashes(),before)

    def test_none_or_truthy_guard_is_not_explicit_authorization(self):
        self.ready();before=self.production_hashes()
        for changes in ({'parent_result':None},{'identity_result':None},
                        {'parent_result':1},{'identity_result':'yes'}):
            with self.subTest(changes=changes):
                reply=self.call('PRIVATE_PREPARE',**changes)
                self.assertFalse(reply['ok'])
                self.assertEqual(reply['error'],'original_root_guard_rejected')
                self.assertEqual(list(self.private.iterdir()),[])
                self.assertEqual(self.production_hashes(),before)

    def test_unmanifested_bytecode_directory_cannot_override_fixed_source(self):
        self.ready();(self.support/'executor/__pycache__').mkdir()
        reply=self.call('PRIVATE_PREPARE')
        self.assertFalse(reply['ok']);self.assertEqual(reply['error'],'unexpected_support_directory')
        self.assertEqual(list(self.private.iterdir()),[])


class FixturePortability(unittest.TestCase):
    def repository(self,root):
        repo=root/'repo';repo.mkdir()
        for name in json.loads(SUPPORT_MANIFEST.read_bytes())['files']:
            relative=FROZEN_SOURCES.get(name,Path(name))
            path=repo/relative;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes((WORK/relative).read_bytes())
        path=repo/FROZEN_CONSUMER;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((WORK/FROZEN_CONSUMER).read_bytes())
        path=repo/PROFILE;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((WORK/PROFILE).read_bytes())
        return repo

    def test_frozen_retention_source_remains_pinned_when_current_scanner_changes(self):
        # Every selected before source must remain original, including the two
        # intake/result files decoupled from future current-tree changes.
        for name,frozen in FROZEN_SOURCES.items():
            with self.subTest(name=name),tempfile.TemporaryDirectory()as temporary:
                root=Path(temporary).resolve();repo=self.repository(root)
                support_fixture(repo,root/'valid-support')
                source=repo/frozen;source.write_bytes(source.read_bytes()+b'\n')
                with self.assertRaisesRegex(ValueError,'fixture_committed_source_pin_changed:'+name):
                    support_fixture(repo,root/'changed-support')
                self.assertFalse((root/'changed-support').exists())

    def test_committed_files_generate_complete_fixture_without_private_archive(self):
        with tempfile.TemporaryDirectory()as temporary:
            out=Path(temporary).resolve()/'support';support_fixture(WORK,out)
            raw=SUPPORT_MANIFEST.read_bytes();doc=json.loads(raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),MANIFEST)
            self.assertEqual({p.relative_to(out).as_posix()for p in out.rglob('*')if p.is_file()},
                             set(doc['files'])|{'SUPPORT_MANIFEST.json'})
            for name,pin in doc['files'].items():
                data=(out/name).read_bytes()
                self.assertEqual(len(data),pin['bytes'])
                self.assertEqual(hashlib.sha256(data).hexdigest(),pin['sha256'])

    def test_old_and_reviewed_current_consumer_generate_identical_f583_closure(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary).resolve();repo=self.repository(root)
            support_fixture(repo,root/'reviewed-support')
            (repo/'executor/freqtrade_consumer.py').write_bytes((repo/FROZEN_CONSUMER).read_bytes())
            support_fixture(repo,root/'old-support')
            def contents(directory):
                return {p.relative_to(directory).as_posix():p.read_bytes()
                        for p in directory.rglob('*')if p.is_file()}
            self.assertEqual(contents(root/'reviewed-support'),contents(root/'old-support'))

    def test_frozen_consumer_corruption_is_rejected_for_old_and_reviewed_current(self):
        for old_current in (False,True):
            with self.subTest(old_current=old_current),tempfile.TemporaryDirectory()as temporary:
                root=Path(temporary).resolve();repo=self.repository(root);frozen=repo/FROZEN_CONSUMER
                if old_current:
                    (repo/'executor/freqtrade_consumer.py').write_bytes(frozen.read_bytes())
                frozen.write_bytes(frozen.read_bytes()+b'\n')
                error=('fixture_committed_source_pin_changed:executor/freqtrade_consumer.py'
                       if old_current else 'frozen_consumer_source_changed')
                with self.assertRaisesRegex(ValueError,'^'+error+'$'):
                    support_fixture(repo,root/'support')
                self.assertFalse((root/'support').exists())

    def test_frozen_consumer_symlink_is_rejected_for_old_and_reviewed_current(self):
        for old_current in (False,True):
            for parent_link in (False,True):
                with self.subTest(old_current=old_current,parent_link=parent_link),tempfile.TemporaryDirectory()as temporary:
                    root=Path(temporary).resolve();repo=self.repository(root);frozen=repo/FROZEN_CONSUMER
                    if old_current:
                        (repo/'executor/freqtrade_consumer.py').write_bytes(frozen.read_bytes())
                    if parent_link:
                        target=root/'original-sources';frozen.parent.rename(target)
                        frozen.parent.symlink_to(target,target_is_directory=True)
                    else:
                        target=root/'original-consumer.py';target.write_bytes(frozen.read_bytes())
                        frozen.unlink();frozen.symlink_to(target)
                    error='fixture_source_path'if old_current else'physical_source_required'
                    with self.assertRaisesRegex(ValueError,'^'+error+'$'):
                        support_fixture(repo,root/'support')
                    self.assertFalse((root/'support').exists())

    def test_changed_same_version_source_cannot_silently_repin_fixture(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary).resolve();repo=self.repository(root)
            path=repo/'executor/freqtrade_consumer.py';path.write_bytes(path.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'^pinned_source_changed:executor/freqtrade_consumer.py$'):
                support_fixture(repo,root/'support')
            self.assertFalse((root/'support').exists())

    def test_old_and_exact_b57_profiles_generate_identical_frozen_closure(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary).resolve();repo=self.repository(root)
            self.assertEqual(hashlib.sha256((repo/PROFILE).read_bytes()).hexdigest(),B57_PROFILE_SHA256)
            support_fixture(repo,root/'b57-support')
            (repo/PROFILE).write_bytes((repo/FROZEN_PROFILE).read_bytes())
            support_fixture(repo,root/'original-support')
            def contents(directory):
                return {p.relative_to(directory).as_posix():p.read_bytes()
                        for p in directory.rglob('*')if p.is_file()}
            self.assertEqual(contents(root/'b57-support'),contents(root/'original-support'))

    def test_changed_current_profile_cannot_hide_behind_valid_frozen_profile(self):
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary).resolve();repo=self.repository(root);path=repo/PROFILE
            path.write_bytes(path.read_bytes()+b'\n# SYNTHETIC_CURRENT_DRIFT\n')
            with self.assertRaisesRegex(ValueError,'^fixture_current_profile_source_pin_changed$'):
                support_fixture(repo,root/'support')
            self.assertFalse((root/'support').exists())


if __name__=='__main__':unittest.main(verbosity=2)
