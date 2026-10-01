"""Read the existing P0 surfaces without dispatching or regenerating them."""
import ast
import json
from context import B, run, save

tree=ast.parse((B.parent/'inspect_initial.py').read_text())
code=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='code' for t in n.targets))
v=run(code,120)
save('initial-p0.json',v)
print(json.dumps({k:v[k] for k in ('at','worker','services','hermes_path','canonical_head','memory','disk','recent_reports','ledger_candidates')},ensure_ascii=False))
