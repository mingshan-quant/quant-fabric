"""Synthetic local references and real HTTPX serialization; transport never sent."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone, timedelta
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'runtime'))
import offpeak_send_once as g
import native_governance_once as native
import httpx


class OwnerIntervalCapture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.state = self.root/'state'; self.state.mkdir(mode=0o700)
        self.binding = dict(schema='main_governance_qualification_20261009_v1',
            authorization_scope='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',
            currency='CNY',provider='deepseek',model='deepseek-flash',
            owner_cap_micro_cny=1600000,available_micro_cny=1600000,
            maximum_physical_api=8,concurrency=1,auto_retry=False,auto_recovery=0,
            expires_utc=g.EXPIRES.isoformat(),
            main_verdict='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME')
        for key in ('authorization','cny_account','runtime','resource_binding'):
            path = self.root/key; path.write_bytes(b'SYNTHETIC_NOT_AUTHORITY'); path.chmod(0o600)
            self.binding[key] = dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for name,value in [('ROOT',self.root),('STATE',self.state),
            ('OWNER_SOURCE_SHA',self.binding['authorization']['sha256'])]:
            patcher=patch.object(g,name,value);patcher.start();self.addCleanup(patcher.stop)

    def guard(self, inspect=True):
        guard=g.BudgetGuard(self.state,'MARKER',self.binding,inspect_only=inspect)
        guard.wall=lambda:datetime(2026,10,9,3,0,tzinfo=timezone.utc) # BJT11:00 peak
        return guard

    def request(self, raw=None):
        if raw is None:
            raw=json.dumps(dict(model='deepseek-flash',tools=[],max_tokens=8192,
                messages=[dict(role='system',content='完整治理边界'),
                          dict(role='user',content='MARKER synthetic only')]),ensure_ascii=False).encode()
        request=httpx.Request('POST','https://api.deepseek.com/chat/completions',content=raw)
        request.extensions['timeout']=dict(connect=30,read=30,write=30,pool=30)
        return request

    def test_old_engineering_cutoff_not_owner_expiry_and_peak_not_discount(self):
        g.clock_window(datetime(2026,10,9,3,0,tzinfo=timezone.utc))
        q=g.cost_qualification()
        self.assertFalse(q['obsolete_offpeak_engineering_window_required'])
        self.assertFalse(q['provider_send_permitted'])
        self.assertEqual(q['reserved_micro_cny'],2162688)

    def test_actual_owner_start_and_expiry_fail_closed(self):
        for stamp in (g.START-timedelta(microseconds=1),g.EXPIRES,
                      g.EXPIRES+timedelta(seconds=1),datetime(2026,10,9)):
            with self.subTest(stamp=stamp),self.assertRaises(RuntimeError):g.clock_window(stamp)
        g.clock_window(g.START)
        g.clock_window(g.EXPIRES-timedelta(microseconds=1))

    def test_complete_final_bytes_not_reserialized_body(self):
        raw=b'{"model":"deepseek-flash", "max_tokens":8192,"tools":[],"messages":[{"role":"system","content":"SYNTHETIC"},{"role":"user","content":"MARKER"}]}'
        guard=self.guard()
        with self.assertRaises(g.old.BudgetInspectionComplete):guard.reserve(self.request(raw))
        self.assertEqual((self.state/'final-wire.raw.json').read_bytes(),raw)
        self.assertEqual(os.stat(self.state/'final-wire.raw.json').st_mode&0o777,0o600)
        observation=json.loads((self.state/'final-wire-identity.json').read_text())
        self.assertEqual(observation['body_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(observation['body_bytes'],len(raw))
        self.assertEqual(observation['physical_send_count'],0)
        self.assertFalse(observation['complete_api_render_verified'])
        self.assertEqual(guard.sent,0)

    def test_unsupported_sdk_shape_original_preserved_before_refusal(self):
        value=json.loads(self.request().read());value['messages'][0]['name']='EXTRA_SDK_FIELD'
        raw=json.dumps(value).encode();guard=self.guard()
        with self.assertRaises(ValueError):guard.reserve(self.request(raw))
        self.assertEqual((self.state/'final-wire.raw.json').read_bytes(),raw)
        self.assertFalse((self.state/'inspect-request.json').exists())
        self.assertEqual(guard.sent,0)

    def test_replay_exclusive_and_original_not_overwritten(self):
        guard=self.guard();request=self.request()
        with self.assertRaises(g.old.BudgetInspectionComplete):guard.reserve(request)
        original=(self.state/'final-wire.raw.json').read_bytes()
        for attempt in (guard,self.guard()):
            with self.assertRaises(FileExistsError):attempt.reserve(self.request())
            self.assertEqual(attempt.sent,0)
        self.assertEqual((self.state/'final-wire.raw.json').read_bytes(),original)
        self.assertFalse((self.state/'physical-send-reservation.json').exists())

    def test_qualification_drift_blocks_even_inspection_artifact(self):
        guard=self.guard();(self.root/'runtime').write_bytes(b'CHANGED')
        with self.assertRaisesRegex(RuntimeError,'qualification_drift'):guard.reserve(self.request())
        self.assertFalse((self.state/'final-wire.raw.json').exists())

    def test_execution_at_peak_still_held_no_reservation_and_charge_not_zero(self):
        guard=self.guard(inspect=False)
        with self.assertRaisesRegex(RuntimeError,'HELD_PEAK_INPUT_BOUND'):guard.reserve(self.request())
        self.assertEqual(guard.sent,0)
        self.assertFalse((self.state/'physical-send-reservation.json').exists())
        self.assertFalse((self.state/'final-wire.raw.json').exists())
        self.assertIsNone(g.provider_observation(b'INCOMPLETE')['actual_charge_micro_cny'])

    def test_wrong_route_or_oversize_not_captured(self):
        guard=self.guard();request=self.request()
        request.url=httpx.URL('https://example.com/chat/completions')
        with self.assertRaisesRegex(RuntimeError,'final_route'):guard.reserve(request)
        with self.assertRaisesRegex(RuntimeError,'input_bytes'):guard.reserve(self.request(b'x'*131073))
        self.assertFalse((self.state/'final-wire.raw.json').exists())

    def test_complete_adjacent_entry_uses_new_pin_and_holds_before_sdk(self):
        import builtins
        original=builtins.__import__
        def no_sdk(name,*args,**kwargs):
            if name in ('dotenv','hermes_cli.config','run_agent'):
                raise AssertionError('SDK_MUST_NOT_BE_INITIALIZED')
            return original(name,*args,**kwargs)
        with patch.object(builtins,'__import__',side_effect=no_sdk):
            result=native.main(['--execute','--directory',str(self.state)])
        self.assertEqual(result,2)
        held=json.loads((self.state/'execution-held.json').read_text())
        self.assertEqual(held['actual_outbound_requests'],0)
        self.assertFalse(held['sdk_initialized'])
        self.assertFalse(held['qualification']['provider_send_permitted'])
        self.assertIsNone(held['actual_charge_micro_cny'])
        with self.assertRaises(FileExistsError):native.main(['--execute','--directory',str(self.state)])


if __name__=='__main__':unittest.main(verbosity=2)
