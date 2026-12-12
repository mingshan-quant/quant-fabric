"""Synthetic Ed25519 identities and real SQLite, no production archive calls."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import closing
import io, json, os, sqlite3, tempfile, unittest, zipfile, sys
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer.contract_v1 import canonical, identity_hash, sha256, sign, ContractError
from executor.intake_v1 import Intake, unpack
from executor.freqtrade_consumer import Consumer
from executor import rejected_retention_v1 as R
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class NotSelected(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.store = Intake(self.root/'intake')
        self.consumer = Consumer(self.store, self.root/'consumer')
        self.key = Ed25519PrivateKey.generate()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.raw = self.make('initial')
        self.manifest, _ = unpack(self.raw)
        self.digest = identity_hash(self.manifest)
        pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.store.register(R.PRODUCER, pub, self.manifest,
                            trusted_receipt_sha256='a'*64, receiver='Main')
        self.store.package(self.raw)
        self.production_mapping = dict(R.ALLOWED_NOT_SELECTED)
        with self.store.connect() as c:
            row = c.execute('SELECT * FROM packages WHERE digest=?',(self.digest,)).fetchone()
        self.pins = {self.digest: dict(archive_sha256=sha256(self.raw), archive_bytes=len(self.raw),
                      record_sha256=sha256(canonical(R._record(row))), consumer_evidence_sha256='b'*64)}
        self.allow = patch.object(R, 'ALLOWED_NOT_SELECTED', self.pins)
        self.allow.start()

    def tearDown(self):
        self.allow.stop(); self.tmp.cleanup()

    def make(self, version, test=True):
        at = self.now.isoformat().replace('+00:00','Z')
        evidence = dict(data_interval='SYNTHETIC', data_sha256='1'*64, freqtrade_version='2026.9',
            fee_basis='SYNTHETIC', funding_basis='SYNTHETIC', trade_count=0, profit=-1.25,
            max_drawdown=2.5, walk_forward='UNKNOWN', double_cost='UNKNOWN', lookahead='UNKNOWN',
            recursive='UNKNOWN', decision='TEST' if test else 'KEEP', generated_at=at)
        files = {'strategy.py':b'class SyntheticArchive: pass\n', 'params.json':b'{}',
            'config_fragment.json':canonical(dict(pairs=['ETH/USDT:USDT'], timeframe='1h',
                trading_mode='futures', margin_mode='isolated', leverage_max=1)),
            'evidence.json':json.dumps(evidence,separators=(',',':')).encode()}
        manifest = dict(schema_version=1, producer_id=R.PRODUCER, package_version=version,
            test=test, strategy_class='SyntheticArchive', generated_at=at,
            expires_at=(self.now+timedelta(days=1)).isoformat().replace('+00:00','Z'),
            files={k:dict(bytes=len(v),sha256=sha256(v)) for k,v in files.items()})
        manifest = sign(manifest,self.key); out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for k,v in files.items():z.writestr(k,v)
            z.writestr('manifest.json',canonical(manifest))
        return out.getvalue()

    def archive(self, **changes):
        return R.retire_not_selected(self.store,self.digest,**(dict(
            consumer_directory=self.consumer.directory,evidence_sha256='b'*64,actor='Main')|changes))

    def rows(self):
        with self.store.connect() as c:
            return (c.execute('SELECT * FROM packages ORDER BY digest').fetchall(),
                    c.execute('SELECT * FROM events ORDER BY id').fetchall(),
                    c.execute('SELECT * FROM payload_retirements ORDER BY digest').fetchall())

    def test_production_scope_is_exact_eight_plus_two_main_pins(self):
        original = {'e28ac759c544f7e0c32ac5702ee7d27b13ef5159a3de16e5f5bb182314158da1', '57bb2142cd8d71f3c85014c63180207a5f35d61533ac31b5c581d7ae9b3c483a', '8f933df495e5a09def7b4dac1a3b63b7d2a0d204d9748c55472d2144a454888a', 'f685f01316e476619c62b9ae1dc6c9ebf95d7330bddd6809789ebe1c70a8ef67', '51a958fe1ebb6ac3bb06d3e60bc3cd0fc7ebce6457e6ffdd0e194c979e68f0d3', '6582ec4cde56f91c85b40c706ae65581a93582af2fff45b946a03e065071c414', 'af4fa8e762c17954017771e6be6cf4b5e1ba074017620410241ad63aa89e11c2', '424b9f4908ce29cc5206e0675fb5ba2277753898c1bbe9bf55a559aea04e11d5'}
        added_digest = 'cbb60b434f5536b4f25b60b83624014f49b54d6e117640eba8490154aa84b2c1'
        p11_digest = 'f0b349da37e63e7eb2d48e7b283f83e5768ff46cbc60f7a03c2644963c22d118'
        self.assertEqual(set(self.production_mapping), original | {added_digest, p11_digest})
        self.assertEqual(len(self.production_mapping), 10)
        self.assertEqual(self.production_mapping[p11_digest], {'archive_sha256': 'a7e0b1c6c62f0138b803aa3334e8b05ebfd1ed60fba39352dc7a5ffc814a2148', 'archive_bytes': 2726, 'record_sha256': '27a1a8e16d7777bd3e7da44c61aa00167f34182c5132eac6c49831abf0ef07d6', 'consumer_evidence_sha256': '67c9c1cb12ae58d5c544d2c3588b69b7ad56f5c9b3de12c5aff903d78f7a90d8'})
        self.assertNotIn(self.digest, self.production_mapping)
        self.assertFalse(set(self.production_mapping) & {p['replacement'] for p in R.ALLOWED_SUPERSEDED.values()})
        for digest in original:
            self.assertEqual(self.production_mapping[digest]['consumer_evidence_sha256'],
                'efe1ec4ac7231159ca44d6e915a0577721b786393f1e5a1ccca98c22b009e496')
        self.assertEqual(self.production_mapping[added_digest], {'archive_sha256': '6bc75697f654f3f0de0c68906e58073574540f961bdec04dd1e0b3a9f6089ec0', 'archive_bytes': 2730, 'record_sha256': '8968cf83921154a988c7092b719db9fbed916f08bb018aad139433a6ced85be5', 'consumer_evidence_sha256': 'b72e7cd5db40aaf3f8153df4d19384ac547387409717b1b5021dae31e4c7a2ae'})
        self.allow.stop()
        try:
            with self.assertRaisesRegex(ContractError, 'authority_or_scope'): self.archive()
        finally: self.allow.start()

    def test_superseded_replacement_reference_is_protected_even_without_native_run(self):
        protected=dict(R.ALLOWED_SUPERSEDED)
        protected['e'*64]={'replacement':self.digest}
        before=self.rows()
        with patch.object(R,'ALLOWED_SUPERSEDED',protected):
            with self.assertRaisesRegex(ContractError,'authority_or_scope'):self.archive()
        self.assertEqual(before,self.rows())

    def test_neutral_archive_preserves_original_receipt_evidence_and_business_times(self):
        before=self.rows(); old_reply=self.store.package(self.raw)
        event=self.archive();after=self.rows()
        self.assertEqual(before[0][0][:-1],after[0][0][:-1]);self.assertEqual(after[0][0][-1],b'')
        self.assertEqual(before[1],after[1]);self.assertEqual(len(after[2]),1)
        self.assertEqual(event['disposition'],'ARCHIVED_NOT_SELECTED')
        self.assertIs(event['economic_rejection_claimed'],False)
        self.assertEqual(event['status_preserved'],'VERIFIED')
        self.assertEqual(Path(event['recovery_path']).read_bytes(),self.raw)
        self.assertEqual(event['physical_bytes_reclaimed_claimed'],0)
        self.assertEqual(event['usage']['total_retained_archive_bytes'],len(self.raw))
        self.assertEqual(event['usage']['active_packages'],0)
        self.assertGreaterEqual(datetime.fromisoformat(event['delete_not_before'])-
            datetime.fromisoformat(event['retired_at']),timedelta(days=14))
        with patch('executor.intake_v1.MAX_STORED_PACKAGES',0):
            self.assertEqual(self.store.package(self.raw),old_reply)
        self.assertEqual(self.rows(),after)

    def test_duplicate_after_restart_keeps_same_event(self):
        one=self.archive();before=self.rows();self.store=Intake(self.root/'intake');two=self.archive()
        self.assertTrue(two['duplicate']);self.assertFalse(one['duplicate'])
        self.assertEqual({k:v for k,v in one.items() if k!='duplicate'},
                         {k:v for k,v in two.items() if k!='duplicate'})
        self.assertEqual(before,self.rows())

    def test_any_consumer_history_or_directory_refuses(self):
        for status in ['PREPARED','RUNNING','STOPPED','UNKNOWN']:
            with self.consumer.connect() as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.digest,'dry-synthetic',status,'t',b'{}'))
            before=self.rows()
            with self.assertRaisesRegex(ContractError,'consumer_reference'):self.archive()
            self.assertEqual(before,self.rows())
            with self.consumer.connect() as c:c.execute('DELETE FROM runs') # synthetic fixture only
        (self.consumer.directory/self.digest).mkdir()
        with self.assertRaisesRegex(ContractError,'directory_reference'):self.archive()

    def test_consumer_lock_then_original_consumer_reads_verified_recovery(self):
        original=R._write_recovery;checked=[]
        def race(*a,**kw):
            with closing(sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None)) as c:
                with self.assertRaises(sqlite3.OperationalError):c.execute('BEGIN IMMEDIATE')
                checked.append(True)
            return original(*a,**kw)
        with patch.object(R,'_write_recovery',race):self.archive()
        self.assertEqual(checked,[True])
        prepared = self.consumer.prepare(self.digest)
        self.assertEqual(prepared['package_sha256'], self.digest)
        self.assertTrue((self.consumer.directory/self.digest).is_dir())
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT archive FROM packages WHERE digest=?',(self.digest,)).fetchone()[0],b'')

    def test_live_readonly_adapters_verify_the_same_retired_payload(self):
        from deploy.owner_r187 import OWNER_R187_R166_SPLIT_DRAFT as operator
        from executor import live_ctl

        ledgers = self.root / '14_ledgers'
        ledgers.mkdir()
        for adapter, name in ((self.store, 'research_intake_v1'),
                              (self.consumer, 'research_live_consumer_v1')):
            adapter.directory = adapter.directory.rename(ledgers / name)
            adapter.db = adapter.directory / adapter.db.name
        original = Path(self.archive()['recovery_path'])
        before = self.rows()

        def check(consumer):
            self.assertEqual(consumer._verified_package(self.digest, self.now), unpack(self.raw))
            damaged = bytearray(self.raw)
            damaged[-1] ^= 1
            original.write_bytes(damaged)
            try:
                with self.assertRaisesRegex(ContractError, 'retention_backup_hash'):
                    consumer._verified_package(self.digest, self.now)
            finally:
                original.write_bytes(self.raw)
            with consumer.intake.connect() as connection:
                with self.assertRaises(sqlite3.OperationalError):
                    connection.execute('CREATE TABLE readonly_probe (id INTEGER)')

        source = 'd' * 40
        release = Path(live_ctl.__file__).resolve().parents[1]
        entries = ('executor/live_ctl.py', 'executor/native_renewal_custody.py', 'executor/freqtrade_consumer.py',
                   'executor/live_first_entry_v1.py', 'producer/freqai_fit_observation.py',
                   'executor/engineering_source_v1.py', 'live-profile.json')
        controller = live_ctl.Controller(root=self.root, clock=lambda: self.now)
        lstat = Path.lstat

        def root_owned_database(path):
            info = lstat(path)
            if path not in (self.store.db, self.consumer.db):
                return info
            fields = list(info)
            fields[4] = 0
            return os.stat_result(fields)

        def publish(consumer, digest, profile, **options):
            check(consumer)
            return 'a' * 64

        with patch.object(Path, 'lstat', root_owned_database):
            with (patch.object(controller, 'deployment', return_value={'source_commit': source, 'release_root': str(release)}),
                  patch.object(live_ctl, 'read_fixed', return_value={'files': dict.fromkeys(entries)}),
                  patch.object(live_ctl, 'selection_lock'), patch.object(Consumer, 'publish_live_renewal', publish)):
                receipt = controller.renewal_receipt(source, self.digest, 'b' * 64, None, None)
                self.assertEqual(receipt['receipt_sha256'], 'a' * 64)
            with (patch.object(operator, 'HOME', self.root), patch.object(operator, 'ROOT', self.consumer.directory),
                  patch.object(sys, 'path', sys.path.copy()), patch.dict(os.environ)):
                modules = operator.modules({'release': str(release)})
                check(modules['ReadOnlyConsumer']())
        self.assertEqual(self.rows(), before)

    def test_bad_pins_actor_evidence_and_original_state_refuse(self):
        for change in [dict(actor='Harness'),dict(evidence_sha256='c'*64)]:
            with self.assertRaisesRegex(ContractError,'authority_or_scope'):self.archive(**change)
        pin=self.pins[self.digest];before=self.rows()
        for key,value in [('archive_sha256','0'*64),('archive_bytes',len(self.raw)+1),('record_sha256','0'*64)]:
            old=pin[key];pin[key]=value
            with self.assertRaises(ContractError):self.archive()
            pin[key]=old;self.assertEqual(before,self.rows())
        pin['archive_bytes']=True
        with self.assertRaisesRegex(ContractError,'authority_or_scope'):self.archive()
        pin['archive_bytes']=len(self.raw)
        with self.store.connect() as c:c.execute("UPDATE packages SET status='DRYRUN' WHERE digest=?",(self.digest,))
        with self.assertRaisesRegex(ContractError,'original_hash_or_state'):self.archive()

    def test_non_test_package_cannot_be_archived_even_with_pinned_record(self):
        raw=self.make('not-test',test=False);m,_=unpack(raw);d=identity_hash(m);reply=self.store.package(raw)
        self.assertEqual(reply['status'],'VERIFIED')
        with self.store.connect() as c:row=c.execute('SELECT * FROM packages WHERE digest=?',(d,)).fetchone()
        self.pins[d]=dict(archive_sha256=sha256(raw),archive_bytes=len(raw),
            record_sha256=sha256(canonical(R._record(row))),consumer_evidence_sha256='b'*64)
        with self.assertRaisesRegex(ContractError,'test_identity'):
            R.retire_not_selected(self.store,d,consumer_directory=self.consumer.directory,
                                 evidence_sha256='b'*64,actor='Main')

    def test_crash_after_fsync_counts_orphan_and_resumes_without_duplicate(self):
        original=R._write_recovery;before=self.rows()
        def crash(*a,**kw):original(*a,**kw);raise RuntimeError('synthetic loss after fsync')
        with patch.object(R,'_write_recovery',crash),self.assertRaises(RuntimeError):self.archive()
        self.assertEqual(before,self.rows())
        with self.store.connect() as c:u=R.retention_usage(c)
        self.assertEqual(u['total_retained_archive_bytes'],2*len(self.raw))
        self.assertEqual(u['uncommitted_or_extra_recovery_bytes'],len(self.raw))
        self.assertFalse(self.archive()['duplicate']);self.assertEqual(len(self.rows()[2]),1)

    def test_crash_after_sql_before_commit_rolls_back_original(self):
        original=R._commit_retirement;before=self.rows()
        def crash(*a,**kw):original(*a,**kw);raise RuntimeError('synthetic loss before commit')
        with patch.object(R,'_commit_retirement',crash),self.assertRaises(RuntimeError):self.archive()
        self.assertEqual(before,self.rows());self.assertFalse(self.archive()['duplicate'])

    def _process_loss(self, function_name, exit_code):
        before=self.rows();pid=os.fork()
        if pid == 0:
            original=getattr(R,function_name)
            def crash(*a,**kw):
                original(*a,**kw);os._exit(exit_code)
            setattr(R,function_name,crash)
            try:self.archive()
            except BaseException:os._exit(99)
            os._exit(98)
        _,status=os.waitpid(pid,0)
        self.assertEqual(os.waitstatus_to_exitcode(status),exit_code)
        self.assertEqual(before,self.rows())
        with self.store.connect() as c:u=R.retention_usage(c)
        self.assertEqual(u['active_packages'],1)
        self.assertEqual(u['total_retained_archive_bytes'],2*len(self.raw))
        self.assertFalse(self.archive()['duplicate']);self.assertEqual(len(self.rows()[2]),1)

    def test_actual_process_exit_after_fsync_preserves_original_and_resume(self):
        self._process_loss('_write_recovery',81)

    def test_actual_process_exit_after_sql_preserves_original_and_resume(self):
        self._process_loss('_commit_retirement',82)

    def test_total_bytes_and_transient_copy_stay_inside_existing_cap(self):
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',len(self.raw)):
            with self.assertRaisesRegex(ContractError,'capacity_reached'):self.archive()
        self.assertEqual(self.archive()['usage']['total_retained_archive_bytes'],len(self.raw))
        raw=self.make('next')
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',len(self.raw)):
            with self.assertRaisesRegex(ContractError,'capacity_reached'):self.store.package(raw)

    def test_actual_32_active_boundary_then_archive_one_allows_exactly_one(self):
        for n in range(31):self.store.package(self.make('fill-'+str(n)))
        extra=self.make('boundary')
        with self.assertRaisesRegex(ContractError,'capacity_reached'):self.store.package(extra)
        self.assertEqual(self.archive()['usage']['active_packages'],31)
        self.assertEqual(self.store.package(extra)['status'],'VERIFIED')
        with self.assertRaisesRegex(ContractError,'capacity_reached'):self.store.package(self.make('beyond'))

    def test_missing_recovery_or_changed_disposition_fails_closed(self):
        event=self.archive();recovery=Path(event['recovery_path']);original=recovery.read_bytes()
        recovery.unlink()
        with self.store.connect() as c:
            with self.assertRaisesRegex(ContractError,'backup_missing'):R.retention_usage(c)
        recovery.write_bytes(original)
        with self.store.connect() as c:
            e=json.loads(c.execute('SELECT event FROM payload_retirements').fetchone()[0]);e['economic_rejection_claimed']=True
            c.execute('UPDATE payload_retirements SET event=?',(canonical(e),))
        with self.store.connect() as c:
            with self.assertRaisesRegex(ContractError,'ledger_inconsistent'):R.retention_usage(c)

    def test_unknown_list_member_and_backup_symlink_refuse_without_external_write(self):
        with self.assertRaisesRegex(ContractError,'authority_or_scope'):
            R.retire_not_selected(self.store,'f'*64,consumer_directory=self.consumer.directory,
                                  evidence_sha256='b'*64,actor='Main')
        root=self.store.directory/R.RECOVERY_DIR;root.mkdir(mode=0o700)
        target=self.root/'outside';target.write_bytes(self.raw)
        (root/(self.digest+'.zip')).symlink_to(target)
        with self.assertRaisesRegex(ContractError,'symlink'):self.archive()
        self.assertEqual(target.read_bytes(),self.raw)


if __name__ == '__main__':unittest.main(verbosity=2)
