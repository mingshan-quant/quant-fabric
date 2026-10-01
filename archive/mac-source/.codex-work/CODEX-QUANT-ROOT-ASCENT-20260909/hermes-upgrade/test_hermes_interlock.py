from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import hermes_interlock as gate


class InterlockTests(unittest.TestCase):
    def fixture(self, root):
        run=root/'run';run.mkdir()
        def command(*args,**kwargs):
            if args[:2]==('busctl','call'):
                return 'o "/unit"'
            if args[:2]==('busctl','get-property'):
                return ('a(sbbsi) 1 "ConditionPathExists" false true "'+str(run/'start.blocked')+'" 0'
                        if gate.DROPIN.exists() else 'a(sbbsi) 0')
            if args[:2]==('systemctl','show'):
                key=args[4]
                return {'DropInPaths':'/original.conf'+(' '+str(gate.DROPIN) if gate.DROPIN.exists() else ''),
                        'FragmentPath':'/etc/systemd/system/'+gate.UNIT,
                        'UnitFileState':'enabled','LoadState':'loaded','MainPID':'0','ConditionResult':'no'}[key]
            return ''
        return gate.Interlock(run,command)

    def test_gate_restores_exact_absence_and_does_not_mask(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td)
            with patch.object(gate,'DROPIN',root/'runtime/unit.d/gate.conf'),patch.object(gate,'WATCHDOG_LOCK',root/'watchdog.lock'),patch.object(gate.Interlock,'prove_watchdog_contract',lambda _:None):
                lock=self.fixture(root);lock.install();lock.refresh()
                self.assertTrue(lock.prove_blocked_start()['actual_production_unit_start_skipped'])
                lock.allow_start();self.assertFalse(lock.marker.exists())
                lock.block_start();self.assertTrue(lock.marker.exists())
                lock.restore_runtime_gate();lock.release_watchdog()
                self.assertFalse(gate.DROPIN.exists());self.assertFalse(gate.DROPIN.parent.exists())
                self.assertFalse(gate.WATCHDOG_LOCK.exists());self.assertFalse(lock.owned)

    def test_foreign_gate_mutation_is_not_removed(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td)
            with patch.object(gate,'DROPIN',root/'runtime/unit.d/gate.conf'),patch.object(gate,'WATCHDOG_LOCK',root/'watchdog.lock'),patch.object(gate.Interlock,'prove_watchdog_contract',lambda _:None):
                lock=self.fixture(root);lock.install()
                gate.DROPIN.write_bytes(b'foreign-fixture')
                with self.assertRaises(AssertionError):lock.restore_runtime_gate()
                self.assertEqual(gate.DROPIN.read_bytes(),b'foreign-fixture')

    def test_preexisting_watchdog_lock_is_not_replaced(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as td:
            root=Path(td)
            with patch.object(gate,'DROPIN',root/'runtime/unit.d/gate.conf'),patch.object(gate,'WATCHDOG_LOCK',root/'watchdog.lock'):
                gate.WATCHDOG_LOCK.write_bytes(b'existing-fixture')
                lock=self.fixture(root)
                with self.assertRaises(AssertionError):lock.install()
                self.assertEqual(gate.WATCHDOG_LOCK.read_bytes(),b'existing-fixture')
                self.assertFalse(gate.DROPIN.exists())


if __name__=='__main__':unittest.main()
