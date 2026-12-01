"""Synthetic local files/real Ed25519 only; no SDK, HTTP or runtime authority."""
from pathlib import Path
import json,sys,tempfile,unittest,zipfile
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
import pack_new as P
import supply_core as S
import result_delivery as D
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


class CountedKey(Ed25519PrivateKey):
    def __init__(self):self.key=Ed25519PrivateKey.generate();self.calls=0
    def sign(self,value):self.calls+=1;return self.key.sign(value)
    def public_key(self):return self.key.public_key()
    def private_bytes(self,*a,**k):raise AssertionError('no key export')
    def private_bytes_raw(self):raise AssertionError('no key export')
    def __copy__(self):return self
    def __deepcopy__(self,memo):return self


class FrozenPublication(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.key=CountedKey();self.pid='research-01-synthetic-frozen'
        S.atomic(self.root/'handoff/HANDOFF.json',{'public_key':P.C.public_key_hex(self.key.public_key())})
        self.files={'strategy.py':b'class FrozenMinute: pass\n','params.json':b'{}\n',
            'config_fragment.json':b'{"timeframe":"1m"}\n','evidence.json':b'{"scope":"synthetic"}\n'}
        self.metadata={'kind':'SYNTHETIC_FROZEN_TEST','source_ref':{'sha256':'a'*64}}
        self.out=self.root/'outbox'/(self.pid+'.queued')
        self.args=dict(producer_id='research-01',package_version='synthetic-frozen',
            strategy_class='FrozenMinute',files=self.files,signer=self.key,outbox_metadata=self.metadata)

    def publish(self,**kw):return P.publish_frozen(self.root,self.pid,**dict(self.args,**kw))

    def test_original_class_files_unknown_status_and_archive_are_not_resigned(self):
        first=self.publish();raw=Path(first['zip']).read_bytes()
        with zipfile.ZipFile(first['zip'])as z:
            manifest=json.loads(z.read('manifest.json'))
            self.assertEqual(z.read('config_fragment.json'),self.files['config_fragment.json'])
            self.assertEqual(manifest['strategy_class'],'FrozenMinute')
            self.assertTrue(P.C.verify_hex(self.key.public_key(),manifest['signature'],
                P.C.canonical_bytes({k:v for k,v in manifest.items()if k!='signature'})))
        first.update(status='UNKNOWN',attempts=1,native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP')
        S.atomic(self.out,first);before=self.out.read_bytes()
        self.assertEqual(self.publish(),first);self.assertEqual(self.out.read_bytes(),before)
        self.assertEqual(Path(first['zip']).read_bytes(),raw);self.assertEqual(self.key.calls,1)

    def test_sync_failure_prevents_outbox_and_recovery_does_not_resign(self):
        real=S.sync_file
        def fail(path,*args):
            if Path(path).name=='strategy.py':raise OSError('synthetic fsync failure')
            return real(path,*args)
        with patch.object(S,'sync_file',side_effect=fail),self.assertRaises(OSError):self.publish()
        self.assertFalse(self.out.exists());self.assertEqual(self.key.calls,1)
        row=self.publish();self.assertTrue(self.out.exists());self.assertEqual(self.key.calls,1)
        self.assertEqual(row['status'],'QUEUED')

    def test_verified_source_mutation_during_sync_refuses_before_outbox(self):
        real=S.sync_file
        def change(path,*args):
            if Path(path).name=='strategy.py':Path(path).write_bytes(b'changed after verification')
            return real(path,*args)
        with patch.object(S,'sync_file',side_effect=change),self.assertRaisesRegex(ValueError,'durable_original_changed'):
            self.publish()
        self.assertFalse(self.out.exists());self.assertEqual(self.key.calls,1)

    def test_capacity_and_pack_locks_and_durable_files_precede_outbox(self):
        events=[];real_sync=S.sync_file;real_atomic=S.atomic
        def budget(root,capacity,**kw):
            for name in ('.core-pack.lock','.core-result-queue.lock'):
                with self.assertRaises(S.LockBusy):
                    with S.lock(self.root/'state'/name,wait=False):pass
            events.append(('budget',kw))
        def sync(path,*args):events.append(('sync',Path(path).name));return real_sync(path,*args)
        def atomic(path,value):
            if path==self.out:
                names=[x[1]for x in events if x[0]=='sync']
                self.assertTrue(set(P.FILES+('manifest.json',self.pid+'.zip'))<=set(names))
                events.append(('outbox',None))
            return real_atomic(path,value)
        with patch.object(D,'_capacity',return_value={'synthetic':True}),patch.object(D,'_budget',side_effect=budget),                patch.object(S,'sync_file',side_effect=sync),patch.object(S,'atomic',side_effect=atomic):
            self.publish()
        calls=[x[1]for x in events if x[0]=='budget'];self.assertEqual(len(calls),2)
        self.assertGreater(calls[1]['add_bytes'],sum(map(len,self.files.values()))+S.MAX_STATE)
        self.assertEqual(sum(x[0]=='outbox'for x in events),1)

    def test_capacity_refusal_before_signature_and_files(self):
        with patch.object(D,'_capacity',return_value={}),patch.object(D,'_budget',side_effect=ValueError('budget')):
            with self.assertRaisesRegex(ValueError,'budget'):self.publish()
        self.assertEqual(self.key.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_changes_to_payload_archive_or_outbox_refuse_original(self):
        row=self.publish();archive=Path(row['zip']);original=archive.read_bytes()
        with self.assertRaisesRegex(ValueError,'existing_package_inspect'):
            self.publish(files=dict(self.files,**{'strategy.py':b'changed caller bytes'}))
        with zipfile.ZipFile(archive,'w')as z:
            for n,b in self.files.items():z.writestr(n,b'changed'if n=='strategy.py'else b)
            z.writestr('manifest.json',(archive.with_suffix('')/'manifest.json').read_bytes())
        with self.assertRaisesRegex(ValueError,'existing_archive_changed'):self.publish()
        archive.write_bytes(original);row['archive_sha256']='f'*64;S.atomic(self.out,row)
        with self.assertRaisesRegex(ValueError,'original_outbox_inspect'):self.publish()
        self.assertEqual(self.key.calls,1)

    def test_replay_crash_recovers_same_zip_then_records_once(self):
        seen=[];journal=self.root/'records/synthetic.jsonl'
        def replay(directory,manifest,digest):
            self.assertFalse(self.out.exists());seen.append((directory,digest))
            raise RuntimeError('synthetic pre-outbox crash')
        def record(row,directory):
            self.assertTrue(self.out.exists())
            S.append_once(journal,{'package_id':row['package_id']},'package_id',row['package_id'])
        with self.assertRaisesRegex(RuntimeError,'pre-outbox crash'):self.publish(before_outbox=replay,recorded=record)
        archive=seen[0][0].with_suffix('.zip');raw=archive.read_bytes();self.assertFalse(self.out.exists())
        self.publish(recorded=record);self.publish(recorded=record)
        self.assertEqual(archive.read_bytes(),raw);self.assertEqual(self.key.calls,1)
        self.assertEqual(len(list(S.journal_rows(journal))),1)

    def test_shadow_wait_reuses_unsigned_identity_and_precedes_first_signature(self):
        now = datetime(2026, 11, 23, tzinfo=timezone.utc)
        marker = self.root/'freeze/forward_signing'/(self.pid+'.json')
        arm = {'run_id': 'synthetic-paper', 'public_config_sha256': 'a'*64}
        observed = []

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        def provider(raw, digest):
            self.assertEqual(self.key.calls, 0)
            self.assertFalse((self.root/'packages'/self.pid).exists())
            self.assertFalse(self.out.exists())
            self.assertEqual(P.C.canonical_bytes(S.load(marker)['unsigned_manifest']), raw)
            observed.append((raw, digest))
            return arm if len(observed) == 2 else None

        def bind(directory, manifest, digest, *, shadow_arm):
            self.assertEqual(self.key.calls, 1)
            self.assertFalse(self.out.exists())
            self.assertEqual(S.load(marker)['shadow_arm'], shadow_arm)
            self.assertEqual((digest, shadow_arm), (observed[0][1], arm))
            self.assertTrue(P.C.verify_hex(self.key.public_key(), manifest['signature'], observed[0][0]))

        with patch.object(P, 'datetime', Clock):
            self.assertEqual(self.publish(shadow_provider=provider, before_outbox=bind)['status'], 'WAIT_SHADOW')
            self.assertEqual(self.key.calls, 0)
            now += timedelta(minutes=1)
            row = self.publish(shadow_provider=provider, before_outbox=bind)
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(row['manifest_sha256'], observed[0][1])
        self.assertEqual(row['status'], 'QUEUED')

    def test_shadow_recovery_never_creates_a_second_arm_or_resigns(self):
        arm = {'run_id': 'synthetic-paper', 'public_config_sha256': 'a'*64}
        seen = []

        def bind(directory, manifest, digest, *, shadow_arm):
            self.assertEqual(arm, shadow_arm)
            seen.append(digest)
            if len(seen) == 1:
                raise RuntimeError('synthetic interruption after signing')

        def forbidden(*args):
            self.fail('signed recovery must not invoke a pre-sign provider')

        with self.assertRaisesRegex(RuntimeError, 'after signing'):
            self.publish(shadow_provider=lambda *_: arm, before_outbox=bind)
        row = self.publish(before_outbox=bind)
        self.assertEqual(self.publish(shadow_provider=forbidden, before_outbox=bind), row)
        self.assertEqual(seen, [row['manifest_sha256']]*3)
        self.assertEqual(self.key.calls, 1)

    def test_guarded_shadow_rechecks_after_provider_and_arm_fsync(self):
        arm = {'run_id': 'synthetic-paper', 'public_config_sha256': 'a'*64}
        now = datetime(2026, 12, 1, 19, 10, 0, tzinfo=timezone.utc)
        until = now + timedelta(seconds=15)
        path = self.root/'freeze/forward_signing'/(self.pid+'.json')

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        def validate(when):
            if when >= until:
                raise ValueError('return_prepare_current_risk_selection_expired')

        def slow_provider(*_):
            nonlocal now
            now = until
            return arm

        atomic = S.atomic_bytes
        def slow_fsync(target, raw):
            nonlocal now
            atomic(target, raw)
            if target == path and json.loads(raw)['shadow_arm'] == arm:
                now = until

        kw = dict(before_outbox=lambda *a, **k: None, before_sign=validate)
        with patch.object(P, 'datetime', Clock):
            self.publish(shadow_provider=lambda *_: None, **kw)
            unsigned = path.read_bytes()
            with patch.object(S, 'atomic_bytes', wraps=atomic) as writes:
                with self.assertRaisesRegex(ValueError, 'risk_selection_expired'):
                    self.publish(shadow_provider=slow_provider, **kw)
                self.assertFalse(writes.called)
            self.assertEqual(path.read_bytes(), unsigned)
            until += timedelta(seconds=15)
            with patch.object(S, 'atomic_bytes', side_effect=slow_fsync):
                with self.assertRaisesRegex(ValueError, 'risk_selection_expired'):
                    self.publish(shadow_provider=lambda *_: arm, **kw)
            self.assertEqual(path.read_bytes(), unsigned)
            self.assertEqual(self.key.calls, 0)
            self.assertFalse(self.out.exists())
            until += timedelta(seconds=15)
            row = self.publish(shadow_provider=lambda *_: arm, **kw)
        self.assertEqual(row['status'], 'QUEUED')
        self.assertEqual(self.key.calls, 1)

    def test_unknown_key_outcome_cannot_clear_a_persisted_arm(self):
        arm = {'run_id': 'synthetic-paper', 'public_config_sha256': 'a'*64}
        kw = dict(before_outbox=lambda *a, **k: None, before_sign=lambda when: None,
                  shadow_provider=lambda *_: arm)
        sign = self.key.sign
        def interrupted(raw):
            sign(raw)
            raise OSError('key returned no receipt')

        with patch.object(self.key, 'sign', side_effect=interrupted):
            with self.assertRaisesRegex(OSError, 'no receipt'):
                self.publish(**kw)
        path = self.root/'freeze/forward_signing'/(self.pid+'.json')
        prior = path.read_bytes()
        self.assertEqual(json.loads(prior)['shadow_arm'], arm)
        with self.assertRaisesRegex(ValueError, 'original_delivery_inspect'):
            self.publish(**kw)
        self.assertEqual(self.key.calls, 1)
        self.assertFalse(self.out.exists())
        self.assertEqual(path.read_bytes(), prior)

    def test_signed_recovery_cannot_replace_a_missing_original(self):
        with self.assertRaisesRegex(ValueError,'signed_package_original_missing'):
            self.publish(recover_only=True)
        self.assertEqual(self.key.calls,0)
        self.assertFalse(self.out.exists())

    def test_pending_unsigned_shadow_cannot_be_bypassed_by_disabling_the_provider(self):
        report = self.publish(shadow_provider=lambda *_: None, before_outbox=lambda *_: None)
        self.assertEqual(report['status'], 'WAIT_SHADOW')
        with self.assertRaisesRegex(ValueError, 'frozen_shadow_signing_context'):
            self.publish(before_outbox=lambda *_: None)
        self.assertEqual(self.key.calls, 0)
        self.assertFalse(self.out.exists())

    def test_published_package_cannot_gain_a_prospective_arm_on_retry(self):
        row = self.publish()
        before = self.out.read_bytes()

        def forbidden(*args):
            self.fail('an old signed package cannot start a prospective arm')

        def bind(directory, manifest, digest, *, shadow_arm=None):
            self.assertIsNone(shadow_arm)
            self.assertEqual(digest, row['manifest_sha256'])

        self.assertEqual(row, self.publish(shadow_provider=forbidden, before_outbox=bind))
        self.assertEqual(self.out.read_bytes(), before)
        self.assertEqual(self.key.calls, 1)
        self.assertFalse((self.root/'freeze/forward_signing').exists())

    def test_expiry_while_waiting_for_shadow_prevents_signature(self):
        now = datetime(2026, 11, 23, tzinfo=timezone.utc)
        deadline = (now + timedelta(seconds=5)).isoformat().replace('+00:00', 'Z')

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        def late(*args):
            nonlocal now
            now += timedelta(seconds=6)
            return {'run_id': 'synthetic-paper', 'public_config_sha256': 'a'*64}

        with patch.object(P, 'datetime', Clock):
            with self.assertRaisesRegex(ValueError, 'checkpoint_expired_before_sign'):
                self.publish(not_after=deadline, shadow_provider=late, before_outbox=lambda *args, **kw: None)
        self.assertEqual(self.key.calls, 0)
        self.assertFalse(self.out.exists())

    def test_orphan_original_and_wrong_signer_never_regenerate(self):
        for signer in (None,CountedKey()):
            with self.assertRaisesRegex(ValueError,'RAM_registered_signer'):self.publish(signer=signer)
        self.assertFalse((self.root/'packages').exists())
        self.out.parent.mkdir();self.out.write_text('{"status":"UNKNOWN"}')
        with self.assertRaisesRegex(ValueError,'original_requires_reconciliation'):self.publish()
        self.assertEqual(self.key.calls,0);self.assertEqual(json.loads(self.out.read_text())['status'],'UNKNOWN')

    def test_checkpoint_expires_between_prepare_and_sign_and_recovery_keeps_original(self):
        now=datetime(2026,11,12,tzinfo=timezone.utc)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return now
        deadline=(now+timedelta(minutes=1)).isoformat().replace('+00:00','Z')
        with patch.object(P,'datetime',Clock):first=self.publish(not_after=deadline)
        raw=Path(first['zip']).read_bytes()
        now+=timedelta(minutes=2)
        with patch.object(P,'datetime',Clock):
            self.assertEqual(self.publish(not_after=deadline),first)
            with self.assertRaisesRegex(ValueError,'checkpoint_expired_before_sign'):
                P.publish_frozen(self.root,self.pid+'-new',not_after=deadline,**self.args)
        self.assertEqual(self.key.calls,1);self.assertEqual(Path(first['zip']).read_bytes(),raw)
        with zipfile.ZipFile(first['zip'])as z:self.assertEqual(json.loads(z.read('manifest.json'))['expires_at'],deadline)
        self.assertFalse((self.root/'outbox'/(self.pid+'-new.queued')).exists())

    def test_legacy_package_uses_same_archive_durability_before_outbox(self):
        from test_r55_native_h9_packaging import NativePackaging
        case=NativePackaging('test_repeat_and_outbox_recovery_never_resign_or_add_trial')
        self.addCleanup(case.doCleanups);case.setUp();case.prepare()
        synced=[];sync=S.sync_file;atomic=S.atomic
        def remember(path,*args):synced.append(Path(path));return sync(path,*args)
        def guard(path,value):
            if Path(path).suffix=='.queued':
                self.assertIn(Path(value['zip']),synced,'archive durability must precede original outbox')
            return atomic(path,value)
        with patch.object(S,'sync_file',side_effect=remember),patch.object(S,'atomic',side_effect=guard):
            case.package()

    def test_publication_paths_do_not_follow_symlinks(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir()
        (self.root/'packages').symlink_to(elsewhere,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'existing_package_changed'):self.publish()
        self.assertEqual(self.key.calls,0);self.assertFalse(self.out.exists())


if __name__=='__main__':unittest.main()
