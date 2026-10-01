import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dsh_routing_attestation as d
from build_worker_extension import build
from test_worker_attestation import function
from types import SimpleNamespace
from unittest.mock import Mock


class RoutingAttestationTests(unittest.TestCase):
    def test_literal_settings(self):
        self.assertEqual(d.selection(b'agent-default-model: {provider: deepseek-official, model: deepseek-flash}')['model'], 'deepseek-flash')

    def test_old_model_is_observed_not_rewritten(self):
        self.assertEqual(d.selection(b'agent-default-model: {provider: deepseek-official, model: deepseek-v4-pro}')['model'], 'deepseek-v4-pro')

    def test_missing_is_not_inferred_from_release(self):
        self.assertEqual(d.selection(b'{}')['status'], 'ABSENT_INHERITANCE_UNRESOLVED')

    def test_ambiguous_dynamic_or_secret_route_refused(self):
        samples = [
            b'agent-default-model: {provider: deepseek-official, model: deepseek-flash, model: deepseek-v4-pro}',
            b'agent-default-model: {provider: deepseek-official, model: !!js process.env.MODEL}',
            b'agent-default-model: &route {provider: deepseek-official, model: deepseek-flash}',
            b'agent-default-model: {provider: deepseek-official, model: SECRET_SENTINEL}',
        ]
        for raw in samples:
            with self.assertRaises(d.Invalid):
                d.selection(raw)

    def test_no_home_no_guess(self):
        self.assertEqual(d.routing_attestation({})['status'], 'UNRESOLVED_HOME_NO_USER_PROFILE_GUESS')

    def test_network_home_refused(self):
        self.assertEqual(d.routing_attestation({'DSH_HOME': '//server/share'})['status'], 'NONLOCAL_OR_RELATIVE_HOME_REFUSED')

    def fixture(self, root):
        profile = root / 'profiles/headless'
        profile.mkdir(parents=True)
        (profile / 'package.json').write_text(json.dumps({'dsh': {'profile': {
            'bundles': ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-headless']}}}))
        (root / 'settings.yaml').write_text('agent-default-model: {provider: deepseek-official, model: deepseek-flash}\nllm-deepseek: {apiKey: SECRET_SENTINEL}\n')
        (root / '.credentials.yaml').write_text('DO_NOT_READ')

    def test_real_static_read_no_credential_access_or_write(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            self.fixture(root)
            before = {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
            original = Path.open
            def guarded(p, *args, **kwargs):
                self.assertNotEqual(p.name, '.credentials.yaml')
                self.assertEqual(args[0] if args else kwargs.get('mode', 'r'), 'rb')
                return original(p, *args, **kwargs)
            with patch.object(Path, 'open', guarded):
                result = d.routing_attestation({'DSH_HOME': str(root)})
            self.assertEqual(result['default_selection']['model'], 'deepseek-flash')
            self.assertEqual(result['effective_loaded_model'], 'UNKNOWN_NOT_BOOTED')
            self.assertNotIn('SECRET_SENTINEL', json.dumps(result))
            self.assertEqual(before, {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()})

    def test_symlink_settings_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            self.fixture(root)
            (root / 'settings.yaml').unlink()
            (root / 'settings.yaml').symlink_to(root / '.credentials.yaml')
            result = d.routing_attestation({'DSH_HOME': str(root)})
            self.assertEqual(result['reason'], 'link_or_reparse_point')

    def test_partial_provider_does_not_promote(self):
        with self.assertRaises(d.Invalid):
            d.selection(b'agent-default-model: {model: deepseek-flash}')

    def test_parser_error_does_not_echo_raw_text(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            self.fixture(root)
            (root / 'settings.yaml').write_text('SECRET_SENTINEL: [')
            result = d.routing_attestation({'DSH_HOME': str(root)})
            self.assertEqual(result['status'], 'UNKNOWN_FAIL_CLOSED')
            self.assertNotIn('SECRET_SENTINEL', json.dumps(result))

    def test_versioned_scope_uses_no_legacy_network_probe(self):
        candidate = build()
        probe = Mock(return_value={'returncode': 0, 'stdout': json.dumps({
            'schema': 'qf_dsh_static_routing_attestation_v1',
            'status': 'STATIC_FACTS_OBSERVED_NOT_EFFECTIVE_MODEL_ACCEPTANCE'})})
        obj = SimpleNamespace(_deepseek_harness_probe=probe,
            _finalize_light_evidence=lambda a,b,c,e:c)
        method = function(candidate / 'local_worker_client.py',
            '_execute_deepseek_harness_attestation', {'json': json})
        result = method(obj, 'fixture', {'attestation_scope': 'routing_only_v1'})
        probe.assert_called_once_with('routing_attestation', timeout=45)
        self.assertTrue(result['status_ok'])
        probe.reset_mock()
        result = method(obj, 'fixture', {'attestation_scope': 'unknown'})
        self.assertFalse(result['status_ok'])
        probe.assert_not_called()

    def test_routing_failure_not_promoted(self):
        candidate = build()
        probe = Mock(return_value={'returncode': 0, 'stdout': json.dumps({
            'schema': 'qf_dsh_static_routing_attestation_v1', 'status': 'UNKNOWN_FAIL_CLOSED'})})
        obj = SimpleNamespace(_deepseek_harness_probe=probe,
            _finalize_light_evidence=lambda a,b,c,e:c)
        method = function(candidate / 'local_worker_client.py',
            '_execute_deepseek_harness_attestation', {'json': json})
        self.assertFalse(method(obj, 'fixture', {'attestation_scope':'routing_only_v1'})['status_ok'])


if __name__ == '__main__':
    unittest.main()
