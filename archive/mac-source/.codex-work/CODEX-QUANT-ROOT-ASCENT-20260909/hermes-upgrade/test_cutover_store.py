import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import cutover_store as store


class StoreTests(unittest.TestCase):
    def test_private_multistore_roundtrip(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td); home=root/'home'; home.mkdir()
            for rel in ('.env','auth.json','config.yaml','memories/MEMORY.md','sessions/fixture.json','cron/jobs.json'):
                p=home/rel;p.parent.mkdir(exist_ok=True);p.write_bytes(b'opaque-fixture\n');p.chmod(0o600)
            with sqlite3.connect(home/'state.db') as c:
                c.execute('CREATE TABLE schema_version(version INTEGER)');c.execute('INSERT INTO schema_version VALUES(26)')
            baseline=store.inventory(home)
            pre=root/'pre';m=store.snapshot(home,pre)
            self.assertEqual(len(m['rows']),7)
            (home/'auth.json').write_bytes(b'changed-fixture\n')
            (home/'new-file').write_bytes(b'new-fixture\n')
            with sqlite3.connect(home/'state.db') as c:c.execute('UPDATE schema_version SET version=30')
            store.restore(home,pre,root/'failed')
            self.assertFalse((home/'new-file').exists())
            for rel,h in baseline.items():
                if rel!='state.db':self.assertEqual(store.digest(home/rel),h)
            with sqlite3.connect(home/'state.db') as c:
                self.assertEqual(c.execute('SELECT version FROM schema_version').fetchone()[0],26)
                self.assertEqual(c.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertTrue((root/'failed/state.db.gz').exists())

    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            home=Path(td);(home/'auth.json').symlink_to('/outside')
            with self.assertRaises(RuntimeError):store.managed(home)

    def test_missing_persistent_path_is_recorded_and_not_ignored(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td);home=root/'home';home.mkdir()
            path=home/'auth.json';path.write_bytes(b'opaque-fixture')
            def vanished(_):
                path.unlink()
                return [path]
            with patch.object(store,'managed',side_effect=vanished):
                with self.assertRaises(FileNotFoundError):store.snapshot(home,root/'pre')
            record=json.loads((root/'pre/progress.private.json').read_text())
            self.assertEqual(record['path'],'auth.json')
            self.assertEqual(record['role'],'persistent-config-or-auth')
            self.assertFalse((root/'pre/manifest.private.json').exists())

    def test_only_known_runtime_metadata_is_excluded(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            home=Path(td);(home/'state').mkdir()
            for n in ('state/gateway.heartbeat','state/gateway.lifecycle.json','auth.json.tmp','config.yaml'):
                (home/n).write_bytes(b'opaque-fixture')
            self.assertEqual({str(p.relative_to(home)) for p in store.managed(home)},
                             {'auth.json.tmp','config.yaml'})
            self.assertEqual(store.role('auth.json.tmp'),'unclassified-preserve-strictly')

    def test_mutated_auth_aborts_without_manifest(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td);home=root/'home';home.mkdir()
            path=home/'auth.json';path.write_bytes(b'opaque-fixture')
            original=store.compress
            def mutate(src,dst,guard):
                result=original(src,dst,guard);src.write_bytes(b'changed-fixture');return result
            with patch.object(store,'compress',side_effect=mutate):
                with self.assertRaises(AssertionError):store.snapshot(home,root/'pre')
            self.assertFalse((root/'pre/manifest.private.json').exists())

    def test_fresh_backup_reference_is_byte_bound_and_restorable(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td);home=root/'home';home.mkdir()
            with sqlite3.connect(home/'state.db') as c:
                c.execute('CREATE TABLE schema_version(version INTEGER)')
                c.execute('INSERT INTO schema_version VALUES(26)')
            first=store.snapshot(home,root/'first')
            archive=root/'first'/first['rows'][0]['stored_path']
            second=store.snapshot(home,root/'second',reusable_archives=(archive,))
            self.assertEqual(second['rows'][0]['archive_reference'],str(archive.resolve()))
            self.assertTrue(second['rows'][0]['fresh_backup_matches_referenced_archive'])
            with sqlite3.connect(home/'state.db') as c:c.execute('UPDATE schema_version SET version=30')
            store.restore(home,root/'second',root/'failed')
            with sqlite3.connect(home/'state.db') as c:
                self.assertEqual(c.execute('SELECT version FROM schema_version').fetchone()[0],26)

    def test_fresh_file_reference_is_verified_and_restorable(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td);home=root/'home';home.mkdir()
            (home/'auth.json').write_bytes(b'opaque-fixture')
            store.snapshot(home,root/'first')
            second=store.snapshot(home,root/'second',reusable_file_preimage=root/'first')
            self.assertTrue(second['rows'][0]['fresh_source_matches_referenced_archive'])
            (home/'auth.json').write_bytes(b'changed-fixture')
            store.restore(home,root/'second',root/'failed')
            self.assertEqual((home/'auth.json').read_bytes(),b'opaque-fixture')

    def test_changed_source_does_not_reuse_old_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td);home=root/'home';home.mkdir()
            (home/'config.yaml').write_bytes(b'first-fixture')
            store.snapshot(home,root/'first')
            (home/'config.yaml').write_bytes(b'new-fixture')
            second=store.snapshot(home,root/'second',reusable_file_preimage=root/'first')
            self.assertNotIn('archive_reference',second['rows'][0])
            self.assertEqual(second['rows'][0]['sha256'],store.digest(home/'config.yaml'))


if __name__=='__main__':unittest.main()
