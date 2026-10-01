"""Read-only independent review of Hermes' display delta; isolated local fixtures."""
import ast
import copy
from datetime import datetime, timezone
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
from fractions import Fraction
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;REMOTE=HERE/'remote'
sys.dont_write_bytecode=True
sys.path.insert(0,str(REMOTE/'10_scripts'))
import reporting_dimensions as dims
import operating_report as report
import reporting_snapshot as snapshot
DAILY=REMOTE/'04_reports/operating_daily/qf-daily-20260914-bj0600'
R1=json.loads((DAILY/'revisions/0001.json').read_bytes())
R2=json.loads((DAILY/'revisions/0002.json').read_bytes())
DATA={}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def frac(v):return Fraction(int(v['numerator']),int(v['denominator']))
def encoded(v):return {'numerator':str(v.numerator),'denominator':str(v.denominator),'exact_decimal':None}
def exact_round(v,dp=6):
    """Integer HALF_EVEN reference: no preliminary Decimal/float rounding."""
    sign='-' if v<0 else '';q,r=divmod(abs(v.numerator)*10**dp,v.denominator)
    if 2*r>v.denominator or (2*r==v.denominator and q%2):q+=1
    return f'{sign}{q//10**dp}.{q%10**dp:0{dp}d}'

tree=ast.parse((REMOTE/'10_scripts/reporting_dimensions.py').read_text())
fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='amount')
namespace={'number':dims.number,'Decimal':Decimal,'UNKNOWN':snapshot.UNKNOWN}
exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'captured_amount_AST','exec'),namespace)
amount=namespace['amount']

spec=importlib.util.spec_from_file_location('hermes_preimage_dimensions',REMOTE/'13_cold_archives/reporting_dimensions_preimage_20260914C1.py')
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)

