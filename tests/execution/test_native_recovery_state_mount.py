"""native_recovery_v1._verify_state_mount: each refusal on its own input.

No loop devices, mounts or Root: host observations and losetup are patched.
"""
import json, os, sys, tempfile, types, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from executor import native_recovery_v1 as R, freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

SIZE = 4096


class StateMount(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / 'pkg'; (self.base / 'state').mkdir(parents=True)
        self.image = self.base / 'state.ext4'; self.image.write_bytes(b'\0' * SIZE); self.image.chmod(0o600)
        s = self.image.stat()
        self.expected = {'bytes': SIZE, 'dev': s.st_dev, 'inode': s.st_ino}
        self.row = {'type': 'ext4', 'source': '/dev/loop7', 'root': '/',
                    'flags': ['rw', 'nosuid', 'nodev', 'noexec', 'relatime'], 'super': ['rw']}
        self.host = None
        self.mounted = True
        self.fs = types.SimpleNamespace(f_blocks=SIZE // 1024, f_frsize=1024)
        self.loops = [{'name': '/dev/loop7', 'back-file': str(self.image), 'offset': '0', 'sizelimit': '0', 'autoclear': '1'}]
        self.returncode = 0
        self.argv = []
        self.uid = os.getuid()

    def verify(self, expected=None, current=False, uid=None):
        def command(argv, **k):
            self.argv.append(argv)
            return types.SimpleNamespace(returncode=self.returncode, stdout=json.dumps({'loopdevices': self.loops}).encode(), stderr=b'')
        with ExitStack() as st:
            st.enter_context(patch.object(N, '_physical', side_effect=lambda p, **k: p))
            st.enter_context(patch.object(R.os.path, 'ismount', side_effect=lambda p: self.mounted and Path(p) == self.base / 'state'))
            st.enter_context(patch.object(R, '_unique_mount', side_effect=lambda p, host=False: dict(self.host if (host and self.host is not None) else self.row)))
            st.enter_context(patch.object(R.os, 'statvfs', side_effect=lambda p: self.fs))
            st.enter_context(patch.object(R, '_command', side_effect=command))
            return R._verify_state_mount(self.base, expected or self.expected, self.uid if uid is None else uid, current=current)

    def refused(self, reason, **kw):
        with self.assertRaisesRegex(ContractError, reason):
            self.verify(**kw)

    def test_accepts_exact_backing_mount_quota_and_loop(self):
        out = self.verify(current=True)
        self.assertEqual(out, {'backing': str(self.image), 'bytes': SIZE, 'mount': self.row, 'loop': self.loops[0]})
        self.assertEqual(self.argv, [['/usr/sbin/losetup', '--json', '--list', '--output',
                                      'NAME,BACK-FILE,OFFSET,SIZELIMIT,AUTOCLEAR', '/dev/loop7']])

    def test_backing_image_identity_each_field(self):
        for key, value in (('bytes', SIZE + 1), ('dev', self.expected['dev'] + 1), ('inode', self.expected['inode'] + 1)):
            with self.subTest(key=key):
                self.refused('original_state_backing_changed', expected=dict(self.expected, **{key: value}))
        for mode in (0o640, 0o400):
            with self.subTest(mode=oct(mode)):
                self.image.chmod(mode); self.refused('original_state_backing_changed'); self.image.chmod(0o600)
        link = self.base / 'second'; os.link(self.image, link)
        self.refused('original_state_backing_changed')

    def test_exactly_the_four_required_flags_is_enough(self):
        self.row = dict(self.row, flags=['rw', 'nosuid', 'nodev', 'noexec'])
        self.assertEqual(self.verify()['mount']['flags'], ['rw', 'nosuid', 'nodev', 'noexec'])

    def test_state_must_be_a_host_mount(self):
        self.mounted = False
        self.refused('host_state_mount_dependency_not_ready')

    def test_parent_and_pid1_views_must_match(self):
        self.host = dict(self.row, source='/dev/loop8')
        self.refused('state_mount_visible_only_in_parent_namespace')

    def test_mount_shape_each_condition(self):
        changes = [{'type': 'xfs'}, {'root': '/sub'}, {'source': '/dev/sda1'}]
        for flag in ('rw', 'nosuid', 'nodev', 'noexec'):
            changes.append({'flags': [f for f in self.row['flags'] if f != flag]})
        for change in changes:
            with self.subTest(change=change):
                saved = self.row; self.row = dict(saved, **change)
                self.refused('original_state_mount_changed')
                self.row = saved

    def test_owner_checked_only_for_current_run(self):
        other = self.uid + 1
        self.verify(current=False, uid=other)
        self.refused('original_state_mount_changed', current=True, uid=other)

    def test_filesystem_may_not_exceed_recorded_bytes(self):
        self.fs = types.SimpleNamespace(f_blocks=SIZE // 1024 + 1, f_frsize=1024)
        self.refused('original_state_filesystem_quota')
        self.fs = types.SimpleNamespace(f_blocks=SIZE // 1024 - 1, f_frsize=1024)
        self.verify()

    def test_loop_inspection_must_succeed(self):
        self.returncode = 1
        self.refused('loop_inspection_failed')

    def test_loop_backing_each_field(self):
        good = dict(self.loops[0])
        for change in ({'name': '/dev/loop8'}, {'back-file': '/elsewhere'}, {'offset': '512'},
                       {'sizelimit': '4096'}, {'autoclear': '0'}):
            with self.subTest(change=change):
                self.loops = [dict(good, **change)]
                self.refused('original_loop_backing_changed')
        for loops in ([], [good, good]):
            with self.subTest(n=len(loops)):
                self.loops = loops
                self.refused('original_loop_backing_changed')


if __name__ == '__main__':
    unittest.main()
