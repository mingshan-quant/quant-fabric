"""One final literal-only AST check; no app/native/process import or execution."""
import ast
import hashlib
import json
from pathlib import Path
p=Path(__file__).absolute().parent
before=ast.parse((p/'failures/review-revision2-schema/adopt_namespace.py').read_bytes())
after=ast.parse((p/'adopt_namespace.py').read_bytes())
class Rename(ast.NodeTransformer):
    def visit_FunctionDef(self,node):
        if node.name=='run':
            for child in ast.walk(node):
                if isinstance(child,ast.Dict):
                    for key in child.keys:
                        if isinstance(key,ast.Constant) and key.value=='restart_requested':key.value='rollback_restart_requested'
        return node
assert ast.dump(Rename().visit(before),include_attributes=False)==ast.dump(after,include_attributes=False)
transaction=next(n for n in after.body if isinstance(n,ast.ClassDef) and n.name=='Transaction')
recover=next(n for n in transaction.body if isinstance(n,ast.FunctionDef) and n.name=='recover')
assert any(isinstance(n,ast.Constant) and n.value=='restart_requested' for n in ast.walk(recover))
result={'schema':'containment_final_literal_check_r3','tests':1,'status':'PASS','changed_only':'Transaction.run return key restart_requested -> rollback_restart_requested','source_sha256':hashlib.sha256((p/'adopt_namespace.py').read_bytes()).hexdigest(),'production_or_native_calls':0}
(p/'AUTHOR_SCHEMA_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