class Arithmetic(unittest.TestCase):
    def test_exact_equations_then_six_decimal_render(self):
        cash=R2['seven_dimensions']['development_results'][0]['paired_cashflow']
        result={}
        for case,values in cash['cases'].items():
            totals={arm:{k:frac(v) for k,v in row.items()} for arm,row in values['arm_totals'].items()}
            for arm,v in totals.items():
                self.assertEqual(v['net'],v['gross_filled']-v['fees']+v['funding'])
                self.assertEqual(v['fees'],v['entry_fee']+v['exit_fee'])
                self.assertEqual(v['slippage_cost'],v['gross_reference']-v['gross_filled'])
                self.assertEqual(v['net'],v['gross_reference']-v['slippage_cost']-v['fees']+v['funding'])
                self.assertEqual(amount(values['arm_totals'][arm]['net']),exact_round(v['net']))
            a,b=cash['arms'];delta=totals[b]['net']-totals[a]['net']
            self.assertEqual(delta,frac(values['second_minus_first_net']))
            self.assertEqual(amount(values['second_minus_first_net']),exact_round(delta))
            display_difference=Decimal(exact_round(totals[b]['net']))-Decimal(exact_round(totals[a]['net']))
            result[case]={'arms':{arm:{k:exact_round(v,12) for k,v in row.items()} for arm,row in totals.items()},
                          'display6':{arm:exact_round(row['net']) for arm,row in totals.items()},
                          'exact_delta_display6':exact_round(delta),'exact_delta_display12':exact_round(delta,12),
                          'difference_of_displayed_arms':str(display_difference),
                          'equation_residuals_exact':'0/1',
                          'full_exact_source':'revisions/0002.json:seven_dimensions.development_results[0].paired_cashflow'}
        DATA['arithmetic']={'cases':result,'cashflow_identity':cash['result_sha256'],
                            'event_count':cash['event_count'],'legs_per_arm':cash['legs_per_arm'],
                            'proof_depth':'EXACT_RECOMPUTATION_FROM_SEALED_TOTAL_FRACTIONS_NOT_NEW_TRADE_EXECUTION'}

    def test_revision_economic_amounts_unchanged(self):
        self.assertEqual(R1['seven_dimensions']['development_results'],R2['seven_dimensions']['development_results'])
        self.assertEqual(R1['window'],R2['window']);self.assertEqual(R1['seal'],R2['seal'])
        self.assertNotEqual(R1['source_identity'],R2['source_identity'])
        self.assertNotEqual(R1['seven_dimensions']['capacity_observation'],R2['seven_dimensions']['capacity_observation'])
        DATA['revision_scope']={'same_cashflow':True,'same_window_and_seal':True,'entire_snapshot_same':False,
                                'old_source_identity':R1['source_identity'],'new_source_identity':R2['source_identity'],
                                'old_as_of':R1['as_of'],'new_as_of':R2['as_of']}

    def test_actual_renderers_reproduce_exact_old_and_new_bytes(self):
        with patch.dict(sys.modules,{'reporting_dimensions':old}):
            self.assertEqual(report.render_markdown(R1).encode(),(DAILY/'revisions/0001.md').read_bytes())
        self.assertEqual(report.render_markdown(R2).encode(),(DAILY/'revisions/0002.md').read_bytes())
        self.assertEqual((REMOTE/'04_reports/daily_report_20260914.md').read_bytes(),(DAILY/'revisions/0002.md').read_bytes())

    def test_patch_does_not_change_aggregation_functions(self):
        before=ast.parse((REMOTE/'13_cold_archives/reporting_dimensions_preimage_20260914C1.py').read_text())
        prior={n.name:ast.dump(n,include_attributes=False) for n in before.body if isinstance(n,ast.FunctionDef)}
        after={n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,ast.FunctionDef)}
        self.assertEqual(set(prior),set(after))
        self.assertEqual([name for name in prior if prior[name]!=after[name]],['render_dimensions'])

    def test_unknown_invalid_fraction_does_not_become_zero(self):
        for v in (None,{}, {'numerator':'not-a-number','denominator':'1'}, {'numerator':'1','denominator':'0'}):
            self.assertEqual(amount(v),snapshot.UNKNOWN)

    def test_counterexample_preliminary_decimal_rounding(self):
        v=Fraction(10000005,10000000)+Fraction(1,10**40)
        with localcontext() as ctx:
            ctx.prec=28;ctx.rounding=ROUND_HALF_EVEN
            actual=amount(encoded(v))
        reference=exact_round(v)
        self.assertEqual(reference,'1.000001');self.assertEqual(actual,'1.000000')
        DATA['rounding_counterexample']={'input':encoded(v),'actual':actual,'exact_HALF_EVEN':reference,
            'severity':'P2_BOUNDARY_PRESENTATION_DEFECT','current_real_six_values_affected':False}

    def test_decimal_context_can_break_same_renderer(self):
        v=R2['seven_dimensions']['development_results'][0]['paired_cashflow']['cases']['base']['arm_totals']['legacy']['net']
        with localcontext() as ctx:
            ctx.prec=6
            with self.assertRaises(Exception) as raised:amount(v)
        DATA['context_failure']={'context_precision':6,'error_class':type(raised.exception).__name__,
                                 'scope':'ISOLATED_CONTEXT_SENSITIVITY_NOT_OBSERVED_PRODUCTION_FAILURE'}

