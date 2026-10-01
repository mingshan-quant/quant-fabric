import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('quiescent_deployment',Path(__file__).with_name('deploy_accepted.py'))
D=importlib.util.module_from_spec(spec);spec.loader.exec_module(D)


class Quiescence(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.state=self.root/'09_configs/research_settlement_receiver_state'
        self.state.mkdir(parents=True)
        self.patch=patch.object(D,'ROOT',self.root);self.patch.start();self.addCleanup(self.patch.stop)

    def test_no_detached_or_queued_work(self):
        with patch.object(D,'command',side_effect=['','']) as cmd:
            D.require_receiver_quiescence()
        self.assertIn('--state=active,activating,deactivating',cmd.call_args_list[0].args)
        self.assertIn('qf-settlement-*',cmd.call_args_list[0].args)

    def test_detached_recovery_wrapper_is_rejected(self):
        with patch.object(D,'command',return_value='qf-settlement-old-recovery-2.service loaded active running'):
            with self.assertRaisesRegex(ValueError,'unit_in_flight'):D.require_receiver_quiescence()

    def test_native_starting_and_stopping_are_rejected(self):
        for state in ('activating','deactivating'):
            with self.subTest(state=state),patch.object(D,'command',return_value='qf-native-review.service loaded '+state):
                with self.assertRaisesRegex(ValueError,'unit_in_flight'):D.require_receiver_quiescence()

    def test_queued_start_is_rejected_before_source_change(self):
        with patch.object(D,'command',side_effect=['','72 qf-settlement-new.service start waiting']):
            with self.assertRaisesRegex(ValueError,'queued_job'):D.require_receiver_quiescence()

    def test_original_unfinished_intent_cannot_be_skipped(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{}')
        with patch.object(D,'command',side_effect=['','']):
            with self.assertRaisesRegex(ValueError,'unfinished_original'):D.require_receiver_quiescence()

    def test_failed_native_terminal_is_retained_not_promoted(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{}')
        raw=json.dumps({'status':'FAILURE_PRESERVED_NO_MODEL_RETRY','error':'original'})
        (event/'completion.json').write_text(raw)
        with patch.object(D,'command',side_effect=['','']):D.require_receiver_quiescence()
        self.assertEqual((event/'completion.json').read_text(),raw)

    def test_unknown_terminal_does_not_authorize_switch(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{}')
        (event/'completion.json').write_text('{"status":"UNKNOWN"}')
        with patch.object(D,'command',side_effect=['','']):
            with self.assertRaisesRegex(ValueError,'unreconciled_original'):D.require_receiver_quiescence()
