"""AST representation delta only; no dataframe/archive/SDK/site execution."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

B=Path(__file__).resolve().parent
P=Path('/workspace/scratch/222dd07213a7/native-mechanism-independent/rendered-strategy.py')
source=P.read_text();source_raw=P.read_bytes()
spec=importlib.util.spec_from_file_location('full_material_r2_reviewed',B/'consume_full_material.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert hashlib.sha256(source_raw).hexdigest()==m.RENDERED_SHA
parse=ast.parse
results=[]

def selected(tree):
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
    return [n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in m.METHOD_NAMES]

def checked_tree(label,change,reason=None):
    tree=parse(source);change(tree);before=ast.dump(tree,include_attributes=True)
    with patch.object(m.ast,'parse',return_value=tree):
        if reason:
            try:m.method_identity(source)
            except ValueError as e:assert reason in str(e);result={'case':label,'status':'PASS_REJECTED','reason':str(e)}
            else:raise AssertionError(label+' accepted')
        else:
            proof=m.method_identity(source)
            assert proof['semantic_ast_sha256']=='0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5'
            result={'case':label,'status':'PASS','proof':proof}
    assert ast.dump(tree,include_attributes=True)==before,'caller AST changed'
    results.append(result)

native=m.method_identity(source)
assert native['interpreter_ast_sha256']=='294b00fb1772d5cf869fff5b3fb3553f543f6af21b098d9b389e6f9b49a7ad93'
assert native['semantic_ast_sha256']=='0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5'
results.append({'case':'native312_empty_fields','status':'PASS','proof':native})

def absent(tree):
    for node in ast.walk(tree):
        if isinstance(node,ast.FunctionDef):
            assert node.type_params==[]
            node._fields=tuple(f for f in node._fields if f!='type_params')
            del node.type_params
checked_tree('modeled311_absent_fields',absent)
assert results[-1]['proof']['interpreter_ast_sha256']==results[-1]['proof']['semantic_ast_sha256']

checked_tree('nonempty_type_params',lambda t:setattr(selected(t)[0],'type_params',[ast.Name(id='T',ctx=ast.Load())]),'METHOD_TYPE_PARAMS_NOT_EMPTY')
checked_tree('malformed_type_params_none',lambda t:setattr(selected(t)[0],'type_params',None),'METHOD_TYPE_PARAMS_NOT_EMPTY')
checked_tree('malformed_type_params_tuple',lambda t:setattr(selected(t)[0],'type_params',()),'METHOD_TYPE_PARAMS_NOT_EMPTY')

def semantic(t):
    node=next(n for n in ast.walk(selected(t)[0]) if isinstance(n,ast.Constant) and n.value=='kind')
    node.value='different_kind'
checked_tree('changed_method_semantics',semantic,'ORIGINAL_SIX_METHODS_CHANGED')

def new_field(t):
    node=selected(t)[0];node._fields=(*node._fields,'future_semantic_field');node.future_semantic_field='different'
checked_tree('unknown_field_retained_not_erased',new_field,'ORIGINAL_SIX_METHODS_CHANGED')

def reorder(t):
    cls=next(n for n in t.body if isinstance(n,ast.ClassDef));a,b=selected(t)[:2];i,j=cls.body.index(a),cls.body.index(b);cls.body[i],cls.body[j]=cls.body[j],cls.body[i]
checked_tree('method_order_changed',reorder,'SIX_METHOD_ORDER_OR_CARDINALITY')
checked_tree('method_duplicate',lambda t:next(n for n in t.body if isinstance(n,ast.ClassDef)).body.append(copy.deepcopy(selected(t)[0])),'SIX_METHOD_ORDER_OR_CARDINALITY')

try:m.method_identity(source+'\n# changed source bytes\n')
except ValueError as e:assert 'ORIGINAL_RENDERED_SOURCE_CHANGED' in str(e);results.append({'case':'full_source_pin_retained','status':'PASS_REJECTED','reason':str(e)})
else:raise AssertionError('changed source accepted')

# Check the unchanged data/cost/scope functions by AST equality rather than
# rerunning prior suites. Only the explicitly reviewed consume splice differs.
old=parse(Path('/workspace/shared/g1_full_material_consumer_review_r1_20261007/payload/consume_full_material.py').read_text())
new=parse((B/'consume_full_material.py').read_text())
of={n.name:n for n in old.body if isinstance(n,ast.FunctionDef)}
nf={n.name:n for n in new.body if isinstance(n,ast.FunctionDef)}
unchanged=[]
for name in of.keys()-{'consume'}:
    assert ast.dump(of[name],include_attributes=False)==ast.dump(nf[name],include_attributes=False),name
    unchanged.append(name)
assert set(nf)-set(of)=={'method_identity'}
results.append({'case':'unchanged_old_boundaries_static','status':'PASS','functions':sorted(unchanged),'only_new_function':'method_identity'})

out={'verdict':'GO_REPRESENTATION_COMPATIBILITY_DELTA_ONLY','source_sha256':hashlib.sha256((B/'consume_full_material.py').read_bytes()).hexdigest(),'local_runtime':'Python3.12.14','modeled311_is_not_actual311_execution':True,'cases':results,'author_suites_run':False,'r1_suite_repeated':False,'dataframe_archive_or_site_executed':False,'production_implementation_changed':False}
(B/'independent-ast-results.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'verdict':out['verdict'],'cases':len(results),'all_pass':True}))
