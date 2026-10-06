"""New boundary only: synthetic paths/argv; no systemd, SDK or Provider."""
import datetime as dt
import hashlib
import importlib.util
import json
import logging
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest.mock import patch

import namespace_profile as profile
import inspect_child as child


def fixture():
    return dict(stage='/tmp/qf-source24-zero-egress-synthetic',
        real_home='/opt/quant-fabric/09_configs/hermes',timeout_seconds=25,
        deadline_monotonic=time.monotonic()+25,
        child={'path':'/tmp/received-candidate/inspect_child.py'},
        sources={'sdk':{'path':'/tmp/fixed-r3/sdk_call.py'},'guard':{'path':'/tmp/fixed-guard/outbound_budget.py'}},
        materials={k:{'path':'/tmp/materials/'+k} for k in ('body','target','candidate','accepted_wrapper')})


class NamespaceContract(unittest.TestCase):
    def props(self,c=None):
        return [s[len('--property='):] for s in profile.argv_for(c or fixture()) if s.startswith('--property=')]

    def test_combined_tmpfs_property_preserves_all_bounds(self):
        props=self.props(); temp=[p for p in props if p.startswith('TemporaryFileSystem=')]
        self.assertEqual(len(temp),1)
        for part in ['/tmp:ro','/run:ro','/dev/shm:ro','cache:size=8M','logs:size=4M','sessions:size=8M','output:size=8M']:
            self.assertIn(part,temp[0])

    def test_no_home_board_config_write_grant(self):
        p=next(s for s in self.props() if s.startswith('ReadWritePaths='))
        self.assertNotIn('kanban',p); self.assertNotIn('config.yaml',p); self.assertNotIn('.env',p)
        entries=p.split('=',1)[1].split()
        self.assertNotIn('/opt/quant-fabric/09_configs/hermes',entries)
        self.assertEqual(len(entries),7)

    def test_state_mapping_is_only_new_three_backing_files(self):
        p=next(s for s in self.props() if s.startswith('BindPaths='))
        entries=p.split('=',1)[1].split(); self.assertEqual(len(entries),3)
        for entry in entries:
            src,dest=entry.split(':')
            self.assertTrue(src.startswith('/tmp/qf-source24-zero-egress-synthetic/scratch-state/'))
            self.assertTrue(dest.startswith('/opt/quant-fabric/09_configs/hermes/state.db'))

    def test_native_network_and_privilege_properties(self):
        p=self.props()
        for required in ['PrivateNetwork=yes','NoNewPrivileges=yes','CapabilityBoundingSet=','AmbientCapabilities=',
                         'ProtectSystem=strict','RestrictNamespaces=yes','SystemCallErrorNumber=EPERM']:
            self.assertIn(required,p)
        self.assertIn('@network-io',next(s for s in p if s.startswith('SystemCallFilter=')))

    def test_actual_venv_entry_not_resolved_base(self):
        argv=profile.argv_for(fixture())
        self.assertIn(str(profile.PYTHON),argv)
        self.assertEqual(argv[argv.index(str(profile.PYTHON))+1:][:2],['-I','-B'])
        self.assertIn('--setenv=HERMES_HOME=/opt/quant-fabric/09_configs/hermes',argv)

    def test_outer_budget_is_remaining_not_fresh_150(self):
        self.assertEqual(profile.budget(profile.EXPIRES-dt.timedelta(seconds=25)),25)
        self.assertEqual(profile.budget(profile.EXPIRES-dt.timedelta(seconds=900)),150)
        with self.assertRaisesRegex(ValueError,'expired'): profile.budget(profile.EXPIRES)

    def test_invalid_time_and_wide_source_bind_refused(self):
        c=fixture(); c['timeout_seconds']=True
        with self.assertRaisesRegex(ValueError,'time_bound'): profile.argv_for(c)
        c=fixture(); c['sources']['sdk']['path']='/tmp/sdk_call.py'
        with self.assertRaisesRegex(ValueError,'overbroad_source_bind'): profile.argv_for(c)
        c=fixture();c['deadline_monotonic']=time.monotonic()-1
        with self.assertRaisesRegex(ValueError,'insufficient_remaining_wait'): profile.argv_for(c)

    def test_path_injection_refused(self):
        for p in ['/tmp/x:y','/tmp/x\ny','/tmp/x y','/tmp/x%u','relative']:
            with self.subTest(path=p),self.assertRaises(ValueError): profile.path(p)

    def test_exact_source_bytes_not_fixtures_same_name(self):
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/'a.py'; b=Path(d)/'b.py'; a.write_text('x=1\n'); b.write_text('x=1\n')
            info=profile.source(a,hashlib.sha256(a.read_bytes()).hexdigest())
            child.verify_loaded(types.SimpleNamespace(__file__=str(a),__name__='synthetic'),info)
            with self.assertRaisesRegex(ValueError,'actual_loaded_source'):
                child.verify_loaded(types.SimpleNamespace(__file__=str(b),__name__='synthetic'),info)
            a.write_text('x=2\n')
            with self.assertRaisesRegex(ValueError,'source_pin'): profile.source(a,info['sha256'])

    def test_mounted_state_must_be_actual_new_inode(self):
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/'new'; b=Path(d)/'old'; a.touch();b.touch()
            info=profile.facts(a); child.same_inode(a,info)
            with self.assertRaisesRegex(ValueError,'mapped_inode'): child.same_inode(b,info)

    def test_most_specific_mount_and_stacked_override(self):
        entries=child.mounts('1 0 0:1 / / ro - ext4 root ro\n2 1 0:2 / /sdk rw - tmpfs tmpfs rw\n3 1 0:3 / /sdk/code ro - tmpfs tmpfs ro\n')
        self.assertEqual(child.effective_mount(entries,'/sdk/state')['options'],{'rw'})
        self.assertEqual(child.effective_mount(entries,'/sdk/code/file')['options'],{'ro'})
        entries.append(dict(path='/sdk/code',options={'rw'},fs='tmpfs',source='tmpfs'))
        self.assertEqual(child.effective_mount(entries,'/sdk/code/file')['options'],{'rw'})

    def test_escaped_mount_is_not_guessed(self):
        with self.assertRaisesRegex(ValueError,'escaped_mountpoint_unqualified'):
            child.mounts('1 0 0:1 / /sdk\\040code ro - ext4 root ro\n')

    def test_source_config_read_witness_is_actual_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.yaml'; q=Path(d)/'other.yaml'; p.write_text('synthetic: true\n');q.write_text('other: true\n')
            info=profile.source(p,hashlib.sha256(p.read_bytes()).hexdigest())
            observed=child.config_observer(info)
            q.read_bytes(); self.assertFalse(observed)
            p.read_bytes(); self.assertEqual(observed,[str(p)])
            with self.assertRaisesRegex(ValueError,'live_config_write_attempt'): p.write_text('drift\n')

    def test_artifact_raw_is_preserved_with_identity(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'stdout.raw';p.write_bytes(b'original synthetic stdout\x00\n')
            observed=[]; old=child.emit
            try:
                child.emit=observed.append; rows=child.artifacts(Path(d))
            finally: child.emit=old
            self.assertEqual(rows[0]['sha256'],hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(observed[-1]['type'],'qualification_artifact_end')
            self.assertEqual(observed[0]['offset'],0)

    def test_warning_after_inspection_is_held_with_original(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'output';out.mkdir();binding=Path(d)/'binding.json';binding.write_text(json.dumps({'stage':d}))
            events=[]
            def inspected(*args):
                logging.warning('SYNTHETIC_WARNING_NOT_ACCEPTANCE')
                return dict(status='INSPECTED_NO_PROVIDER_SEND',provider_calls=0)
            with patch.object(child.sys,'argv',['inspect_child',str(binding)]),patch.object(child,'inspect',inspected),patch.object(child,'emit',events.append):
                self.assertEqual(child.main(),2)
            self.assertEqual(events[-1]['status'],'HELD')
            self.assertIn('SYNTHETIC_WARNING_NOT_ACCEPTANCE',(out/'warnings-original.json').read_text())

    def test_boundary_failure_not_overwritten_by_failed_output_capture(self):
        with tempfile.TemporaryDirectory() as d:
            # Missing output simulates failed effective mount setup: the named
            # primary boundary failure must survive the second capture failure.
            binding=Path(d)/'binding.json';binding.write_text(json.dumps({'stage':d}))
            events=[]
            def failed(*args): raise ValueError('zero_egress_inspection:source_or_board_not_readonly:synthetic')
            with patch.object(child.sys,'argv',['inspect_child',str(binding)]),patch.object(child,'inspect',failed),patch.object(child,'emit',events.append):
                self.assertEqual(child.main(),2)
            self.assertEqual(events[-1]['status'],'HELD')
            self.assertIn('source_or_board_not_readonly',events[-1]['reason'])
            self.assertFalse(events[-1]['artifact_stream_complete'])


if __name__ == '__main__': unittest.main(verbosity=2)
