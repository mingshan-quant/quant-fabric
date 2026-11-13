"""R246 failed before its entrypoint: preserve the source-volume mount skeleton."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec=importlib.util.spec_from_file_location('r187_source_repair',
    Path(__file__).resolve().parents[1]/'deploy/owner_r187/R187_MINI_SOURCE_REPAIR.py')
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)


class SourceVolumeAssets(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve();self.tmpfs={'/qf/runtime/tmp':{},'/tmp':{}}
        self.cfg={'mount_contract':{'/qf/runtime':['source',False],'/qf/runtime/outbox':['data',True],
            '/qf/runtime/config':['config',False]},'source_commit':'a'*40,'guest_env':{}}
        bodies={'producer/loop.py':b'original loop','runner/research_item.py':b'original runner'}
        manifest={'source_commit':self.cfg['source_commit'],'files':{name:{'bytes':len(raw),
            'sha256':M.sha(raw)}for name,raw in bodies.items()}}
        bodies['NODE_SOURCE_MANIFEST.json']=json.dumps(manifest).encode()
        self.cfg['source_manifest_sha256']=M.sha(bodies['NODE_SOURCE_MANIFEST.json'])
        bodies.update({'public-cache/ledger.json':b'public ledger',
            'public-cache/exchangeInfo.json':b'public exchange',
            'public-data/public_metadata/exchangeInfo.json':b'public exchange'})
        self.cfg['guest_env'].update(QF_PUBLIC_CACHE_LEDGER_SHA256=M.sha(b'public ledger'),
            QF_PUBLIC_METADATA_SHA256=M.sha(b'public exchange'))
        for name,raw in bodies.items():
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        for name in('outbox','config','tmp'):(self.root/name).mkdir()

    def snapshot(self):
        return {p.relative_to(self.root).as_posix():p.read_bytes()for p in self.root.rglob('*')if p.is_file()}

    def test_complete_skeleton_reads_all_sources_without_mutation(self):
        before=self.snapshot();result=M.source_assets(self.root,self.cfg,self.tmpfs)
        self.assertEqual(result['source_files'],2)
        self.assertEqual(result['mountpoint_directories'],['config','outbox','tmp'])
        self.assertEqual(self.snapshot(),before)

    def test_descriptor_does_not_hide_absent_or_symlink_mountpoint(self):
        p=self.root/'outbox';p.rmdir()
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
            M.source_assets(self.root,self.cfg,self.tmpfs)
        p.symlink_to(self.root/'config',target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
            M.source_assets(self.root,self.cfg,self.tmpfs)
        self.assertTrue(p.is_symlink())

    def test_missing_public_metadata_or_changed_source_never_pass(self):
        for name,expected in(('public-data/public_metadata/exchangeInfo.json','SOURCE_PUBLIC_ASSET_CHANGED'),
                              ('public-cache/ledger.json','SOURCE_PUBLIC_ASSET_CHANGED'),
                              ('producer/loop.py','SOURCE_FILE_CHANGED')):
            with self.subTest(name=name):
                p=self.root/name;original=p.read_bytes();p.write_bytes(b'wrong')
                with self.assertRaisesRegex(RuntimeError,expected):M.source_assets(self.root,self.cfg,self.tmpfs)
                p.write_bytes(original)
        p=self.root/'public-cache/exchangeInfo.json';p.unlink()
        with self.assertRaisesRegex(RuntimeError,'SOURCE_ASSET_MISSING_OR_ALIAS'):
            M.source_assets(self.root,self.cfg,self.tmpfs)

    def test_manifest_identity_and_extra_source_are_checked(self):
        cfg=copy.deepcopy(self.cfg);cfg['source_manifest_sha256']='0'*64
        with self.assertRaisesRegex(RuntimeError,'SOURCE_MANIFEST_CHANGED'):
            M.source_assets(self.root,cfg,self.tmpfs)
        (self.root/'producer/stale.py').write_bytes(b'stale')
        with self.assertRaisesRegex(RuntimeError,'SOURCE_FILE_SET_CHANGED'):
            M.source_assets(self.root,self.cfg,self.tmpfs)

    def test_missing_mountpoint_stops_repair_before_control_or_process_changes(self):
        (self.root/'outbox').rmdir();control=Mock();call=Mock()
        with patch.object(M,'base',return_value={'need':Mock(),'call':call,'control':control}), \
             patch.object(M,'failed_start_precheck',side_effect=lambda:M.source_assets(self.root,self.cfg,self.tmpfs)):
            with self.assertRaisesRegex(RuntimeError,'SOURCE_MOUNTPOINT_MISSING:outbox'):
                M.repair({'resume_existing':True},emit=Mock())
        control.assert_not_called();call.assert_not_called()


if __name__=='__main__':unittest.main()
