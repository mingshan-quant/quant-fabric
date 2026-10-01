import hashlib
import unittest

from dsh_model_candidate import settings_candidate
from flash_migration import Refused


class DshTests(unittest.TestCase):
    def context(self, raw):
        return {'producing_node': 'local-01', 'worker_package_sha256': 'a' * 64,
                'dsh_version': '0.1.5-rc.1', 'profile': 'headless',
                'settings_sha256': hashlib.sha256(raw).hexdigest(), 'composition_sha256': 'b' * 64,
                'composition_default_model': 'deepseek-flash', 'composition_default_provider': 'deepseek-official',
                'active_frozen_model_calls': 0}

    def test_model_only(self):
        raw = b'agent-default-model:\n  provider: deepseek-official\n  model: deepseek-v4-pro\n  reasoningEffort: max\nllm-deepseek:\n  maxTokens: 1024\n'
        revised, proof = settings_candidate(raw, self.context(raw))
        self.assertEqual(revised, raw.replace(b'deepseek-v4-pro', b'"deepseek-flash"'))
        self.assertEqual(proof['action'], 'CANDIDATE_ONLY')

    def test_no_override_keep(self):
        raw = b'{}\n'
        self.assertEqual(settings_candidate(raw, self.context(raw))[0], raw)

    def test_missing_fact_refused(self):
        with self.assertRaises(Refused):
            settings_candidate(b'{}', {})

    def test_hash_mismatch(self):
        with self.assertRaises(Refused):
            settings_candidate(b'{ }', self.context(b'{}'))

    def test_inflight_refused(self):
        raw = b'{}'
        ctx = self.context(raw)
        ctx['active_frozen_model_calls'] = 1
        with self.assertRaises(Refused):
            settings_candidate(raw, ctx)

    def test_other_provider_refused(self):
        raw = b'agent-default-model: {provider: other, model: deepseek-v4-pro}'
        with self.assertRaises(Refused):
            settings_candidate(raw, self.context(raw))

    def test_old_unproved_default_refused(self):
        raw = b'{}'
        ctx = self.context(raw)
        ctx['composition_default_model'] = 'deepseek-v4-pro'
        with self.assertRaises(Refused):
            settings_candidate(raw, ctx)


if __name__ == '__main__':
    unittest.main()
