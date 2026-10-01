"""Offline interval/Boolean soundness challenge through the real normalizer."""
import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parent
DSL = C/'grammar-r6/preimage/deterministic_hypothesis_dsl.py'
CHAIN = C/'material-chain/20260920T024732535273Z.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    exec(compile(path.read_bytes(), str(path), 'exec'), mod.__dict__)
    return mod


def cases():
    def compare(op, value=0, feature='f'):
        return {'op': op, 'feature': feature, **({'value': value} if op != 'is_finite' else {})}
    std = {'op':'rolling_std', 'window':3, 'min_periods':3, 'baseline_lag':1}
    mean = {'op':'rolling_mean', 'window':3, 'min_periods':3, 'baseline_lag':1}
    z = {'op':'rolling_z', 'window':3, 'min_periods':3, 'baseline_lag':1}
    false = compare('lt', 0); unknown = compare('gt', 2, 'u')
    result = []
    def add(name, transforms, expression, reject, witness=False, long=None, extra=None):
        result.append({'name': name, 'transforms': transforms, 'short': expression, 'long': long,
                       'must_reject': reject, 'witness_required': witness, 'extra': extra or []})
    add('std_lt_zero', [std], false, True)
    add('std_eq_negative', [std], compare('eq', -1), True)
    add('std_lte_negative', [std], compare('lte', -1), True)
    add('std_lte_zero', [std], compare('lte'), False, True)
    add('std_eq_zero', [std], compare('eq'), False, True)
    add('abs_lt_zero', [{'op':'abs'}], false, True)
    add('abs_eq_zero', [{'op':'difference','periods':1},{'op':'abs'}], compare('eq'), False, True)
    add('std_negative_multiplier', [std, {'op':'multiply','value':-1}], false, False, True)
    add('std_zero_multiplier_eq', [std, {'op':'multiply','value':0}], compare('eq'), False, True)
    add('std_zero_multiplier_gt', [std, {'op':'multiply','value':0}], compare('gt'), True)
    add('clip_negative_upper', [std, {'op':'clip','upper':-1}], false, False, True)
    add('clip_constant_negative', [std, {'op':'clip','lower':-2,'upper':-1}], compare('eq', -1), False, True)
    add('clip_positive_floor', [std, {'op':'clip','lower':2}], compare('lt', 2), True)
    add('std_then_log', [std, {'op':'log','floor':0.01}], false, False, True)
    add('std_then_difference', [std, {'op':'difference','periods':1}], false, False, True)
    add('std_then_pct_change', [std, {'op':'pct_change','periods':1}], false, False, True)
    add('std_then_z', [std, z], false, False, True)
    # No closed-range proof is demanded across floating rolling arithmetic.
    add('std_then_mean_unknown', [std, mean], false, False)
    add('mean_may_overshoot_clip_upper', [{'op':'clip','lower':0.1,'upper':0.3}, mean], compare('gt',0.3), False)
    add('mean_may_undershoot_clip_lower', [{'op':'clip','lower':0.1,'upper':0.3}, mean], compare('lt',0.1), False)
    add('all_false_unknown', [std], {'op':'all','args':[false,unknown]}, True)
    add('any_false_unknown', [std], {'op':'any','args':[false,unknown]}, False, True)
    add('any_false_false', [std], {'op':'any','args':[false,compare('eq',-2)]}, True)
    add('nested_unknown_survives', [std], {'op':'all','args':[{'op':'any','args':[false,unknown]},compare('is_finite')]}, False, True)
    add('one_feasible_direction', [std], false, False, True, long=unknown)
    add('fresh_std_eq_zero', [std], {'op':'fresh_true','arg':compare('eq')}, False, True)
    add('fresh_nonnegative', [std], {'op':'fresh_true','arg':compare('gte')}, False, True)
    add('not_false', [std], {'op':'not','arg':false}, False, True)
    add('not_unknown', [std], {'op':'not','arg':unknown}, False, True)
    add('finite_unknown', [std], compare('is_finite'), False, True)
    add('std_multiply_signed_feature', [std, {'op':'multiply','feature':'signed'}], false, False, True,
        extra=[{'name':'signed','source':{'kind':'candle','column':'close','lag_buckets':1},
                'transforms':[{'op':'difference','periods':1}]}])
    return result


