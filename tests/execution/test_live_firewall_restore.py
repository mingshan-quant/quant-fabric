"""Rebuilding the strategy UID's egress chains on a live quiet start.

When the original (non-market) firewall policy is unreadable at a live quiet
start, native_recovery_v1.restore_firewall rebuilds only a family whose chain
is wholly absent, journals every command, and accepts the result only after
the supervisor's strict reader passes. Only the market variant had tests.
A simulated iptables table; no real firewall, network or order.
"""
from pathlib import Path
from types import SimpleNamespace as NS
import json
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from producer.contract_v1 import ContractError
from executor import freqtrade_native_supervisor as N, native_recovery_v1 as R

V4, V6, UID, IPS = 'QF_LIVE4', 'QF_LIVE6', 65532, ('8.8.8.8', '9.9.9.9')


class Kernel:
    """Minimal iptables -S/-N/-A/-I for two families, as the kernel prints rules."""

    def __init__(self):
        self.output = {'4': [], '6': []}
        self.chains = {'4': None, '6': None}
        self.writes = []
        self.read_error = {}
        self.fail = None

    def __call__(self, argv, *, timeout=30, input_data=None):
        family = '6' if Path(argv[0]).name.startswith('ip6') else '4'
        assert argv[1:3] == ['-w', '3'] and input_data is None
        op, args = argv[3], argv[4:]
        if op == '-S':
            if args == ['OUTPUT']:
                rows = ['-P OUTPUT ACCEPT'] + self.output[family]
                return NS(returncode=0, stdout=('\n'.join(rows) + '\n').encode(), stderr=b'')
            if family in self.read_error:
                return NS(returncode=self.read_error[family][0], stdout=b'',
                          stderr=self.read_error[family][1])
            rows = self.chains[family]
            if rows is None:
                return NS(returncode=1, stdout=b'',
                          stderr=b'iptables: No chain/target/match by that name.\n')
            return NS(returncode=0, stdout=('\n'.join(rows) + '\n').encode(), stderr=b'')
        self.writes.append(argv)
        if self.fail is not None and len(self.writes) == self.fail[0]:
            if self.fail[1] == 'timeout':
                raise subprocess.TimeoutExpired(argv, 30)
            return NS(returncode=1, stdout=b'', stderr=b'refused')
        if op == '-N':
            assert self.chains[family] is None
            self.chains[family] = ['-N ' + args[0]]
        elif op == '-A':
            self.chains[family].append('-A ' + shlex.join(args))
        elif op == '-I' and args[0] == 'OUTPUT':
            self.output[family].insert(0, '-A OUTPUT ' + shlex.join(args[2:]))
        elif op == '-I':
            chain, rest = args[0], args[2:]
            rest = rest[:4] + ['-m', 'tcp'] + rest[4:]
            self.chains[family].insert(1, '-A ' + chain + ' ' + shlex.join(rest))
        return NS(returncode=0, stdout=b'', stderr=b'')

    def install(self, family):
        chain = V4 if family == '4' else V6
        self.chains[family] = ['-N ' + chain] + (
            [f'-A {chain} -d {ip}/32 -p tcp -m tcp --dport 443 -j ACCEPT' for ip in IPS]
            if family == '4' else []) + [f'-A {chain} -j REJECT']
        self.output[family] = [f'-A OUTPUT -m owner --uid-owner {UID} -j {chain}']


