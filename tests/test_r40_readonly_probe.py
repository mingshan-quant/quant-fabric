import hashlib,json,sqlite3,tempfile,unittest
from pathlib import Path
from probe_existing_scope import probe

class ReadonlyProbe(unittest.TestCase):
    def test_original_TEXT_and_BLOB_hash_original_bytes(self):
        for blob in (False,True):
            with self.subTest(blob=blob),tempfile.TemporaryDirectory() as td:
                root=Path(td).resolve();db=root/'consumer.sqlite3'
                raw=b'{ "run_id": "dry-test", "package_sha256": "'+b'a'*64+b'", "mode": "DRYRUN" }'
                with sqlite3.connect(db) as c:
                    c.executescript('CREATE TABLE runs(run_id TEXT,status TEXT,record BLOB);CREATE TABLE order_events(run_id TEXT);')
                    c.execute('INSERT INTO runs VALUES(?,?,?)',('dry-test','PREPARED',raw if blob else raw.decode()))
                before=db.read_bytes();out=probe(root)
                self.assertEqual(out['runs'][0]['record_sha256'],hashlib.sha256(raw).hexdigest())
                self.assertEqual(out['runs'][0]['native_db'],'MISSING')
                self.assertEqual(before,db.read_bytes());self.assertEqual(list(root.iterdir()),[db])

if __name__=='__main__':unittest.main()
