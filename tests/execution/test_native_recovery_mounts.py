"""verify_restored_mounts and mountinfo parsing: each refusal on its own input.

No mounts, systemd, Root, firewall or orders: every host observation is patched.
"""
import os, stat, sys, tempfile, types, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from executor import native_recovery_v1 as R, freqtrade_native_supervisor as N
from executor import account_native_root as A, account_native_client as C
from producer.contract_v1 import ContractError

def mount(**kw):
    row = {'type': 'overlay', 'source': 'overlay', 'flags': ['ro', 'nosuid'], 'root': '/', 'super': []}
    row.update(kw)
    return row


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.target = self.root / 'rootfs'; self.target.mkdir()
        self.site = self.root / 'site'; self.site.mkdir()
        self.physical = self.root / 'layer'; self.physical.mkdir()
        self.alias = self.root / 'alias'; self.alias.symlink_to(self.physical)
        s = self.physical.stat()
        self.lower = {'path': str(self.alias), 'resolved': str(self.physical), 'uid': s.st_uid,
                      'mode': oct(stat.S_IMODE(s.st_mode)), 'dev': s.st_dev, 'inode': s.st_ino}
        self.lowerdir = 'lowerdir=' + str(self.alias)
        self.mounts = {str(self.target): mount(super=['ro', self.lowerdir, 'index=off', 'metacopy=on']),
                       str(self.site): mount(root='/site-packages')}
        self.host_mounts = None
        self.ismount = {str(self.target): True, str(self.site): True}
        self.ordinary = True
        self.packages = {'p' * 64}
        self.reference = None
        self.state_calls = []
        self.limits = types.SimpleNamespace(uid=1234, validate=Mock())
        self.supervisor = types.SimpleNamespace(consumer=types.SimpleNamespace(directory=self.root),
                                                limits=self.limits, _quota=Mock())

    def policy(self, **kw):
        p = {'readonly_mounts': [
                {'kind': 'overlay', 'target': str(self.target), 'lowerdirs': [dict(self.lower)]},
                {'kind': 'bind', 'target': str(self.site), 'root': '/site-packages'}],
             'historical_state_mounts': [], 'state_image_bytes': 4096,
             'state_image_identity': {'dev': 7, 'inode': 8}}
        p.update(kw)
        return p

    def image(self, package):
        d = self.root / package; d.mkdir(exist_ok=True)
        (d / 'state.ext4').write_bytes(b'x' * 10)
        return d / 'state.ext4'

    def state(self, base, expected, uid, *, current=False):
        self.state_calls.append((Path(base), dict(expected), uid, current))
        return {'base': Path(base).name, 'current': current}

    def run_verify(self, policy, record=None):
        hosts = self.host_mounts if self.host_mounts is not None else self.mounts
        with ExitStack() as st:
            st.enter_context(patch.object(N, '_path', side_effect=lambda v: Path(v)))
            st.enter_context(patch.object(N, '_official_readonly', side_effect=lambda p, root, **k: p))
            st.enter_context(patch.object(N, '_physical', side_effect=lambda p, **k: p))
            st.enter_context(patch.object(C, 'native_hub_engine', return_value={'rootfs': str(self.root)}))
            st.enter_context(patch.object(R.os.path, 'ismount', side_effect=lambda p: self.ismount.get(str(p), False)))
            st.enter_context(patch.object(R, '_unique_mount', side_effect=lambda p, host=False: dict((hosts if host else self.mounts)[str(p)])))
            st.enter_context(patch.object(A, 'ordinary_test_record', side_effect=lambda r: self.ordinary))
            st.enter_context(patch.object(A, 'account_state_packages', side_effect=lambda c, r: set(self.packages)))
            st.enter_context(patch.object(A, '_isolated_reference', side_effect=lambda c, r: self.reference))
            st.enter_context(patch.object(A, '_isolated_source', return_value=types.SimpleNamespace(INACTIVE_PACKAGE='i' * 64)))
            st.enter_context(patch.object(R, '_verify_state_mount', side_effect=self.state))
            st.enter_context(patch.object(R, '_command', side_effect=AssertionError('no command')))
            return R.verify_restored_mounts(self.supervisor, record or {'package_sha256': 'c' * 64}, policy, self.root)


