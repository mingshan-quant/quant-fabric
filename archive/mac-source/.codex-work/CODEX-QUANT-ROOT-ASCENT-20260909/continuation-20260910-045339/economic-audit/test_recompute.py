"""Pure/synthetic negative controls plus exact retained development evidence."""
import copy
from decimal import Decimal as D
import io
import json
from pathlib import Path
import random
import unittest
import zipfile

import recompute as a


class RecomputeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=a.audit()
        cls.raw_run=a.load_run('v9')
        archive=a.old.checked_file(a.old.INPUT_ARCHIVE,a.old.PINS['input_container'])
        members=a.old.read_members(archive,{c['artifact_path'] for c in cls.raw_run['manifest']['components']})
        cls.data={c['component']:a.parse(members[c['artifact_path']]) for c in cls.raw_run['manifest']['components']}

    def account(self,trade=None,funding=None,marks=None,contract=None):
        return a.accounting(trade or copy.deepcopy(self.raw_run['native']['trades'][0]),
                            self.data['funding'] if funding is None else funding,
                            {r[0]:r for r in self.data['mark']} if marks is None else marks,
                            contract or self.raw_run['cash']['contract'])

    def test_raw_v7_totals(self):
        t=self.result['versions']['v7']['totals']
        self.assertEqual(t['native_net'],D('14.91371551'))
        self.assertEqual(t['net_after_slippage'],D('14.24182361'))
        self.assertEqual(t['stress_net'],D('13.56993171'))

    def test_raw_v9_totals(self):
        t=self.result['versions']['v9']['totals']
        self.assertEqual(t['price_pnl'],D('-8.5686'))
        self.assertEqual(t['fees'],D('.6681355'))
        self.assertEqual(t['native_net'],D('-9.55057941'))
        self.assertEqual(t['net_after_slippage'],D('-10.21871491'))
        self.assertEqual(t['stress_net'],D('-10.88685041'))

    def test_all_funding_events_reconcile_not_just_native_aggregates(self):
        self.assertEqual(self.result['versions']['v7']['funding_events'],130)
        self.assertEqual(self.result['versions']['v9']['funding_events'],131)
        for version in self.result['versions'].values():
            for row in version['rows']:
                self.assertLess(abs(row['funding_pnl']-row['native_funding_pnl']),D('1e-15'))

    def test_funding_sign_mutation_rejected(self):
        trade=copy.deepcopy(self.raw_run['native']['trades'][0])
        trade['funding_fees']=-trade['funding_fees']
        with self.assertRaisesRegex(ValueError,'funding_reconciliation'):self.account(trade)

    def test_missing_mark_rejected(self):
        with self.assertRaisesRegex(ValueError,'missing_funding_mark'):self.account(marks={})

    def test_boundary_funding_is_not_guessed(self):
        t=self.raw_run['native']['trades'][0]
        with self.assertRaisesRegex(ValueError,'ambiguous_funding_boundary'):
            self.account(funding=[[t['open_timestamp'],D('.01')]])

    def test_profit_mutation_rejected(self):
        t=copy.deepcopy(self.raw_run['native']['trades'][0]);t['profit_abs']+=D('.000001')
        with self.assertRaisesRegex(ValueError,'native_round8'):self.account(t)

    def test_fee_schedule_mutation_rejected(self):
        t=copy.deepcopy(self.raw_run['native']['trades'][0]);t['fee_close']=D('.0004')
        with self.assertRaisesRegex(ValueError,'fee_schedule'):self.account(t)

    def test_margin_notional_confusion_rejected(self):
        t=copy.deepcopy(self.raw_run['native']['trades'][0]);t['stake_amount']=D(100)
        with self.assertRaisesRegex(ValueError,'stake_reconciliation'):self.account(t)

    def test_order_timestamp_mutation_rejected(self):
        t=copy.deepcopy(self.raw_run['native']['trades'][0]);t['orders'][0]['order_filled_timestamp']+=1000
        with self.assertRaisesRegex(ValueError,'order_identity'):self.account(t)

    def test_order_reordering_is_identity_safe(self):
        t=copy.deepcopy(self.raw_run['native']['trades'][0]);t['orders'].reverse()
        self.assertEqual(self.account(t),self.account())

    def test_pairing_invariant_to_both_list_orders(self):
        x=copy.deepcopy(self.result['versions']['v7']['rows']);y=copy.deepcopy(self.result['versions']['v9']['rows'])
        expected=a.compare(x,y)
        random.Random(7).shuffle(x);random.Random(9).shuffle(y)
        self.assertEqual(a.compare(x,y),expected)

    def test_summary_rows_are_matched_without_list_position(self):
        rows=self.raw_run['cash']['trades']
        self.assertEqual(a.unique_by(rows,a.identity),a.unique_by(list(reversed(rows)),a.identity))

    def test_duplicate_trade_identity_rejected(self):
        row=self.result['versions']['v7']['rows'][0]
        with self.assertRaisesRegex(ValueError,'duplicate_trade_identity'):a.unique_by([row,row],a.identity)

    def test_pairing_is_four_plus_one_plus_two_each_not_seven_pairs(self):
        p=self.result['pairing']
        self.assertEqual({k:len(v) for k,v in p.items()},
            {'exact_intervals':4,'same_entry_different_exit':1,'v7_unmatched':2,'v9_unmatched':2})
        self.assertEqual(p['same_entry_different_exit'][0]['v9']['exit_reason'],'stop_loss')
        self.assertEqual(p['same_entry_different_exit'][0]['v9']['hold_hours'],41)

    def test_no_native_trade_id_is_fabricated(self):
        for version in self.result['versions'].values():
            self.assertFalse(version['native_trade_ids_present'])
            for row in version['rows']:
                self.assertIsNone(row['native_trade_id'])
                self.assertEqual(len(row['derived_audit_key_not_native_id']),64)

    def test_equal_interval_signed_price_and_funding_cancel(self):
        for pair in self.result['pairing']['exact_intervals']:
            x,y=pair['v7'],pair['v9']
            self.assertEqual(x['price_pnl']+y['price_pnl'],0)
            self.assertEqual(x['funding_pnl']+y['funding_pnl'],0)
            self.assertEqual(x['fees'],y['fees'])

    def test_stress_replaces_base_does_not_stack(self):
        for version in self.result['versions'].values():
            t=version['totals']
            self.assertEqual(t['stress_net'],t['native_net']-t['stress_slippage_cost'])
            self.assertNotEqual(t['stress_net'],t['net_after_slippage']-t['stress_slippage_cost'])

    def test_synthetic_1972_1944_is_same_schedule_not_stress_switch(self):
        s=a.synthetic_f3()
        self.assertEqual(s['old_gate'],D('19.72'))
        self.assertEqual(s['correct_same_schedule_gate'],D('19.44'))
        self.assertEqual(s['separate_alternative_stress'],D('18.85'))
        self.assertTrue(s['old_gate']>s['threshold']>s['correct_same_schedule_gate'])
        self.assertTrue(s['correct_same_schedule_gate']>D(19)>s['separate_alternative_stress'])

    def test_duplicate_json_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate_json_key'):a.parse(b'{"x":1,"x":2}')

    def test_nonfinite_json_rejected(self):
        with self.assertRaisesRegex(ValueError,'nonfinite_json'):a.parse(b'{"x":NaN}')

    def test_capsule_member_tamper_rejected(self):
        run=self.raw_run;buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for name,raw in run['members'].items():z.writestr(name,raw+b' ' if name=='stats.json' else raw)
        with self.assertRaisesRegex(ValueError,'source_member_hash'):a.old.validate_capsule(buf.getvalue())

    def test_full_zip_scope_not_promoted_from_capsules(self):
        for version in self.result['versions'].values():
            self.assertFalse(version['original_full_zip']['independently_read'])

    def test_no_budget_or_economic_authority_created(self):
        self.assertFalse(self.result['formal_acceptance'])
        self.assertEqual(self.result['new_experiments'],0)
        self.assertEqual(self.result['new_independent_positive_evidence'],0)
        hub=json.loads((a.HERE/'hub_snapshot.json').read_bytes())
        self.assertFalse(hub['canonical_query_truncated'])
        v9=next(p['document'] for p in hub['programs'] if p['document']['program_id'].endswith('-v9'))
        self.assertEqual(v9['continuation_lineage']['old_attempts_charged']+v9['budget']['max_executions'],6)
        self.assertFalse(v9['continuation_lineage']['cross_program_counter_enforced_by_this_json'])


if __name__=='__main__':
    unittest.main(verbosity=2)
