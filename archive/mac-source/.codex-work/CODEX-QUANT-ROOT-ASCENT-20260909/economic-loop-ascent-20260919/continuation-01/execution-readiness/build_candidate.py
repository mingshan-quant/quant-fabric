"""Create a local, preimage-pinned native patch; never upload or deploy it."""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import sys
import textwrap

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

EXPECTED = 'aaaab618f81e1a6e497741988826f890f95f24e9e0b7cd452353e6ece24b3c16'
TARGET = '/opt/quant-fabric/06_services/freqtrade/freqtrade/freqtrade/freqtradebot.py'

def function(source, name):
    tree = ast.parse(source)
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    lines = source.splitlines(keepends=True)
    return ''.join(lines[node.lineno-1:node.end_lineno])

if __name__ == '__main__':
    fact = run('''import json,hashlib\nfrom pathlib import Path\np=Path('''+repr(TARGET)+''')\nraw=p.read_bytes()\nprint(json.dumps({'path':str(p),'resolved':str(p.resolve()),'sha256':hashlib.sha256(raw).hexdigest(),'source':raw.decode()}))\n''')
    assert fact['sha256'] == EXPECTED
    original = fact['source']
    candidate_module = (HERE / 'startup_reconciliation_candidate.py').read_text()
    startup = textwrap.indent(function(candidate_module, 'startup_update_open_orders'), '    ')
    prior_startup = function(original, 'startup_update_open_orders')
    candidate = original.replace(prior_startup, startup, 1)
    old = 'if self.config.get("cancel_open_orders_on_exit"):'
    assert function(candidate, 'cleanup').count(old) == 1
    prior_cleanup = function(candidate, 'cleanup')
    new_cleanup = prior_cleanup.replace(old, 'if self.config.get("cancel_open_orders_on_exit") and not getattr(\n                self, "_startup_reconciliation_pending", False\n            ):')
    candidate = candidate.replace(prior_cleanup, new_cleanup, 1)
    helper = function(candidate_module, 'validate_order_observation')
    classes = [n for n in ast.parse(candidate).body if isinstance(n, ast.ClassDef) and n.name == 'FreqtradeBot']
    assert len(classes) == 1
    lines = candidate.splitlines(keepends=True)
    index = classes[0].lineno-1
    candidate = ''.join(lines[:index])+'from decimal import Decimal, InvalidOperation\n\n\n'+helper+'\n\n'+''.join(lines[index:])
    compile(candidate, TARGET, 'exec')
    out = HERE / 'candidate'
    out.mkdir(exist_ok=True)
    files = {'freqtradebot.py.preimage': original,
             'freqtradebot.py': candidate,
             'freqtradebot.patch': ''.join(difflib.unified_diff(original.splitlines(True), candidate.splitlines(True), fromfile=TARGET, tofile=TARGET))}
    for name, text in files.items():
        with (out/name).open('x') as f:f.write(text)
    record = {'target':TARGET,'resolved_target':fact['resolved'],'preimage_sha256':EXPECTED,
              'candidate_sha256':hashlib.sha256(candidate.encode()).hexdigest(),
              'candidate_is_deployed':False,'files':{n:hashlib.sha256(t.encode()).hexdigest() for n,t in files.items()},
              'scope':['startup_update_open_orders','cleanup automatic-cancel condition','validate_order_observation helper'],
              'rollback':'Restore exact preimage bytes only if current candidate SHA matches; preserve any actual exchange effects and databases. No production mutation has occurred.'}
    with (out/'identity.json').open('x') as f:json.dump(record,f,indent=2);f.write('\n')
    print(json.dumps(record,indent=2))
