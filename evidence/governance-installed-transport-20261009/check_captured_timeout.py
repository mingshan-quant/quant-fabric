"""Evaluate the fixed R4 timeout check against already captured native extensions."""
import ast,json,math
from pathlib import Path
B=Path(__file__).resolve().parent
x=json.loads((B/'hub-results/aiagent-once/result.json').read_text())
source=(B/'closure/runtime/peak_send_once.py').read_text()
tree=ast.parse(source)
node=next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
          and n.func.id=='check' and len(n.args)==2 and isinstance(n.args[1],ast.Constant) and n.args[1].value=='timeout')
expression=ast.get_source_segment(source,node.args[0])
timeout=x['wire']['timeout'];MAX_SECONDS=420
accepted=eval(compile(ast.Expression(node.args[0]),'<exact-fixed-R4-timeout-check>','eval'),{'math':math,'MAX_SECONDS':MAX_SECONDS,'timeout':timeout})
assert accepted is False
print(json.dumps({'captured_timeout':timeout,'bound_seconds':MAX_SECONDS,'exact_check':expression,
 'accepted':accepted,'expected_rejection':'peak_once:timeout','no_new_AIAgent_or_provider':True},indent=2))
