import ast,copy,hashlib,importlib.util,json,sys,unittest
from decimal import Decimal
from pathlib import Path
X=Path(__file__).resolve().parent
def load(name,p):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
old=load('old_cashflow',X/'preimage/10_scripts/qf_research_cashflow.py')
new=load('new_cashflow',X/'candidate/qf_research_cashflow.py')
RAW=(X/'received/stats.json').read_bytes()
REQUEST=json.loads(max(X.glob('custody-probe-*.json')).read_bytes())['request']
PARAMS=REQUEST['original_task']['params'];STRATEGY=PARAMS['strategy_class']

class ParserFix(unittest.TestCase):
    def test_actual_original_repro_and_fix(self):
        self.assertEqual(hashlib.sha256(RAW).hexdigest(),'15a12675c1ffb735d7e3c071bfaa3d35a5877bdf84fc29ec6094fdb321bc4f34')
        with self.assertRaisesRegex(old.CashflowError,'numeric_bound_exceeded'):old.load_export_bytes(RAW)
        got=new.load_export_bytes(RAW)
        self.assertEqual(len(got['strategy'][STRATEGY]['trades']),130)
        self.assertEqual(got['strategy'][STRATEGY]['exit_reason_summary'][3]['p_value'],Decimal('4.514436253738811E-21'))

    def test_actual_cost_after_accounting(self):
        got=new.build_cashflow_evidence(new.load_export_bytes(RAW),STRATEGY,PARAMS)
        self.assertEqual(got['status'],'VALID',got)

    def test_unchanged_money_and_contract_ast(self):
        def funcs(p):return {x.name:ast.dump(x) for x in ast.parse(p.read_text()).body if isinstance(x,ast.FunctionDef)}
        a=funcs(X/'preimage/10_scripts/qf_research_cashflow.py');b=funcs(X/'candidate/qf_research_cashflow.py')
        for k in a:
            if k!='_validate_tree':self.assertEqual(a[k],b[k],k)

    def test_money_still_rejects_high_scale(self):
        for number in ('4.514436253738811E-21','1e-33','1e25','1e350','1e-351','NaN','Infinity'):
            with self.subTest(number=number):
                with self.assertRaises(new.CashflowError):new._number(number,'trade.amount')

    def test_export_boundaries(self):
        for number in ('1e-350','1e-324','4.514436253738811e-21','1e24'):
            new.load_export_bytes(('{"metric":'+number+'}').encode())
        for number in ('1e-351','1e25','NaN','Infinity','123456789012345678901234567890123.0'):
            with self.subTest(number=number):
                with self.assertRaises(new.CashflowError):new.load_export_bytes(('{"metric":'+number+'}').encode())
        for raw in (b'{"x":1,"x":2}',b'{"x":"'+b'x'*4097+b'"}'):
            with self.assertRaises(new.CashflowError):new.load_export_bytes(raw)

    def test_actual_monetary_mutation_rejected(self):
        got=new.load_export_bytes(RAW)
        for field in ('amount','open_rate','close_rate','fee_open','fee_close'):
            val=copy.deepcopy(got);val['strategy'][STRATEGY]['trades'][0][field]=Decimal('1e-33')
            report=new.build_cashflow_evidence(val,STRATEGY,PARAMS)
            self.assertNotEqual(report['status'],'VALID',field)

    def test_replay_determinism(self):
        reports=[new.build_cashflow_evidence(new.load_export_bytes(RAW),STRATEGY,PARAMS) for _ in range(3)]
        self.assertEqual(reports[0],reports[1]);self.assertEqual(reports[1],reports[2])

if __name__=='__main__':unittest.main(verbosity=2)
