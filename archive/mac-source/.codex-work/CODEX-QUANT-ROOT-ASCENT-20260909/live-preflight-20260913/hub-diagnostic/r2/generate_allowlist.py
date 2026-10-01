"""Build-time constant extraction only; no runtime reason-prefix acceptance."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
N = HERE.parent.parent
target = HERE / 'candidate/06_services/cloud-hub-api/main.py'
tree = ast.parse(target.read_bytes())
helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'paired_claim_rejection_diagnostic')
assignment = helper.body[1]
assert isinstance(assignment, ast.Assign) and assignment.targets[0].id == 'reasons'
reasons = set(ast.literal_eval(assignment.value))
provenance, fallback = [], []
for filename in ('paired_research_contract.py', 'research_program_controller.py'):
    path = N / 'hub-integration/r3/10_scripts' / filename
    source = ast.parse(path.read_bytes())
    parents = {child: parent for parent in ast.walk(source) for child in ast.iter_child_nodes(parent)}
    entries = []
    for call in ast.walk(source):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            continue
        required = call.func.id == 'require' and len(call.args) >= 2
        raised = call.func.id == 'ValueError' and call.args
        if not (required or raised):
            continue
        expression = call.args[1 if required else 0]
        values = []
        if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
            values = [expression.value]
        elif (isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Add)
              and isinstance(expression.left, ast.Constant) and isinstance(expression.left.value, str)
              and isinstance(expression.right, ast.Name)):
            parent = parents.get(call)
            while parent is not None:
                if isinstance(parent, ast.For) and isinstance(parent.iter, (ast.Tuple, ast.List, ast.Set)):
                    names = [parent.target] if isinstance(parent.target, ast.Name) else getattr(parent.target, 'elts', [])
                    indexes = [i for i, name in enumerate(names) if isinstance(name, ast.Name) and name.id == expression.right.id]
                    if indexes:
                        for item in parent.iter.elts:
                            key = item if isinstance(parent.target, ast.Name) else item.elts[indexes[0]]
                            assert isinstance(key, ast.Constant) and isinstance(key.value, str)
                            values.append(expression.left.value + key.value)
                        break
                parent = parents.get(parent)
        if required:
            assert values, ('unresolved require reason', filename, call.lineno)
            values = ['paired_' + value for value in values]
        if values:
            reasons.update(values)
            entries.append({'line': call.lineno, 'codes': values})
        else:
            fallback.append({'source': filename, 'line': call.lineno,
                             'expression': ast.unparse(expression), 'policy': 'STATIC_EXCEPTION_CLASS_ONLY'})
    provenance.append({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'entries': entries})
raw = target.read_text().splitlines(keepends=True)
replacement = '    reasons = {\n' + ''.join('        ' + repr(reason) + ',\n' for reason in sorted(reasons)) + '    }\n'
target.write_text(''.join(raw[:assignment.lineno - 1]) + replacement + ''.join(raw[assignment.end_lineno:]))
with (HERE / 'allowlist-provenance.json').open('x') as out:
    json.dump({'reason_count': len(reasons), 'sources': provenance, 'unbounded_dynamic_fallbacks': fallback,
               'runtime_policy': 'EXACT_STATIC_SET_MEMBERSHIP_ONLY', 'codes': sorted(reasons)}, out, indent=2)
print(json.dumps({'codes': len(reasons), 'source_sha256': hashlib.sha256(target.read_bytes()).hexdigest()}))
