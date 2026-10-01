"""Local sign-custody checks using public features and zero-outcome stubs only."""
import copy
import difflib
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
from unittest.mock import patch

B=Path(__file__).resolve().parent
RUN=B/'behavior-operator-sign';RUN.mkdir(exist_ok=False)
stub=types.ModuleType('jsonl_safe_reader')
stub.iter_jsonl_stream=lambda *a,**k: (_ for _ in ())
sys.modules['jsonl_safe_reader']=stub
gate=types.ModuleType('worker_dispatch_gate');gate.evaluate_worker_dispatch=lambda *a,**k: {'test_only':True}
sys.modules['worker_dispatch_gate']=gate

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

old=load(B/'preimage/v81_information_gain_controller.py','old_sign')
new=load(B/'candidate/v81_information_gain_controller.py','new_sign')
public=json.loads((B/'public-data-authority.json').read_bytes())
fields={'cross_asset_basis_crowding':'relative_basis_z','cross_asset_flow_crowding':'relative_taker_flow_z','cross_asset_deleveraging':'lagged_relative_return_z'}
conflicts=[]
for row in public['feature_rows']:
    for op in row['operator_candidates']:
        expected=1 if row[fields[op]]>0 else -1
        if row['event_sign']!=expected:
            conflicts.append({'operator_id':op,'timestamp_ms':row['timestamp_ms'],'legacy_event_sign':row['event_sign'],
                              'advertised_operator_sign':expected,'public_feature':fields[op],'value':row[fields[op]]})
assert conflicts
checks=[]
for op in fields:
    rows=[r for r in public['feature_rows'] if op in r['operator_candidates']]
    pos=sum(r[fields[op]]>0 for r in rows)
    summary=new.compact_visible_summary(public['feature_rows'])['operators'][op]
    assert summary['positive_sign_count']==pos
    checks.append({'case':'public_summary_'+op,'pass':True,'expected_positive':pos,'old_positive':old.compact_visible_summary(public['feature_rows'])['operators'][op]['positive_sign_count']})

base=1788307200000
panel=[{'timestamp_ms':base+i*3600000,'assets':{pair:{'price':100.0,'basis_rate':2.0 if j==0 else 0.0,
          'taker_log_ratio':-2.0 if j==0 else 0.0,'oi_change':-2.0 if j==0 else 0.0,
          'price_return':1.0 if j==0 else 0.0} for j,pair in enumerate(old.PAIRS)}} for i in range(120)]
outputs={}
for name,module in [('preimage',old),('candidate',new)]:
    module.DATASET_READ_DIAGNOSTICS={'source_sha256':'1'*64,'excluded_hours':[],'reader':'TEST_ONLY_panel_stub','records_read':120,'parse_errors':0,'structural_warnings':[],'duplicate_rows_removed':0}
    with patch.object(module,'load_panel',return_value=panel),patch.object(module,'zscore',side_effect=lambda history,current:current):
        visible,escrow,metadata=module.build_precommit()
    assert all(set(r['relative_returns'].values())=={0.0} for r in escrow['records'])
    outputs[name]={'visible':visible,'empty_price_change_synthetic_escrow':escrow,'metadata':metadata}
assert outputs['preimage']['visible']['visible_summary']['operators']['cross_asset_flow_crowding']['positive_sign_count']>0
assert outputs['candidate']['visible']['visible_summary']['operators']['cross_asset_flow_crowding']['positive_sign_count']==0
assert all(r['operator_event_signs']['cross_asset_flow_crowding']==-1 for r in outputs['candidate']['empty_price_change_synthetic_escrow']['records'])
checks.append({'case':'whole_producer_sign_map_custody_to_new_escrow','pass':True})

model={'operator_id':'cross_asset_flow_crowding','response':'continuation','horizon_hours':1,'minimum_events':60}
legacy=copy.deepcopy(outputs['preimage']['empty_price_change_synthetic_escrow'])
assert old.fast_screen(model,legacy)==new.fast_screen(model,legacy)
checks.append({'case':'legacy_sealed_escrow_numerical_behavior_unchanged','pass':True})
for label,mutation in [('missing_sign',lambda e:e['records'][0]['operator_event_signs'].clear()),
                       ('boolean_sign',lambda e:e['records'][0]['operator_event_signs'].update(cross_asset_flow_crowding=True)),
                       ('mismatched_sign_contract',lambda e:e.update(event_sign_contract='wrong'))]:
    escrow=copy.deepcopy(outputs['candidate']['empty_price_change_synthetic_escrow']);mutation(escrow)
    try:new.fast_screen(model,escrow)
    except ValueError as e:checks.append({'case':label,'pass':True,'error':str(e)})
    else:raise AssertionError(label)

pre=B/'preimage/v81_information_gain_controller.py';candidate=B/'candidate/v81_information_gain_controller.py'
assert pre.read_bytes()==(B/'snapshot/10_scripts/v81_information_gain_controller.py').read_bytes()
diff=''.join(difflib.unified_diff(pre.read_text().splitlines(True),candidate.read_text().splitlines(True),
    fromfile='a/10_scripts/v81_information_gain_controller.py',tofile='b/10_scripts/v81_information_gain_controller.py'))
(B/'candidate/operator-sign.patch').write_text(diff)
summary={'kind':'LOCAL_CANDIDATE_NOT_DEPLOYED_BUILDER_TEST','public_conflicts':conflicts,'cases':checks,
         'candidate_passed':len(checks),'candidate_total':len(checks),
         'preimage_sha256':hashlib.sha256(pre.read_bytes()).hexdigest(),'candidate_sha256':hashlib.sha256(candidate.read_bytes()).hexdigest(),
         'diff_sha256':hashlib.sha256(diff.encode()).hexdigest(),'protected_outcomes_read':False,'actual_model_calls':0,'economic_dispatches':0,
         'contract_migration':'new precommits only; old sealed escrow evaluator behavior preserved; terminal lineage not reopened'}
(RUN/'RESULTS.json').write_text(json.dumps(summary,indent=2,sort_keys=True))
(RUN/'synthetic-producer-raw.json').write_text(json.dumps(outputs,indent=2,sort_keys=True))
print(json.dumps(summary,indent=2))
