"""Native supervisor limits, firewall shape, path and address checks, protected reads and the request wake hint."""
from dataclasses import replace
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as n
from producer.contract_v1 import ContractError

ROOT = '/opt/quant-fabric'
MIB = 1024 ** 2


def limits(**changes):
    return replace(n.NativeLimits(
        memory_bytes=768 * MIB, cpu_millis=500, pids=64, state_bytes=128 * MIB, uid=65532,
        python_entry=ROOT + '/06_services/freqtrade/venv-2026.9/bin/python',
        host_python_entry=ROOT + '/06_services/python/cpython/bin/python3.11',
        release_root=ROOT + '/06_services/research-executor/releases/fixed',
        readonly_runtime_mounts=((ROOT + '/06_services/freqtrade/venv-2026.9', ROOT + '/06_services/freqtrade/venv-2026.9'),),
        hosts_path=ROOT + '/09_configs/research_executor_v1/hosts', hosts_sha256='a' * 64,
        resolv_path=ROOT + '/09_configs/research_executor_v1/resolv.conf', resolv_sha256='b' * 64,
        ca_path=ROOT + '/06_services/freqtrade/venv-2026.9/cacert.pem',
        allowed_binance_ips=('1.2.3.4', '8.8.4.4'), ipv4_chain='QF_NATIVE_4', ipv6_chain='QF_NATIVE_6',
        local_preflight_sha256='c' * 64, collector_source_sha256='d' * 64), **changes)


def refused(case, reason, call, *args, **kwargs):
    with case.assertRaises(ContractError) as caught:
        call(*args, **kwargs)
    case.assertEqual(str(caught.exception), reason)


