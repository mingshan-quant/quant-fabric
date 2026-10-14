"""89-code finite source delta only; no reloading native/Worker closures."""
import ast
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.dont_write_bytecode=True
BASE=Path('/workspace/typed-research-successor-20261014')
NEW=BASE/'operational-diagnostic-r1'
sys.path.insert(0,str(NEW/'runtime'))
import qf_d_operational_diagnostic_v1 as d
positive_raw=(BASE/'frozen/runtime277/candidate/runtime/d_finite_existing_slots_r1/qf_d_finite_positive_operational_bootstrap_v6.py').read_bytes()
assert len(positive_raw)==44099 and hashlib.sha256(positive_raw).hexdigest()=='016a06fa4ce87bbc40ae8b180aa015d9b58421d6494938961060dc659f71d2ef'
literal={n.args[1].value for n in ast.walk(ast.parse(positive_raw)) if isinstance(n,ast.Call)
    and isinstance(n.func,ast.Name) and n.func.id=='need' and len(n.args)>1
    and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is str}
actual=set(json.loads((NEW/'metadata/POSITIVE_CODES.json').read_bytes()))
tree=ast.parse((NEW/'runtime/qf_d_finite_positive_operational_config_v6.py').read_bytes())
declared=next(n.value.args[0] for n in tree.body if isinstance(n,ast.Assign)
    and any(isinstance(x,ast.Name) and x.id=='POSITIVE_CODES' for x in n.targets))
assert actual==literal==set(ast.literal_eval(declared)) and len(actual)==89
cases=[{'case':'ALL89_FIXED_CODES_EQUAL_44099B_ORIGINAL_AST_AND_CONFIG_DECLARATION','status':'PASS'}]
positive=SimpleNamespace(failure_code=lambda e:('UNAVAILABLE','UNMAPPED'),
    held_result=lambda e:{'details':{'D_initialization_effect_attempted':None}})
config_codes=json.loads((NEW/'metadata/CONFIG_CODES.json').read_bytes())
for code in actual:
    error=ValueError('D_positive_bootstrap:'+code)
    result=d.result(error,positive,config_codes,actual)['details']
    assert result['source_layer']=='POSITIVE_SOURCE' and result['predicate']==code
    assert result['D_initialization_effect_attempted'] is None and not result['admission_issued']
cases.append({'case':'ALL89_SOURCE_LABELS_MAPPED_WHEN_OLD_LAYER_UNAVAILABLE','status':'PASS'})
error=ValueError('D_positive_bootstrap:actual_original_source_changed')
positive.failure_code=lambda e:('POSITIVE_BUDGET','OLD_AUTHORITATIVE_LABEL')
assert d.result(error,positive,config_codes,actual)['details']['predicate']=='OLD_AUTHORITATIVE_LABEL'
cases.append({'case':'ORIGINAL_MAPPED_LAYER_PRESERVED','status':'PASS'})
positive.failure_code=lambda e:('UNAVAILABLE','UNMAPPED')
for code in ('SECRET_PATH_TOKEN_ARGV','actual_original_source_changed:SECRET_SUFFIX'):
    out=d.result(ValueError('D_positive_bootstrap:'+code),positive,config_codes,actual)
    assert out['details']['predicate']=='UNMAPPED' and 'SECRET' not in json.dumps(out)
cases.append({'case':'UNKNOWN_AND_DYNAMIC_SUFFIX_NO_SECRET_EXPORT','status':'PASS'})
out=d.result(ValueError('D_positive_bootstrap:config_v2:actual_loaded_source_modules_required'),positive,config_codes,actual)
assert out['details']['source_layer']=='CONFIG_ADAPTER'
cases.append({'case':'CONFIG34_MAPPING_PRECEDENCE_UNCHANGED','status':'PASS'})
print(json.dumps({'schema':'independent_positive_source_enum_delta_r1','cases':cases,
 'native_executed':False,'full_graph_reexecuted':False,'source_guard_changed':False},indent=2))
