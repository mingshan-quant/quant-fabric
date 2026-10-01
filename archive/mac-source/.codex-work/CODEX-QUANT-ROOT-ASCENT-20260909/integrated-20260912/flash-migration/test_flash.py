import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import patch

import yaml

import flash_canary as canary
import flash_migration as fm

BASE = Path(__file__).resolve().parent


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=BASE, prefix='.test-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'
        self.home.mkdir()
        (self.home / 'cron').mkdir()
        (self.home / 'sessions').mkdir()
        (self.home / 'config.yaml').write_text('model: deepseek-v4-pro\napprovals: {mode: manual, cron_mode: deny}\nauxiliary: {compression: {provider: auto, model: ""}}\n')
        (self.home / '.env').write_text('HERMES_INFERENCE_PROVIDER=deepseek\nOPENAI_BASE_URL=https://api.deepseek.com\nHERMES_MODEL="deepseek-v4-pro"\nHERMES_INFERENCE_MODEL=deepseek-v4-pro\nDEEPSEEK_API_KEY=synthetic-secret\n')
        (self.home / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'a', 'enabled': True, 'no_agent': True,
            'provider': 'deepseek', 'model': 'deepseek-v4-flash', 'prompt': 'Do not change me', 'schedule': 'UNCHANGED'}]}))
        (self.home / 'sessions/sessions.json').write_text('{}')
        self.bundle = Path(self.tmp.name) / 'preimage'

    def test_exact_roundtrip_and_secret_absence_in_receipt(self):
        before = {n: (self.home / n).read_bytes() for n in fm.FILES}
        plan, _ = fm.build_plan(self.home)
        receipt = fm.commit(self.home, self.bundle, plan['plan_sha256'])
        self.assertNotIn('synthetic-secret', json.dumps(receipt))
        self.assertEqual((self.home / '.env').read_text().count('synthetic-secret'), 1)
        result = fm.rollback(self.home, self.bundle)
        self.assertEqual(result['state'], 'RESTORED')
        for name, raw in before.items():
            self.assertEqual((self.home / name).read_bytes(), raw)
        fm.rollback(self.home, self.bundle)

    def test_idempotent_transform(self):
        raw = (self.home / 'config.yaml').read_bytes()
        revised, _ = fm.transform('config.yaml', raw)
        self.assertEqual(fm.transform('config.yaml', revised), (revised, []))

    def test_no_agent_and_disabled_preserved(self):
        raw = (self.home / 'cron/jobs.json').read_bytes()
        revised, _ = fm.transform('cron/jobs.json', raw)
        a, b = json.loads(raw), json.loads(revised)
        a['jobs'][0]['model'] = fm.TARGET
        self.assertEqual(a, b)

    def test_auxiliary_auto_preserved(self):
        revised, _ = fm.transform('config.yaml', (self.home / 'config.yaml').read_bytes())
        self.assertEqual(yaml.safe_load(revised)['auxiliary']['compression'], {'provider': 'auto', 'model': ''})

    def test_all_explicit_slots(self):
        cfg = {'model': {'default': 'deepseek-v4-pro', 'provider': 'deepseek'},
            'auxiliary': {'compression': {'model': 'deepseek-v4-pro', 'provider': 'deepseek',
                'fallback_chain': [{'model': 'deepseek-v4-flash', 'provider': 'deepseek'}]}},
            'fallback_providers': [{'provider': 'deepseek', 'model': 'deepseek-v4-pro'}],
            'fallback_model': {'provider': 'openrouter', 'model': 'deepseek-v4-pro'},
            'delegation': {'model': 'deepseek-v4-pro'}, 'cron': {'model': 'deepseek-v4-pro'},
            'platforms': {'qqbot': {'channel_overrides': {'id': {'model': 'deepseek-v4-pro'}}}}}
        changed, edits = fm.transform('config.yaml', yaml.safe_dump(cfg).encode())
        out = yaml.safe_load(changed)
        self.assertEqual(len(edits), 7)
        self.assertEqual(out['fallback_model']['model'], 'deepseek-v4-pro')

    def test_other_provider_and_endpoint_kept(self):
        cfg = {'model': 'deepseek-v4-pro', 'auxiliary': {'vision': {'provider': 'custom',
                'base_url': 'https://example.invalid', 'model': 'deepseek-v4-pro'}}}
        out, _ = fm.transform('config.yaml', yaml.safe_dump(cfg).encode())
        self.assertEqual(yaml.safe_load(out)['auxiliary'], cfg['auxiliary'])

    def test_sessions_require_explicit_selection(self):
        raw = json.dumps({'s': {'model_override': {'provider': 'deepseek', 'model': 'deepseek-v4-pro'}}}).encode()
        with self.assertRaises(fm.Refused):
            fm.transform('sessions/sessions.json', raw)
        revised, _ = fm.transform('sessions/sessions.json', raw, ['s'])
        self.assertEqual(json.loads(revised)['s']['model_override']['model'], fm.TARGET)

    def test_snapshot_pins(self):
        raw = json.dumps({'jobs': [{'id': 'x', 'model': None, 'provider_snapshot': 'deepseek',
                                   'model_snapshot': 'deepseek-v4-pro', 'no_agent': False}]}).encode()
        revised, _ = fm.transform('cron/jobs.json', raw)
        self.assertEqual(json.loads(revised)['jobs'][0]['model_snapshot'], fm.TARGET)

    def test_duplicate_cron(self):
        raw = b'{"jobs":[{"id":"x"},{"id":"x"}]}'
        with self.assertRaises(fm.Refused):
            fm.transform('cron/jobs.json', raw)

    def test_duplicate_env_rejected(self):
        with self.assertRaises(fm.Refused):
            fm.transform('.env', b'HERMES_MODEL=deepseek-v4-pro\nHERMES_MODEL=deepseek-v4-pro\n')

    def test_duplicate_yaml_key_rejected(self):
        with self.assertRaises(fm.Refused):
            fm.transform('config.yaml', b'model: x\nmodel: deepseek-v4-pro\n')

    def test_plan_drift_no_write(self):
        plan, _ = fm.build_plan(self.home)
        (self.home / 'config.yaml').write_text('model: deepseek-v4-flash\n')
        with self.assertRaises(fm.Refused):
            fm.commit(self.home, self.bundle, plan['plan_sha256'])
        self.assertFalse(self.bundle.exists())

    def test_symlink_rejected(self):
        p = self.home / 'config.yaml'
        p.rename(self.home / 'other')
        p.symlink_to(self.home / 'other')
        with self.assertRaises(fm.Refused):
            fm.build_plan(self.home)

    def test_rollback_wont_clobber_new_change(self):
        plan, _ = fm.build_plan(self.home)
        fm.commit(self.home, self.bundle, plan['plan_sha256'])
        (self.home / 'config.yaml').write_text('model: newer-model\n')
        with self.assertRaises(fm.Refused):
            fm.rollback(self.home, self.bundle)
        self.assertEqual((self.home / 'config.yaml').read_text(), 'model: newer-model\n')

    def test_partial_commit_recovery(self):
        plan, _ = fm.build_plan(self.home)
        real = fm.atomic
        count = 0
        def broken(path, *args, **kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise OSError('injected')
            return real(path, *args, **kwargs)
        with patch.object(fm, 'atomic', broken), self.assertRaises(OSError):
            fm.commit(self.home, self.bundle, plan['plan_sha256'])
        self.assertEqual(fm.rollback(self.home, self.bundle)['state'], 'RESTORED')

    def test_preimage_corrupt_fail_closed(self):
        plan, _ = fm.build_plan(self.home)
        fm.commit(self.home, self.bundle, plan['plan_sha256'])
        (self.bundle / '0.preimage').write_text('corrupt')
        with self.assertRaises(fm.Refused):
            fm.rollback(self.home, self.bundle)

    def test_wrong_route_rejected(self):
        (self.home / '.env').write_text('HERMES_INFERENCE_PROVIDER=other\n')
        with self.assertRaises(fm.Refused):
            fm.build_plan(self.home)


class FakeMessage:
    def __init__(self, **values):
        self.__dict__.update(values)
    def model_dump(self, **kwargs):
        return {'role': 'assistant', 'tool_calls': [{'id': 'fixture-call', 'type': 'function',
                'function': {'name': self.tool_calls[0].function.name, 'arguments': self.tool_calls[0].function.arguments}}]}


class CanaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=BASE, prefix='.canary-test-')
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / 'once'
        self.calls = []

    def fake(self, wrong=False, truncated=False, error=False):
        def create(**kwargs):
            self.calls.append(kwargs)
            if error:
                raise TimeoutError('synthetic sensitive body must not appear')
            if len(self.calls) == 1:
                nonce = re.search(r'with nonce ([0-9a-f]+)', kwargs['messages'][1]['content'])[1]
                message = FakeMessage(tool_calls=[NS(id='fixture-call', function=NS(name='wrong' if wrong else 'echo_nonce',
                    arguments=json.dumps({'nonce': nonce})))])
                finish = 'tool_calls'
            else:
                data = json.loads(kwargs['messages'][-1]['content'])
                message = NS(content=json.dumps(data))
                finish = 'length' if truncated else 'stop'
            return NS(model=canary.TARGET, usage=None, choices=[NS(message=message, finish_reason=finish)])
        return NS(chat=NS(completions=NS(create=create)))

    def test_compatibility_two_calls_no_external_tool(self):
        result = canary.run(self.fake(), self.out)
        self.assertEqual(result['status'], 'PASS_COMPATIBILITY')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[0]['max_tokens'], 512)
        self.assertEqual(self.calls[1]['max_tokens'], 256)

    def test_wrong_tool_stops(self):
        result = canary.run(self.fake(wrong=True), self.out)
        self.assertEqual(result['status'], 'FAILED_OR_UNCERTAIN_NO_RETRY')
        self.assertEqual(len(self.calls), 1)

    def test_timeout_no_retry_no_sensitive_body(self):
        result = canary.run(self.fake(error=True), self.out)
        self.assertEqual(result['model_requests_attempted'], 1)
        self.assertNotIn('synthetic sensitive body', json.dumps(result))
        with self.assertRaises(FileExistsError):
            canary.run(self.fake(), self.out)
        self.assertEqual(len(self.calls), 1)

    def test_truncation_rejected(self):
        result = canary.run(self.fake(truncated=True), self.out)
        self.assertEqual(result['status'], 'FAILED_OR_UNCERTAIN_NO_RETRY')


if __name__ == '__main__':
    unittest.main()