class ReadonlyMounts(Harness):
    def setUp(self):
        super().setUp()
        for p in self.packages: self.image(p)

    def test_accepts_exact_overlay_and_bind_then_checks_current_state(self):
        out = self.run_verify(self.policy())
        self.assertEqual(out['current'], True)
        self.assertEqual(out['base'], 'c' * 64)
        current = self.state_calls[-1]
        self.assertEqual(current, (self.root / ('c' * 64), {'bytes': 4096, 'dev': 7, 'inode': 8}, 1234, True))
        self.limits.validate.assert_called_once_with()
        self.supervisor._quota.assert_called_once_with(self.root / ('c' * 64) / 'state')

    def refused(self, reason, policy=None):
        with self.assertRaisesRegex(ContractError, reason):
            self.run_verify(policy or self.policy())

    def test_layer_alias_must_still_resolve_to_recorded_layer(self):
        other = self.root / 'other'; other.mkdir()
        self.alias.unlink(); self.alias.symlink_to(other)
        self.refused('official_layer_alias_changed')

    def test_layer_metadata_fields_each_checked(self):
        for key, value in (('uid', self.lower['uid'] + 1), ('mode', '0o700' if self.lower['mode'] != '0o700' else '0o755'),
                           ('dev', self.lower['dev'] + 1), ('inode', self.lower['inode'] + 1)):
            with self.subTest(key=key):
                bad = self.policy(); bad['readonly_mounts'][0]['lowerdirs'][0][key] = value
                self.refused('official_layer_metadata_changed', bad)

    def test_each_lowerdir_checked_not_only_first(self):
        second = self.root / 'layer2'; second.mkdir()
        s = second.stat()
        bad_row = {'path': str(second), 'resolved': str(second), 'uid': s.st_uid,
                   'mode': oct(stat.S_IMODE(s.st_mode)), 'dev': s.st_dev, 'inode': s.st_ino + 1}
        bad = self.policy(); bad['readonly_mounts'][0]['lowerdirs'].append(bad_row)
        self.refused('official_layer_metadata_changed', bad)

    def test_target_must_be_a_host_mount(self):
        for name in (self.target, self.site):
            with self.subTest(target=name.name):
                self.ismount = {str(self.target): True, str(self.site): True, str(name): False}
                self.refused('host_mount_dependency_not_ready')

    def test_parent_and_pid1_views_must_match_for_every_target(self):
        for name in (self.target, self.site):
            with self.subTest(target=name.name):
                self.host_mounts = {k: dict(v) for k, v in self.mounts.items()}
                self.host_mounts[str(name)]['root'] = '/elsewhere'
                self.refused('mount_visible_only_in_parent_namespace')

    def test_effective_mount_must_be_readonly_overlay(self):
        for change in ({'type': 'ext4'}, {'source': 'tmpfs'}, {'flags': ['nosuid']}, {'flags': ['ro', 'rw']}):
            for attr in ('target', 'site'):
                with self.subTest(change=change, target=attr):
                    self.mounts = {k: dict(v) for k, v in self.mounts.items()}
                    self.mounts[str(getattr(self, attr))].update(change)
                    self.host_mounts = None
                    self.refused('official_effective_overlay_changed')
                    self.setUp()

    def test_overlay_options_and_root_must_be_original(self):
        good = ['ro', self.lowerdir, 'index=off', 'metacopy=on']
        for change in ({'root': '/sub'}, {'super': good[:-1]}, {'super': good + ['xino=on']},
                       {'super': ['ro', 'lowerdir=/other', 'index=off', 'metacopy=on']},
                       {'super': ['rw', self.lowerdir, 'index=off', 'metacopy=on']}):
            with self.subTest(change=change):
                self.mounts[str(self.target)] = mount(**dict({'super': good}, **change))
                self.refused('original_overlay_options_changed')

    def test_lowerdir_option_joins_every_layer_in_order(self):
        second = self.root / 'layer2'; second.mkdir(); s = second.stat()
        row = {'path': str(second), 'resolved': str(second), 'uid': s.st_uid,
               'mode': oct(stat.S_IMODE(s.st_mode)), 'dev': s.st_dev, 'inode': s.st_ino}
        p = self.policy(); p['readonly_mounts'][0]['lowerdirs'].append(row)
        joined = 'lowerdir=' + str(self.alias) + ':' + str(second)
        self.mounts[str(self.target)]['super'] = ['ro', joined, 'index=off', 'metacopy=on']
        self.run_verify(p)
        reversed_ = 'lowerdir=' + str(second) + ':' + str(self.alias)
        self.mounts[str(self.target)]['super'] = ['ro', reversed_, 'index=off', 'metacopy=on']
        with self.assertRaisesRegex(ContractError, 'original_overlay_options_changed'):
            self.run_verify(p)

    def test_bind_root_and_device_must_match_first_overlay(self):
        self.mounts[str(self.site)]['root'] = '/other'
        self.refused('official_site_not_same_readonly_overlay')
        self.mounts[str(self.site)]['root'] = '/site-packages'
        p = self.policy(); p['readonly_mounts'][1]['target'] = '/proc'
        self.mounts['/proc'] = mount(root='/site-packages'); self.ismount['/proc'] = True
        self.refused('official_site_not_same_readonly_overlay', p)


