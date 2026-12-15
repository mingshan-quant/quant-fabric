"""Native supervisor read-only checks: the per-UID firewall rules for both address families and the hard bound
on the persistent state mount."""
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

UID = 65532
V4, V6 = 'QF_NATIVE_4', 'QF_NATIVE_6'
IPS = ('1.2.3.4', '5.6.7.8')


def supervisor(**limits):
    values = dict(uid=UID, ipv4_chain=V4, ipv6_chain=V6, allowed_binance_ips=IPS, state_bytes=128 * 1024 ** 2)
    values.update(limits)
    s = SimpleNamespace(limits=SimpleNamespace(**values))
    s._firewall_family = lambda *args: N.NativeSupervisor._firewall_family(s, *args)
    return s


def output(chain, *extra, uid=UID, policy='-P OUTPUT DROP'):
    return '\n'.join((policy, '-A OUTPUT -m owner --uid-owner %s -j %s' % (uid, chain)) + extra) + '\n'


def accept(chain, network, **change):
    row = dict(d=network, p='tcp', m='tcp', dport='443', j='ACCEPT')
    row.update(change)
    return '-A %s -d %s -p %s -m %s --dport %s -j %s' % (chain, row['d'], row['p'], row['m'], row['dport'], row['j'])


def rules(chain, *lines, final=None):
    return '\n'.join(('-N ' + chain,) + lines + ((final or '-A %s -j REJECT' % chain),)) + '\n'


V4_RULES = rules(V4, accept(V4, '5.6.7.8/32'), accept(V4, '1.2.3.4/32'))