class Delivery(unittest.TestCase):
    def setUp(self):
        runtime=HERE/'test-runtime';runtime.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=runtime);self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.folder=self.root/'04_reports/operating_daily'/R2['report_id']
        shutil.copytree(DAILY,self.folder)
        self.clock=lambda:datetime.fromisoformat('2026-09-14T00:55:00+00:00')
    def test_current_rev2_passes_read_ready(self):
        r=report.read_ready(self.folder,snapshot.stamp(R2['window']['end']))
        self.assertEqual(r[0]['revision'],2)
    def test_valid_historical_rev1_rejected_by_current_renderer(self):
        pointer={'report_id':R1['report_id'],'source_identity':R1['source_identity'],
                 'json':{'path':'revisions/0001.json','sha256':sha(self.folder/'revisions/0001.json')},
                 'md':{'path':'revisions/0001.md','sha256':sha(self.folder/'revisions/0001.md')}}
        (self.folder/'current.json').write_bytes(snapshot.json_bytes(pointer))
        end=snapshot.stamp(R1['window']['end'])
        with patch.dict(sys.modules,{'reporting_dimensions':old}):
            self.assertEqual(report.read_ready(self.folder,end)[0]['revision'],1)
        self.assertIsNone(report.read_ready(self.folder,end))
        DATA['historical_readiness_regression']={'hashes_seal_window_valid':True,
            'with_generation_renderer':'READY','with_current_renderer':'NOT_READY',
            'path':'10_scripts/operating_report.py:read_ready current-render equality',
            'impact':'existing_only previous-window revision consumer refuses valid older-rendered pair; a never-sent old-rendered report can degrade'}
    def test_sent_rev1_blocks_rev2_sender_and_preserves_original(self):
        before={p.name:p.read_bytes() for p in (self.folder/'delivery.json',self.folder/'delivery_message.md')}
        def no_send(*args):self.fail('unexpected sender call')
        result=report.deliver(self.root,sender=no_send,now=self.clock)
        self.assertEqual(result['revision'],1);self.assertEqual(result['status'],'SENT')
        self.assertNotEqual(result['artifact']['md_sha256'],sha(self.folder/'revisions/0002.md'))
        self.assertEqual(before,{p.name:p.read_bytes() for p in (self.folder/'delivery.json',self.folder/'delivery_message.md')})
        DATA['revision_delivery']={'live_receipt_revision':1,'live_current_revision':2,
                                  'isolated_rev2_sender_calls':0,'old_receipt_unchanged':True}
    def test_stale_attempt_unknown_no_blind_retry(self):
        p=self.folder/'delivery.json';v=json.loads(p.read_bytes());v['status']='ATTEMPTING';p.write_bytes(snapshot.json_bytes(v))
        def no_send(*args):self.fail('unexpected replay')
        result=report.deliver(self.root,sender=no_send,now=self.clock)
        self.assertEqual(result['status'],'UNKNOWN');self.assertEqual(result['revision'],1)
    def test_initial_transport_ack_is_not_delivery_or_read_evidence(self):
        (self.folder/'delivery.json').unlink();calls=[]
        def sender(path,timeout):
            calls.append({'sha256':sha(path),'timeout':timeout})
            return {'success':True,'message_id':'SYNTHETIC_FIXTURE_ONLY','delivered':None,'verified':None}
        result=report.deliver(self.root,sender=sender,now=self.clock)
        self.assertEqual(len(calls),1);self.assertEqual(result['revision'],2);self.assertEqual(result['status'],'SENT')
        self.assertIsNone(result['transport_receipt']['delivered']);self.assertIsNone(result['transport_receipt']['verified'])
        self.assertEqual(calls[0]['sha256'],sha(self.folder/'revisions/0002.md'))
        DATA['transport_strength']={'live_receipt_status':'SENT','success':True,'message_id_present':True,
                                   'delivered':None,'verified':None,'body_readback':False,'human_read':False,
                                   'proof':'INSTALLED_TRANSPORT_ACK_NOT_END_USER_FULL_BODY_RECEIPT'}
    def test_explicit_unknown_or_false_receipt_not_sent(self):
        for response in ({'success':True,'message_id':'fixture','delivered':False},
                         {'success':True,'message_id':'fixture','verified':False},
                         {'success':True,'message_id':'fixture','unverified':True},
                         {'success':True,'message_id':'fixture','skipped':True},
                         {'success':True}):
            (self.folder/'delivery.json').unlink(missing_ok=True)
            self.assertEqual(report.deliver(self.root,sender=lambda *a:response,now=self.clock)['status'],'UNKNOWN')

if __name__=='__main__':
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    DATA.update({'scope':'INDEPENDENT_REVIEW_OF_HERMES_DISPLAY_PATCH_ONLY_NOT_GLOBAL_ACCEPTANCE',
                 'reviewer_did_not_implement_Hermes_delta':True,'production_writes':0,'real_sends':0,'economic_executions':0,
                 'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
                 'all_audit_assertions_passed':result.wasSuccessful(),'output':stream.getvalue()})
    dest=HERE/('audit-tests-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with dest.open('x') as f:json.dump(DATA,f,ensure_ascii=True,indent=2)
    print(stream.getvalue());print(json.dumps({'receipt':str(dest),'sha256':sha(dest),'results':{k:v for k,v in DATA.items() if k!='output'}},ensure_ascii=False))
    raise SystemExit(not result.wasSuccessful())
