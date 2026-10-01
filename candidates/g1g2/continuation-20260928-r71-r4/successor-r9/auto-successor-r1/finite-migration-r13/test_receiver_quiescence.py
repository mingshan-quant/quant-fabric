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
        self.out=self.root/'review';self.out.mkdir()
        (self.out/'native-quiescence-history.json').write_text(json.dumps(dict(
            schema_version='observed_native_terminal_binding_v1',attempts=[])))
        self.out_patch=patch.object(D,'OUT',self.out);self.out_patch.start();self.addCleanup(self.out_patch.stop)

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
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{"unit":"qf-settlement-test"}')
        with patch.object(D,'command',side_effect=['','']):
            with self.assertRaisesRegex(ValueError,'unfinished_original'):D.require_receiver_quiescence()

    def test_failed_native_terminal_is_retained_not_promoted(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{"unit":"qf-settlement-test"}')
        raw=json.dumps({'status':'FAILURE_PRESERVED_NO_MODEL_RETRY','error':'original'})
        (event/'completion.json').write_text(raw)
        with patch.object(D,'command',side_effect=['','']):D.require_receiver_quiescence()
        self.assertEqual((event/'completion.json').read_text(),raw)

    def test_unknown_terminal_does_not_authorize_switch(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{"unit":"qf-settlement-test"}')
        (event/'completion.json').write_text('{"status":"UNKNOWN"}')
        with patch.object(D,'command',side_effect=['','']):
            with self.assertRaisesRegex(ValueError,'unreconciled_original'):D.require_receiver_quiescence()

    def native_fixture(self, exit_code=1):
        folder=self.state/('a'*64)/'repairs/check/native-attempts/acceptor'
        folder.mkdir(parents=True)
        intent=folder/'launch-intent.json'
        intent.write_text(json.dumps(dict(unit='qf-native-check',authorization_ref='manifest-sha256:original',
            status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')))
        receipt=self.root/'receipt.json'
        receipt.write_text(json.dumps(dict(schema='native-run/v1',
            binding=dict(run_id='check',authorization_ref='manifest-sha256:original'),
            execution=dict(origin='observed_process',raw_complete=True,reason='exited',native_exit_code=exit_code))))
        out=self.out
        history=dict(schema_version='observed_native_terminal_binding_v1',attempts=[
            dict(intent=dict(path=str(intent.relative_to(self.root)),sha256=D.sha(intent.read_bytes())),
                 receipt=dict(path=str(receipt.relative_to(self.root)),sha256=D.sha(receipt.read_bytes())))])
        (out/'native-quiescence-history.json').write_text(json.dumps(history))
        return intent,receipt,out,history

    def check_native(self,out):
        with patch.object(D,'OUT',out),patch.object(D,'command',side_effect=['','']):
            D.require_receiver_quiescence()

    def test_nested_failed_native_is_finished_not_accepted_or_rewritten(self):
        intent,receipt,out,_=self.native_fixture()
        before=intent.read_bytes()
        self.check_native(out)
        self.assertEqual(intent.read_bytes(),before)
        self.assertEqual(json.loads(receipt.read_bytes())['execution']['native_exit_code'],1)

    def test_nested_unknown_native_cannot_be_ignored(self):
        _,_,out,history=self.native_fixture()
        history['attempts']=[]
        (out/'native-quiescence-history.json').write_text(json.dumps(history))
        with self.assertRaisesRegex(ValueError,'new_or_missing_native'):self.check_native(out)

    def test_nested_mutated_receipt_rejected(self):
        _,receipt,out,_=self.native_fixture()
        receipt.write_text('{}')
        with self.assertRaisesRegex(ValueError,'receipt_mutated'):self.check_native(out)

    def test_nested_no_observed_exit_rejected(self):
        _,receipt,out,history=self.native_fixture(exit_code=None)
        with self.assertRaisesRegex(ValueError,'terminal_unproven'):self.check_native(out)

    def timeout_fixture(self):
        intent, receipt, out, history = self.native_fixture(-9)
        value = json.loads(receipt.read_bytes())
        value['execution']['reason'] = 'timeout'
        value['binding'].update(source_id='existing-hermes-governance-acceptor',
            task_id='CODEX-QUANT-ROOT-ASCENT-20260909')
        receipt.write_text(json.dumps(value))
        history['attempts'][0]['receipt']['sha256'] = D.sha(receipt.read_bytes())
        (out/'native-quiescence-history.json').write_text(json.dumps(history))
        return intent, receipt, out

    def test_known_timeout_is_terminal_failure_not_success(self):
        intent, receipt, out = self.timeout_fixture()
        before = receipt.read_bytes()
        terminal = ('ActiveState=failed\nSubState=failed\nResult=exit-code\n'
            'ExecMainCode=1\nExecMainStatus=124\nMainPID=0\nExecMainExitTimestamp=now\n')
        with patch.object(D, 'command', side_effect=['', '', terminal]):
            D.require_receiver_quiescence()
        self.assertEqual(receipt.read_bytes(), before)
        self.assertEqual(json.loads(before)['execution']['reason'], 'timeout')

    def test_timeout_unknown_or_active_unit_fail_closed(self):
        self.timeout_fixture()
        for value in ('', 'ActiveState=active\nMainPID=123\n',
            'ActiveState=failed\nSubState=failed\nExecMainStatus=1\n'):
            with self.subTest(value=value), patch.object(D, 'command', side_effect=['', '', value]):
                with self.assertRaisesRegex(ValueError, 'timeout_terminal_unproven'):
                    D.require_receiver_quiescence()

    def test_timeout_wrong_capture_identity_fail_closed(self):
        intent, receipt, _ = self.timeout_fixture()
        value = json.loads(receipt.read_bytes())
        value['binding']['source_id'] = 'builder'
        with self.assertRaisesRegex(ValueError, 'timeout_capture_unbound'):
            D.require_observed_timeout_terminal(json.loads(intent.read_bytes()), value)

    def test_unknown_timeout_exit_is_not_reinterpreted(self):
        intent, receipt, _ = self.timeout_fixture()
        value = json.loads(receipt.read_bytes())
        value['execution']['native_exit_code'] = 0
        with self.assertRaisesRegex(ValueError, 'timeout_capture_unbound'):
            D.require_observed_timeout_terminal(json.loads(intent.read_bytes()), value)

    def test_unknown_non_native_intent_rejected(self):
        event=self.state/('a'*64);event.mkdir();(event/'launch-intent.json').write_text('{"unit":"unknown"}')
        with patch.object(D,'command',side_effect=['','']):
            with self.assertRaisesRegex(ValueError,'unknown_receiver'):D.require_receiver_quiescence()

    def test_drain_honors_existing_90_second_units(self):
        with patch.object(D,'command',side_effect=['1min 30s']*3+['']+['inactive']*3) as cmd:
            D.stop_owners()
        self.assertEqual(cmd.call_args_list[3].kwargs,{'timeout':105})

    def test_drain_policy_drift_rejected_before_stop(self):
        with patch.object(D,'command',return_value='infinity') as cmd:
            with self.assertRaisesRegex(ValueError,'drain_configuration_changed'):D.stop_owners()
        self.assertEqual(cmd.call_count,1)

    def test_owner_still_stopping_is_not_quiescent(self):
        with patch.object(D,'command',side_effect=['1min 30s']*3+['','deactivating']):
            with self.assertRaisesRegex(ValueError,'owner_not_quiescent'):D.stop_owners()

    def test_exact_current_review_terminal_after_freeze_not_circular(self):
        intent,receipt,out,history=self.native_fixture()
        manifest=out/'manifest.json';manifest.write_text('{}')
        auth='manifest-sha256:'+D.sha(manifest.read_bytes())
        value=json.loads(intent.read_bytes())
        value.update(unit='qf-native-consumer-migration-r13-qual',authorization_ref=auth)
        intent.write_text(json.dumps(value))
        value=json.loads(receipt.read_bytes())
        value['binding'].update(run_id='consumer-migration-r13-qual',authorization_ref=auth)
        capture=self.root/'independent-consumer-review-r13/capture/run/attempt'
        capture.mkdir(parents=True)
        (capture/'receipt.json').write_text(json.dumps(value))
        history['attempts']=[]
        (out/'native-quiescence-history.json').write_text(json.dumps(history))
        with patch.object(D,'HERE',self.root/'candidate'):
            self.check_native(out)

    def test_wrong_current_review_manifest_does_not_escape_history_gate(self):
        intent,_,out,history=self.native_fixture()
        (out/'manifest.json').write_text('{}')
        value=json.loads(intent.read_bytes())
        value['unit']='qf-native-consumer-migration-r13-qual'
        intent.write_text(json.dumps(value))
        history['attempts']=[]
        (out/'native-quiescence-history.json').write_text(json.dumps(history))
        with self.assertRaisesRegex(ValueError,'new_or_missing_native'):
            self.check_native(out)

    def test_all_historical_intents_missing_cannot_skip_custody(self):
        intent,_,out,_=self.native_fixture()
        intent.unlink()
        with self.assertRaisesRegex(ValueError,'new_or_missing_native'):self.check_native(out)
