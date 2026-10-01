import copy
import os
from pathlib import Path
import tempfile
import unittest
from qualified_prune import prune_exact, qualify_shared
from test_exact_purge import rows


class QualificationTests(unittest.TestCase):
    def proof(self):
        return {'status':'ABSTAIN_UNKNOWN','target_snapshot':{'exists':True},'protected_reasons':[],
                'consumers':{'text':['registry','custody'],'imports':[],'symlinks':[],'processes':[],'open_files':[]},
                'unknowns':[{'origin':'data_manifest','path':'opaque','reason':'utf-8 decode'}]}

    def qualify(self,p):
        return qualify_shared(p,{'manifest.json'},'registry','custody',{('data_manifest','opaque')})

    def test_typed_prune_does_not_authorize_whole_root(self):
        result=self.qualify(self.proof())
        self.assertFalse(result['whole_root_deletion_authorized'])
        self.assertEqual(result['generic_whole_root_status'],'ABSTAIN_UNKNOWN')

    def test_active_and_new_references_fail_closed(self):
        for field in ('text','imports','symlinks','processes','open_files'):
            p=self.proof();p['consumers'][field].append('new consumer')
            with self.assertRaises(ValueError):self.qualify(p)

    def test_new_unknown_or_protected_surface_fail_closed(self):
        p=self.proof();p['unknowns'].append({'origin':'new','path':'new','reason':'utf-8'})
        with self.assertRaises(ValueError):self.qualify(p)
        p=self.proof();p['protected_reasons']=['active_runtime']
        with self.assertRaises(ValueError):self.qualify(p)

    def test_retained_locator_and_unique_file_unchanged_and_noop(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as t:
            base=Path(t)/'candidate';(base/'venv').mkdir(parents=True);(base/'.git').mkdir()
            (base/'manifest.json').write_bytes(b'historical locator')
            (base/'.git/index').write_bytes(b'unique recovery bytes')
            (base/'venv/file').write_bytes(b'duplicate')
            os.link(base/'venv/file',Path(t)/'final-copy')
            keep={'manifest.json','.git/index'}
            before={p:((base/p).read_bytes(),(base/p).stat().st_ino) for p in keep}
            progress={'removed_files':0,'removed_directories':0}
            result=prune_exact(base,rows(base),keep,progress)
            self.assertEqual(result['removed_files'],1)
            self.assertFalse((base/'venv').exists())
            self.assertEqual((Path(t)/'final-copy').read_bytes(),b'duplicate')
            self.assertEqual(before,{p:((base/p).read_bytes(),(base/p).stat().st_ino) for p in keep})
            result=prune_exact(base,rows(base),keep,{'removed_files':0,'removed_directories':0})
            self.assertEqual(result['removed_files'],0)

    def test_new_file_not_in_manifest_is_preserved(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as t:
            base=Path(t);(base/'dir').mkdir();(base/'keep').write_bytes(b'k');(base/'dir/old').write_bytes(b'o')
            manifest=rows(base);(base/'dir/new').write_bytes(b'new unique')
            with self.assertRaises(OSError):prune_exact(base,manifest,{'keep'},{'removed_files':0,'removed_directories':0})
            self.assertTrue((base/'dir/new').exists())


if __name__=='__main__':unittest.main(verbosity=2)
