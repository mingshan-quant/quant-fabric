"""Recovery policy binding (native_recovery_v1.configuration_policy past its field check).

A recovery policy may re-arm a same-run restart only while it names the exact
selected package, the exact immutable configuration, the exact control and
execution releases with pinned metadata and members, the original start
attempt and the state quota. Nothing here starts, mounts, probes or orders:
release files live in a temporary tree and the fixed root is pointed at it.
"""
import copy, json, os, sys, tempfile, unittest
from types import SimpleNamespace
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from executor import native_recovery_v1 as R, freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError, sha256
from test_native_supervisor import limits

BOOT = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
ROOTFS = '/opt/quant-fabric/06_services/freqtrade/official-fixed/rootfs'
SITE = '/home/ftuser/.local/lib/python3.14/site-packages'


def mounts():
    layers = [{'path': '/var/lib/containers/storage/overlay/' + format(i, '064x') + '/diff',
               'resolved': '/var/lib/containers/storage/overlay/' + format(i, '064x') + '/diff',
               'uid': 0, 'mode': '0o555', 'dev': 123, 'inode': i + 1} for i in range(9)]
    return [{'kind': 'overlay', 'target': ROOTFS, 'lowerdirs': layers},
            {'kind': 'bind', 'target': str(Path(ROOTFS).parent / 'official-site'), 'source': ROOTFS + SITE,
             'root': SITE}]


