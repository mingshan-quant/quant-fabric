"""Only fixed mount-mode collision, quota/type and bounded capture contract edges."""
import ast
import contextlib
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import namespace_profile as profile
import inspect_child as child

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'source24-zero-egress-compat-r5-20261007'
HOME='/opt/quant-fabric/09_configs/hermes'


def config():
    return dict(stage='/tmp/qf-source24-zero-egress-SYNTHETIC',real_home=HOME,timeout_seconds=90,deadline_monotonic=1100.0,
        sources={'sdk':{'path':'/opt/quant-fabric/04_reports/sdk/sdk.py'},'guard':{'path':'/opt/quant-fabric/04_reports/guard.py'}},
        child={'path':'/opt/quant-fabric/04_reports/inspect/inspect_child.py'},materials={})


def properties(module,c):
    with patch.object(module.time,'monotonic',return_value=1000.0):a=module.argv_for(c)
    return dict(v.removeprefix('--property=').split('=',1) for v in a if v.startswith('--property='))


def equal_path_modes(props):
    # Minimal external semantic model from systemd v252/current enum priority,
    # path comparator and duplicate removal. It executes no systemd or mount.
    rows={}
    for mode,key in [('RO','ReadOnlyPaths'),('RW','ReadWritePaths'),('TMPFS','TemporaryFileSystem')]:
        for value in props[key].split():rows.setdefault(value.split(':',1)[0],set()).add(mode)
    return rows