class RestoreFirewall(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.kernel = Kernel()
        limits = NS(ipv4_chain=V4, ipv6_chain=V6, uid=UID, allowed_binance_ips=IPS)
        self.supervisor = N.NativeSupervisor(None, limits)
        self.supervisor._command = self.kernel
        for mock in (patch.object(R, '_command', self.kernel),
                     patch.object(R.os, 'readlink', return_value='host-net')):
            mock.start()
            self.addCleanup(mock.stop)

    def restore(self):
        return R.restore_firewall(self.supervisor, self.work)

    def journal(self):
        return sorted(p.name for p in self.work.iterdir())

    def test_absent_families_are_rebuilt_and_read_back(self):
        self.assertEqual(self.restore(), {'state': 'ORIGINAL_UID_POLICY_RESTORED_AND_READ_VERIFIED'})
        self.assertEqual([w[0] for w in self.kernel.writes], ['/usr/sbin/iptables'] * 5 + ['/usr/sbin/ip6tables'] * 3)
        self.assertEqual(self.kernel.writes[-1], ['/usr/sbin/ip6tables', '-w', '3', '-I', 'OUTPUT', '1',
                                                  '-m', 'owner', '--uid-owner', str(UID), '-j', V6])
        self.assertFalse(any('ACCEPT' in w for w in self.kernel.writes if w[0].endswith('ip6tables')))
        self.assertEqual({w[w.index('-d') + 1] for w in self.kernel.writes if '-d' in w},
                         {ip + '/32' for ip in IPS})
        self.supervisor._firewall()
        self.assertEqual(len(self.journal()), 16)
        intent = json.loads((self.work / 'firewall-0-0.intent.json').read_text())
        self.assertEqual(intent['argv'], ['/usr/sbin/iptables', '-w', '3', '-N', V4])

    def test_existing_policy_is_verified_without_writes(self):
        self.kernel.install('4')
        self.kernel.install('6')
        self.assertEqual(self.restore(), {'state': 'EXISTING_ORIGINAL_POLICY_VERIFIED'})
        self.assertEqual(self.kernel.writes, [])
        self.assertEqual(self.journal(), [])

    def test_only_the_absent_family_is_written(self):
        self.kernel.install('4')
        self.restore()
        self.assertTrue(self.kernel.writes)
        self.assertTrue(all(w[0] == '/usr/sbin/ip6tables' for w in self.kernel.writes))

    def test_an_existing_changed_family_is_never_rewritten(self):
        self.kernel.install('4')
        self.kernel.chains['4'].pop(1)
        with self.assertRaisesRegex(ContractError, 'ip_set_mismatch'):
            self.restore()
        self.assertTrue(all(w[0] == '/usr/sbin/ip6tables' for w in self.kernel.writes))
        self.assertEqual(len(self.kernel.chains['4']), 3)

    def test_absent_chain_already_referenced_by_output_is_not_authoritative(self):
        self.kernel.output['4'] = [f'-A OUTPUT -m owner --uid-owner {UID} -j {V4}']
        with self.assertRaisesRegex(ContractError, 'firewall_missing_not_authoritative'):
            self.restore()
        self.assertEqual(self.kernel.writes, [])

    def test_unreadable_chain_is_not_taken_as_absent(self):
        for code, error in ((4, b'iptables: Permission denied (you must be root)\n'),
                            (1, b'iptables: Resource temporarily unavailable.\n'),
                            (2, b'iptables: No chain/target/match by that name.\n')):
            with self.subTest(code=code, error=error):
                self.kernel.read_error['4'] = (code, error)
                with self.assertRaisesRegex(ContractError, 'firewall_missing_not_authoritative'):
                    self.restore()
                self.assertEqual(self.kernel.writes, [])

    def test_failed_write_stops_and_is_journaled(self):
        self.kernel.fail = (2, 'refused')
        with self.assertRaisesRegex(ContractError, 'command_failed_inspect_only'):
            self.restore()
        self.assertEqual(len(self.kernel.writes), 2)
        result = json.loads((self.work / 'firewall-0-1.result.json').read_text())
        self.assertEqual(result['returncode'], 1)
        self.assertFalse((self.work / 'firewall-0-2.intent.json').exists())

    def test_unanswered_write_is_journaled_unknown(self):
        self.kernel.fail = (1, 'timeout')
        with self.assertRaises(subprocess.TimeoutExpired):
            self.restore()
        self.assertEqual(json.loads((self.work / 'firewall-0-0.unknown.json').read_text()),
                         {'state': 'UNKNOWN_INSPECT_ONLY'})
        self.assertEqual(len(self.kernel.writes), 1)

    def test_rebuild_is_accepted_only_after_the_strict_read_back(self):
        original = self.kernel.__call__
        def drop_output_jump(argv, **kw):
            if argv[3:5] == ['-I', 'OUTPUT']:
                self.kernel.writes.append(argv)
                return NS(returncode=0, stdout=b'', stderr=b'')
            return original(argv, **kw)
        self.supervisor._command = drop_output_jump
        with patch.object(R, '_command', drop_output_jump):
            with self.assertRaisesRegex(ContractError, 'uid_first_jump_required'):
                self.restore()

    def test_unreadable_output_chain_stops_before_writes(self):
        original = self.kernel.__call__
        def output_unknown(argv, **kw):
            if argv[3:] == ['-S', 'OUTPUT']:
                return NS(returncode=4, stdout=b'', stderr=b'locked')
            return original(argv, **kw)
        self.supervisor._command = output_unknown
        with patch.object(R, '_command', output_unknown):
            with self.assertRaisesRegex(ContractError, 'firewall_output_unknown'):
                self.restore()
        self.assertEqual(self.kernel.writes, [])

    def test_rebuild_refused_outside_host_network_namespace(self):
        with patch.object(R.os, 'readlink', side_effect=['container-net', 'host-net']):
            with self.assertRaisesRegex(ContractError, 'host_network_namespace_required'):
                self.restore()
        self.assertEqual(self.kernel.writes, [])


if __name__ == '__main__':
    unittest.main()