class PolicyBinding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.releases = self.base / '06_services/research-executor-v1/releases'
        self.control = self.release('control', {'executor/native_recovery_v1.py': b'control recovery\n',
                                                'executor/freqtrade_native_supervisor.py': b'control native\n'})
        self.execution = self.release('execution', {'executor/freqtrade_consumer.py': b'execution consumer\n'})
        lim = asdict(limits(release_root=str(self.execution)))
        lim['execution_profile'] = {'engine': {'rootfs': ROOTFS}}
        self.cfg = {'selected_package_sha256': '1' * 64, 'limits': lim, 'preflight': {'observed_at': 'OLD'}}
        self.cfg['recovery_policy'] = self.policy()
        self.manifests = {root: (root / 'SOURCE_MANIFEST.json').read_bytes() for root in (self.control, self.execution)}
        self.reads = []
        real_read = N._read

        def read(path, maximum=50000, **_):
            self.reads.append((Path(path).relative_to(self.base).as_posix(), maximum))
            return Path(path).read_bytes()
        for target, name, value in ((N, 'ROOT', self.base), (N, '_read', read),
                                    (N, '__file__', str(self.control / 'executor/freqtrade_native_supervisor.py')),
                                    (R, '__file__', str(self.control / 'executor/native_recovery_v1.py'))):
            p = patch.object(target, name, value); p.start(); self.addCleanup(p.stop)
        self.assertIsNot(N._read, real_read)

    def release(self, name, files):
        root = self.releases / name
        for relative, raw in files.items():
            (root / relative).parent.mkdir(parents=True, exist_ok=True); (root / relative).write_bytes(raw)
        manifest = R.encoded({'files': {k: R.pin(v) for k, v in files.items()}}) + b'\n'
        (root / 'SOURCE_MANIFEST.json').write_bytes(manifest)
        (root / 'SOURCE_CUSTODY_RECEIPT.json').write_bytes(b'{"custody":"' + name.encode() + b'"}\n')
        return root

    def policy(self):
        meta = lambda root, name: R.pin((root / name).read_bytes())
        return {'schema_version': 1, 'kind': R.SCHEMA, 'LIVE': False,
                'selected_package_sha256': '1' * 64, 'run_id': 'dry-' + '2' * 32, 'record_sha256': '3' * 64,
                'immutable_configuration_sha256': sha256(R.encoded(R.immutable_configuration(self.cfg))),
                'original_boot_id': BOOT, 'original_start_attempt': {'bytes': 900, 'sha256': '4' * 64},
                'state_image_bytes': self.cfg['limits']['state_bytes'],
                'state_image_identity': {'dev': 123, 'inode': 20},
                'historical_state_mounts': [{'package_sha256': '2' * 64, 'bytes': 128 * 1024 ** 2,
                                             'dev': 123, 'inode': 21}],
                'readonly_mounts': mounts(),
                'control_release_root': str(self.control), 'execution_release_root': str(self.execution),
                'control_manifest_pin': meta(self.control, 'SOURCE_MANIFEST.json'),
                'control_custody_pin': meta(self.control, 'SOURCE_CUSTODY_RECEIPT.json'),
                'execution_manifest_pin': meta(self.execution, 'SOURCE_MANIFEST.json'),
                'execution_custody_pin': meta(self.execution, 'SOURCE_CUSTODY_RECEIPT.json')}

    def refused(self, reason, cfg=None):
        with self.assertRaisesRegex(ContractError, reason):
            R.configuration_policy(self.cfg if cfg is None else cfg)

    def changed(self, **values):
        cfg = copy.deepcopy(self.cfg); cfg['recovery_policy'].update(values); return cfg

    def test_exact_policy_is_returned_and_every_release_file_is_read_with_its_bound(self):
        self.assertEqual(R.configuration_policy(self.cfg), self.cfg['recovery_policy'])
        meta = [(k + '/' + n, 30000) for k in ('control', 'execution')
                for n in ('SOURCE_MANIFEST.json', 'SOURCE_CUSTODY_RECEIPT.json', 'SOURCE_MANIFEST.json')]
        members = [('control/executor/native_recovery_v1.py', 200000),
                   ('control/executor/freqtrade_native_supervisor.py', 200000),
                   ('execution/executor/freqtrade_consumer.py', 200000)]
        got = [(path.split('releases/', 1)[1], bound) for path, bound in self.reads]
        self.assertEqual(sorted(got), sorted(meta + members))

    def test_policy_for_another_package_configuration_or_release_is_refused(self):
        other_cfg = copy.deepcopy(self.cfg); other_cfg['limits']['pids'] += 1
        moved = copy.deepcopy(self.cfg); moved['limits']['release_root'] = str(self.control)
        cases = {'package': self.changed(selected_package_sha256='5' * 64), 'configuration': other_cfg,
                 'execution_release': moved, 'control_release': self.changed(control_release_root=str(self.execution))}
        for name, cfg in cases.items():
            with self.subTest(name):
                self.refused('immutable_execution_configuration_changed', cfg)
        # Only the local preflight pin may differ: it is outside the immutable projection.
        fresh = copy.deepcopy(self.cfg); fresh['limits']['local_preflight_sha256'] = 'e' * 64
        self.assertEqual(R.configuration_policy(fresh)['run_id'], 'dry-' + '2' * 32)

    def test_supervisor_loaded_from_another_release_is_refused(self):
        with patch.object(N, '__file__', str(self.execution / 'executor/freqtrade_native_supervisor.py')):
            self.refused('immutable_execution_configuration_changed')

    def test_identity_must_name_one_test_run_boot_and_record(self):
        for name, values in {'short_run': dict(run_id='dry-' + '2' * 31), 'upper_run': dict(run_id='dry-' + 'A' * 32),
                             'boot': dict(original_boot_id=BOOT.upper()), 'boot_tail': dict(original_boot_id=BOOT + '0'),
                             'record': dict(record_sha256='3' * 63), 'record_upper': dict(record_sha256='A' * 64),
                             'record_type': dict(record_sha256=None)}.items():
            with self.subTest(name):
                self.refused('policy_identity', self.changed(**values))

    def test_releases_must_sit_under_the_fixed_release_directory(self):
        outside = self.base / 'elsewhere'
        (outside / 'executor').mkdir(parents=True)
        cfg = copy.deepcopy(self.cfg); cfg['limits']['release_root'] = str(outside)
        cfg['recovery_policy']['execution_release_root'] = str(outside)
        cfg['recovery_policy']['immutable_configuration_sha256'] = sha256(R.encoded(R.immutable_configuration(cfg)))
        self.refused('fixed_control_execution_releases', cfg)
        with patch.object(N, 'ROOT', self.base / 'other'):
            self.refused('fixed_control_execution_releases')

    def test_metadata_pins_have_exact_fields_and_bounds(self):
        good = self.cfg['recovery_policy']['control_manifest_pin']
        for name, pin in {'extra': dict(good, extra=1), 'missing': {'bytes': good['bytes']},
                          'zero': dict(good, bytes=0), 'over': dict(good, bytes=30001), 'bool': dict(good, bytes=True),
                          'text': dict(good, bytes=str(good['bytes'])), 'short_sha': dict(good, sha256='a' * 63),
                          'not_dict': [good['bytes'], good['sha256']]}.items():
            for key in ('control_manifest_pin', 'execution_custody_pin'):
                with self.subTest(name, key=key):
                    self.refused('source_metadata_pin_fields', self.changed(**{key: pin}))

    def test_metadata_of_one_byte_and_of_exactly_the_bound_is_accepted(self):
        for size in (1, 30000):
            with self.subTest(size=size):
                raw = b'x' * size; (self.execution / 'SOURCE_CUSTODY_RECEIPT.json').write_bytes(raw)
                self.assertTrue(R.configuration_policy(self.changed(execution_custody_pin=R.pin(raw))))

    def test_policy_fields_kind_schema_and_test_only_flag(self):
        policy = self.cfg['recovery_policy']
        extra = dict(policy, extra=1); missing = dict(policy); del missing['record_sha256']
        for name, value in {'schema_2': dict(policy, schema_version=2), 'schema_bool': dict(policy, schema_version=True),
                            'schema_text': dict(policy, schema_version='1'), 'kind': dict(policy, kind=R.SCHEMA + 'x'),
                            'live': dict(policy, LIVE=True), 'live_zero': dict(policy, LIVE=0),
                            'extra': extra, 'missing': missing, 'list': [policy]}.items():
            with self.subTest(name):
                cfg = copy.deepcopy(self.cfg); cfg['recovery_policy'] = value
                self.refused('policy_fields', cfg)

    def test_metadata_bytes_must_match_their_pins(self):
        for key in ('control_manifest_pin', 'control_custody_pin', 'execution_manifest_pin', 'execution_custody_pin'):
            pin = self.cfg['recovery_policy'][key]
            for name, value in {'sha': dict(pin, sha256='0' * 64), 'size': dict(pin, bytes=pin['bytes'] + 1)}.items():
                with self.subTest(key, change=name):
                    self.refused('release_metadata_pin', self.changed(**{key: value}))

    def restore(self):
        for root, raw in self.manifests.items():
            (root / 'SOURCE_MANIFEST.json').write_bytes(raw)

    def rewrite_manifest(self, root, manifest):
        raw = R.encoded(manifest) + b'\n'; (root / 'SOURCE_MANIFEST.json').write_bytes(raw)
        kind = 'control' if root == self.control else 'execution'
        return self.changed(**{kind + '_manifest_pin': R.pin(raw)})

    def test_release_member_set_is_bounded_and_control_must_carry_recovery(self):
        files = {'executor/m%d.py' % i: R.pin(b'x') for i in range(65)}
        for i in range(65):
            (self.execution / ('executor/m%d.py' % i)).write_bytes(b'x')
        cases = {'not_dict': (self.execution, {'files': []}), 'empty': (self.execution, {'files': {}}),
                 'over': (self.execution, {'files': files}), 'missing': (self.execution, {}),
                 'no_recovery': (self.control, {'files': {'executor/freqtrade_native_supervisor.py':
                                                          R.pin(b'control native\n')}})}
        for name, (root, manifest) in cases.items():
            with self.subTest(name):
                self.refused('release_member_set', self.rewrite_manifest(root, manifest))
            self.restore()
        sixty_four = dict(list(files.items())[:64])
        self.assertTrue(R.configuration_policy(self.rewrite_manifest(self.execution, {'files': sixty_four})))

    def test_release_members_are_plain_python_paths_with_exact_pins(self):
        for bad in ('executor/../x.py', 'executor/a.pyc', 'qf/a.py', '/executor/a.py', 'executor/sub/a.py',
                    'executor/a-b.py', 'executor/.py'):
            with self.subTest(bad):
                manifest = {'files': {bad: R.pin(b'x'), 'executor/freqtrade_consumer.py': R.pin(b'execution consumer\n')}}
                self.refused('release_member_path', self.rewrite_manifest(self.execution, manifest))
        for prefix in ('producer', 'tools'):
            (self.execution / prefix).mkdir(exist_ok=True); (self.execution / prefix / 'a.py').write_bytes(b'x')
            ok = self.rewrite_manifest(self.execution, {'files': {prefix + '/a.py': R.pin(b'x')}})
            self.assertTrue(R.configuration_policy(ok))
        self.restore()
        self.assertTrue(R.configuration_policy(self.cfg))
        (self.control / 'executor/native_recovery_v1.py').write_bytes(b'control recovery changed\n')
        self.refused('release_member_pin')

    def test_original_attempt_pin_fields_and_bounds(self):
        good = self.cfg['recovery_policy']['original_start_attempt']
        for name, value in {'zero': dict(good, bytes=0), 'over': dict(good, bytes=50001), 'bool': dict(good, bytes=True),
                            'sha': dict(good, sha256='g' * 64), 'extra': dict(good, x=1), 'none': None}.items():
            with self.subTest(name):
                self.refused('original_attempt_pin', self.changed(original_start_attempt=value))
        for edge in (1, 50000):
            self.assertTrue(R.configuration_policy(self.changed(original_start_attempt=dict(good, bytes=edge))))

    def test_state_quota_must_equal_the_configured_state_bytes(self):
        quota = self.cfg['limits']['state_bytes']
        for value in (quota + 1, quota - 1, float(quota), str(quota)):
            with self.subTest(value=value):
                self.refused('state_quota_changed', self.changed(state_image_bytes=value))

    def test_mount_policy_runs_last_and_still_refuses(self):
        rows = mounts(); rows[0]['lowerdirs'][0]['mode'] = '0o755'
        self.refused('official_layer_identity', self.changed(readonly_mounts=rows))



