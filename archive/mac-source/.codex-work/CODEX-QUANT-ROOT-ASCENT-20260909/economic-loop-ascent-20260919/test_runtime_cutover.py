"""Offline maintenance ownership/failure checks. No services or network."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        stubs = {'hermes_interlock': types.SimpleNamespace(Interlock=object),
                 'target_guard': types.SimpleNamespace(identity=lambda: None),
                 'transaction': types.SimpleNamespace(production_gate=lambda *a: None, atomic=lambda *a: None)}
        with patch.dict(sys.modules, stubs):
            spec = importlib.util.spec_from_file_location('cutover_fixture', HERE / 'runtime_cutover.py')
            self.m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.m)
        m = self.m
        m.HOME = self.root / 'home'; m.HOME.mkdir()
        m.RUN = self.root / 'run'; m.RUN.mkdir()
        m.TX = self.root / 'tx'
        m.OLD = self.root / 'old'; m.OLD.mkdir()
        m.NEW = self.root / 'new'; m.NEW.mkdir()
        m.LINK = self.root / 'current'; m.LINK.symlink_to(m.OLD)
        m.emit = Mock(); m.command = Mock(); m.service = Mock(return_value={'MainPID': '0'})

    def tearDown(self):
        self.temp.cleanup()

    def test_own_marker_and_idempotent_release(self):
        m = self.m
        m.own_marker('ESTOP', {'scope': 'fixture'})
        self.assertTrue((m.HOME / 'ESTOP').is_file())
        m.clear_markers(); m.clear_markers()
        self.assertFalse((m.HOME / 'ESTOP').exists())

    def test_foreign_marker_is_not_overwritten(self):
        m = self.m
        (m.HOME / 'ESTOP').write_text('foreign')
        with self.assertRaises(FileExistsError): m.own_marker('ESTOP', {})
        self.assertEqual((m.HOME / 'ESTOP').read_text(), 'foreign')

    def test_foreign_mutation_is_not_deleted(self):
        m = self.m; m.own_marker('ESTOP', {})
        (m.HOME / 'ESTOP').write_text('foreign')
        with self.assertRaises(AssertionError): m.clear_markers()
        self.assertEqual((m.HOME / 'ESTOP').read_text(), 'foreign')

    def test_no_state_rewind_after_release(self):
        m = self.m; m.released = True; m.transaction = Mock()
        m.recover(); m.transaction.assert_not_called(); m.command.assert_not_called()

    def test_prestart_failure_releases_only_owned_controls(self):
        m = self.m; m.own_marker('ESTOP', {})
        m.recover()
        self.assertEqual(m.phase, 'restored_original')
        self.assertFalse((m.HOME / 'ESTOP').exists())

    def test_unknown_pointer_refuses_restore(self):
        m = self.m; m.LINK.unlink(); m.LINK.symlink_to(self.root / 'foreign')
        m.transaction = Mock()
        with self.assertRaises(AssertionError): m.recover()
        m.transaction.assert_not_called()

    def test_switched_runtime_requires_transaction_receipt(self):
        m = self.m; m.LINK.unlink(); m.LINK.symlink_to(m.NEW)
        m.transaction = Mock()
        with self.assertRaises(AssertionError): m.recover()
        m.transaction.assert_not_called()

    def test_later_write_refusal_is_not_bypassed(self):
        m = self.m; m.LINK.unlink(); m.LINK.symlink_to(m.NEW); m.TX.mkdir()
        (m.TX / 'state.json').write_text(json.dumps({'phase':'CODE_SWITCHED_HELD_NOT_RELEASED'}))
        m.transaction = Mock(side_effect=AssertionError('Later writes: rollback forbidden'))
        with self.assertRaises(AssertionError): m.recover()
        m.transaction.assert_called_once_with('rollback')
        self.assertEqual(m.LINK.resolve(), m.NEW)

    def test_old_runtime_restarts_after_valid_prestart_rollback(self):
        m = self.m; m.stopped = True; m.wait_state = Mock()
        m.recover()
        m.command.assert_called_once_with('systemctl', 'start', m.UNIT, timeout=35)
        m.wait_state.assert_called_once_with('running', m.OLD_SHA)


if __name__ == '__main__':
    unittest.main()
