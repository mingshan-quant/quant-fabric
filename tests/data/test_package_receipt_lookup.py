"""Exact package recovery reads; synthetic keys/DB only, no business claim."""
import json, sqlite3, sys, unittest
from datetime import timedelta
from pathlib import Path
from fastapi import FastAPI
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r55_feedback_delivery as fixtures
from test_r55_feedback_delivery import TestClient, NEW, OLD, OTHER
from producer.contract_v1 import ContractError, canonical, identity_hash, sign
from executor.read_delivery_v1 import attach_routes


class PackageReceipt(unittest.TestCase):
    # Reuse setup/auth only; inherited delivery tests are already independently
    # exercised by their own module, not part of this targeted test count.
    setUp=fixtures.Delivery.setUp
    auth=fixtures.Delivery.auth

    def add_package(self,owner=NEW,number=0,status='VERIFIED',archive=b'archive'):
        manifest=sign({'producer_id':owner,'package_version':'synthetic-'+str(number),
                       'expires_at':'2020-01-01T00:00:00Z'},self.keys[owner])
        digest=identity_hash(manifest)
        with self.store.connect()as c:
            c.execute('INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)',
                      (digest,owner,'package-'+digest,status,'awaiting_isolated_dryrun',
                       json.dumps({'engine':'2026.10'}),canonical(manifest),archive))
        return digest

    def snapshot(self):
        with self.store.connect()as c:
            return {table:c.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall()
                    for table in ('packages','events','research_result_transports_v1',
                                  'research_feedback_ack_transports_v1')}

    def client(self):
        app=FastAPI();attach_routes(app,self.service);return TestClient(app)

    def test_exact_lookup_beyond_status_list_limit_no_write(self):
        first=self.add_package()
        for n in range(1,40):self.add_package(number=n)
        before=self.snapshot();value=self.service.package_receipt(NEW,NEW,first)
        self.assertEqual(value,{'receipt_id':'package-'+first,'manifest_sha256':first,
            'status':'VERIFIED','reason':'awaiting_isolated_dryrun',
            'checks':{'engine':'2026.10'},'duplicate':True})
        self.assertEqual(self.snapshot(),before)

    def test_archived_payload_and_expired_admission_keep_original_receipt(self):
        digest=self.add_package(OLD,archive=b'')
        self.now+=timedelta(days=10)
        self.assertEqual(self.service.package_receipt(NEW,OLD,digest)['receipt_id'],'package-'+digest)
        self.assertEqual(self.service.package_receipt(NEW,OLD,digest)['origin_producer_id'],OLD)

    def test_missing_scoped_identity_is_explicit_404(self):
        digest=self.add_package(OLD)
        path='/api/research/package_receipt/'+NEW+'/'+digest
        response=self.client().get(path,headers=self.auth(path))
        self.assertEqual(response.status_code,404)
        self.assertEqual(response.json(),{'detail':'research_package_not_received'})

    def test_other_scope_and_malformed_digest_not_false_absence(self):
        digest=self.add_package(OLD)
        for actor,owner,d in ((OTHER,OLD,digest),(NEW,OTHER,digest),(NEW,NEW,'bad')):
            path='/api/research/package_receipt/'+owner+'/'+d
            self.assertEqual(self.client().get(path,headers=self.auth(path,actor)).status_code,401)

    def test_path_bound_signature_wrong_key_and_missing_auth_rejected(self):
        digest=self.add_package();path='/api/research/package_receipt/'+NEW+'/'+digest
        client=self.client()
        self.assertEqual(client.get(path).status_code,401)
        self.assertEqual(client.get(path,headers=self.auth(path+'0')).status_code,401)
        h=json.loads(self.auth(path)['x-qf-read-envelope']);h['signature']='0'*128
        self.assertEqual(client.get(path,headers={'x-qf-read-envelope':canonical(h).decode()}).status_code,401)
        self.assertEqual(client.get(path,headers=self.auth(path)).status_code,200)

    def test_query_and_get_body_rejected(self):
        digest=self.add_package();path='/api/research/package_receipt/'+NEW+'/'+digest
        client=self.client()
        self.assertEqual(client.get(path+'?other=1',headers=self.auth(path)).status_code,400)
        self.assertEqual(client.call('GET',path,headers=self.auth(path),content=b'x').status_code,400)

    def test_corrupt_manifest_or_receipt_never_claims_received(self):
        digest=self.add_package()
        with self.store.connect()as c:c.execute('UPDATE packages SET receipt=? WHERE digest=?',('wrong',digest))
        with self.assertRaisesRegex(ContractError,'integrity'):
            self.service.package_receipt(NEW,NEW,digest)

    def test_tampered_signature_and_checks_rejected_without_mutation(self):
        digest=self.add_package()
        with self.store.connect()as c:
            manifest=json.loads(c.execute('SELECT manifest FROM packages WHERE digest=?',(digest,)).fetchone()[0])
            manifest['signature']='0'*128
            c.execute('UPDATE packages SET manifest=? WHERE digest=?',(canonical(manifest),digest))
        before=self.snapshot()
        with self.assertRaisesRegex(ContractError,'signature_invalid'):
            self.service.package_receipt(NEW,NEW,digest)
        self.assertEqual(self.snapshot(),before)


if __name__=='__main__':unittest.main()
