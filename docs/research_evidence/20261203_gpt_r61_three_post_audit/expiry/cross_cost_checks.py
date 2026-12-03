"""Independent synthetic cost-review checks; reads code and writes one local result.

Does not prove market profitability, original-source authenticity, or eligibility.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import sys

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--cost-root',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
root=args.cost_root.resolve()
pins={n:hashlib.sha256((root/n).read_bytes()).hexdigest()
      for n in ('cost_reprice.py','reprice_counterexamples.py')}
sys.path.insert(0,str(root))
from cost_reprice import run
fixture=runpy.run_path(str(root/'reprice_counterexamples.py'))['fixture']
checks=[]
def check(name, actual, expected):
    assert actual==expected,(name,actual,expected)
    checks.append(dict(name=name,actual=actual,expected=expected,passed=True))

d=fixture();d['fee_observations']=[]
r=run(d)
check('missing_fee_cannot_be_positive',(r['unknown_candidates'],r['positive_count'],r['best_net_usdt']),(3,None,None))
d=fixture();del d['fee_observations'][0]['notional_usdt']
r=run(d)
check('missing_fee_notional_cannot_be_positive',(r['unknown_candidates'],r['positive_count']),(3,None))
d=fixture();d['fee_observations'][0]['fee_usdt']='-0.01'
r=run(d)
check('negative_fee_input_is_not_a_rebate_profit',(r['unknown_candidates'],r['positive_count']),(3,None))
d=fixture();d['candidates'][0]['funding_coverage_complete']=False
r=run(d)
check('incomplete_funding_keeps_total_unknown',(r['unknown_candidates'],r['positive_count'],r['best_net_usdt']),(1,None,None))
d=fixture();d['candidates'][2]['legs'][1]['quantity']='0.5'
r=run(d)
check('open_inventory_preserves_known_lower_bound_without_total_positive',
      (r['denominator'],r['unknown_candidates'],r['positive_known_lower_bound'],r['positive_possible_upper_bound'],r['positive_count'],r['best_net_usdt']),
      (3,1,1,2,None,None))
d=fixture();d['candidates'][0]['funding_events'].append(deepcopy(d['candidates'][0]['funding_events'][0]))
r=run(d)
check('duplicate_funding_id_not_double_counted',(r['unknown_candidates'],r['positive_count']),(1,None))
d=fixture();d['candidates'][0]['legs'][1]['leg_id']='entry'
r=run(d)
check('duplicate_leg_id_not_double_counted',(r['unknown_candidates'],r['positive_count']),(1,None))

limitations=[]
d=fixture();d['fee_observations'][0]['source']='UNKNOWN'
r=run(d)
check('placeholder_fee_source_cannot_be_called_complete',
      (r['complete_candidates'],r['unknown_candidates'],r['positive_count']),(0,3,None))
limitations.append(dict(case='UNKNOWN_source_marker',complete_candidates=r['complete_candidates'],
                        positive_count=r['positive_count'],requires_upstream_provenance=True))
d=fixture();winner=deepcopy(d['candidates'][0]);d['candidates']=[dict(deepcopy(winner),candidate_id='copy-'+str(i))for i in range(3)]
r=run(d)
limitations.append(dict(case='same_count_different_candidate_set',denominator=r['denominator'],
                        positive_count=r['positive_count'],requires_independent_expected_candidate_identity_manifest=True))
for n,pin in pins.items():
    assert hashlib.sha256((root/n).read_bytes()).hexdigest()==pin,'source_changed_during_review:'+n
out=dict(scope='SYNTHETIC_REVIEW_ONLY',source_sha256=pins,
         reviewer_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         checks=checks,passed=len(checks),limitations=limitations)
destination=args.output.resolve();destination.parent.mkdir(parents=True,exist_ok=True)
destination.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(out,ensure_ascii=False,indent=2))
