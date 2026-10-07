"""Only affected pure mount/plan/early capture edges; no SDK/systemd/Provider."""
import ast
import contextlib
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import inspect_child as child
import namespace_profile as profile

HERE=Path(__file__).resolve().parent
HOME='/opt/quant-fabric/09_configs/hermes'
CANARY='SYNTHETIC_SECRET_NOT_A_CREDENTIAL'


class MountBoundary(unittest.TestCase):
    def entries(self):
        return [dict(mount_id=i,path=HOME+'/'+name,options={'rw','nosuid','nodev','noexec'},fs='tmpfs',source=CANARY)
                for i,name in enumerate(('cache','logs','sessions'),10)]

    def observe(self,entries,flags=None,quota=None,nonempty=False,open_error=None):
        opened=[];listed=[];closed=[]
        def open_fd(p,flags):
            role=Path(p).name;opened.append(role)
            if open_error==role: raise PermissionError(errno.EACCES,CANARY,CANARY)
            return {'cache':10,'logs':11,'sessions':12}[role]
        def fs(fd):
            return SimpleNamespace(f_flag=(flags or {}).get(fd,0),f_blocks=(quota or {}).get(fd,1024),f_frsize=4096)
        def scan(fd):
            listed.append(fd)
            return contextlib.nullcontext(iter([CANARY] if nonempty and fd==10 else []))
        def mounted(rows,fd):return next(e for e in rows if e['mount_id']==fd)
        with patch.object(child.os,'open',side_effect=open_fd),patch.object(child.os,'close',side_effect=closed.append),\
             patch.object(child,'mount_for_fd',side_effect=mounted),patch.object(child.os,'fstatvfs',side_effect=fs),\
             patch.object(child.os,'scandir',side_effect=scan):
            try: result=child.sdk_directories(entries,HOME);error=None
            except BaseException as exc: result=exc.sdk_mount_observations;error=exc
        return result,error,opened,listed,closed

    def test_kernel_fd_id_selects_active_layer_not_line_order(self):
        raw='10 1 0:2 / '+HOME+'/cache rw - tmpfs tmpfs rw\n20 1 8:1 / '+HOME+'/cache ro - ext4 /secret ro\n'
        entries=child.mounts(raw)
        for ordering in (entries,entries[::-1]):
            with patch('builtins.open',return_value=io.StringIO('pos:\t0\nmnt_id:\t10\n')):
                e=child.mount_for_fd(ordering,99)
            self.assertEqual(e['mount_id'],10);self.assertEqual(e['fs'],'tmpfs')

    def test_absent_duplicate_oversize_or_unknown_kernel_id_is_held(self):
        entries=self.entries()
        for raw in ('pos: 0\n','mnt_id: 10\nmnt_id: 10\n','mnt_id: 99\n','x'*4097,'mnt_id: true\n'):
            with self.subTest(raw=raw[:30]),patch('builtins.open',return_value=io.StringIO(raw)),self.assertRaises(ValueError):
                child.mount_for_fd(entries,7)
        with patch('builtins.open',return_value=io.StringIO('mnt_id: 10\n')),self.assertRaises(ValueError):
            child.mount_for_fd(entries+[entries[0]],7)

    def test_three_good_roles_bind_same_fd_quota_empty_and_close(self):
        rows,error,opened,listed,closed=self.observe(self.entries())
        self.assertIsNone(error);self.assertEqual(opened,['cache','logs','sessions'])
        self.assertEqual(listed,[10,11,12]);self.assertEqual(closed,[10,11,12])
        self.assertEqual([r['predicate'] for r in rows],['PASS']*3)
        self.assertNotIn(CANARY,json.dumps(rows))

    def test_mount_shape_type_rw_statvfs_quota_nonempty_each_fail_closed(self):
        cases=[('EXACT_MOUNTPOINT',{'path':HOME},{},{}),('TMPFS_TYPE',{'fs':'ext4'},{},{}),
            ('MOUNT_RW',{'options':{'ro'}},{},{}),('MOUNT_RW',{'options':{'rw','ro'}},{},{}),
            ('STATVFS_RW',{}, {10:os.ST_RDONLY},{}),('QUOTA',{}, {},{10:4096})]
        for expected,change,flags,quota in cases:
            with self.subTest(expected=expected):
                entries=self.entries();entries[0].update(change)
                rows,error,opened,listed,closed=self.observe(entries,flags=flags,quota=quota)
                self.assertIsNotNone(error);self.assertEqual(rows[0]['predicate'],expected)
                self.assertNotIn(10,listed);self.assertEqual(opened,['cache','logs','sessions'])
                self.assertEqual(closed,[10,11,12]);self.assertEqual(rows[1]['predicate'],'PASS')
        rows,error,*_=self.observe(self.entries(),nonempty=True)
        self.assertIsNotNone(error);self.assertEqual(rows[0]['predicate'],'EMPTY');self.assertFalse(rows[0]['empty'])

    def test_open_failure_preserves_errno_all_roles_and_no_arbitrary_values(self):
        rows,error,opened,listed,closed=self.observe(self.entries(),open_error='cache')
        child.mark('EPHEMERAL_SDK_STATE')
        result=child.public_frame(dict(type='qualification_result',status='HELD',failure_diagnostic=child.failure_diagnostic(error,'OS_BOUNDARY')))
        out=result['failure_diagnostic']['sdk_mount_observations']
        self.assertEqual(len(out),3);self.assertEqual(out[0]['predicate'],'DIRECTORY_OPEN')
        self.assertEqual(out[0]['errno'],errno.EACCES);self.assertNotIn(CANARY,json.dumps(result))
        self.assertNotIn(HOME,json.dumps(result));self.assertEqual(opened,['cache','logs','sessions'])
        self.assertEqual(closed,[11,12]);self.assertEqual(listed,[11,12])

    def test_public_rows_reject_unknown_role_strings_flags_nonbool_and_duplicates(self):
        rows=[dict(role='CACHE',predicate=CANARY,fs_type=CANARY,error_class=CANARY,errno=True,
                   mount_rw=CANARY,path=CANARY,source=CANARY,flags=[CANARY]),dict(role=CANARY)]
        out=child.public_mount_observations(rows)
        self.assertNotIn(CANARY,json.dumps(out));self.assertIsNone(out[0]['mount_rw']);self.assertIsNone(out[0]['errno'])
        self.assertEqual(child.public_mount_observations([rows[0],rows[0]]),[])
        out=child.public_mount_observations([dict(role='CACHE',predicate={},error_class=[],fs_type={})])
        self.assertEqual(out[0]['predicate'],'UNCLASSIFIED');self.assertEqual(out[0]['fs_type'],'UNKNOWN')

    def test_early_failure_three_diagnostics_without_sdk_or_private_raw(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'output';out.mkdir();retained=root/'retained-originals';retained.mkdir(mode=0o700)
            (out/'native-start.json').write_text(CANARY);before=(out/'native-start.json').read_bytes()
            (root/'binding.json').write_text(json.dumps({'stage':d}))
            script="""import inspect_child as c
def check(b):
 c.mark('EPHEMERAL_SDK_STATE')
 e=c.InspectionBoundaryError('ephemeral_sdk_dir:SYNTHETIC_SECRET_NOT_A_CREDENTIAL')
 e.sdk_mount_observations=[dict(role=r,predicate='MOUNT_RW',fs_type='TMPFS',mount_rw=False,mount_ro=True,error_class='InspectionBoundaryError') for r in c.SDK_ROLES]
 raise e
c.check_os=check
c.inspect=lambda *a: (_ for _ in ()).throw(AssertionError('SDK_MUST_NOT_RUN'))
raise SystemExit(c.main())
"""
            run=subprocess.run([sys.executable,'-B','-c',script,str(root/'binding.json')],cwd=HERE,capture_output=True,timeout=5)
            self.assertEqual(run.returncode,2);self.assertEqual(run.stderr,b'');self.assertNotIn(CANARY.encode(),run.stdout)
            frame=json.loads(run.stdout);self.assertEqual(len(frame['failure_diagnostic']['sdk_mount_observations']),3)
            self.assertFalse(frame['os_boundary_verified']);self.assertNotIn('session_id',frame)
            self.assertEqual(frame['raw_evidence_status'],'NOT_ATTEMPTED_UNVERIFIED_BOUNDARY')
            self.assertEqual(list(retained.iterdir()),[]);self.assertEqual((out/'native-start.json').read_bytes(),before)

    def test_unit_plan_unchanged_precise_rw_exceptions_not_home_or_board(self):
        c=dict(stage='/tmp/qf-source24-zero-egress-SYNTHETIC',real_home=HOME,timeout_seconds=90,deadline_monotonic=1100.0,
            sources={'sdk':{'path':'/opt/quant-fabric/04_reports/sdk/sdk.py'},'guard':{'path':'/opt/quant-fabric/04_reports/guard.py'}},
            child={'path':'/opt/quant-fabric/04_reports/inspect/inspect_child.py'},materials={})
        with patch.object(profile.time,'monotonic',return_value=1000.0):argv=profile.argv_for(c)
        props=[a.removeprefix('--property=') for a in argv if a.startswith('--property=')]
        self.assertIn('ProtectSystem=strict',props);self.assertIn('ReadOnlyPaths=/opt/quant-fabric '+c['stage'],props)
        rw=next(p.split('=',1)[1].split() for p in props if p.startswith('ReadWritePaths='))
        self.assertNotIn(HOME,rw);self.assertNotIn(HOME+'/kanban.db',rw);self.assertNotIn(HOME+'/config.yaml',rw)
        for name in ('cache','logs','sessions'):self.assertIn(HOME+'/'+name,rw)
        self.assertEqual((HERE/'namespace_profile.py').read_bytes(),(HERE.parent/'source24-zero-egress-compat-r4-20261007/namespace_profile.py').read_bytes())

    def test_affected_delta_keeps_signal_gateway_session_raw_retention_unchanged(self):
        def funcs(p):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        old=funcs(HERE.parent/'source24-zero-egress-compat-r4-20261007/inspect_child.py');new=funcs(HERE/'inspect_child.py')
        for name in ('signal_boundary','gateway_identity','terminal','artifacts','save_private','original_streams','inspect','main'):
            self.assertEqual(old[name],new[name],name)


if __name__=='__main__':unittest.main(verbosity=2)