class Family(unittest.TestCase):
    def check(self, out, chain_rules, v6=False, **limits):
        N.NativeSupervisor._firewall_family(supervisor(**limits), V6 if v6 else V4, v6,
                                            out.encode(), chain_rules.encode())

    def refused(self, reason, out, chain_rules, v6=False, **limits):
        with self.assertRaises(ContractError) as caught:
            self.check(out, chain_rules, v6, **limits)
        self.assertEqual(str(caught.exception), reason)

    def test_exact_rules_pass_for_both_families(self):
        self.check(output(V4, '-A OUTPUT -j ACCEPT', policy='-P OUTPUT ACCEPT'), V4_RULES)
        self.check('\n' + output(V4) + '\n  \n', '\n' + V4_RULES + '\n\n')
        self.check(output(V4), rules(V4, accept(V4, '1.2.3.4/32'), accept(V4, '5.6.7.8/32'),
                                     final='-A %s -j REJECT --reject-with icmp-port-unreachable' % V4))
        self.check(output(V6), rules(V6), v6=True)
        self.check(output(V6), rules(V6, final='-A %s -j REJECT --reject-with icmp6-port-unreachable' % V6), v6=True)

    def test_the_uid_jump_must_follow_the_policy_line_directly(self):
        reason = 'native_firewall_uid_first_jump_required'
        jump = '-A OUTPUT -m owner --uid-owner %s -j %s' % (UID, V4)
        for out in ('-P OUTPUT DROP\n', jump + '\n', '-P OUTPUT DROP\n-A OUTPUT -j ACCEPT\n' + jump + '\n',
                    jump + '\n-P OUTPUT DROP\n', output(V4, uid=UID + 1), output(V6), output(V4, policy='-P INPUT DROP'),
                    output(V4).replace('-j ' + V4, '-j %s -m comment' % V4), ''):
            with self.subTest(out=out):
                self.refused(reason, out, V4_RULES)

    def test_the_chain_must_be_declared_first(self):
        for chain_rules in ('', V4_RULES.replace('-N ' + V4, '-N OTHER'), V4_RULES.replace('-N ' + V4 + '\n', ''),
                            '-A %s -j REJECT\n-N %s\n' % (V4, V4)):
            with self.subTest(rules=chain_rules):
                self.refused('native_firewall_chain_shape', output(V4), chain_rules)

    def test_the_chain_must_end_in_the_family_reject(self):
        reason = 'native_firewall_final_reject_required'
        self.refused(reason, output(V4), '-N %s\n' % V4)
        for final in ('-A %s -j ACCEPT' % V4, '-A %s -j DROP' % V4,
                      '-A %s -j REJECT --reject-with icmp6-port-unreachable' % V4,
                      '-A %s -j REJECT --reject-with tcp-reset' % V4, '-A OTHER -j REJECT'):
            with self.subTest(final=final):
                self.refused(reason, output(V4), rules(V4, accept(V4, '1.2.3.4/32'), final=final))
        self.refused(reason, output(V6), rules(V6, final='-A %s -j REJECT --reject-with icmp-port-unreachable' % V6),
                     v6=True)
        self.refused(reason, output(V4), rules(V4, '-A %s -j REJECT' % V4, accept(V4, '1.2.3.4/32'),
                                               accept(V4, '5.6.7.8/32'), final=accept(V4, '1.2.3.4/32')))

    def test_only_narrow_https_accepts_are_allowed_and_never_for_ipv6(self):
        reason = 'native_firewall_narrow_https_rule_required'
        self.refused(reason, output(V6), rules(V6, accept(V6, '1.2.3.4/32')), v6=True)
        for line in (accept(V4, '1.2.3.4/32', dport='80'), accept(V4, '1.2.3.4/32', p='udp'),
                     accept(V4, '1.2.3.4/32', m='udp'), accept(V4, '1.2.3.4/32', j='RETURN'),
                     accept(V4, '1.2.3.4/32').replace(' -d ', ' -s '), accept('OTHER', '1.2.3.4/32'),
                     accept(V4, '1.2.3.4/32') + ' -m comment', '-A %s -j REJECT' % V4):
            with self.subTest(line=line):
                self.refused(reason, output(V4), rules(V4, line, accept(V4, '5.6.7.8/32')))

    def test_each_accept_is_one_listed_address(self):
        for network in ('9.9.9.9/32', '5.6.7.8/31', '1.2.3.0/24'):
            with self.subTest(network=network):
                self.refused('native_firewall_unlisted_ip', output(V4),
                             rules(V4, accept(V4, network), accept(V4, '1.2.3.4/32')),
                             allowed_binance_ips=IPS + ('1.2.3.0',))
        with self.assertRaises(ValueError) as caught:
            self.check(output(V4), rules(V4, accept(V4, '1.2.3.5/31'), accept(V4, '5.6.7.8/32')))
        self.assertIs(type(caught.exception), ValueError)

    def test_the_accepts_must_cover_exactly_the_listed_addresses(self):
        reason = 'native_firewall_ip_set_mismatch'
        for chain_rules in (rules(V4), rules(V4, accept(V4, '1.2.3.4/32')),
                            rules(V4, accept(V4, '1.2.3.4/32'), accept(V4, '1.2.3.4/32'))):
            with self.subTest(rules=chain_rules):
                self.refused(reason, output(V4), chain_rules)
        self.check(output(V4), rules(V4, accept(V4, '1.2.3.4/32'), accept(V4, '1.2.3.4/32'),
                                     accept(V4, '5.6.7.8/32')))


