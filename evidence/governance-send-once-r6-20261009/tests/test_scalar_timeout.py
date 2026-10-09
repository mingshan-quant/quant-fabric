"""Only the installed scalar compatibility counterexample; no SDK session."""
from pathlib import Path
import sys
import types
import unittest
import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
import timeout_helpers_r5 as helpers


class ScalarTests(unittest.TestCase):
    def setUp(self):
        self.helper=helpers.TimeoutTests(methodName='test_original_failure_reproduced_despite_client_420')
        self.helper.setUp();self.addCleanup(self.helper.doCleanups)

    def actual_shape(self,value):
        return types.SimpleNamespace(client=types.SimpleNamespace(timeout=value),_client_kwargs={'timeout':value})

    def test_installed_provider_float120_and_model_float90(self):
        for provider,model,scalar in [(120,None,120.),(240,90,90.)]:
            with self.subTest(scalar=scalar):
                self.helper.configure(provider,model);binding=self.helper.binding();agent=self.actual_shape(scalar)
                binding.narrow_client(agent)
                self.assertEqual(agent.client.timeout.read,scalar)
                self.assertEqual(agent._client_kwargs['timeout'].write,scalar)
                self.assertEqual(self.helper.stream_timeout().read,scalar)

    def test_valid_scalar_after_sdk_rebuild_validates_and_real_httpx_extensions_are_smaller(self):
        self.helper.configure(240,90);binding=self.helper.binding();agent=self.actual_shape(90.)
        binding.narrow_client(agent);agent.client.timeout=90.;agent._client_kwargs['timeout']=90.
        binding.validate(agent)
        with httpx.Client(timeout=agent.client.timeout,transport=httpx.MockTransport(lambda r:httpx.Response(200))) as client:
            request=client.build_request('POST','https://api.deepseek.com/chat/completions',json={'synthetic':True})
            self.assertEqual(set(request.extensions['timeout'].values()),{90.})

    def test_bool_nan_inf_zero_negative_and_string_shapes_refused(self):
        binding=self.helper.binding()
        for value in [True,False,float('nan'),float('inf'),0,-1,'90',{},None]:
            with self.subTest(value=str(value)),self.assertRaises(ValueError):binding.narrow_client(self.actual_shape(value))

    def test_post_binding_scalar_drift_above_config_bound_is_refused(self):
        self.helper.configure(120,None);binding=self.helper.binding();agent=self.actual_shape(120.)
        binding.narrow_client(agent)
        for value in [121,421,float('nan'),True]:
            agent.client.timeout=value
            with self.assertRaises(ValueError):binding.validate(agent)

    def test_mixed_four_dimensional_timeout_retains_lower_components(self):
        self.helper.configure(120,None);binding=self.helper.binding()
        agent=self.actual_shape(httpx.Timeout(connect=10,read=90,write=240,pool=15));binding.narrow_client(agent)
        self.assertEqual(agent.client.timeout.as_dict(),{'connect':10,'read':90,'write':120.,'pool':15})

    def test_conflicting_config_and_final_wire_ceiling_are_not_relaxed(self):
        self.helper.test_invalid_or_masked_config_fails_before_environment_mutation()
        self.helper.test_final_wire_timeout_predicate_remains_fail_closed()

    def test_source_closure_and_future_approval_pins_still_fixed(self):
        self.helper.test_full_adjacent_closure_pins_and_current_version()


if __name__=='__main__':unittest.main(verbosity=2)
