import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

H=Path(__file__).resolve().parent;W=H.parents[1];PRE=W/'preimage'
sys.path[:0]=[str(H),str(PRE)]
import research_development_supply as supply
import research_material_projection as material
import governance_feedback_v2_candidate as feedback

RAW=json.loads((H.parent/'raw-recomputation.json').read_bytes())
FRESH=json.loads((H/'fresh-integration-context.json').read_bytes())
HISTORY=json.loads((H/'raw-history-nine.json').read_bytes())
FILES={**RAW['sources'],**HISTORY['files']}
ROOT=Path('/opt/quant-fabric')
POLICY=json.loads(FRESH['files'][str(ROOT/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03/policy.json')]['text'])
REQUEST=json.loads(RAW['sources'][str(ROOT/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03/requests/001/request.json')]['text'])
PROOFS=[]


def checked(root,ref):
    name=str(root/ref['path']);record=FILES[name]
    if hashlib.sha256(record['text'].encode()).hexdigest()!=ref['sha256']:raise ValueError('reference_hash')
    return name


def load(name):return json.loads(FILES[str(name)]['text'])


def context(child='03'):
    program=load(ROOT/f'11_packages/research_programs/economic-loop-c01-governed-r9-child-{child}-run-01/program.json')
    cash=RAW['children'][child]['cashflow']
    evidence={'trial':{'path':RAW['children'][child]['capsule_path'],'sha256':RAW['children'][child]['capsule_sha256'],
        'development_interpretation':{'classification':'DEVELOPMENT_VALID_CASHFLOW',
        'cashflow':{'totals':cash['totals'],'count':cash['count']['emitted']}}}}
    with patch.object(supply,'checked',checked),patch.object(supply,'load',load):
        return supply.compact_context(program,{'status':'BUDGET_COMPLETE'},evidence,[],ROOT)


def history():
    rows=copy.deepcopy(HISTORY['rows'])
    for row in rows:
        row['development_results']=[]
        for item in row['results']:
            contract=load(item['contract_path']);task=load(item['task_path'])
            row['development_results'].append(dict(item['summary'],
                currency=task['params'].get('stake_currency','UNKNOWN'),
                cost_policy=task['params'].get('cashflow_evidence_contract',{}),
                observed_input=supply.observed_input_feedback(contract)))
    return rows


def future_rows(count):
    rows=history();new_result=context()['development_results'][0]
    for index in range(count):
        child=index//2+1
        result=copy.deepcopy(new_result)
        result['evidence_sha256']=hashlib.sha256(f'ENGINEERING_FIXTURE_EVIDENCE_{child}'.encode()).hexdigest()
        # Distinct feature expressions stress all six successor inputs; never economic evidence.
        result['observed_input']['feature_expression_sha256']=hashlib.sha256(f'FIXTURE_FEATURE_{child}'.encode()).hexdigest()
        result['observed_input']['transforms'][0]['window']=91+child
        result['observed_input']['transforms'][0]['min_periods']=91+child
        rows.append({'policy_directory':f'11_packages/research_supply/ENGINEERING_FIXTURE_child_{child:02d}',
          'policy_sha256':hashlib.sha256(str(child).encode()).hexdigest(),'sequence':index%2+1,
          'request_sha256':hashlib.sha256(f'req{index}'.encode()).hexdigest(),
          'decision_sha256':hashlib.sha256(f'dec{index}'.encode()).hexdigest(),
          'task_id':f'ENGINEERING_FIXTURE_{index}',
          'decision':{'status':'PROPOSAL_REJECTED' if index%2==0 else 'PROGRAM_PUBLISHED',
             'hypothesis':('long hypothesis '+str(index))*200,
             'reason':('different diagnosis '+str(index))*80 if index%2==0 else None},
          'development_results':[result]})
    return rows


def task_for(rows, child=1, current=None):
    c=context() if current is None else copy.deepcopy(current)
    c['previous_proposals']=feedback.project_history(rows)+c['previous_proposals']
    for k in ('governed_material','material_projection'):c[k]=copy.deepcopy(REQUEST['context'][k])
    c['feedback_projection_version']='cross_allocation_feedback_v3_bounded_parent_v2'
    policy=copy.deepcopy(POLICY)
    policy['policy_id']=f'economic-loop-c01-r48-parent-v2-child-{child:02d}'
    params=REQUEST['task']['params']
    prefix=params['research_request'].split('Full research feedback follows;',1)[0]
    observations=[x for x in params['input_artifact']['observations'] if x.get('kind')!='frozen_material_projection']
    task=material.build_governed_material_request(policy,1,c,observations,prefix)
    return task,c


class IntegrationTests(unittest.TestCase):
    def test_full_source_only_target_functions_changed(self):
        old=ast.parse((PRE/'research_development_supply.py').read_text())
        new=ast.parse((H/'research_development_supply.py').read_text())
        new_fns={n.name:n for n in new.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        for node in old.body:
            if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name!='compact_context':
                self.assertEqual(ast.dump(node),ast.dump(new_fns[node.name]),node.name)

    def test_original_cost_values_and_native_preserved(self):
        for child in ('01','02','03'):
            r=context(child)['development_results'][0]
            for k,v in r['cashflow'].items():self.assertEqual(v,RAW['children'][child]['cashflow']['totals'][k])
            self.assertEqual(r['currency'],'USDT')
            self.assertFalse(r['observed_input']['independent_mechanism_increment'])

    def test_original_nine_rounds_bound(self):
        rows=history();self.assertEqual(len(rows),9)
        packet=feedback.project_history(rows)[0]
        self.assertEqual(len(packet['rounds']),9)
        self.assertEqual(len(packet['decision_reference']['rows']),9)
        self.assertEqual(sum(r[1]=='PROGRAM_PUBLISHED' for r in packet['rounds']),3)

    def test_frozen_v1_request_reconstruction_unchanged(self):
        observations=[x for x in REQUEST['task']['params']['input_artifact']['observations']
                      if x.get('kind')!='frozen_material_projection']
        self.assertEqual(supply.model_request(POLICY,1,REQUEST['context'],observations),REQUEST['task'])

    def test_six_children_and_max_twenty_one_fit_real_guard(self):
        for child in range(1,7):
            # Includes both slots of the child itself as extra conservative history.
            rows=future_rows(2*child)
            task,c=task_for(rows,child)
            proof=material.request_transport_proof(task)
            PROOFS.append(dict(child=child,history_rows=len(rows),**proof))
            self.assertLess(proof['conservative_argv_utf16_units'],30000)
            self.assertLessEqual(proof['prompt_utf8_bytes'],27000)
            self.assertEqual(c['material_projection'],REQUEST['context']['material_projection'])

    def test_c2_stress_present_in_historical_rows(self):
        packet=feedback.project_history(history())[0]
        i=packet['result_columns'].index('stress_net')
        self.assertIn('-60.69047212',[str(r[i]) for r in packet['results']])

    def test_round_duplicate_and_result_conflict_fail(self):
        rows=history()
        with self.assertRaisesRegex(ValueError,'duplicate_round'):feedback.project_history(rows+[rows[-1]])
        rows=future_rows(2)
        rows[-1]['development_results'][0]['cashflow']['net_after_slippage']='999'
        with self.assertRaisesRegex(ValueError,'conflicting_result'):feedback.project_history(rows)

    def test_replay_no_input_mutation(self):
        rows=future_rows(12);before=copy.deepcopy(rows)
        self.assertEqual(task_for(rows),task_for(rows));self.assertEqual(rows,before)

    def test_missing_metric_remains_unknown(self):
        rows=future_rows(1);rows[-1]['development_results'][0]['cashflow'].pop('stress_net')
        packet=feedback.project_history(rows)[0]
        self.assertIsNone(packet['results'][-1][packet['result_columns'].index('stress_net')])

    def test_source_hash_mutation_fails(self):
        with patch.dict(FILES,{next(p for p in FILES if p.endswith('child-03-run-01-trial.contract.json')):{'text':'{}'}}):
            with self.assertRaisesRegex(ValueError,'reference_hash'):context()

    def test_observed_input_not_label_name(self):
        c=load(ROOT/'11_packages/research_programs/economic-loop-c01-governed-r9-child-03-run-01/economic-loop-c01-governed-r9-child-03-run-01-trial.contract.json')
        first=supply.observed_input_feedback(c);c['economic_mechanism']='invented new basis label'
        self.assertEqual(first,supply.observed_input_feedback(c))
        self.assertEqual(first['sources'],[{'kind':'candle','column':'close','lag_buckets':1}])

    def test_v1_helper_rejected(self):
        class V1:
            @staticmethod
            def verify_child(*args):return {'schema_version':'research_development_delegation_v1'},{}
        with self.assertRaisesRegex(ValueError,'parent_v2_only'):feedback.inherited_feedback_v2(ROOT,{},V1)

    def test_incomplete_legacy_fails_explicitly_not_dropped(self):
        class V2:
            @staticmethod
            def verify_child(*args):return {'schema_version':feedback.PARENT_SCHEMA},{}
            @staticmethod
            def read(*args):return {}
        policy={'delegated_allocation':{'prior_policies':[{}]}}
        with patch.object(feedback,'rounds_at',return_value=[{'decision':{'status':'EXECUTION_FAILURE'},'request':{}}]):
            with self.assertRaisesRegex(ValueError,'legacy_context_missing_requires_source_recovery'):
                feedback.inherited_feedback_v2(ROOT,policy,V2)

    def test_oversize_prose_explicit_excerpts(self):
        row=supply.compact_proposal_feedback({'status':'PROPOSAL_REJECTED','reason':'诊断"\\'*2000,'hypothesis':'z'*10000})
        self.assertTrue(row['reason']['abridged']);self.assertTrue(row['hypothesis']['abridged'])
        self.assertLess(len(json.dumps(row,ensure_ascii=True)),1000)


if __name__=='__main__':unittest.main()
