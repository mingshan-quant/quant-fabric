import copy
import json
from pathlib import Path
import unittest
from economic_truth import reconcile, feedback_economics, compare_value, number

DATA = json.loads((Path(__file__).parent/'raw-recomputation.json').read_bytes())['children']


class TruthTests(unittest.TestCase):
    def test_original_cashflows_match(self):
        for child in DATA.values():
            self.assertEqual(reconcile(child)['economic_execution_delta'], 0)

    def test_true_negative_is_valid_not_fabricated(self):
        for child in DATA.values():
            result=feedback_economics(child['cashflow'])
            self.assertEqual(result['status'],'VALID')
            self.assertLess(number(result['cashflow']['net_after_slippage']),0)
            self.assertEqual(result['sample_class'],'DEVELOPMENT_EXPOSED')

    def test_same_basis_rank_only(self):
        a,b,c=[feedback_economics(DATA[k]['cashflow']) for k in ['01','02','03']]
        for key in ['native_profit_abs','net_after_slippage','stress_net']:
            self.assertGreater(compare_value(a,key,c,key),0)
            self.assertGreater(compare_value(c,key,b,key),0)

    def test_mixed_basis_rejected(self):
        a,b=[feedback_economics(DATA[k]['cashflow']) for k in ['01','02']]
        with self.assertRaisesRegex(ValueError,'incomparable'):
            compare_value(a,'net_after_slippage',b,'native_profit_abs')

    def test_currency_and_unknown_currency_rejected(self):
        a=feedback_economics(DATA['01']['cashflow']);b=copy.deepcopy(a)
        for currency in ['BTC','UNKNOWN']:
            b['currency']=currency
            with self.assertRaises(ValueError):compare_value(a,'stress_net',b,'stress_net')

    def test_changed_cost_policy_rejected(self):
        a=feedback_economics(DATA['01']['cashflow']);b=copy.deepcopy(a)
        b['cost_policy']['slippage']['open_rate']='0'
        with self.assertRaisesRegex(ValueError,'cost_policy'):compare_value(a,'stress_net',b,'stress_net')

    def test_missing_stress_unknown_not_zero(self):
        x=copy.deepcopy(DATA['02']['cashflow']);del x['totals']['stress_net']
        r=feedback_economics(x)
        self.assertEqual(r['status'],'UNAVAILABLE');self.assertEqual(r['cashflow'],{})

    def test_nonfinite_or_boolean_money(self):
        for value in [True,None,'NaN','Infinity','-Infinity']:
            with self.assertRaises(ValueError):number(value)

    def test_bad_trade_mutation_rejected(self):
        x=copy.deepcopy(DATA['03']);x['native_trades'][0]['amount']='1'
        with self.assertRaises(ValueError):reconcile(x)

    def test_tampered_totals_rejected(self):
        x=copy.deepcopy(DATA['02']);x['cashflow']['totals']['stress_net']='0'
        with self.assertRaisesRegex(ValueError,'total_mismatch'):reconcile(x)

    def test_transaction_mutation_rejected(self):
        x=copy.deepcopy(DATA['01']);x['cashflow']['transactions'][0]['cashflow']='0'
        with self.assertRaisesRegex(ValueError,'conservation'):reconcile(x)

    def test_funding_is_not_pure_price_gross(self):
        r=reconcile(DATA['03'])
        self.assertNotEqual(r['pure_price_gross'],r['price_plus_signed_funding_before_fees'])
        self.assertEqual(r['pure_price_gross'],'-9.4555')

    def test_stress_is_alternative_not_double_cost(self):
        c=DATA['02']['cashflow'];t=c['totals']
        stress=number(t['native_profit_abs'])-number(t['stress_slippage_open'])-number(t['stress_slippage_close'])
        self.assertEqual(stress,number(t['stress_net']))
        self.assertNotEqual(stress,number(t['net_after_slippage'])-number(t['stress_slippage_open'])-number(t['stress_slippage_close']))

    def test_replay_identical_no_input_mutation(self):
        before=json.dumps(DATA,sort_keys=True)
        a={k:reconcile(v)for k,v in DATA.items()};b={k:reconcile(v)for k,v in DATA.items()}
        self.assertEqual(a,b);self.assertEqual(before,json.dumps(DATA,sort_keys=True))


if __name__=='__main__':unittest.main()
