import hashlib,json,sqlite3,tempfile,unittest
from pathlib import Path
from tools.probe_existing_scope import probe
from executor.freqtrade_native_supervisor import _PreparedReadOnly

class ReadonlyProbe(unittest.TestCase):
    def test_prepared_wrapper_uses_original_ledger_owner_and_checks_input(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();digest='b'*64
            inp=root/digest/'input';(inp/'strategies').mkdir(parents=True)
            (root/'consumer.sqlite3').touch()
            (inp/'strategies/strategy.py').write_bytes(b'# synthetic strategy\n')
            (inp/'config.json').write_bytes(b'{}')
            # Historical prepared-file binding; no native engine or order is run.
            rec={'package_sha256':digest,'params_mode':'DEFAULTS','mode':'DRYRUN','freqtrade_version_required':'2026.9',
                 'strategy_sha256':hashlib.sha256((inp/'strategies/strategy.py').read_bytes()).hexdigest(),
                 'config_sha256':hashlib.sha256(b'{}').hexdigest()}
            obj=_PreparedReadOnly();obj.directory=root
            self.assertEqual(obj.db,root/'consumer.sqlite3');obj._check_prepared(rec)
            (inp/'config.json').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'prepared_input_changed'):
                obj._check_prepared(rec)
    def test_prepared_wrapper_path_lookup_does_not_create_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            obj=_PreparedReadOnly();obj.directory=Path(td)/'missing'
            self.assertEqual(obj.db,obj.directory/'consumer.sqlite3')
            self.assertFalse(obj.db.exists())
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
