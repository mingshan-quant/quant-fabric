"""R5 two source counterexamples -> bounded R6 pure-data/read delta."""
import ast,json
from pathlib import Path
import runpy,tempfile
R=Path(__file__).resolve().parents[1]/'runtime';e=runpy.run_path(str(R/'qf_ft9_kernel_entry_r5.py'))
checks=[]
value=json.loads('[[1,1e309]]')
try:e['candle_rows'](value,3)
except e['Refusal'] as x:assert x.predicate=='CANDLE_SCALAR_NONFINITE_OR_TYPE' and x.input_context==dict(file_ordinal=3,row_ordinal=0,column_ordinal=1);checks.append('overflow_exponent_refuses_before_vendor')
else:raise AssertionError('overflow accepted')
assert e['candle_rows']([[1791849600000,0.001], [1791878400000,-0.0002]],0)==2;checks.append('finite_funding_values_retained')
for label,value in [('null',[[1,None]]),('bool',[[1,False]]),('object',[[1,{}]])]:
 try:e['candle_rows'](value,0)
 except e['Refusal']:checks.append('exact_numeric_'+label+'_refused')
 else:raise AssertionError(label)
with tempfile.TemporaryDirectory() as d:
 p=Path(d);(p/'Finite.py').write_text('plain fixture\n');e['single_strategy_name'](p,'Finite.py');checks.append('single_entry_scan')
 for i in range(5):(p/(str(i)+'.txt')).write_text('fixture\n')
 try:e['single_strategy_name'](p,'Finite.py')
 except e['Refusal']:checks.append('second_entry_refuses')
 else:raise AssertionError('multiple entries')
t=ast.parse((R/'qf_ft9_kernel_entry_r5.py').read_bytes());f=next(n for n in t.body if type(n) is ast.FunctionDef and n.name=='single_strategy_name');assert not any(type(n) is ast.Call and ast.unparse(n.func)=='list' for n in ast.walk(f));checks.append('no_list_scan_allocation')
print(json.dumps(dict(schema='FT9_kernel_source_delta_r6',checks=checks,count=len(checks),vendor_application_or_Job_or_Thread_executed=False,source_directory_fixture_only=True,native_or_deployment_qualified=False)))