class HistoricalMounts(Harness):
    def test_ordinary_uses_sql_packages_and_policy_identity_when_present(self):
        a, b = 'a' * 64, 'b' * 64
        self.packages = {a, b}
        for p in self.packages: self.image(p)
        recorded = {'package_sha256': a, 'bytes': 99, 'dev': 1, 'inode': 2}
        out = self.run_verify(self.policy(historical_state_mounts=[recorded]))
        hist = {c[0].name: c for c in self.state_calls if not c[3]}
        self.assertEqual(set(hist), {a, b})
        self.assertEqual(hist[a][1], recorded)
        st = (self.root / b / 'state.ext4').stat()
        self.assertEqual(hist[b][1], {'bytes': st.st_size, 'dev': st.st_dev, 'inode': st.st_ino})
        self.assertTrue(all(c[2] == 1234 for c in self.state_calls))
        self.assertEqual(out['historical_mounts']['count'], 2)
        self.assertEqual(len(out['historical_mounts']['sha256']), 64)

    def test_ordinary_history_digest_changes_with_any_proof(self):
        self.packages = {'a' * 64}
        self.image('a' * 64)
        first = self.run_verify(self.policy())['historical_mounts']
        self.assertEqual(first['count'], 1)
        orig = self.state
        self.state = lambda base, e, u, *, current=False: dict(orig(base, e, u, current=current), extra=1)
        second = self.run_verify(self.policy())['historical_mounts']
        self.assertNotEqual(first['sha256'], second['sha256'])

    def test_ordinary_missing_image_is_refused_not_skipped(self):
        self.packages = {'a' * 64}
        with self.assertRaises(FileNotFoundError):
            self.run_verify(self.policy())

    def isolated(self, rows, databases):
        self.ordinary = False
        self.reference = {'schema_version': 3, 'rows': rows, 'databases': databases}

    def test_isolated_needs_schema3_reference(self):
        self.ordinary = False
        for ref in (None, {'schema_version': 2, 'rows': [], 'databases': {}}):
            with self.subTest(ref=ref):
                self.reference = ref
                with self.assertRaisesRegex(ContractError, 'historical_reference3_required'):
                    self.run_verify(self.policy())

    def test_isolated_mounts_must_equal_ledgers_plus_fixed_packages(self):
        self.isolated([{'run_id': 'r1', 'digest': 'd' * 64}, {'run_id': 'r2', 'digest': 'e' * 64}],
                      {'r1/ledger.sqlite3': {}})
        need = ['d' * 64, 'i' * 64, A._ISOLATED_AF5_PACKAGE]
        rows = [{'package_sha256': p, 'bytes': 1, 'dev': 1, 'inode': 1} for p in need]
        out = self.run_verify(self.policy(historical_state_mounts=rows))
        self.assertEqual([r['base'] for r in out['historical_mounts']], need)
        self.assertEqual([c[1] for c in self.state_calls if not c[3]], rows)
        for bad in (rows[:-1], rows + [{'package_sha256': 'e' * 64}], rows[1:] + [{'package_sha256': 'f' * 64}]):
            with self.subTest(n=len(bad)):
                with self.assertRaisesRegex(ContractError, 'historical_mounts_must_cover_account_ledgers'):
                    self.run_verify(self.policy(historical_state_mounts=bad))


