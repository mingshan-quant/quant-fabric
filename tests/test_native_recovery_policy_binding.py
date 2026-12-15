"""Recovery policy binding (native_recovery_v1.configuration_policy past its field check).

A recovery policy may re-arm a same-run restart only while it names the exact
selected package, the exact immutable configuration, the exact control and
execution releases with pinned metadata and members, the original start
attempt and the state quota. Nothing here starts, mounts, probes or orders:
release files live in a temporary tree and the fixed root is pointed at it.
"""
import copy, sys, tempfile, unittest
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


if __name__ == '__main__':
    unittest.main()