def contract_for(base, case):
    c = copy.deepcopy(base)
    source = {'kind':'candle','column':'close','lag_buckets':1}
    c['features'] = [{'name':'u','source':source,'transforms':[]}]+copy.deepcopy(case['extra'])+[
        {'name':'f','source':source,'transforms':copy.deepcopy(case['transforms'])}]
    c['signals'] = {'enter_long':case['long'],'enter_short':case['short'], 'exit_long':None,'exit_short':None}
    return c


def renderer(dsl, contract):
    """Execute only known generated math/Boolean methods, not model Python."""
    import pandas as pd
    import numpy as np
    source = ast.parse(dsl.render_strategy_source('QFBuilderSynthetic', contract))
    cls = next(node for node in source.body if isinstance(node, ast.ClassDef))
    wanted = {'_source_series','_transform','_condition','populate_indicators','populate_entry_trend'}
    cls.bases = []; cls.decorator_list = []
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    namespace = {'pd':pd, 'np':np, 'DataFrame':pd.DataFrame}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), '<reviewed-generated-math>', 'exec'), namespace)
    instance = namespace[cls.name](); instance.DSL_CONTRACT = contract
    return instance


def witnesses(dsl, contract):
    import pandas as pd
    import numpy as np
    patterns = [([1.0]*32,'constant'), ([1.,2.,4.,2.,1.,1.,1.,3.,3.,8.,4.,2.,2.,2.,2.,2.]*3,'varied'),
                ([1.,2.,3.,float('nan'),1.,1.,1.,1.,1.,2.,4.,1.]*4,'missing'),
                ([0.01,0.02,0.01,0.01,0.03,0.01,0.02,0.01]*6,'small'),
                ([1.,float('inf'),2.,2.,2.,2.,1.,1.,1.,1.]*4,'nonfinite')]
    inst = renderer(dsl,contract); result = []
    with np.errstate(all='ignore'):
        for values, label in patterns:
            frame = pd.DataFrame({'close':values,'open':values,'high':values,'low':values,'volume':[1.]*len(values)})
            inst.populate_indicators(frame,{})
            inst.populate_entry_trend(frame,{})
            total = int((frame['enter_long']|frame['enter_short']).sum())
            if total: result.append({'synthetic_pattern':label,'entries':total})
    return result


def run(candidate):
    sys.path.insert(0,str(candidate))
    before = {p.name:sha(p) for p in candidate.glob('*.py')}
    dsl = module('deterministic_hypothesis_dsl', DSL)
    norm = module('research_development_supply_contract', candidate/'research_development_supply_contract.py')
    event = json.loads(CHAIN.read_bytes()); actual = event['raw'][0]['value']['model_response']
    rows = []
    trials = [{'name':'actual_preserved_model_output','model':actual,'must_reject':True,'witness_required':False}]
    for case in cases():
        proposal = copy.deepcopy(actual)
        proposal['freqtrade_followup']['execution_contract'] = contract_for(actual['freqtrade_followup']['execution_contract'], case)
        trials.append(dict(case, model=proposal))
    for trial in trials:
        contract = trial['model']['freqtrade_followup']['execution_contract']
        found = witnesses(dsl,contract)
        try:
            norm.normalize_proposal(trial['model'],prior_keys=set(),validate_dsl=dsl.validate_execution_contract)
            rejected, error = False, None
        except ValueError as exc:
            rejected, error = True, str(exc)
        ok = rejected == trial['must_reject'] and (not trial['witness_required'] or bool(found))
        rows.append({'name':trial['name'],'expected_reject':trial['must_reject'],'rejected':rejected,
                     'error':error,'rendered_witnesses':found,'pass':ok})
    stable = before == {p.name:sha(p) for p in candidate.glob('*.py')}
    return {'schema_version':'proposal_feasibility_builder_challenge_v1','at':datetime.now(timezone.utc).isoformat(),
        'candidate_files':before,'stable':stable,'compiler_sha256':sha(DSL),'chain_capture_sha256':sha(CHAIN),
        'raw_reference_sha256':event['raw'][0]['sha256'],'tests':rows,
        'status':'PASS' if stable and all(row['pass'] for row in rows) else 'FINDINGS',
        'production_mutations':0,'model_calls':0,'economic_results':0,'formal_acceptance':False}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=run(args.candidate.resolve())
    with args.output.open('x') as stream: json.dump(result,stream,sort_keys=True,indent=2)
    print(json.dumps({'status':result['status'],'stable':result['stable'],'tests':len(result['tests']),
                      'failures':[row for row in result['tests'] if not row['pass']]}))
