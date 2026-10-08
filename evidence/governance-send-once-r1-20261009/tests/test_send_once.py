"""Synthetic receipts/requests only; never an acceptance or real balance test."""
import copy
from datetime import timedelta
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import httpx

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import offpeak_send_once as g
import native_governance_once as entry


class TestGuard(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.state = self.root / 'state'; self.state.mkdir(mode=0o700)
        self.binding = dict(schema='main_governance_qualification_20261009_v1',
            authorization_scope='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',
            currency='CNY', provider='deepseek', model='deepseek-flash',
            owner_cap_micro_cny=1600000, available_micro_cny=1600000,
            maximum_physical_api=8, concurrency=1, auto_retry=False, auto_recovery=0,
            expires_utc=g.EXPIRES.isoformat(),
            main_verdict='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME')
        for key in ('authorization', 'cny_account', 'runtime', 'resource_binding'):
            path = self.root / key; path.write_bytes(b'SYNTHETIC_OFFLINE_ONLY'); path.chmod(0o600)
            self.binding[key] = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.patches = [patch.object(g, 'ROOT', self.root), patch.object(g, 'STATE', self.state),
            patch.object(g, 'OWNER_SOURCE_SHA', self.binding['authorization']['sha256'])]
        for p in self.patches: p.start()
        self.body = dict(model='deepseek-flash', max_tokens=8192,
            messages=[dict(role='user', content='SYNTHETIC_MARKER')])

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def guard(self, inspect=False):
        guard = g.BudgetGuard(self.state, 'SYNTHETIC_MARKER', self.binding, inspect)
        guard.wall = lambda: g.START
        return guard

    def request(self, body=None, url='https://api.deepseek.com/chat/completions'):
        return httpx.Request('POST', url, content=json.dumps(body or self.body).encode(),
            extensions={'timeout': dict(connect=30, read=420, write=30, pool=30)})

    def test_peak_bound_blocks_even_valid_offpeak_and_qualification(self):
        guard = self.guard()
        with self.assertRaisesRegex(RuntimeError, 'HELD_PEAK_INPUT_BOUND'):
            guard.reserve(self.request())
        self.assertEqual(guard.sent, 0)
        self.assertFalse((self.state / 'physical-send-reservation.json').exists())
        self.assertEqual(g.cost_qualification()['reserved_micro_cny'], 2162688)

    def test_inspection_no_send_no_fee_reservation(self):
        guard = self.guard(True)
        with self.assertRaises(g.old.BudgetInspectionComplete): guard.reserve(self.request())
        self.assertFalse((self.state / 'physical-send-reservation.json').exists())
        self.assertEqual(guard.sent, 0)

    def test_reservation_primitive_second_and_new_process_replay(self):
        # Test unreachable send-reservation branch using a synthetic reduced fee
        # only inside this isolated test; production constant remains > cap.
        with patch.object(g, 'RESERVED_MICRO_CNY', 1):
            guard = self.guard(); guard.reserve(self.request())
            raw = (self.state / 'physical-send-reservation.json').read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'second_send'): guard.reserve(self.request())
            with self.assertRaises(FileExistsError): self.guard().reserve(self.request())
            self.assertEqual(raw, (self.state / 'physical-send-reservation.json').read_bytes())
            data = json.loads(raw)
            self.assertIsNone(data['actual_charge_micro_cny']); self.assertFalse(data['refund'])

    def test_fsync_failure_preserves_unknown_reservation_and_blocks_replay(self):
        with patch.object(g, 'RESERVED_MICRO_CNY', 1):
            with patch.object(g.os, 'fsync', side_effect=OSError('SYNTHETIC_FSYNC')):
                with self.assertRaises(OSError): self.guard().reserve(self.request())
            self.assertTrue((self.state / 'physical-send-reservation.json').exists())
            with self.assertRaises(FileExistsError): self.guard().reserve(self.request())

    def test_expiry_peak_before_window_and_crossing(self):
        for when in (g.START-timedelta(seconds=1), g.END-timedelta(seconds=419),
            g.EXPIRES, g.START+timedelta(hours=1)):
            with self.subTest(when=when), self.assertRaises(RuntimeError): g.clock_window(when)

    def test_wrong_route_and_auxiliary(self):
        for url in ('http://api.deepseek.com/chat/completions', 'https://elsewhere.invalid/chat/completions',
            'https://api.deepseek.com/chat/completions?x=1', 'https://api.deepseek.com/anthropic',
            'https://user@api.deepseek.com/chat/completions'):
            with self.subTest(url=url), self.assertRaisesRegex(RuntimeError, 'final_route'):
                self.guard(True).reserve(self.request(url=url))

    def test_tools_output_marker_model_and_bool_denied(self):
        changes = [dict(tools=[{'type':'function'}]), dict(tool_choice='auto'),
            dict(max_tokens=8193), dict(max_tokens=True), dict(max_completion_tokens=10),
            dict(model='other'), dict(n=True), dict(n=2), dict(functions=[]),
            dict(messages=[dict(role='user', content='missing')]), dict(suffix='aux')]
        for change in changes:
            body = copy.deepcopy(self.body); body.update(change)
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                self.guard(True).reserve(self.request(body))

    def test_duplicates_nonfinite_and_timeout(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}'):
            with self.assertRaises(RuntimeError): g.strict(raw)
        req=self.request(); req.extensions['timeout']['read']=421
        with self.assertRaisesRegex(RuntimeError, 'wire_timeout'): self.guard(True).reserve(req)

    def test_qualification_drift_and_currency(self):
        guard=self.guard(True)
        Path(self.binding['runtime']['path']).write_bytes(b'CHANGED')
        with self.assertRaisesRegex(RuntimeError, 'qualification_drift'): guard.reserve(self.request())
        self.binding['currency']='USD'
        with self.assertRaisesRegex(RuntimeError, 'account_route_currency'): self.guard()

    def test_symlink_and_hardlink_rejected(self):
        path=self.root/'runtime'; link=self.root/'alias'; os.link(path,link)
        with self.assertRaisesRegex(RuntimeError,'type_or_links'): self.guard()
        link.unlink(); path.unlink(); path.symlink_to(self.root/'authorization')
        with self.assertRaisesRegex(RuntimeError,'physical_path'): self.guard()

    def test_execute_durable_held_before_any_sdk_import(self):
        self.assertEqual(entry.main(['--execute','--directory',str(self.state)]),2)
        row=json.loads((self.state/'execution-held.json').read_bytes())
        self.assertEqual(row['actual_outbound_requests'],0); self.assertFalse(row['sdk_initialized'])
        with self.assertRaises(FileExistsError): entry.main(['--execute','--directory',str(self.state)])

    def test_provider_stop_independent_incomplete_length_and_unknown_charge(self):
        normal=dict(completed=True, failed=False, turn_exit_reason='text_response(finish_reason=stop)')
        for reason in ('stop','length','tool_calls',None):
            obs=g.provider_observation(json.dumps({'choices':[{'finish_reason':reason}]}).encode())
            self.assertEqual(g.terminal_qualified(normal,obs),reason=='stop')
            self.assertIsNone(obs['actual_charge_micro_cny'])
        obs=g.provider_observation(b'data: {"choices":[{"finish_reason":"stop"}]}\n\ndata: [DONE]\n')
        self.assertTrue(g.terminal_qualified(normal,obs))
        for changes in (dict(completed=False),dict(failed=True),dict(turn_exit_reason='max_iterations_reached(1/1)')):
            bad=normal|changes; self.assertFalse(g.terminal_qualified(bad,obs))
        incomplete=g.provider_observation(b'data: {"choices":[{"finish_reason":"stop"}]}\n')
        self.assertFalse(incomplete['complete_provider_stop'])


if __name__ == '__main__': unittest.main()
