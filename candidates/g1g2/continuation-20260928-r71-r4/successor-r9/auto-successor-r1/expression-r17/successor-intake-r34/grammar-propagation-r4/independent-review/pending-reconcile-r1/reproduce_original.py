import ast,copy,json,hashlib,traceback
from pathlib import Path
g=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
s=g/'transition/candidate/10_scripts/research_development_supply.py'
raw=s.read_bytes(); tree=ast.parse(raw,filename=str(s))
manifest=json.loads((g/'deployment/review/manifest.json').read_bytes())
pin=manifest['consumer_migration_scope']['replacement_source_pins'][s.name]
assert hashlib.sha256(raw).hexdigest()==pin
ns={'copy':copy,'json':json}
planning=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='planning_rounds')
exec(compile(ast.Module(body=[planning],type_ignores=[]),str(s),'exec'),ns)
base=g.parent/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11'
p=json.loads((base/'policy.json').read_bytes())
rows=[{'sequence':1,'directory':base/'requests/001','request':json.loads((base/'requests/001/request.json').read_bytes()),'decision':json.loads((base/'requests/001/decision.json').read_bytes())},
{'sequence':2,'directory':g/'request002','request':json.loads((g/'request002/request.json').read_bytes())}]
ns.update(root=g,policy=p,rounds=rows)
observer=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='observer_candidate')
nodes=[n for n in ast.walk(observer) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('planning','format_negative') for t in n.targets)]
nodes.sort(key=lambda n:n.lineno)
try:exec(compile(ast.Module(body=nodes,type_ignores=[]),str(s),'exec'),ns)
except KeyError as ex:
 print('SOURCE_PIN='+pin);print('ROWS=001:'+rows[0]['decision']['status']+',002:no_decision');traceback.print_exc()
else:raise AssertionError('expected original KeyError')
