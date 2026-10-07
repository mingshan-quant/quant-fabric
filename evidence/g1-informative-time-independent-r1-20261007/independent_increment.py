"""Two new bounded observations only; no author suite or real data execution."""
import ast
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import sys

B=Path(__file__).resolve().parent
P=B/'payload'
sys.path.insert(0,str(P))
import pure_merge_probe as p

ns,methods,obj,method_pin=p.load()
base,mark=p.fixtures()
base=base.iloc[:3].copy();mark=mark.iloc[:3].copy()
mark['open']=mark['close'];mark['high']=mark['close']+1;mark['low']=mark['close']-1
assert (mark['low']<=mark['close']).all() and (mark['close']<=mark['high']).all()
# The first informative label lies after base00:00, while01:00/02:00 match.
# This deliberately violates the fixed archive's exact integer-hour grid.
mark.loc[0,'date']+=p.pd.Timedelta(minutes=30)
merged,_=p.original_merge(ns,base,mark)
assert merged.loc[0,'date']==p.pd.Timestamp('2000-01-01T00:00Z')
assert merged.loc[0,'mark_date']==p.pd.Timestamp('2000-01-01T00:30Z')
assert merged.loc[0,'mark_date']>merged.loc[0,'date']
first={'case':'leading_fill_offgrid_future_label','observed':{'base_label':merged.loc[0,'date'].isoformat(),'merged_mark_label':merged.loc[0,'mark_date'].isoformat(),'merged_mark_close':float(merged.loc[0,'mark_close'])},'status':'COUNTEREXAMPLE_OUTSIDE_FIXED_PROFILE','meaning':'General same-timeframe helper does not enforce past-only labels on off-grid leading gaps. Exact complete ordered source grid remains required. No claim this occurred on actual data.'}

# Execute only the pinned original normalizer fragment with deliberately empty
# synthetic prior state and a validator double. This is not a real proposal.
raw=(P/'reuse/research_development_supply_contract.py').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259'
names={'sha','digest','semantic_dsl','normalize_proposal'}
constants={'SAMPLE','FOLLOWUP_FIELDS','_ANNOTATION_KEY','MAX_TOLERATED_ANNOTATIONS','MAX_ANNOTATION_CHARS'}
nodes=[n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in n.targets)]
normalizer={'copy':copy,'hashlib':hashlib,'json':json,'math':math,'re':re}
exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned-normalizer-only>','exec'),normalizer)
contract=json.loads((P/'fixtures/execution-contract.json').read_bytes())
model={'abstain':False,'mechanism_class':'SYNTHETIC_ONLY','hypothesis':'NOT_SUBMITTED','uncertainty':'NO_ACTUAL_PARENT_OR_INVENTORY','falsifiers':['STRUCTURAL_TEST_ONLY'],'freqtrade_followup':{'execution_contract':contract,'experiment_kind':'MECHANISM_IMPROVEMENT','fresh_reason':'SYNTHETIC_EMPTY_PRIOR_IS_NOT_ACTUAL_INVENTORY','parent_lineage':'SYNTHETIC_STRING_NOT_CANONICAL_PARENT','information_source':'SYNTHETIC','mechanism_relation':'SYNTHETIC'}}
result=normalizer['normalize_proposal'](model,prior_keys=set(),validate_dsl=lambda c:c,entry_feasibility=False)
assert result['execution_key']=='47765fe0ac8bd5d83e19145ea0964f4d6444398507016b46133bd6b2f0091c01'
assert result['parent_lineage']=='SYNTHETIC_STRING_NOT_CANONICAL_PARENT'
assert not result['independent_mechanism_increment']
second={'case':'empty_fixture_prior_and_unverified_parent_string','status':'PARSER_ACCEPTS_NOT_ADMISSION','execution_key':result['execution_key'],'independent_mechanism_increment':result['independent_mechanism_increment'],'meaning':'The normalizer relies on caller-supplied inventory and parent binding. An accepted syntactic fixture proves neither an empty actual inventory nor a canonical parent. Real inventory was not read.'}
out={'verdict':'GO_CONDITIONAL_SOURCE_TIME_FINDING_WITH_EXPLICIT_GRID_BOUNDARY','new_observations':[first,second],'author_merge_tests_run':False,'author_normalizer_tests_run':False,'prior_suites_run':False,'real_data_or_site_run':False,'generated_six_methods_data_execution':False,'dependency_doubles':['one_hour_minutes','mark_only_provider','CandleType/column_names/exception','dict_cache_not_TLRU','identity_normalizer_validator_with_feasibility_off'],'original_001_002_or_candidate_changed':False}
(B/'independent-observations.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