class Limits(unittest.TestCase):
    def setUp(self):
        self.physical = []
        p = patch.object(n, '_physical', side_effect=lambda path, **kw: self.physical.append((str(path), kw.get('directory'))) or Path(path))
        p.start()
        self.addCleanup(p.stop)

    def test_the_fixed_limits_pass_and_check_every_protected_path(self):
        self.assertIsNone(limits().validate())
        self.assertEqual(self.physical, [
            (ROOT + '/06_services/python/cpython/bin/python3.11', False),
            (ROOT + '/06_services/research-executor/releases/fixed', True),
            (ROOT + '/06_services/freqtrade/venv-2026.9', None),
            (ROOT + '/06_services/freqtrade/venv-2026.9/cacert.pem', False)])

    def test_the_numeric_limits_are_inclusive_and_typed(self):
        edges = dict(memory_bytes=(256 * MIB, 1280 * MIB), cpu_millis=(100, 1000), pids=(16, 128),
                     state_bytes=(32 * MIB, 256 * MIB), uid=(10000, 65534))
        for field, (low, high) in edges.items():
            for value in (low, high):
                with self.subTest(field=field, value=value):
                    limits(**{field: value}).validate()
            for value in (low - 1, high + 1, float(low), str(low), None):
                with self.subTest(field=field, value=value):
                    refused(self, 'native_finite_limits_and_dedicated_uid_required', limits(**{field: value}).validate)
        refused(self, 'native_finite_limits_and_dedicated_uid_required', limits(uid=True).validate)

    def test_every_source_pin_is_lowercase_hex(self):
        for field in ('hosts_sha256', 'resolv_sha256', 'local_preflight_sha256', 'collector_source_sha256'):
            for value in ('A' * 64, 'a' * 63, 'a' * 65, None, 'a' * 63 + '\n'):
                with self.subTest(field=field, value=value):
                    refused(self, 'native_source_pin_required', limits(**{field: value}).validate)

    def test_the_launcher_and_release_stay_in_the_service_tree(self):
        for change in (dict(host_python_entry=ROOT + '/06_services/freqtrade/python3'),
                       dict(host_python_entry='/usr/bin/python3'),
                       dict(release_root=ROOT + '/09_configs/releases'), dict(release_root='/srv/releases')):
            with self.subTest(change=change):
                refused(self, 'native_fixed_launcher_source_required', limits(**change).validate)
        limits(release_root=ROOT + '/06_services').validate()

    def test_the_python_entry_is_inside_a_freqtrade_venv(self):
        limits(python_entry=ROOT + '/06_services/freqtrade/venv/bin/python').validate()
        for entry in (ROOT + '/06_services/freqtrade/venvx/bin/python', ROOT + '/06_services/freqtrade/venv',
                      ROOT + '/06_services/python/bin/python', '/usr/bin/python3'):
            with self.subTest(entry=entry):
                refused(self, 'native_venv_entry_required', limits(python_entry=entry).validate)
        refused(self, 'native_path_boundary', limits(python_entry=ROOT + '/06_services/freqtrade/venv/../x').validate)

    def test_runtime_mounts_are_bounded_and_narrow(self):
        venv = ROOT + '/06_services/freqtrade/venv-2026.9'
        refused(self, 'native_runtime_mount_limit', limits(readonly_runtime_mounts=()).validate)
        many = tuple((venv + '/m%d' % i, venv + '/m%d' % i) for i in range(32))
        limits(readonly_runtime_mounts=many).validate()
        refused(self, 'native_runtime_mount_limit', limits(readonly_runtime_mounts=many + ((venv + '/x', venv + '/x'),)).validate)
        good = [('/lib64', '/lib64'), ('/usr/lib64', '/usr/lib64'), ('/lib64/a', '/lib64/a'), ('/usr/lib64/a', '/usr/lib64/a'),
                ('/usr/lib/x86_64', '/usr/lib/x86_64'), ('/lib/x86_64', '/lib/x86_64'), (venv + '/lib', '/lib/x')]
        for pair in good:
            with self.subTest(pair=pair):
                limits(readonly_runtime_mounts=(pair,)).validate()
        bad = [('/opt', '/lib64'), (ROOT, '/lib64'), (ROOT + '/06_services', '/lib64'), ('/usr', '/lib64'),
               ('/etc', '/lib64'), ('/var', '/lib64'), ('/lib64', '/usr'), ('/lib64', '/etc'),
               ('/usr/lib', '/lib64'), ('/lib', '/lib64'), ('/lib64', '/usr/lib'), ('/usr/local/lib', '/lib64'),
               ('/lib64', '/opt/other'), (venv + '/root/x', '/lib64'), (venv + '/home', '/lib64'),
               (ROOT + '/06_services/09_configs', '/lib64'), (venv + '/14_ledgers/x', '/lib64'), (venv + '/.env', '/lib64'),
               (ROOT + '/06_servicesx/a', '/lib64'), ('/lib64x', '/lib64')]
        for pair in bad:
            with self.subTest(pair=pair):
                refused(self, 'native_runtime_mount_boundary', limits(readonly_runtime_mounts=(pair,)).validate)
        refused(self, 'native_runtime_mount_boundary',
                limits(readonly_runtime_mounts=(('/lib64', '/lib64'), ('/usr/lib64', '/lib64'))).validate)
        self.physical.clear()
        limits(readonly_runtime_mounts=(('/lib64/a', '/lib64/a'), ('/usr/lib/b', '/usr/lib/b'))).validate()
        self.assertIn(('/lib64/a', None), self.physical)
        self.assertIn(('/usr/lib/b', None), self.physical)

    def test_an_official_profile_pins_the_entry_and_the_mounts(self):
        mounts = (('/rootfs/usr/lib', '/usr/lib'), ('/rootfs/lib64', '/lib64'))
        profile = {'engine': {'python_entry': '/usr/local/bin/python3.14', 'rootfs': '/rootfs'},
                   'readonly_runtime_mounts': [list(m) for m in mounts]}
        seen = []
        with patch('executor.native_prepare_profile.validate_execution_profile', return_value=profile) as check, \
                patch.object(n, '_check_official_files', side_effect=seen.append), \
                patch.object(n, '_official_readonly', side_effect=lambda source, root: seen.append((source, root))):
            good = limits(python_entry='/usr/local/bin/python3.14', readonly_runtime_mounts=mounts, execution_profile={'p': 1})
            self.assertIsNone(good.validate())
            check.assert_called_once_with({'p': 1})
            self.assertEqual(seen, [profile, ('/rootfs/usr/lib', Path('/rootfs')), ('/rootfs/lib64', Path('/rootfs'))])
            for change in (dict(python_entry='/usr/local/bin/python3'), dict(readonly_runtime_mounts=mounts[:1]),
                           dict(readonly_runtime_mounts=mounts[::-1])):
                with self.subTest(change=change):
                    refused(self, 'native_official_runtime_profile_mismatch', replace(good, **change).validate)

    def test_the_network_files_live_under_the_executor_config(self):
        for field in ('hosts_path', 'resolv_path'):
            for value in ('/etc/hosts', ROOT + '/09_configs/other/hosts', ROOT + '/09_configs/research_executor_v1x/hosts'):
                with self.subTest(field=field, value=value):
                    refused(self, 'native_main_network_file_required', limits(**{field: value}).validate)
        refused(self, 'native_path_boundary', limits(ca_path='relative/cacert.pem').validate)

    def test_the_frozen_address_list(self):
        limits(allowed_binance_ips=tuple('8.8.%d.%d' % (i // 200, i % 200 + 1) for i in range(32))).validate()
        for ips in ((), tuple('8.8.%d.%d' % (i // 200, i % 200 + 1) for i in range(33)), ('8.8.8.8', '8.8.8.8')):
            with self.subTest(count=len(ips)):
                refused(self, 'native_frozen_ip_set_required', limits(allowed_binance_ips=ips).validate)
        refused(self, 'native_ipv6_not_enabled', limits(allowed_binance_ips=('2001:4860:4860::8888',)).validate)
        refused(self, 'native_public_exact_ip_required', limits(allowed_binance_ips=('10.0.0.1',)).validate)

    def test_the_firewall_chains_are_dedicated(self):
        for field in ('ipv4_chain', 'ipv6_chain'):
            limits(**{field: 'QF_' + 'A' * 20}).validate()
            for value in ('QF_', 'QF_' + 'A' * 21, 'qf_native', 'OUTPUT', 'QF_NATIVE-4', 'QF_NATIVE\n', None):
                with self.subTest(field=field, value=value):
                    refused(self, 'native_dedicated_firewall_chain_required', limits(**{field: value}).validate)


class Addresses(unittest.TestCase):
    def test_paths_are_absolute_normal_and_plain(self):
        for value in ('/a', '/opt/quant-fabric/x_y.z+1-2'):
            self.assertEqual(n._path(value), Path(value))
        for value in ('a/b', '/a/../b', '/a/./b', '/a//b', '/a/', '/a b', '/a\n', '/', '', None, Path('/a'), '/a:b', '/ä'):
            with self.subTest(value=value):
                refused(self, 'native_path_boundary', n._path, value)
        self.assertEqual(n._path('/a..b'), Path('/a..b'))

    def test_an_address_is_exact_public_and_unicast(self):
        self.assertEqual(n._public_ip('8.8.8.8').version, 4)
        self.assertEqual(n._public_ip('2001:4860:4860::8888').version, 6)
        self.assertEqual(n._public_ip('2a00:1450:4001::abcd').version, 6)
        for value in ('10.0.0.1', '127.0.0.1', '100.64.0.1', '224.1.1.1', '233.252.0.1', 'ff0e::1',
                      '2001:4860:4860:0::8888', '2a00:1450:4001::abcd'.upper()):
            with self.subTest(value=value):
                refused(self, 'native_public_exact_ip_required', n._public_ip, value)
        with self.assertRaises(ValueError):
            n._public_ip('8.8.8')


class Firewall(unittest.TestCase):
    def setUp(self):
        self.s = n.NativeSupervisor.__new__(n.NativeSupervisor)
        self.s.limits = limits()

    def output(self, chain='QF_NATIVE_4', uid=65532, policy='-P OUTPUT ACCEPT', extra=''):
        return ('%s\n-A OUTPUT -m owner --uid-owner %d -j %s\n%s' % (policy, uid, chain, extra)).encode()

    def rules(self, chain='QF_NATIVE_4', ips=('1.2.3.4', '8.8.4.4'), final='-j REJECT --reject-with icmp-port-unreachable'):
        lines = ['-N ' + chain] + ['-A %s -d %s/32 -p tcp -m tcp --dport 443 -j ACCEPT' % (chain, ip) for ip in ips]
        return ('\n'.join(lines + ['-A %s %s' % (chain, final)]) + '\n').encode()

    def check(self, output, rules, chain='QF_NATIVE_4', v6=False):
        return self.s._firewall_family(chain, v6, output, rules)

    def test_the_expected_v4_and_v6_shapes_pass(self):
        self.assertIsNone(self.check(self.output(), self.rules()))
        self.assertIsNone(self.check(self.output(), self.rules(final='-j REJECT')))
        self.assertIsNone(self.check(self.output(extra='-A OUTPUT -j ACCEPT\n'), self.rules(ips=('8.8.4.4', '1.2.3.4'))))
        self.assertIsNone(self.check(b'\n' + self.output(), b'  \n' + self.rules()))
        for final in ('-j REJECT', '-j REJECT --reject-with icmp6-port-unreachable'):
            with self.subTest(final=final):
                self.assertIsNone(self.check(self.output('QF_NATIVE_6'), self.rules('QF_NATIVE_6', (), final), 'QF_NATIVE_6', True))

    def test_the_uid_jump_must_come_first(self):
        for output in (self.output(uid=65533), self.output(chain='QF_OTHER'), self.output(policy='-P INPUT ACCEPT'),
                       b'-P OUTPUT ACCEPT\n', b'', b'-P OUTPUT ACCEPT\n-A OUTPUT -j ACCEPT\n' + self.output(policy='').strip(),
                       self.output(policy='-A OUTPUT -j ACCEPT')):
            with self.subTest(output=output):
                refused(self, 'native_firewall_uid_first_jump_required', self.check, output, self.rules())
        self.assertIsNone(self.check(self.output(policy='-P OUTPUT DROP'), self.rules()))

    def test_the_chain_starts_with_its_own_name(self):
        for rules in (b'', self.rules()[len(b'-N QF_NATIVE_4\n'):], self.rules().replace(b'-N QF_NATIVE_4', b'-N QF_OTHER')):
            with self.subTest(rules=rules[:30]):
                refused(self, 'native_firewall_chain_shape', self.check, self.output(), rules)

    def test_the_chain_ends_with_its_family_reject(self):
        for rules in (b'-N QF_NATIVE_4\n', self.rules(final='-j ACCEPT'), self.rules(final='-j DROP'),
                      self.rules(final='-j REJECT --reject-with icmp6-port-unreachable'),
                      self.rules(final='-j REJECT --reject-with tcp-reset'),
                      self.rules().replace(b'-A QF_NATIVE_4 -j REJECT', b'-A QF_OTHER -j REJECT')):
            with self.subTest(rules=rules[-50:]):
                refused(self, 'native_firewall_final_reject_required', self.check, self.output(), rules)
        refused(self, 'native_firewall_final_reject_required', self.check, self.output('QF_NATIVE_6'),
                self.rules('QF_NATIVE_6', (), '-j REJECT --reject-with icmp-port-unreachable'), 'QF_NATIVE_6', True)

    def test_only_narrow_https_accepts_for_listed_v4_addresses(self):
        good = '-A QF_NATIVE_4 -d 1.2.3.4/32 -p tcp -m tcp --dport 443 -j ACCEPT'
        for line in (good.replace('443', '80'), good.replace('tcp -m tcp', 'udp -m udp'), good.replace('-d', '-s'),
                     good + ' -m comment', good.replace('ACCEPT', 'RETURN'), '-A QF_NATIVE_4 -j ACCEPT'):
            rules = self.rules(ips=('8.8.4.4',)).replace(b'-N QF_NATIVE_4\n', ('-N QF_NATIVE_4\n' + line + '\n').encode())
            with self.subTest(line=line):
                refused(self, 'native_firewall_narrow_https_rule_required', self.check, self.output(), rules)
        v6 = self.rules('QF_NATIVE_6', ('2001:4860:4860::8888',), '-j REJECT')
        refused(self, 'native_firewall_narrow_https_rule_required', self.check, self.output('QF_NATIVE_6'), v6, 'QF_NATIVE_6', True)
        refused(self, 'native_firewall_unlisted_ip', self.check, self.output(), self.rules(ips=('1.2.3.4', '8.8.4.4', '9.9.9.9')))
        wide = self.rules().replace(b'1.2.3.4/32', b'1.2.3.4/31')
        with self.assertRaises(ValueError):
            self.check(self.output(), wide)
        self.s.limits = limits(allowed_binance_ips=('1.2.3.4', '1.2.3.5'))
        refused(self, 'native_firewall_unlisted_ip', self.check, self.output(),
                self.rules(ips=('1.2.3.5',)).replace(b'1.2.3.5/32', b'1.2.3.4/31'))

    def test_the_accepts_must_cover_exactly_the_frozen_set(self):
        refused(self, 'native_firewall_ip_set_mismatch', self.check, self.output(), self.rules(ips=('1.2.3.4',)))
        refused(self, 'native_firewall_ip_set_mismatch', self.check, self.output(), self.rules(ips=()))
        self.assertIsNone(self.check(self.output(), self.rules(ips=('1.2.3.4', '8.8.4.4', '1.2.3.4'))))


    def test_each_accept_field_is_checked_on_its_own(self):
        good = '-A QF_NATIVE_4 -d 1.2.3.4/32 -p tcp -m tcp --dport 443 -j ACCEPT'
        for line in (good.replace(' -d ', ' -s '), good.replace('-m tcp', '-m udp'), good.replace('-p tcp', '-p udp')):
            rules = self.rules(ips=('8.8.4.4',)).replace(b'-N QF_NATIVE_4\n', ('-N QF_NATIVE_4\n' + line + '\n').encode())
            with self.subTest(line=line):
                refused(self, 'native_firewall_narrow_https_rule_required', self.check, self.output(), rules)
        with self.assertRaises(ValueError) as caught:
            self.check(self.output(), self.rules().replace(b'1.2.3.4/32', b'1.2.3.5/31'))
        self.assertIs(type(caught.exception), ValueError)

class ProtectedFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()
        self.file = self.dir / 'f.json'
        self.file.write_bytes(b'x' * 10)
        os.chmod(self.file, 0o644)

    def test_a_protected_path_is_physical_root_owned_and_not_writable_by_others(self):
        self.assertEqual(n._physical('/usr', directory=True), Path('/usr'))
        self.assertEqual(n._physical('/usr'), Path('/usr'))
        if Path('/usr/bin/env').resolve() == Path('/usr/bin/env'):
            self.assertEqual(n._physical('/usr/bin/env', directory=False), Path('/usr/bin/env'))
            self.assertEqual(n._physical('/usr/bin/env'), Path('/usr/bin/env'))
            refused(self, 'native_protected_path_required', n._physical, '/usr/bin/env', directory=True)
        refused(self, 'native_protected_path_required', n._physical, '/usr', directory=False)
        if os.getuid() != 0:
            refused(self, 'native_protected_path_required', n._physical, self.file)
            refused(self, 'native_protected_path_required', n._physical, self.dir)
        os.symlink(self.file, self.dir / 'link')
        refused(self, 'native_physical_path_required', n._physical, self.dir / 'link')
        refused(self, 'native_physical_path_required', n._physical, '/usr/../usr')
        with self.assertRaises(FileNotFoundError):
            n._physical(self.dir / 'missing')

    def test_a_read_is_owned_bounded_and_unchanged(self):
        me = os.getuid()
        self.assertEqual(n._read(self.file, owner=me), b'x' * 10)
        self.assertEqual(n._read(self.file, 10, owner=me), b'x' * 10)
        refused(self, 'native_read_changed_or_large', n._read, self.file, 9, owner=me)
        refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me + 1)
        os.chmod(self.file, 0o664)
        refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me)
        os.chmod(self.file, 0o646)
        refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me)
        os.chmod(self.file, 0o600)
        self.assertEqual(n._read(self.file, owner=me), b'x' * 10)
        os.symlink(self.file, self.dir / 'link')
        refused(self, 'native_read_physical_required', n._read, self.dir / 'link', owner=me)
        with self.assertRaises(OSError):
            n._read(self.dir, owner=me)

    def test_a_protected_path_refuses_group_or_world_write(self):
        real = Path.lstat
        def as_root(mode):
            def lstat(path):
                st = real(path)
                return os.stat_result((mode,) + tuple(st)[1:4] + (0,) + tuple(st)[5:])
            return lstat
        for mode in (0o100644, 0o100444, 0o040755):
            with self.subTest(mode=oct(mode)), patch.object(Path, 'lstat', as_root(mode)):
                self.assertEqual(n._physical(self.file), self.file)
        for mode in (0o100664, 0o100646, 0o100666, 0o040775, 0o040757):
            with self.subTest(mode=oct(mode)), patch.object(Path, 'lstat', as_root(mode)):
                refused(self, 'native_protected_path_required', n._physical, self.file)
        for mode in (0o010644, 0o120644, 0o140644):
            with self.subTest(mode=oct(mode)), patch.object(Path, 'lstat', as_root(mode)):
                refused(self, 'native_protected_path_required', n._physical, self.file)

    def test_a_read_refuses_a_path_replaced_while_read(self):
        me = os.getuid()
        other = self.dir / 'other.json'
        other.write_bytes(b'x' * 10)
        os.chmod(other, 0o644)
        real = os.fstat
        def swapped(fd):
            os.replace(other, self.file)
            return real(fd)
        with patch.object(n.os, 'fstat', side_effect=swapped):
            refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me)

    def test_a_read_checks_the_path_again_after_reading(self):
        me = os.getuid()
        real = Path.stat
        calls = []
        def later_moved(path, **kwargs):
            st = real(path, **kwargs)
            calls.append(path)
            if len(calls) == 1:
                return st
            values = list(st)
            values[1] += 1
            return os.stat_result(values)
        with patch.object(Path, 'stat', later_moved):
            refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me)
        self.assertEqual(len(calls), 2)

    def test_a_read_refuses_a_file_that_changes_while_read(self):
        me = os.getuid()
        real = os.fstat
        def grown(fd):
            with open(self.file, 'ab') as handle:
                handle.write(b'y')
            return real(fd)
        with patch.object(n.os, 'fstat', side_effect=grown):
            refused(self, 'native_read_changed_or_large', n._read, self.file, owner=me)


class WakeHint(unittest.TestCase):
    def event(self, name, mask=n._IN_MOVED_TO, pad=0):
        raw = name.encode() + b'\0' * pad if name else b''
        return n._INOTIFY_EVENT.pack(1, mask, 0, len(raw)) + raw

    def test_only_a_rename_onto_the_request_file_wakes(self):
        self.assertTrue(n._request_replaced(self.event('account_request.json', pad=4)))
        self.assertTrue(n._request_replaced(self.event('account_request.json')))
        self.assertTrue(n._request_replaced(self.event('account_request.json', mask=n._IN_MOVED_TO | 0x40000000, pad=12)))
        for events in (self.event('account_request.json', mask=0x100), self.event('account_request.json.tmp', pad=2),
                       self.event('request.json', pad=8), self.event(''), b'', self.event('account_request.json')[:-1],
                       self.event('account_request.json')[:15]):
            with self.subTest(events=events[:40]):
                self.assertFalse(n._request_replaced(events))

    def test_every_event_in_the_buffer_is_read(self):
        many = self.event('other', pad=3) + self.event('account_request.json', mask=0x100, pad=4) + self.event('account_request.json', pad=4)
        self.assertTrue(n._request_replaced(many))
        self.assertFalse(n._request_replaced(self.event('other', pad=3) + self.event('x', pad=7)))
        self.assertTrue(n._request_replaced(self.event('account_request.json', pad=4) + b'\x00' * 3))
        self.assertTrue(n._request_replaced(self.event('other', pad=3) + self.event('account_request.json', pad=4)))

    def test_the_name_ends_at_its_first_null(self):
        raw = b'account_request.json\0\x01\x02\0'
        self.assertTrue(n._request_replaced(n._INOTIFY_EVENT.pack(1, n._IN_MOVED_TO, 0, len(raw)) + raw))


class FirewallRead(unittest.TestCase):
    def setUp(self):
        self.s = n.NativeSupervisor.__new__(n.NativeSupervisor)
        self.s.limits = limits()
        self.calls, self.codes = [], {}
        accept = '-A QF_NATIVE_4 -d %s/32 -p tcp -m tcp --dport 443 -j ACCEPT'
        self.texts = {('/usr/sbin/iptables', 'OUTPUT'): '-P OUTPUT DROP\n-A OUTPUT -m owner --uid-owner 65532 -j QF_NATIVE_4\n',
                      ('/usr/sbin/iptables', 'QF_NATIVE_4'): '\n'.join(['-N QF_NATIVE_4', accept % '1.2.3.4', accept % '8.8.4.4',
                                                                       '-A QF_NATIVE_4 -j REJECT']),
                      ('/usr/sbin/ip6tables', 'OUTPUT'): '-P OUTPUT DROP\n-A OUTPUT -m owner --uid-owner 65532 -j QF_NATIVE_6\n',
                      ('/usr/sbin/ip6tables', 'QF_NATIVE_6'): '-N QF_NATIVE_6\n-A QF_NATIVE_6 -j REJECT\n'}

        def command(argv):
            self.calls.append(argv)
            key = (argv[0], argv[-1])
            return subprocess.CompletedProcess(argv, self.codes.get(key, 0), self.texts[key].encode(), b'')
        self.s._command = command

    def test_both_families_are_read_and_checked_in_order(self):
        seen = []
        real = self.s._firewall_family
        with patch.object(self.s, '_firewall_family', side_effect=lambda *a: (seen.append(a[:2]), real(*a))[1]):
            self.s._firewall()
        self.assertEqual(self.calls, [['/usr/sbin/iptables', '-w', '3', '-S', 'OUTPUT'],
                                      ['/usr/sbin/iptables', '-w', '3', '-S', 'QF_NATIVE_4'],
                                      ['/usr/sbin/ip6tables', '-w', '3', '-S', 'OUTPUT'],
                                      ['/usr/sbin/ip6tables', '-w', '3', '-S', 'QF_NATIVE_6']])
        self.assertEqual(seen, [('QF_NATIVE_4', False), ('QF_NATIVE_6', True)])

    def test_a_failed_read_stops_the_check(self):
        for key in self.texts:
            with self.subTest(key=key):
                self.codes, self.calls[:] = {key: 1}, []
                refused(self, 'native_firewall_read_failed', self.s._firewall)
                self.assertEqual(len(self.calls), 2 if key[0].endswith('/iptables') else 4)

    def test_an_open_ipv6_family_is_refused_after_ipv4_passes(self):
        self.texts[('/usr/sbin/ip6tables', 'QF_NATIVE_6')] = (
            '-N QF_NATIVE_6\n-A QF_NATIVE_6 -d 1.2.3.4/32 -p tcp -m tcp --dport 443 -j ACCEPT\n-A QF_NATIVE_6 -j REJECT\n')
        refused(self, 'native_firewall_narrow_https_rule_required', self.s._firewall)


class StateQuota(unittest.TestCase):
    STATE = Path('/var/lib/qf-native/state')

    def check(self, *, mounted=True, blocks=32768, frsize=4096, mountinfo=None):
        rows = mountinfo if mountinfo is not None else [
            '22 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw',
            '41 22 7:3 / %s rw,nosuid,nodev - ext4 /dev/loop3 rw' % self.STATE]
        s = n.NativeSupervisor.__new__(n.NativeSupervisor)
        s.limits = limits()
        with (patch.object(n.os, 'statvfs', return_value=SimpleNamespace(f_blocks=blocks, f_frsize=frsize)) as statvfs,
              patch.object(n.os.path, 'ismount', return_value=mounted) as ismount,
              patch.object(Path, 'read_text', lambda path: '\n'.join(rows) + '\n'
                           if str(path) == '/proc/self/mountinfo' else self.fail(path))):
            s._quota(self.STATE)
        statvfs.assert_called_once_with(self.STATE)
        ismount.assert_called_once_with(self.STATE)

    def test_a_bounded_ext4_or_xfs_mount_passes(self):
        self.check()
        self.check(mountinfo=['41 22 7:3 / %s rw - xfs /dev/loop3 rw' % self.STATE,
                              '42 22 7:4 / %s/other rw - tmpfs tmpfs rw' % self.STATE])

    def test_the_state_must_be_its_own_mount_within_the_byte_bound(self):
        for kwargs in (dict(mounted=False), dict(blocks=32769), dict(blocks=1, frsize=128 * MIB + 1)):
            with self.subTest(**kwargs):
                refused(self, 'native_persistent_state_hard_bound_required', self.check, **kwargs)

    def test_the_state_mount_must_be_one_ext4_or_xfs_filesystem(self):
        line = '41 22 7:3 / %s rw - %s /dev/loop3 rw'
        for rows in ([line % (self.STATE, 'tmpfs')], [line % (self.STATE, 'ext3')], [line % (self.STATE.parent, 'ext4')],
                     [line % (self.STATE, 'ext4'), line % (self.STATE, 'ext4')],
                     [line % (self.STATE, 'ext4'), line % (self.STATE, 'xfs')]):
            with self.subTest(rows=rows):
                refused(self, 'native_persistent_ext4_xfs_required', self.check, mountinfo=rows)


if __name__ == '__main__':
    unittest.main()