class Firewall(unittest.TestCase):
    def setUp(self):
        self.s = supervisor()
        self.calls = []
        self.codes = {}
        self.texts = {('/usr/sbin/iptables', 'OUTPUT'): output(V4), ('/usr/sbin/iptables', V4): V4_RULES,
                      ('/usr/sbin/ip6tables', 'OUTPUT'): output(V6), ('/usr/sbin/ip6tables', V6): rules(V6)}

        def command(argv):
            self.calls.append(argv)
            key = (argv[0], argv[-1])
            return subprocess.CompletedProcess(argv, self.codes.get(key, 0), self.texts[key].encode(), b'')
        self.s._command = command

    def test_both_families_are_read_and_checked_in_order(self):
        seen = []
        real = self.s._firewall_family
        self.s._firewall_family = lambda *args: (seen.append(args[:2]), real(*args))
        N.NativeSupervisor._firewall(self.s)
        self.assertEqual(self.calls, [['/usr/sbin/iptables', '-w', '3', '-S', 'OUTPUT'],
                                      ['/usr/sbin/iptables', '-w', '3', '-S', V4],
                                      ['/usr/sbin/ip6tables', '-w', '3', '-S', 'OUTPUT'],
                                      ['/usr/sbin/ip6tables', '-w', '3', '-S', V6]])
        self.assertEqual(seen, [(V4, False), (V6, True)])

    def test_a_failed_read_stops_the_check(self):
        for key in self.texts:
            with self.subTest(key=key):
                self.codes = {key: 1}
                self.calls.clear()
                with self.assertRaises(ContractError) as caught:
                    N.NativeSupervisor._firewall(self.s)
                self.assertEqual(str(caught.exception), 'native_firewall_read_failed')
                self.assertEqual(len(self.calls), 2 if key[0].endswith('/iptables') else 4)

    def test_an_open_ipv6_family_is_refused_after_ipv4_passes(self):
        self.texts[('/usr/sbin/ip6tables', V6)] = rules(V6, accept(V6, '1.2.3.4/32'))
        with self.assertRaises(ContractError) as caught:
            N.NativeSupervisor._firewall(self.s)
        self.assertEqual(str(caught.exception), 'native_firewall_narrow_https_rule_required')


class Quota(unittest.TestCase):
    STATE = Path('/var/lib/qf-native/state')

    def check(self, *, mounted=True, blocks=32768, frsize=4096, mountinfo=None):
        rows = mountinfo if mountinfo is not None else [
            '22 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw',
            '41 22 7:3 / %s rw,nosuid,nodev - ext4 /dev/loop3 rw' % self.STATE]
        fs = SimpleNamespace(f_blocks=blocks, f_frsize=frsize)
        with (patch.object(N.os, 'statvfs', return_value=fs) as statvfs,
              patch.object(N.os.path, 'ismount', return_value=mounted) as ismount,
              patch.object(Path, 'read_text', lambda path: '\n'.join(rows) + '\n'
                           if str(path) == '/proc/self/mountinfo' else self.fail(path))):
            N.NativeSupervisor._quota(supervisor(), self.STATE)
        statvfs.assert_called_once_with(self.STATE)
        ismount.assert_called_once_with(self.STATE)

    def refused(self, reason, **kwargs):
        with self.assertRaises(ContractError) as caught:
            self.check(**kwargs)
        self.assertEqual(str(caught.exception), reason)

    def test_a_bounded_ext4_or_xfs_mount_passes(self):
        self.check()
        self.check(blocks=128 * 256, frsize=4096)
        self.check(mountinfo=['41 22 7:3 / %s rw - xfs /dev/loop3 rw' % self.STATE,
                              '42 22 7:4 / %s/other rw - tmpfs tmpfs rw' % self.STATE])

    def test_the_state_must_be_its_own_mount_within_the_byte_bound(self):
        reason = 'native_persistent_state_hard_bound_required'
        self.refused(reason, mounted=False)
        self.refused(reason, blocks=32769)
        self.refused(reason, blocks=1, frsize=128 * 1024 ** 2 + 1)

    def test_the_state_mount_must_be_one_ext4_or_xfs_filesystem(self):
        reason = 'native_persistent_ext4_xfs_required'
        line = '41 22 7:3 / %s rw - %s /dev/loop3 rw'
        for rows in ([line % (self.STATE, 'tmpfs')], [line % (self.STATE, 'ext3')],
                     [line % (self.STATE.parent, 'ext4')],
                     [line % (self.STATE, 'ext4'), line % (self.STATE, 'ext4')],
                     [line % (self.STATE, 'ext4'), line % (self.STATE, 'xfs')]):
            with self.subTest(rows=rows):
                self.refused(reason, mountinfo=rows)


if __name__ == '__main__':
    unittest.main()
