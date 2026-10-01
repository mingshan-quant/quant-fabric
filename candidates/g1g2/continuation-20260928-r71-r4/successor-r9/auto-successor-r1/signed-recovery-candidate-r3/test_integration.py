"""Both frozen runner proposals and original adapter regression checks."""
import ast
import tempfile
import types
import unittest
from unittest.mock import patch
import fixtures as T
import integration as I
import trusted_capture as W
from test_recovery import RecoveryTests

class IntegrationTests(unittest.TestCase):
    def test_native_launch_budget_and_main_unchanged_in_both_proposals(self):
        for baseline in ('repair','live'):
            original,candidate = map(ast.parse,I.candidate_source(baseline))
            functions = lambda tree:{n.name:ast.dump(n) for n in tree.body if isinstance(n,ast.FunctionDef)}
            before,after = functions(original),functions(candidate)
            for name in before:
                if name not in {'finish_registration','process'}:
                    self.assertEqual(before[name],after[name],(baseline,name))

    def test_live_runner_exact_failure_routing(self):
        fixture = RecoveryTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.witness()
        f = fixture.f
        live = types.ModuleType('offline_live_proposal')
        live.__file__ = 'not-installed-live-proposal.py'
        with patch.dict(T.sys.modules,research_settlement_relay=T.R):
            exec(compile(I.candidate_source('live')[1],live.__file__,'exec'),live.__dict__)
        original = f.S.module
        with patch.object(live,'module',side_effect=lambda root,ref,name:
                          T.A if ref==f.adapter_ref else f.verifier if ref==f.witness_ref else original(root,ref,name)):
            event = f.control/'event.json'
            f.put(event,f.event)
            for reason in ('native_template_identity','native_capture_binding'):
                failure = live.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING','ValueError:settlement_receiver:'+reason)
                with patch.object(live,'recover_native',side_effect=failure),patch.object(live,'native',side_effect=AssertionError('NO_MODEL')):
                    with self.assertRaises(live.RecoveryPending):
                        live.process(f.root,event,f.config)
            f.f.F.register.assert_not_called()
            failure = live.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING','ValueError:settlement_receiver:native_failure_preserved')
            with patch.object(live,'recover_native',side_effect=failure),patch.object(live,'native',side_effect=AssertionError('NO_MODEL')):
                result = live.process(f.root,event,f.config)
            self.assertEqual(result['native_status'],'FAILURE_PRESERVED_NO_MODEL_RETRY')

    def test_nonlinux_default_probe_refuses_without_process_or_side_effect(self):
        with patch.object(W.os,'geteuid',return_value=501):
            with self.assertRaisesRegex(ValueError,'linux_root_observer_required'):
                W.linux_identity(None,'unit',[])

    def test_duplicate_json_and_nonfinite_numbers_rejected(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                W.decode(raw)

def adapter_regression_suite():
    # Existing regression fixtures also remain wholly under r3.
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T.B.AdapterTests)
    return suite

if __name__ == '__main__':
    unittest.main(verbosity=2)
