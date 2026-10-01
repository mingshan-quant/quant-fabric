import importlib.util,json,tempfile,unittest
from pathlib import Path
P=Path(__file__).parent/'batch_cleanup.py'
s=importlib.util.spec_from_file_location('capacity_batch',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class BatchTests(unittest.TestCase):
    def test_archive_restore_hash_and_retire(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);source=d/'source';source.mkdir();(source/'data.txt').write_text('repeatable data\n'*100)
            (source/'relative-link').symlink_to('data.txt')
            items,protected=m.inventory([source]);self.assertFalse(protected)
            archive=d/'data.tgz';m.make_archive(archive,items)
            self.assertTrue(m.verify_archive(archive,items,d/'restore')['all_file_hashes_match'])
            m.verify_identity(items);m.retire(items);self.assertFalse(source.exists())
    def test_mutation_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x';p.write_text('old');items,_=m.inventory([p]);p.write_text('new')
            with self.assertRaises(AssertionError):m.verify_identity(items)
    def test_secret_unread_and_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);p=d/'fixture';p.mkdir();secret=p/'.env';secret.write_text('not-a-real-secret')
            (p/'normal').write_text('safe');items,protected=m.inventory([p])
            self.assertEqual(len(protected),1);self.assertNotIn('sha256',protected[0])
            m.retire(items);self.assertTrue(secret.exists())
    def test_symlink_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);external=d/'keep';external.write_text('keep');p=d/'fixture';p.mkdir();(p/'pointer').symlink_to(external)
            items,_=m.inventory([p]);m.retire(items);self.assertEqual(external.read_text(),'keep')
    def test_bad_archive_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);p=d/'file';p.write_text('before');items,_=m.inventory([p]);p.write_text('after!');a=d/'a.tgz';m.make_archive(a,items)
            with self.assertRaises(AssertionError):m.verify_archive(a,items,d/'restore')
if __name__=='__main__':unittest.main(verbosity=2)