class StateBacking(unittest.TestCase):
    """_verify_state_mount: the restored state must be the original image on its own loop device."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / ('1' * 64)
        (self.base / 'state').mkdir(parents=True)
        self.image = self.base / 'state.ext4'; self.image.write_bytes(b'\0' * 4096); self.image.chmod(0o600)
        st = self.image.stat()
        self.expected = {'bytes': 4096, 'dev': st.st_dev, 'inode': st.st_ino}
        self.row = {'type': 'ext4', 'source': '/dev/loop7', 'root': '/', 'flags': ['rw', 'nosuid', 'nodev', 'noexec',
                                                                                   'relatime'], 'super': ['rw']}
        self.host_row = None
        self.loop = {'name': '/dev/loop7', 'back-file': str(self.image), 'offset': '0', 'sizelimit': '0', 'autoclear': '1'}
        self.blocks = (1, 4096)
        self.loop_rc = 0
        self.ismount = True
        self.uid = os.stat(self.base / 'state').st_uid
        self.commands = []

        def rows(*, host=False):
            row = self.host_row if host and self.host_row is not None else self.row
            return {str(self.base / 'state'): [row] if row else []}

        def command(argv, **_):
            self.commands.append(argv)
            out = R.encoded({'loopdevices': [self.loop] if self.loop else []})
            return SimpleNamespace(returncode=self.loop_rc, stdout=out, stderr=b'')
        for target, name, value in ((N, '_physical', lambda *a, **k: None), (R, '_mount_rows', rows),
                                    (R, '_command', command),
                                    (R.os.path, 'ismount', lambda p: self.ismount),
                                    (R.os, 'statvfs', lambda p: SimpleNamespace(f_blocks=self.blocks[0],
                                                                                  f_frsize=self.blocks[1]))):
            p = patch.object(target, name, value); p.start(); self.addCleanup(p.stop)

    def verify(self, *, current=False, uid=None):
        return R._verify_state_mount(self.base, self.expected, self.uid if uid is None else uid, current=current)

    def refused(self, reason, **kw):
        with self.assertRaisesRegex(ContractError, reason):
            self.verify(**kw)

    def test_original_image_on_its_own_loop_is_accepted(self):
        got = self.verify(current=True)
        self.assertEqual(got, {'backing': str(self.image), 'bytes': 4096, 'mount': self.row, 'loop': self.loop})
        self.assertEqual(self.commands, [['/usr/sbin/losetup', '--json', '--list', '--output',
                                          'NAME,BACK-FILE,OFFSET,SIZELIMIT,AUTOCLEAR', '/dev/loop7']])

    def test_backing_file_must_be_the_original_private_image(self):
        for name, change in {'bytes': dict(bytes=4097), 'dev': dict(dev=self.expected['dev'] + 1),
                             'inode': dict(inode=self.expected['inode'] + 1)}.items():
            with self.subTest(name):
                self.expected = dict(self.expected, **change)
                self.refused('original_state_backing_changed')
                self.setUp()
        for mode in (0o640, 0o400):
            with self.subTest(mode=oct(mode)):
                self.image.chmod(mode); self.refused('original_state_backing_changed'); self.image.chmod(0o600)
        os.link(self.image, self.base / 'second')
        self.refused('original_state_backing_changed')

    def test_mount_must_exist_and_be_the_same_in_the_host_view(self):
        self.ismount = False; self.refused('host_state_mount_dependency_not_ready'); self.ismount = True
        self.host_row = dict(self.row, source='/dev/loop8'); self.refused('state_mount_visible_only_in_parent_namespace')
        self.host_row = None; self.row = None; self.refused('unique_mount_required')

    def test_mount_is_writable_ext4_without_setuid_devices_or_exec_on_a_loop(self):
        row = self.row
        for name, change in {'type': dict(type='xfs'), 'root': dict(root='/sub'), 'source': dict(source='/dev/sda1'),
                             'ro': dict(flags=['ro', 'nosuid', 'nodev', 'noexec']),
                             'suid': dict(flags=['rw', 'nodev', 'noexec']), 'dev': dict(flags=['rw', 'nosuid', 'noexec']),
                             'exec': dict(flags=['rw', 'nosuid', 'nodev'])}.items():
            with self.subTest(name):
                self.row = dict(row, **change); self.loop = dict(self.loop, name=self.row['source'])
                self.refused('original_state_mount_changed')
        self.row = dict(row, flags=['noexec', 'nodev', 'nosuid', 'rw']); self.loop = dict(self.loop, name=row['source'])
        self.assertEqual(self.verify()['mount']['flags'], ['noexec', 'nodev', 'nosuid', 'rw'])

    def test_only_the_current_run_requires_the_dedicated_owner(self):
        other = self.uid + 1
        self.assertEqual(self.verify(current=False, uid=other)['bytes'], 4096)
        self.refused('original_state_mount_changed', current=True, uid=other)

    def test_filesystem_may_not_exceed_the_image_quota(self):
        self.blocks = (2, 2048); self.assertTrue(self.verify())
        self.blocks = (2, 2049); self.refused('original_state_filesystem_quota')

    def test_loop_device_must_point_at_this_image_without_offset_and_clear_itself(self):
        loop = self.loop
        for name, change in {'name': dict(name='/dev/loop8'), 'file': dict(**{'back-file': str(self.image) + '.old'}),
                             'offset': dict(offset='512'), 'size': dict(sizelimit='4096'),
                             'autoclear': dict(autoclear='0')}.items():
            with self.subTest(name):
                self.loop = dict(loop, **change); self.refused('original_loop_backing_changed')
        self.loop = None; self.refused('original_loop_backing_changed')
        self.loop = loop; self.loop_rc = 1; self.refused('loop_inspection_failed')


class FixedCommands(unittest.TestCase):
    """_command runs only fixed binaries, bounds output, and _record_command never hides an unknown result."""

    def run_with(self, argv, *, input_data=None, out=b'', err=b'', rc=0):
        calls = []

        def run(a, **kw):
            calls.append((a, kw)); return SimpleNamespace(returncode=rc, stdout=out, stderr=err)
        with patch.object(R.subprocess, 'run', run):
            return R._command(argv, input_data=input_data), calls

    def test_only_fixed_binaries_and_fixed_firewall_transactions_run(self):
        for binary in ('/usr/sbin/losetup', '/usr/bin/systemd-run', '/usr/bin/systemctl', '/usr/bin/ps',
                       '/usr/sbin/iptables', '/usr/sbin/ip6tables'):
            self.assertEqual(self.run_with([binary, 'x'])[0].returncode, 0)
        _r, calls = self.run_with(['/usr/sbin/iptables-restore', '-w', '3', '--noflush'], input_data=b'*filter\n')
        self.assertEqual(calls[0][1]['env'], {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C.UTF-8'})
        self.assertEqual(calls[0][1]['input'], b'*filter\n')
        for argv in (['/bin/sh', '-c', 'x'], ['/usr/sbin/iptables-restore', '-w', '3', '--noflush'], ['losetup']):
            with self.subTest(argv=argv), self.assertRaisesRegex(ContractError, 'fixed_binary'):
                self.run_with(argv)
        for argv in (['/usr/sbin/iptables', '-w', '3', '--noflush'], ['/usr/sbin/ip6tables-restore', '-w', '3'],
                     ['/usr/sbin/iptables-restore', '-w', '3', '--noflush', '-T', 'nat']):
            with self.subTest(argv=argv), self.assertRaisesRegex(ContractError, 'fixed_firewall_transaction'):
                self.run_with(argv, input_data=b'x')

    def test_output_is_bounded_at_exactly_its_limits(self):
        self.run_with(['/usr/bin/ps'], out=b'x' * 250000, err=b'y' * 50000)
        for out, err in ((b'x' * 250001, b''), (b'', b'y' * 50001)):
            with self.assertRaisesRegex(ContractError, 'command_output_bound'):
                self.run_with(['/usr/bin/ps'], out=out, err=err)

    def test_recorded_command_keeps_intent_result_or_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            with patch.object(R, '_command', return_value=SimpleNamespace(returncode=0, stdout=b'ok', stderr=b'')):
                R._record_command(work, 'a', ['/usr/bin/systemctl', 'reset-failed', 'u'])
            self.assertEqual(json.loads((work / 'a.intent.json').read_bytes()), {'argv': ['/usr/bin/systemctl', 'reset-failed', 'u']})
            self.assertEqual(json.loads((work / 'a.result.json').read_bytes())['stdout'], R.pin(b'ok'))
            with patch.object(R, '_command', return_value=SimpleNamespace(returncode=2, stdout=b'', stderr=b'no')):
                with self.assertRaisesRegex(ContractError, 'command_failed_inspect_only'):
                    R._record_command(work, 'b', ['/usr/bin/systemctl'])
            self.assertEqual(json.loads((work / 'b.result.json').read_bytes())['returncode'], 2)
            with patch.object(R, '_command', side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    R._record_command(work, 'c', ['/usr/bin/systemctl'])
            self.assertEqual(json.loads((work / 'c.unknown.json').read_bytes()), {'state': 'UNKNOWN_INSPECT_ONLY'})
            self.assertFalse((work / 'c.result.json').exists())
            with self.assertRaises(FileExistsError):  # the same intent is never written twice
                R._record_command(work, 'a', ['/usr/bin/systemctl'])

    def test_mount_inventory_rows_and_bound(self):
        line = ('36 25 7:3 / /opt/s rw,nosuid,nodev,noexec,relatime shared:1 - ext4 /dev/loop3 rw\n'
                '37 25 0:5 /sub /opt/s ro - overlay overlay ro,lowerdir=/a:/b,index=off\n').encode()
        reads = []

        class FakePath:
            def __init__(self, p): self.p = p
            def read_bytes(self): reads.append(self.p); return self.raw
        FakePath.raw = line
        with patch.object(R, 'Path', FakePath):
            rows = R._mount_rows(host=True)
            self.assertEqual(rows['/opt/s'][0], {'type': 'ext4', 'source': '/dev/loop3', 'root': '/',
                                                 'flags': ['rw', 'nosuid', 'nodev', 'noexec', 'relatime'], 'super': ['rw']})
            self.assertEqual(rows['/opt/s'][1]['super'], ['ro', 'lowerdir=/a:/b', 'index=off'])
            R._mount_rows()
            self.assertEqual(reads, ['/proc/1/mountinfo', '/proc/self/mountinfo'])
            with self.assertRaisesRegex(ContractError, 'unique_mount_required'):
                R._unique_mount('/opt/s')
            with self.assertRaisesRegex(ContractError, 'unique_mount_required'):
                R._unique_mount('/absent')
            FakePath.raw = line.split(b'\n')[0] + b'\n'
            self.assertEqual(R._unique_mount('/opt/s')['source'], '/dev/loop3')
            FakePath.raw = b'x' * 2000000
            with self.assertRaises(ValueError) as at_bound:  # at the bound it is parsed (and this junk is not a row)
                R._mount_rows()
            self.assertNotIsInstance(at_bound.exception, ContractError)
            FakePath.raw = b'x' * 2000001
            with self.assertRaisesRegex(ContractError, 'mount_inventory_bound'):
                R._mount_rows()

if __name__ == '__main__':
    unittest.main()
