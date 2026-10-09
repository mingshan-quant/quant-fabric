import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'runtime'))
import fee_feasibility as f
spec = importlib.util.spec_from_file_location('original_wire', BASE/'fixtures/original_final_wire.py')
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
RAW = (BASE/'fixtures/current-owner.json').read_bytes()
NOW = datetime(2026, 10, 9, 4, 0, tzinfo=timezone.utc)


def synthetic_wire(**extra):
    body = {'model': 'deepseek-flash', 'messages': [{'role':'system','content':'SYNTHETIC_NO_AUTHORITY'},
        {'role':'user','content':'SYNTHETIC_GOVERNANCE'}], 'max_tokens':8192,
        'tools':[], 'tool_choice':'none', 'thinking':{'type':'enabled'}, 'reasoning_effort':'high'}
    body.update(extra)
    return json.dumps(body, ensure_ascii=False).encode()


class Feasibility(unittest.TestCase):
    def test_original_approval_and_joint_bound(self):
        x = f.fixed_report(RAW, NOW)
        self.assertEqual(x['owner_source_sha256'], '6633f38e0ba4a05961d5f1b5836e2a65e87791755830f60a885577fa1c6b6f4c')
        self.assertEqual(x['owner_cap_micro_cny'], 1600000)
        self.assertEqual(x['original_independent_rectangle_reservation_micro_cny'], 2162688)
        self.assertEqual(x['joint_capacity_maximum_micro_cny'], 2146304)
        self.assertEqual(x['overreservation_removed_by_joint_arithmetic_micro_cny'], 16384)
        self.assertEqual(x['status'], 'HELD_NO_AUTHENTICATED_NARROW_INPUT_BOUND')
        self.assertFalse(x['provider_send_permitted'])
        self.assertFalse(x['existing_dispatch_guard_changed'])

    def test_output_only_reduction_cannot_close_current_cap(self):
        rows = f.fixed_report(RAW, NOW)['output_only_profiles']
        self.assertTrue(all(not row['within_original_owner_cap'] for row in rows))
        self.assertEqual(rows[0]['maximum_micro_cny'], 2097158)
        self.assertTrue(all(row['actual_input_tokens'] is None for row in rows))

    def test_required_bound_and_one_token_over_boundary(self):
        n = f.required_input_bound(1600000)
        self.assertEqual(n, 767232)
        self.assertEqual(f.peak_ceiling(conditional_input_cap=n)['maximum_micro_cny'], 1600000)
        self.assertEqual(f.peak_ceiling(conditional_input_cap=n+1)['maximum_micro_cny'], 1600002)
        self.assertFalse(f.peak_ceiling(conditional_input_cap=n)['provider_send_permitted'])

    def test_eight_is_limit_not_eight_requests_allocated(self):
        self.assertEqual(f.required_input_bound(1600000, physical_sends=8), 67232)
        self.assertEqual(f.peak_ceiling(physical_sends=8)['maximum_micro_cny'], 8*2146304)
        self.assertEqual(f.fixed_report(RAW, NOW)['physical_sends'], 0)

    def test_joint_ceiling_covers_boundary_cases(self):
        for cap in (1, 512, 8192):
            ceiling = f.peak_ceiling(cap)['maximum_micro_cny']
            for out in (0, 1, cap):
                for inp in (0, 1, f.MODEL_CONTEXT-out):
                    self.assertLessEqual(2*inp + 8*out, ceiling)
            self.assertEqual(ceiling, 2*f.MODEL_CONTEXT+6*cap)

    def test_proposed_cap_does_not_become_authorization(self):
        for cap in ('2.17', '2.146304', '999.00'):
            x = json.loads(RAW); x['total_fee_cap'] = cap
            with self.assertRaisesRegex(ValueError, 'unbound_owner_source'):
                f.fixed_report(json.dumps(x).encode(), NOW)

    def test_expiry_is_original_not_r2_engineering_window(self):
        self.assertEqual(f.fixed_report(RAW, datetime(2026,10,10,0,0,tzinfo=timezone.utc))['status'],
            'HELD_ORIGINAL_APPROVAL_EXPIRED')
        self.assertEqual(f.fixed_report(RAW, datetime(2026,10,9,23,59,59,tzinfo=timezone.utc))['status'],
            'HELD_NO_AUTHENTICATED_NARROW_INPUT_BOUND')
        self.assertEqual(f.fixed_report(RAW, datetime(2026,10,8,23,0,tzinfo=timezone.utc))['status'],
            'HELD_BEFORE_ORIGINAL_INTERVAL')
        with self.assertRaises(ValueError): f.fixed_report(RAW, datetime(2026,10,9))

    def test_non_integer_nan_bool_zero_negative_and_too_large_reject(self):
        for x in (True, False, 0, -1, 8193, 1.0, float('nan'), float('inf'), '8192', None):
            with self.subTest(x=x), self.assertRaises(ValueError): f.peak_ceiling(x)
        for x in (True, 0, 9, 1.0, '1'):
            with self.subTest(sends=x), self.assertRaises(ValueError): f.peak_ceiling(physical_sends=x)
        for x in (True, 0, f.MODEL_CONTEXT+1, 1.5):
            with self.assertRaises(ValueError): f.peak_ceiling(conditional_input_cap=x)

    def test_duplicate_and_nonfinite_json_reject(self):
        for raw in (b'{"n":1,"n":2}', b'{"n":NaN}', b'{"n":Infinity}'):
            with self.assertRaises(ValueError): f.strict(raw)

    def test_actual_original_wire_contract_rejects_invented_input_caps(self):
        for name in ('max_input_tokens','context_window','context_length','max_context_tokens',
                     'input_token_limit','context_management','truncation'):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, 'wire_model_fields'):
                w.wire(synthetic_wire(**{name:65536}), 'SYNTHETIC_GOVERNANCE')

    def test_lower_output_is_supported_but_does_not_prove_input(self):
        self.assertEqual(w.wire(synthetic_wire(max_tokens=1), 'SYNTHETIC_GOVERNANCE')['max_tokens'], 1)
        self.assertGreater(f.peak_ceiling(1)['maximum_micro_cny'], 1600000)

    def test_message_utf8_size_does_not_set_token_proof(self):
        body = json.loads(synthetic_wire())
        body['messages'][0]['content'] = '合成\U0001f600'*64
        self.assertIsInstance(w.wire(json.dumps(body,ensure_ascii=False).encode(), 'SYNTHETIC_GOVERNANCE'), dict)
        report = f.fixed_report(RAW, NOW)
        self.assertTrue(all(not row['narrower_input_bound_proved'] for row in report['output_only_profiles']))

    def test_original_wire_rejects_tools_auxiliary_wrong_model_and_output_drift(self):
        for extra in ({'tools':[{'type':'function'}]}, {'model':'deepseek-v4-pro'}, {'max_tokens':8193},
                      {'messages':[{'role':'system','content':'x'},{'role':'user','content':'AUXILIARY'}]}):
            with self.subTest(extra=extra), self.assertRaises(RuntimeError):
                w.wire(synthetic_wire(**extra), 'SYNTHETIC_GOVERNANCE')

    def test_same_offline_report_replay_never_consumes_or_refunds(self):
        before = {str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in str(p)}
        for _ in range(2):
            x = f.fixed_report(RAW, NOW)
            self.assertIsNone(x['actual_charge_micro_cny'])
            self.assertFalse(x['automatic_retry'])
            self.assertEqual(x['physical_sends'], 0)
        after = {str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in str(p)}
        self.assertEqual(before, after)
        self.assertNotIn('openai', sys.modules)
        self.assertNotIn('run_agent', sys.modules)

    def test_fixed_cli_held_and_no_execute_or_inspect_path(self):
        script = str(BASE/'runtime/fee_feasibility.py')
        for args in (['--offline-report'], ['--execute'], ['--inspect-request'], ['--offline-report','--cap','2.17']):
            r = subprocess.run([sys.executable,'-I','-B',script,*args], capture_output=True, text=True, timeout=5)
            self.assertEqual(r.returncode, 2)
            self.assertFalse(json.loads(r.stdout)['provider_send_permitted'])


if __name__ == '__main__': unittest.main(verbosity=2)
