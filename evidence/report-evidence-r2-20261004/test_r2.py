"""New bounded r2 regressions only; synthetic facts and temporary local reports.

Real generate/locks/CAS/correction staging are exercised ONLY inside TemporaryDirectory,
with collector/project/render explicitly substituted. No send, model, Hub or live report.
"""
import ast
import copy
import hashlib
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'candidate'))
sys.path.insert(0, str(HERE / 'fixtures'))
import operating_report as R
import reporting_evidence as E
import reporting_snapshot as S
from legacy_closed_fact_identity import closed_fact_identity as LEGACY
from r1_closed_fact_identity import closed_fact_identity as R1
from reproduce_r1 import report, fact, WINDOW
from source_cases import observe

END, NOW = WINDOW['end'], '2026-10-03T22:05:00+00:00'
def text(value, length):
    return str(value)[:length]
def view(facts):
    result = report(facts)
    result.update(as_of=NOW, source_identity='4'*64)
    return result

class R2(unittest.TestCase):
    def test_legacy_missing_empty_and_disconnected_identity_exact(self):
        base = report()
        expected = LEGACY(base)
        for status in ['READ', 'FIELD_NOT_CONNECTED', 'SOURCE_UNAVAILABLE_OR_UNVERIFIED']:
            empty = report([]); empty['owner_evidence']['status'] = status
            self.assertEqual(R.closed_fact_identity(empty), expected)
        self.assertEqual(R.closed_fact_identity(base), expected)
        self.assertNotEqual(R1(base), R1(report([])))

    def test_order_is_irrelevant_for_all_permutations(self):
        facts = [fact(), fact('SYNTHETIC_B', 'READY'), fact('SYNTHETIC_C', 0)]
        expected = R.closed_fact_identity(report(facts))
        for ordered in itertools.permutations(facts):
            self.assertEqual(R.closed_fact_identity(report(list(ordered))), expected)
        self.assertNotEqual(R1(report(facts)), R1(report(facts[::-1])))

    def test_read_and_provenance_churn_not_business_fact(self):
        a = fact(); b = copy.deepcopy(a)
        b.update(known_at=NOW, selectors={'value':['new_envelope','value']}, source_size_bytes=999,
                 source={'path':'04_reports/SYNTHETIC_relocated.json','sha256':'2'*64},
                 independent_signature_reverified=False, late_known=True, closed_window_count_increment=False)
        self.assertEqual(R.closed_fact_identity(report([a])), R.closed_fact_identity(report([b])))
        self.assertEqual(report([b])['owner_evidence']['facts'][0]['known_at'], NOW)
        absent = fact(); null = fact(); null['unit'] = None
        self.assertEqual(R.closed_fact_identity(report([absent])),R.closed_fact_identity(report([null])))

    def test_new_changed_and_withdrawn_facts_detected(self):
        empty, a, both = report([]), report([fact()]), report([fact(),fact('SYNTHETIC_B')])
        self.assertNotEqual(R.closed_fact_identity(empty), R.closed_fact_identity(a))
        self.assertNotEqual(R.closed_fact_identity(a), R.closed_fact_identity(both))
        self.assertNotEqual(R.closed_fact_identity(a), R.closed_fact_identity(empty))
        for key,value in [('id','NEW'),('category','owner_action'),('scope','NEW_SCOPE'),
                          ('event_at','2026-10-03T20:01:00+00:00'),('status','NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE'),
                          ('value','REVOKED'),('unit','CNY')]:
            changed = fact();changed[key] = value
            self.assertNotEqual(R.closed_fact_identity(a),R.closed_fact_identity(report([changed])),key)

    def test_unknown_and_postseal_not_closed_facts_late_known_is(self):
        for status in ['NOT_KNOWN_AT_CUTOFF','FIELD_NOT_CONNECTED','SOURCE_UNAVAILABLE_OR_UNVERIFIED']:
            unknown = fact();unknown['status'] = status
            self.assertEqual(R.closed_fact_identity(report([unknown])),R.closed_fact_identity(report()))
        current = fact();current['period']='CURRENT_OR_LATER_CONTEXT_NOT_CLOSED_WINDOW'
        self.assertEqual(R.closed_fact_identity(report([current])),R.closed_fact_identity(report()))
        self.assertNotEqual(R.closed_fact_identity(report([fact()])),R.closed_fact_identity(report()))
        historical = fact();historical['period']='HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT'
        self.assertNotEqual(R.closed_fact_identity(report([historical])),R.closed_fact_identity(report()))

    def test_canonical_changes_and_retrospective_metrics_still_material(self):
        a=report([]);b=report([]);b['changes']=[{'event_id':'SYNTHETIC_CHANGE','value':1}]
        self.assertNotEqual(R.closed_fact_identity(a),R.closed_fact_identity(b))
        a['seven_dimensions']={'retrospective':{'1d':{'metrics':{'m':{'value':1}},'economic_results':[],
            'coverage_complete':True,'economic_coverage_complete':False}}}
        b=copy.deepcopy(a);b['seven_dimensions']['retrospective']['1d']['metrics']['m']['value']=2
        self.assertNotEqual(R.closed_fact_identity(a),R.closed_fact_identity(b))
        self.assertEqual(R.closed_fact_identity(a),LEGACY(a))

    def test_firstscreen_relevance_and_counts_order_independent_readonly(self):
        history=fact('HISTORY','OLD');history.update(category='owner_action',period='HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT')
        unknown=fact('UNKNOWN',None);unknown.update(category='owner_action',status='FIELD_NOT_CONNECTED')
        pending=fact('PENDING','SYNTHETIC_REVIEW_REQUIRED');pending['category']='owner_action'
        lines=[]
        for fs in itertools.permutations([history,unknown,pending]):
            data=view(list(fs));before=copy.deepcopy(data)
            line=next(l for l in E.summary_lines(data,text) if 'Owner动作原件' in l)
            self.assertIn('SYNTHETIC_REVIEW_REQUIRED',line)
            self.assertIn('共3条',line);self.assertIn('其余2条见JSON',line)
            self.assertIn('本窗2/封口后0/历史1/时窗未接0；状态未知1',line)
            self.assertEqual(data,before);lines.append(line)
        self.assertEqual(len(set(lines)),1)

    def test_firstscreen_newest_then_native_id_tiebreak(self):
        a,b=fact('B','VALUE_B'),fact('A','VALUE_A')
        self.assertIn('VALUE_A',E.summary_lines(view([a,b]),text)[0])
        a['event_at']='2026-10-03T20:01:00+00:00'
        self.assertIn('VALUE_B',E.summary_lines(view([b,a]),text)[0])

    def bill_view(self, *, billed=True):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            def write(path,doc):
                raw=S.json_bytes(doc);q=root/path;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(raw)
                return {'path':path,'sha256':hashlib.sha256(raw).hexdigest()}
            ref=write('04_reports/SYNTHETIC_UNPAID.json',{'identity':'UNPAID','value':80,'event_at':'2026-10-03T20:00:00Z',
                'known_at':'2026-10-03T21:00:00Z','scope':'SYNTHETIC_ONLY','unit':'CNY','is_billed_cost':billed,'payment_status':'UNPAID','synthetic':True})
            row={'id':'UNPAID','category':'actual_api_cost','scope':'SYNTHETIC_ONLY','source':ref,
                 'fields':{k:[k] for k in ['identity','value','event_at','known_at','scope','unit','is_billed_cost']}}
            index=write('04_reports/SYNTHETIC_INDEX.json',{'schema':E.SCHEMA,'records':[row]})
            evidence=E.read_sources(root,index,observed_at=NOW)
            data=view([]);data['owner_evidence_input']=evidence;data['owner_evidence']=E.project(data,evidence)
            return data

    def test_unpaid_bill_cannot_be_called_cash_paid(self):
        data=self.bill_view();f=data['owner_evidence']['facts'][0]
        self.assertEqual(f['status'],'SOURCE_REPORTED');self.assertEqual(f['value'],80)
        line=next(l for l in E.summary_lines(data,text) if '账单金额' in l)
        self.assertIn('80 CNY',line);self.assertIn('付款未验证',line);self.assertIn('本窗原件',line)
        self.assertNotIn('实付',line);self.assertNotIn('已支付',line)

    def test_estimate_stays_unknown_and_not_bill_or_payment(self):
        data=self.bill_view(billed=False)
        self.assertEqual(data['owner_evidence']['facts'][0]['status'],'FIELD_NOT_CONNECTED')
        line=next(l for l in E.summary_lines(data,text) if '账单金额' in l)
        self.assertIn('UNKNOWN',line);self.assertNotIn('80 CNY',line)

    def test_scope_is_native_not_self_attested_by_index(self):
        f=observe(E,'adoption',0,index_scope='ALL_MISSION',coverage_complete=True)['facts'][0]
        self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')
        self.assertEqual(f['reason'],'NATIVE_SOURCE_SCOPE_MISSING_OR_MISMATCH')
        self.assertEqual(f['scope'],'SERVICE_A_ONLY');self.assertEqual(f['index_scope'],'ALL_MISSION')
        for options in [{'bind_scope':False},{'native_scope':None},{'native_scope':'OTHER_SERVICE'}]:
            f=observe(E,'adoption',0,coverage_complete=True,**options)['facts'][0]
            self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')

    def test_native_bounded_zero_adoption_without_complete_not_nonoccurrence(self):
        f=observe(E,'adoption',0,coverage_complete=True)['facts'][0]
        self.assertEqual(f['status'],'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE')
        self.assertEqual(f['scope'],'SERVICE_A_ONLY')
        f=observe(E,'adoption',0,coverage_complete=False)['facts'][0]
        self.assertEqual(f['status'],'SOURCE_REPORTED')

    def test_knowledge_scalar_score_and_wrong_units_not_field_coverage(self):
        for value,unit in [(87,'SCORE'),(0,'FIELDS'),({'known':7,'expected':10},'SCORE'),
                           ({'known':11,'expected':10},'FIELDS')]:
            f=observe(E,'knowledge_coverage',value,unit=unit)['facts'][0]
            self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')
            self.assertEqual(f['reason'],'KNOWLEDGE_COVERAGE_REQUIRES_KNOWN_EXPECTED_FIELDS')

    def test_native_knowledge_known_expected_fields_not_score(self):
        observations=observe(E,'knowledge_coverage',{'known':7,'expected':10},unit='FIELDS')
        self.assertEqual(observations['facts'][0]['status'],'SOURCE_REPORTED')
        data=view([]);data['owner_evidence']=E.project(data,observations)
        line=next(l for l in E.summary_lines(data,text) if '知识' in l)
        self.assertIn('7/10已知字段/应有字段，非评分',line)

    def test_zero_bill_125_calls_is_zero_bill_not_business_nonoccurrence(self):
        observations=observe(E,'actual_api_cost',0,unit='CNY',is_billed_cost=True,coverage_complete=True,api_calls=125)
        self.assertEqual(observations['facts'][0]['status'],'SOURCE_REPORTED')
        data=view([]);data['owner_evidence']=E.project(data,observations)
        line=next(l for l in E.summary_lines(data,text) if '账单金额' in l)
        self.assertIn('0 CNY',line);self.assertNotIn('业务未发生',line)
        self.assertIn('付款未验证',line)

    def test_native_clocks_identity_pin_failclosed_preserved(self):
        f=observe(E,'owner_action','SYNTHETIC',known_at='2026-10-03T19:00:00Z')['facts'][0]
        self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')
        self.assertEqual(f['reason'],'FACT_OR_ARRIVAL_CLOCK_NOT_BOUND')
        bad=observe(E,'owner_action','SYNTHETIC',identity='OTHER')
        self.assertEqual(bad['status'],'SOURCE_UNAVAILABLE_OR_UNVERIFIED');self.assertEqual(bad['facts'],[])
        self.assertEqual(bad['source']['reason'],'NATIVE_SOURCE_IDENTITY_NOT_BOUND')
        f=observe(E,'owner_action','SYNTHETIC',corrupt_pin=True)['facts'][0]
        self.assertEqual(f['status'],'SOURCE_UNAVAILABLE_OR_UNVERIFIED');self.assertEqual(f['reason'],'SOURCE_PIN_DRIFT')

    def generate_pair(self, first, second, identity=None):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);root=Path(temporary.name)
        def collector(*args,**kwargs):
            return {'source_watermarks':{'canonical':{'status':'READ','authorized_task_ids':[]}}}
        def projected(template):
            def project(snapshot,*,as_of,generated_at,revision):
                data=copy.deepcopy(template)
                data.update(report_id=R.report_id(END),schema_version=S.SCHEMA,revision=revision,source_identity='4'*64,
                    source_watermarks={'canonical':{'status':'READ','authorized_task_ids':[]}})
                return data
            return project
        with patch.object(R,'render_markdown',return_value='SYNTHETIC TEMP REPORT ONLY'):
            with patch.object(R,'project_report',side_effect=projected(first)):
                initial=R.generate(root,end=END,now=NOW,collector=collector,publish_compat=False)
            folder=R.directory(root,R.stamp(END));seal=(folder/'seal.json').read_bytes();old=(folder/'revisions/0001.json').read_bytes()
            context=patch.object(R,'closed_fact_identity',identity or R.closed_fact_identity)
            with context,patch.object(R,'project_report',side_effect=projected(second)):
                result=R.generate(root,end=END,now=NOW,revise=True,if_changed=True,existing_only=True,
                                  collector=collector,publish_compat=False)
            self.assertEqual((folder/'seal.json').read_bytes(),seal)
            self.assertEqual((folder/'revisions/0001.json').read_bytes(),old)
            requests=list(folder.glob('revision_delivery/*/request.json'))
            return root,result,requests

    def test_real_generate_legacy_empty_r1_false_queue_r2_no_revision(self):
        _,r1,req1=self.generate_pair(report(),report([]),R1)
        self.assertEqual(r1['revision'],2);self.assertEqual(json.loads(req1[0].read_bytes())['trigger'],'MATERIAL_FACT_CORRECTION')
        _,r2,req2=self.generate_pair(report(),report([]))
        self.assertEqual(r2['revision'],1);self.assertFalse(req2)

    def test_real_generate_reorder_r1_false_queue_r2_no_revision(self):
        a,b=fact(),fact('SYNTHETIC_B')
        _,r1,req1=self.generate_pair(report([a,b]),report([b,a]),R1)
        self.assertEqual(r1['revision'],2);self.assertEqual(len(req1),1)
        _,r2,req2=self.generate_pair(report([a,b]),report([b,a]))
        self.assertEqual(r2['revision'],1);self.assertFalse(req2)

    def test_real_generate_new_changed_removed_queue_and_binding(self):
        for first,second in [(report(),report([fact()])),(report([fact()]),report([fact(value='REVOKED')])),
                             (report([fact()]),report([]))]:
            root,result,requests=self.generate_pair(first,second)
            self.assertEqual(result['revision'],2);self.assertEqual(len(requests),1)
            request=json.loads(requests[0].read_bytes());self.assertEqual(request['trigger'],'MATERIAL_FACT_CORRECTION')
            self.assertNotEqual(request['closed_fact_sha256'],request['baseline_closed_fact_sha256'])
            with patch.object(R,'render_markdown',return_value='SYNTHETIC TEMP REPORT ONLY'):
                bound,_=R._validate_request(R.directory(root,R.stamp(END)),R.stamp(END),request)
            self.assertEqual(bound['revision'],2)

    def test_only_three_bounded_functions_changed_other_code_identical(self):
        pins=json.loads((HERE/'fixtures/r1-function-pins.json').read_bytes())['functions']
        exceptions={'operating_report.py':{'closed_fact_identity'},'reporting_evidence.py':{'summary_lines','read_sources'}}
        for name,source in pins.items():
            raw=(HERE/'candidate'/name).read_bytes()
            functions={n.name:hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()
                       for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
            self.assertEqual(set(functions),set(source['functions']))
            for fn,sha in source['functions'].items():
                if fn not in exceptions.get(name,set()):self.assertEqual(functions[fn],sha,(name,fn))
            if name not in exceptions:self.assertEqual(hashlib.sha256(raw).hexdigest(),source['body_sha256'])
        self.assertEqual(hashlib.sha256(ast.dump(ast.parse((HERE/'fixtures/r1_closed_fact_identity.py').read_bytes()).body[-1],
                         include_attributes=False).encode()).hexdigest(),pins['operating_report.py']['functions']['closed_fact_identity'])
        self.assertEqual(hashlib.sha256((HERE/'fixtures/r1_reporting_evidence.py').read_bytes()).hexdigest(),
                         pins['reporting_evidence.py']['body_sha256'])

if __name__=='__main__':
    unittest.main(verbosity=2)