class MountPlan(unittest.TestCase):
    def test_old_four_collisions_are_reproduced_and_new_plan_removes_them(self):
        spec=importlib.util.spec_from_file_location('frozen_r5_profile',OLD/'namespace_profile.py');old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        before,after=properties(old,config()),properties(profile,config())
        expected={HOME+'/'+x for x in ('cache','logs','sessions')}|{config()['stage']+'/output'}
        rows=equal_path_modes(before)
        self.assertEqual({p for p,m in rows.items() if 'RW' in m and 'TMPFS' in m},expected)
        # Equal path sorting gives RW precedence to TMPFS; NOT a claim that the
        # actual installed systemd version or R5 executed argv was retained.
        priority={'RO':0,'RW':1,'TMPFS':2}
        self.assertTrue(all(min(rows[p],key=priority.get)=='RW' for p in expected))
        fixed=equal_path_modes(after)
        self.assertTrue(all(fixed[p]=={'TMPFS'} for p in expected))
        self.assertEqual({k for k in before if before[k]!=after[k]}, {'TemporaryFileSystem','ReadWritePaths'})

    def test_tmpfs_has_exact_rw_quota_mode_without_host_rw_or_bind_collision(self):
        c=config();p=properties(profile,c)
        declared=p['TemporaryFileSystem'].split()
        for name,size in [('cache','8M'),('logs','4M'),('sessions','8M')]:
            self.assertIn(HOME+'/'+name+':rw,size='+size+',mode=0700',declared)
        self.assertIn(c['stage']+'/output:rw,size=8M,mode=0700',declared)
        self.assertEqual(declared[:3],['/tmp:ro','/run:ro','/dev/shm:ro'])
        tmpfs={x.split(':',1)[0] for x in declared}
        self.assertFalse(tmpfs & set(p['ReadWritePaths'].split()))
        binds={x.split(':')[-1] for x in p['BindPaths'].split()}
        self.assertFalse(tmpfs & binds)
        self.assertEqual(set(p['ReadWritePaths'].split()),{HOME+'/'+n for n in profile.STATE_NAMES}|{c['stage']+'/retained-originals'})
        self.assertEqual(p['ReadOnlyPaths'],'/opt/quant-fabric '+c['stage'])
        self.assertNotIn(HOME,p['ReadWritePaths'].split());self.assertNotIn(HOME+'/kanban.db',p['ReadWritePaths'].split())

    def test_exact_source_bind_collision_refused_before_argv(self):
        c=config();c['sources']['sdk']['path']=HOME+'/cache/sdk.py'
        with self.assertRaisesRegex(ValueError,'conflicting_exact_tmpfs_mount_mode'):properties(profile,c)
        c=config();c['child']['path']=c['stage']+'/output/inspect.py'
        with self.assertRaisesRegex(ValueError,'conflicting_exact_tmpfs_mount_mode'):properties(profile,c)

    def observe(self,fs_type='tmpfs',blocks=1024,readonly=False):
        entries=[dict(mount_id=i,path=HOME+'/'+name,fs=fs_type,options={'rw','nodev'},source='SYNTHETIC_PRIVATE_SOURCE')
            for i,name in enumerate(('cache','logs','sessions'),10)]
        listed=[]
        def opening(p,flags):return {'cache':10,'logs':11,'sessions':12}[Path(p).name]
        with patch.object(child.os,'open',side_effect=opening),patch.object(child.os,'close'),\
             patch.object(child,'mount_for_fd',side_effect=lambda es,fd:next(e for e in es if e['mount_id']==fd)),\
             patch.object(child.os,'fstatvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY if readonly else 0,f_blocks=blocks,f_frsize=4096)),\
             patch.object(child.os,'scandir',side_effect=lambda fd:(listed.append(fd),contextlib.nullcontext(iter([])))[1]):
            try:return child.sdk_directories(entries,HOME),None,listed
            except BaseException as exc:return exc.sdk_mount_observations,exc,listed

    def test_positive_tmpfs_and_non_tmpfs_or_oversize_still_fail_closed(self):
        rows,error,listed=self.observe();self.assertIsNone(error);self.assertEqual(listed,[10,11,12])
        for fs_type,expected in [('ext4','EXT4'),('xfs','XFS'),('overlay','OVERLAY'),('ramfs','RAMFS'),('SYNTHETIC_SECRET','OTHER')]:
            with self.subTest(fs=fs_type):
                rows,error,listed=self.observe(fs_type=fs_type)
                self.assertIsNotNone(error);self.assertEqual(listed,[])
                self.assertEqual(rows[0]['predicate'],'TMPFS_TYPE');self.assertEqual(rows[0]['fs_type'],expected)
                self.assertNotIn('SYNTHETIC_SECRET',json.dumps(rows))
        for blocks,readonly,predicate in [(4096,False,'QUOTA'),(1024,True,'STATVFS_RW')]:
            rows,error,listed=self.observe(blocks=blocks,readonly=readonly)
            self.assertIsNotNone(error);self.assertEqual(listed,[]);self.assertEqual(rows[0]['predicate'],predicate)

    def test_precise_fs_enum_never_exports_dynamic_source_or_unknown_class(self):
        rows=child.public_mount_observations([dict(role='CACHE',predicate='TMPFS_TYPE',fs_type='EXT4',source='SYNTHETIC_SECRET',path='SYNTHETIC_SECRET')])
        self.assertEqual(rows[0]['fs_type'],'EXT4');self.assertNotIn('SYNTHETIC_SECRET',json.dumps(rows))
        bad=child.public_mount_observations([dict(role='CACHE',predicate='TMPFS_TYPE',fs_type='SYNTHETIC_SECRET')])
        self.assertEqual(bad[0]['fs_type'],'UNKNOWN');self.assertNotIn('SYNTHETIC_SECRET',json.dumps(bad))

    def test_signal_role_expiry_mount_id_and_raw_session_functions_are_unchanged(self):
        def funcs(p):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        old,new=funcs(OLD/'inspect_child.py'),funcs(HERE/'inspect_child.py')
        for n in ('signal_boundary','effective_mount','mount_for_fd','gateway_identity','terminal','artifacts','save_private','original_streams','inspect','main'):
            self.assertEqual(old[n],new[n],n)
        old,new=funcs(OLD/'namespace_profile.py'),funcs(HERE/'namespace_profile.py')
        for n in ('budget','prepare','release'):self.assertEqual(old[n],new[n],n)


if __name__=='__main__':unittest.main(verbosity=2)
