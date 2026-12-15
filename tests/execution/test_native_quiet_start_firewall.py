"""Native supervisor _live_firewall_for_quiet_start: a working firewall is left alone; a broken one is restored once per
boot, under a protected history directory, with the market or ordinary recovery, and never over an unknown attempt."""
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import native_recovery_v1 as R
from producer.contract_v1 import ContractError

BOOT = '0123abcd-4567-89ab-cdef-0123456789ab'
BOOT_ID = '/proc/sys/kernel/random/boot_id'


class QuietStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / 'package'
        (self.base / 'control').mkdir(parents=True)
        self.history = self.base / 'control/native_boot_recovery'
        self.boot = BOOT + '\n'
        self.s = SimpleNamespace(limits=SimpleNamespace(name='limits'), _firewall=Mock(side_effect=ContractError('native_firewall_scope')))
        self.physical = []
        self.calls = []
        real_read = Path.read_text

        def read_text(path, *args, **kwargs):
            if str(path) == BOOT_ID:
                return self.boot
            return real_read(path, *args, **kwargs)

        self.market = Mock(return_value=False)
        for target, name, value in ((Path, 'read_text', read_text), (N, '_physical', self.fake_physical),
                                    (R, 'market_firewall', self.market),
                                    (R, 'restore_firewall', Mock(side_effect=lambda s, w: self.calls.append(('ordinary', s, w)))),
                                    (R, 'restore_market_firewall', Mock(side_effect=lambda s, w: self.calls.append(('market', s, w))))):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def fake_physical(self, path, **kwargs):
        self.physical.append((Path(path), kwargs))
        return Path(path)

    def quiet_start(self):
        return N.NativeSupervisor._live_firewall_for_quiet_start(self.s, self.base)

    def work(self):
        return self.history / ('live-firewall-' + BOOT)


class Working(QuietStart):
    def test_a_firewall_that_reads_correctly_is_left_alone(self):
        self.s._firewall = Mock(return_value=None)
        self.assertIsNone(self.quiet_start())
        self.s._firewall.assert_called_once_with()
        self.assertFalse(self.history.exists())
        self.assertEqual((self.calls, self.physical), ([], []))
        self.market.assert_not_called()

    def test_only_a_contract_refusal_starts_a_restore(self):
        for error in (OSError('read failed'), RuntimeError('other'), KeyError('x')):
            with self.subTest(error=type(error).__name__):
                self.s._firewall = Mock(side_effect=error)
                with self.assertRaises(type(error)):
                    self.quiet_start()
        self.assertFalse(self.history.exists())
        self.assertEqual(self.calls, [])


class Restore(QuietStart):
    def test_the_ordinary_restore_runs_in_a_new_private_boot_directory(self):
        self.assertIsNone(self.quiet_start())
        self.assertEqual(self.calls, [('ordinary', self.s, self.work())])
        self.market.assert_called_once_with(self.s.limits)
        self.assertEqual(self.physical, [(self.history, dict(directory=True))])
        for path in (self.history, self.work()):
            self.assertTrue(path.is_dir())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0)

    def test_an_ordinary_restore_never_reuses_an_earlier_attempt_of_this_boot(self):
        self.history.mkdir()
        self.work().mkdir()
        for make in (lambda p: None, lambda p: (p.rmdir(), p.write_text('x')),
                     lambda p: (p.unlink(), p.symlink_to(self.base / 'missing'))):
            with self.subTest():
                make(self.work())
                with self.assertRaises(ContractError) as caught:
                    self.quiet_start()
                self.assertEqual(str(caught.exception), 'native_live_firewall_recovery_unknown_inspect')
        self.assertEqual(self.calls, [])
        self.work().unlink()
        (self.history / ('live-firewall-' + 'f' * 8 + BOOT[8:])).mkdir()
        self.quiet_start()
        self.assertEqual(self.calls, [('ordinary', self.s, self.work())])

    def test_the_market_restore_may_resume_this_boot_and_checks_its_directory(self):
        self.market.return_value = True
        self.quiet_start()
        self.assertEqual(self.calls, [('market', self.s, self.work())])
        self.assertEqual(self.physical, [(self.history, dict(directory=True)), (self.work(), dict(directory=True))])
        self.quiet_start()
        self.assertEqual(self.calls, [('market', self.s, self.work())] * 2)
        self.assertEqual(stat.S_IMODE(self.work().stat().st_mode) & 0o077, 0)

    def test_the_boot_identity_must_be_a_lowercase_uuid(self):
        for boot in (BOOT.upper(), BOOT[:-1], BOOT + '0', 'not-a-boot', '', BOOT.replace('-', '')):
            with self.subTest(boot=boot):
                self.boot = boot + '\n'
                with self.assertRaises(ContractError) as caught:
                    self.quiet_start()
                self.assertEqual(str(caught.exception), 'native_live_firewall_boot_identity')
        self.assertFalse(self.history.exists())
        self.boot = '  ' + BOOT + '  \n'
        self.quiet_start()
        self.assertEqual(self.calls, [('ordinary', self.s, self.work())])

    def test_a_refused_history_directory_stops_before_any_restore(self):
        with patch.object(N, '_physical', side_effect=ContractError('native_protected_path_required')):
            with self.assertRaises(ContractError):
                self.quiet_start()
        self.assertEqual(self.calls, [])
        self.assertFalse(self.work().exists())


if __name__ == '__main__':
    unittest.main()