class MountInfo(unittest.TestCase):
    LINE = '36 35 98:0 /mnt1 /mnt/target rw,noatime master:1 - ext3 /dev/root rw,errors=continue'

    def rows(self, raw, host=False):
        seen = []
        def read(self_path):
            seen.append(str(self_path)); return raw
        with patch.object(R.Path, 'read_bytes', read):
            out = R._mount_rows(host=host)
        return out, seen

    def test_parses_fields_and_picks_pid1_or_self(self):
        out, seen = self.rows(self.LINE.encode())
        self.assertEqual(seen, ['/proc/self/mountinfo'])
        self.assertEqual(out, {'/mnt/target': [{'type': 'ext3', 'source': '/dev/root', 'root': '/mnt1',
                                                'flags': ['rw', 'noatime'], 'super': ['rw', 'errors=continue']}]})
        _, seen = self.rows(self.LINE.encode(), host=True)
        self.assertEqual(seen, ['/proc/1/mountinfo'])

    def test_inventory_size_bound(self):
        raw = self.LINE + ','
        raw = (raw + ',' * (2000000 - len(raw))).encode()
        self.assertEqual(len(raw), 2000000)
        self.assertIn('/mnt/target', self.rows(raw)[0])
        with self.assertRaisesRegex(ContractError, 'mount_inventory_bound'):
            self.rows(raw + b',')

    def test_unique_mount_needs_exactly_one_row(self):
        two = (self.LINE + '\n' + self.LINE.replace('/mnt1', '/mnt2')).encode()
        with patch.object(R.Path, 'read_bytes', lambda p: two):
            with self.assertRaisesRegex(ContractError, 'unique_mount_required'):
                R._unique_mount('/mnt/target')
            with self.assertRaisesRegex(ContractError, 'unique_mount_required'):
                R._unique_mount('/absent')
        with patch.object(R.Path, 'read_bytes', lambda p: self.LINE.encode()):
            self.assertEqual(R._unique_mount(Path('/mnt/target'))['root'], '/mnt1')


class RecordCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_nonzero_return_is_recorded_then_refused(self):
        for code, ok in ((0, True), (1, False)):
            with self.subTest(code=code):
                result = types.SimpleNamespace(returncode=code, stdout=b'out', stderr=b'')
                with patch.object(R, '_command', return_value=result) as command:
                    if ok:
                        self.assertIs(R._record_command(self.work, 'c%d' % code, ['x']), result)
                    else:
                        with self.assertRaisesRegex(ContractError, 'command_failed_inspect_only'):
                            R._record_command(self.work, 'c%d' % code, ['x'])
                command.assert_called_once_with(['x'])
                self.assertTrue((self.work / ('c%d.intent.json' % code)).exists())
                self.assertTrue((self.work / ('c%d.result.json' % code)).exists())

    def test_unknown_outcome_is_marked_and_reraised(self):
        with patch.object(R, '_command', side_effect=RuntimeError('lost')):
            with self.assertRaisesRegex(RuntimeError, 'lost'):
                R._record_command(self.work, 'u', ['x'])
        self.assertTrue((self.work / 'u.unknown.json').exists())
        self.assertFalse((self.work / 'u.result.json').exists())


if __name__ == '__main__':
    unittest.main()
