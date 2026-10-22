"""Synthetic Owner authorization and possession; never a production key."""
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from producer.contract_v1 import ContractError, FILES, canonical, identity_hash, sha256, sign
from executor.intake_v1 import Intake
from executor.pairing_v1 import Pairing, AUDIENCE, HANDOFF_DOMAIN, PROOF_DOMAIN, stamp

CRYPTO = importlib.util.find_spec('cryptography') is not None


@unittest.skipUnless(CRYPTO, 'existing cryptography missing; pairing UNVERIFIED, no install')
class PairingTests(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.key = Ed25519PrivateKey.generate();self.other = Ed25519PrivateKey.generate()
        self.pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.other_pub = self.other.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.tmp = tempfile.TemporaryDirectory();self.directory = Path(self.tmp.name).resolve()
        self.store = Intake(self.directory);self.pairing = Pairing(self.store, lambda: self.now)
        self.original = json.dumps({'producer_id':'SYNTHETIC-test-producer','public_key':self.pub,'account':'SYNTHETIC'},indent=2)+'\n'
        self.owner_source = 'a'*64
        self.config = {'schema_version':1,'enabled':True,'public_key':self.pub,
                       'handoff_sha256':sha256(self.original.encode()),'owner_source_sha256':self.owner_source,
                       'expires_at':stamp(self.now+timedelta(hours=2)),'audience':AUDIENCE}
        self.authorize()

    def tearDown(self):self.tmp.cleanup()

    def authorize(self):
        self.pairing.authority.write_bytes(canonical(self.config));os.chmod(self.pairing.authority,0o600)

    def handoff(self, **changes):
        value={'phase':'handoff','domain':HANDOFF_DOMAIN,'producer_id':'SYNTHETIC-test-producer',
               'public_key':self.pub,'handoff_utf8':self.original,'handoff_sha256':sha256(self.original.encode()),
               'generated_at':stamp(self.now),'nonce':'synthetic-nonce'}
        value.update(changes);return sign(value,self.key)

    def sample(self, **changes):
        value={'schema_version':1,'producer_id':'SYNTHETIC-test-producer','package_version':'synthetic-v1',
               'test':True,'strategy_class':'SyntheticIStrategy','generated_at':stamp(self.now),
               'expires_at':stamp(self.now+timedelta(hours=1)),
               'files':{n:{'bytes':1,'sha256':'0'*64}for n in FILES}}
        value.update(changes);return sign(value,self.key)

    def proof(self, challenge, **changes):
        value={'phase':'proof','domain':PROOF_DOMAIN,'producer_id':'SYNTHETIC-test-producer',
               'public_key':self.pub,'challenge':challenge,'sample_manifest':self.sample(),
               'generated_at':stamp(self.now)}
        value.update(changes);return sign(value,self.key)

    def receive(self, value):return self.pairing.receive(canonical(value))

    def challenged(self):return self.receive(self.handoff())['challenge']

    def test_default_disabled_and_permissions(self):
        self.pairing.authority.unlink()
        self.assertFalse(self.pairing.info()['pairing_enabled'])
        with self.assertRaisesRegex(ContractError,'closed_or_disabled'):self.receive(self.handoff())
        self.authorize();os.chmod(self.pairing.authority,0o644)
        with self.assertRaisesRegex(ContractError,'permissions'):self.receive(self.handoff())

    def test_unknown_key_tamper_and_producer_mismatch(self):
        bad=sign({**self.handoff(),'public_key':self.other_pub},self.other)
        with self.assertRaisesRegex(ContractError,'not_owner_authorized'):self.receive(bad)
        with self.assertRaisesRegex(ContractError,'owner_hash_mismatch'):self.receive(self.handoff(handoff_utf8=self.original+' '))
        with self.assertRaisesRegex(ContractError,'producer_mismatch'):self.receive(self.handoff(producer_id='SYNTHETIC-impostor'))

    def test_challenge_is_bound_repeated_request_never_extends(self):
        first=self.challenged();self.now+=timedelta(seconds=20)
        second=self.receive(self.handoff(nonce='different-attempt'))
        self.assertEqual(first,second['challenge']);self.assertTrue(second['duplicate'])
        self.assertEqual(first['audience'],AUDIENCE)
        self.assertEqual(first['owner_source_sha256'],self.owner_source)

    def test_bad_signature_does_not_consume_challenge(self):
        challenge=self.challenged();bad=self.proof(challenge);bad['signature']='0'*128
        with self.assertRaisesRegex(ContractError,'signature_invalid'):self.receive(bad)
        self.assertEqual(self.receive(self.proof(challenge))['status'],'RECEIVED')
        with self.store.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM producers').fetchone()[0],0)

    def test_wrong_challenge_audience_and_expiry_rejected(self):
        challenge=self.challenged()
        for key in ['nonce','audience','challenge_id','producer_id']:
            bad=copy.deepcopy(challenge);bad[key]='SYNTHETIC-wrong'
            with self.subTest(key=key),self.assertRaisesRegex(ContractError,'challenge_changed'):self.receive(self.proof(bad))
        self.now+=timedelta(seconds=601)
        with self.assertRaisesRegex(ContractError,'challenge_expired'):self.receive(self.proof(challenge))

    def test_sample_producer_wrong_key_and_expired_rejected(self):
        challenge=self.challenged()
        samples=[self.sample(producer_id='SYNTHETIC-other'),sign(self.sample(),self.other),self.sample(expires_at=stamp(self.now-timedelta(seconds=1)))]
        for sample in samples:
            with self.subTest(sample=identity_hash(sample)),self.assertRaises(ContractError):self.receive(self.proof(challenge,sample_manifest=sample))

    def test_proof_duplicate_and_concurrent_once_no_registration(self):
        proof=self.proof(self.challenged())
        with ThreadPoolExecutor(max_workers=2)as pool:results=list(pool.map(lambda _:self.receive(proof),range(2)))
        self.assertEqual(results[0]['receipt_id'],results[1]['receipt_id'])
        self.assertEqual(sum(not x['duplicate']for x in results),1)
        self.now+=timedelta(seconds=700)
        self.assertTrue(self.receive(proof)['duplicate'])
        with self.assertRaisesRegex(ContractError,'already_consumed'):self.receive(self.proof(proof['challenge']))

    def test_main_registration_closes_and_restart_stays_closed(self):
        self.receive(self.proof(self.challenged()))
        with self.assertRaisesRegex(ContractError,'main_local'):self.pairing.register_pending(receiver='HTTP',owner_source_sha256=self.owner_source)
        with self.assertRaisesRegex(ContractError,'source_not_confirmed'):self.pairing.register_pending(receiver='Main',owner_source_sha256='b'*64)
        receipt=self.pairing.register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        self.assertEqual(receipt['registration_status'],'REGISTERED')
        restarted=Pairing(self.store,lambda:self.now)
        self.assertFalse(restarted.info()['pairing_enabled'])
        self.assertEqual(restarted.register_pending(receiver='Main',owner_source_sha256=self.owner_source),receipt)
        with self.assertRaisesRegex(ContractError,'closed_or_disabled'):self.receive(self.handoff())

    def test_registration_after_crash_closes_without_new_identity(self):
        self.receive(self.proof(self.challenged()))
        original=self.pairing.close_authority
        self.pairing.close_authority=lambda *_:(_ for _ in ()).throw(RuntimeError('SYNTHETIC-crash'))
        with self.assertRaises(RuntimeError):self.pairing.register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        self.pairing.close_authority=original
        receipt=Pairing(self.store,lambda:self.now).register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        self.assertEqual(receipt['registration_status'],'REGISTERED')
        self.assertFalse(self.pairing.info()['pairing_enabled'])

    def test_bounds_duplicates_unicode_and_secret_original_rejected(self):
        for raw in [b'x'*50001,b'{"phase":"handoff","phase":"proof"}',b'{"x":"\\ud800"}']:
            with self.assertRaises(ContractError):self.pairing.receive(raw)
        secret=json.dumps({'producer_id':'SYNTHETIC-test-producer','public_key':self.pub,'private_key':'SYNTHETIC-NOT-A-SECRET'})
        self.config['handoff_sha256']=sha256(secret.encode());self.authorize()
        with self.assertRaisesRegex(ContractError,'secret_field'):self.receive(self.handoff(handoff_utf8=secret,handoff_sha256=sha256(secret.encode())))
        for value in [['PUBLIC-SYNTHETIC'], {'value':'PUBLIC-SYNTHETIC'}, 123]:
            original=json.dumps({'producer_id':'SYNTHETIC-test-producer','public_key':self.pub,'api_token':value})
            self.config['handoff_sha256']=sha256(original.encode());self.authorize()
            with self.subTest(value_type=type(value).__name__),self.assertRaisesRegex(ContractError,'secret_field'):
                self.receive(self.handoff(handoff_utf8=original,handoff_sha256=sha256(original.encode())))

    def test_original_handoff_public_key_object_and_private_path_metadata(self):
        import base64
        original={'producer_id':'SYNTHETIC-test-producer','public_key':{
            'algorithm':'Ed25519','raw_b64u':base64.urlsafe_b64encode(bytes.fromhex(self.pub)).rstrip(b'=').decode(),
            'fingerprint_sha256':sha256(bytes.fromhex(self.pub))},'private_key':{
            'path':'D:/qf_thin/handoff/keys/synthetic.pem','stored_on_host':True,'transmitted':False,
            'note':'private key stays on this host; only the public key above is handed off'}}
        def submit(value):
            raw=json.dumps(value,indent=2)+'\n';self.config['handoff_sha256']=sha256(raw.encode());self.authorize()
            return self.receive(self.handoff(handoff_utf8=raw,handoff_sha256=sha256(raw.encode())))
        for field,value in [('stored_on_host',1),('transmitted',True),('path','PUBLIC-SYNTHETIC-MATERIAL'),('material','PUBLIC-SYNTHETIC')]:
            bad=copy.deepcopy(original);bad['private_key'][field]=value
            with self.subTest(field=field),self.assertRaisesRegex(ContractError,'secret_field'):submit(bad)
        bad=copy.deepcopy(original);bad['public_key']['fingerprint_sha256']='0'*64
        with self.assertRaisesRegex(ContractError,'public_key_mismatch'):submit(bad)
        self.assertEqual(submit(original)['status'],'CHALLENGED')

    def test_crash_after_producer_commit_recovers_after_authority_and_sample_expire(self):
        self.receive(self.proof(self.challenged()))
        original = self.store.register
        def committed_then_crashed(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError('SYNTHETIC-after-producer-commit')
        self.store.register = committed_then_crashed
        with self.assertRaises(RuntimeError):
            self.pairing.register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        self.assertEqual(self.pairing.pending()['status'], 'RECEIVED')
        self.now += timedelta(hours=3)
        self.store.register = original
        receipt = self.pairing.register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        self.assertEqual(receipt['registration_status'], 'REGISTERED')
        self.assertFalse(self.pairing.info()['pairing_enabled'])
        with self.store.connect() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM producers').fetchone()[0],1)

    def test_expired_authority_without_committed_registration_stays_closed(self):
        self.receive(self.proof(self.challenged()))
        self.now += timedelta(hours=3)
        with self.assertRaisesRegex(ContractError,'closed_or_disabled'):
            self.pairing.register_pending(receiver='Main',owner_source_sha256=self.owner_source)
        with self.store.connect() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM producers').fetchone()[0],0)


if __name__=='__main__':unittest.main()
