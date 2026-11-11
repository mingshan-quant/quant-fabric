"""Protected real support bytes; synthetic signed-package verification fixture."""
from pathlib import Path
import hashlib,io,json,sqlite3,tempfile,unittest,zipfile
from unittest.mock import patch
import test_freqtrade_consumer as prior
from producer.contract_v1 import canonical,identity_hash,sha256,ContractError
from executor.native_prepare_profile import require_runtime_adapter,check_profile,WINDOW
from executor.daily_probe_ctl import validate_config

HERE=Path(__file__).resolve().parents[1]

class PrepareBridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=HERE);self.root=Path(self.tmp.name).resolve()
        self.intake=prior.IntakeFixture(self.root/'intake.sqlite3');self.consumer=prior.mod.Consumer(self.intake,self.root/'consumer')
        self.verify=patch.object(prior.mod,'verify',return_value=None);self.verify.start()
        old,m,files=self.intake.add();frag=json.loads(files['config_fragment.json']);frag.update(pairs=['ETH/USDT:USDT'],leverage_max=1)
        files['config_fragment.json']=canonical(frag)
        m.update(expires_at='2026-10-31T00:00:00Z',files={n:dict(bytes=len(v),sha256=sha256(v)) for n,v in files.items()})
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            for n,v in files.items():z.writestr(n,v)
            z.writestr('manifest.json',canonical(m))
        self.digest=identity_hash(m)
        with self.intake.connect() as c:c.execute('INSERT INTO packages VALUES(?,?,?,?)',(self.digest,'VERIFIED',canonical(m),out.getvalue()))
        from tools.build_input_support import build
        support=self.root/'staged_support'
        build(HERE, support)
        hashes=json.loads((support/'BUILD_RECEIPT.json').read_bytes())['daily_support_sha256']
        self.cfg={'schema_version':1,'environment':'TEST','exchange':'binance','account_id':'SYNTHETIC_TEST_ACCOUNT',
            'source_commit':'b'*40,'signal_ttl_seconds':60,'daily_diagnostic':True,'legacy_run_ids':[],
            'support_directory':str(support),'support_sha256':hashes}
        self.profile=self.root/'main-profile.json';self.save()
    def tearDown(self):self.verify.stop();self.tmp.cleanup()
    def save(self):self.profile.write_bytes(canonical(self.cfg));self.profile.chmod(0o600)
    def prepare(self):return self.consumer.prepare(self.digest,now=prior.NOW,native_profile=self.profile)
    def test_fixed_real_support_and_config_bound_to_original_SQLite(self):
        r=self.prepare();inp=self.consumer.directory/self.digest/'input'
        self.assertIn('qf_daily_support/executor/position_policy.py',r['native_prepared_files']);self.assertIn('executor/position_policy.py',r['daily_support_sha256'])
        self.assertIn('executor/account_native_client.py',r['daily_support_sha256']);self.assertNotIn('executor/account_native_root.py',r['daily_support_sha256'])
        cfg=json.loads((inp/'daily_config.json').read_bytes());validate_config(cfg)
        self.assertFalse(cfg['default_enabled']);self.assertEqual(cfg['native_run_id'],r['run_id'])
        self.assertEqual(cfg['window'],WINDOW);self.assertEqual(r['account_gate_scope']['signal_ttl_seconds'],60)
        with self.consumer.connect() as c:stored=json.loads(c.execute('SELECT record FROM runs WHERE digest=?',(self.digest,)).fetchone()[0])
        self.assertEqual(stored,json.loads((inp/'binding.json').read_bytes()));self.consumer._authoritative(r)
        require_runtime_adapter(r)
        with self.assertRaisesRegex(ContractError,'original_native_observer'):self.consumer.container_plan(r,None)
        for name in r['native_prepared_files']:self.assertEqual((inp/name).stat().st_mode&0o777,0o444)
    def test_existing_run_not_hot_upgraded_or_outbox_overwritten(self):
        old=self.consumer.prepare(self.digest,now=prior.NOW)
        p=self.consumer.directory/self.digest/'state/outbox.keep';p.write_bytes(b'preserve')
        with self.assertRaisesRegex(ContractError,'profile_immutable'):self.prepare()
        self.assertEqual(p.read_bytes(),b'preserve');self.assertNotIn('account_gate_scope',old)
    def test_LIVE_and_unbounded_TTL_refused_before_files(self):
        self.cfg['environment']='LIVE';self.save()
        with self.assertRaisesRegex(ContractError,'test_scope'):self.prepare()
        self.cfg['environment']='TEST';self.cfg['signal_ttl_seconds']=121;self.save()
        with self.assertRaisesRegex(ContractError,'bounded_ttl'):self.prepare()
        self.assertFalse((self.consumer.directory/self.digest).exists())
    def test_root_adapter_never_copied_to_sandbox_and_tamper_detected(self):
        r=self.prepare();inp=self.consumer.directory/self.digest/'input'
        self.assertFalse((inp/'qf_daily_support/executor/account_native_root.py').exists())
        p=inp/'qf_daily_support/executor/account_native_client.py';p.chmod(0o600);p.write_bytes(b'changed')
        with self.assertRaisesRegex(ContractError,'prepared_source_changed'):self.consumer._authoritative(r)
    def test_source_hash_failure_does_not_leave_orphan_run(self):
        self.cfg['support_sha256']['executor/account_native_client.py']='0'*64;self.save()
        with self.assertRaisesRegex(ContractError,'hash_mismatch'):self.prepare()
        self.assertFalse((self.consumer.directory/self.digest).exists())
    def test_ordinary_source_prepares_without_daily_window_or_control_config(self):
        self.cfg['daily_diagnostic']=False;self.save();r=self.prepare()
        self.assertEqual(r['account_execution_role'],'ORIGINAL_STRATEGY')
        self.assertEqual(r['account_gate_scope']['entry_mode'],'STRATEGY')
        self.assertNotIn('daily_config_sha256',r);self.assertNotIn('daily_execution_role',r)
        self.assertIn('qf_daily_support/executor/position_policy.py',r['native_prepared_files']);require_runtime_adapter(r)
        self.assertIn('qf_daily_support/executor/account_native_ordinary.py',r['native_prepared_files'])
        inp=self.consumer.directory/self.digest/'input'
        self.assertFalse((inp/'daily_config.json').exists());self.consumer._authoritative(r)
    def test_entry_role_flip_is_not_a_runtime_adapter(self):
        self.cfg['daily_diagnostic']=False;self.save();r=self.prepare()
        r['account_execution_role']='OWNER_DAILY_DIAGNOSTIC'
        with self.assertRaisesRegex(ContractError,'fixed_TEST_native'):require_runtime_adapter(r)

    def test_configured_window_reaches_the_frozen_prepared_input(self):
        window=dict(WINDOW,first_date_jst='2026-10-25',last_date_jst='2026-10-29',
            slot_jst='13:15',slot_utc='04:15',valid_from='2026-10-25T04:15:00Z',valid_until='2026-10-30T04:15:00Z')
        self.cfg['daily_window']=window;self.save();r=self.prepare()
        p=self.consumer.directory/self.digest/'input/daily_config.json'
        before=p.read_bytes();cfg=json.loads(before);validate_config(cfg)
        self.assertEqual(cfg['window'],window);self.assertEqual(cfg['slot_jst'],'13:15')
        self.assertFalse(cfg['default_enabled']);self.assertEqual(r['daily_config_sha256'],sha256(before))
        self.assertTrue(self.prepare()['resumed']);self.assertEqual(p.read_bytes(),before)

    def test_window_must_be_consistent_and_covered_by_the_signed_package(self):
        self.cfg['daily_window']=dict(WINDOW,slot_utc='01:00');self.save()
        with self.assertRaisesRegex(ContractError,'daily_window_config'):self.prepare()
        self.assertFalse((self.consumer.directory/self.digest).exists())
        self.cfg['daily_window']=dict(WINDOW,first_date_jst='2026-11-10',last_date_jst='2026-11-16',
            valid_from='2026-11-10T00:00:00Z',valid_until='2026-11-17T00:00:00Z');self.save()
        with self.assertRaisesRegex(ContractError,'cover_frozen_window'):self.prepare()
        self.assertFalse((self.consumer.directory/self.digest).exists())

    def test_ordinary_profile_does_not_silently_accept_daily_window(self):
        self.cfg.update(daily_diagnostic=False,daily_window=dict(WINDOW));self.save()
        with self.assertRaisesRegex(ContractError,'requires_diagnostic_profile'):self.prepare()
        self.assertFalse((self.consumer.directory/self.digest).exists())

if __name__=='__main__':unittest.main()
