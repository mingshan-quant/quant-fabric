"""Read-only AST inspection of the fixed R14 caller; never import or run it."""
import ast
import hashlib
import json
from pathlib import Path
import sys

path = Path(sys.argv[1])
raw = path.read_bytes()
assert hashlib.sha256(raw).hexdigest() == 'f3961a84fe0323286938cf7e43b2b86a0a1b8a9dcc44872b91cb3f322420163c'
tree = ast.parse(raw, filename=str(path))
functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def calls(function, name):
    return sorted(node.lineno for node in ast.walk(functions[function])
                  if isinstance(node, ast.Call)
                  and ((isinstance(node.func, ast.Name) and node.func.id == name)
                       or (isinstance(node.func, ast.Attribute) and node.func.attr == name)))


scope_authority = calls('exact_scope', 'original_authority')
recheck_authority = calls('recheck', 'original_authority')
scope_entry = calls('main', 'exact_scope')
recheck_entry = calls('main', 'recheck')
phase_entry = calls('main', 'phase_write')
assert scope_authority == [423] and recheck_authority == [650]
assert scope_entry == [748] and recheck_entry == [786] and phase_entry == [792]
assert scope_entry[0] < recheck_entry[0] < phase_entry[0]
fenced = [node for node in ast.walk(functions['main'])
          if isinstance(node, ast.With) and any(
              isinstance(item.context_expr, ast.Call)
              and isinstance(item.context_expr.func, ast.Name)
              and item.context_expr.func.id == 'fences' for item in node.items)]
assert len(fenced) == 1
assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
           and node.func.id == 'recheck' for node in ast.walk(fenced[0]))
assert not calls('exact_scope', 'phase_write') and not calls('recheck', 'phase_write')
print(json.dumps({'status': 'PASS_STATIC_FIXED_CALLER_LIFECYCLE',
                  'caller_sha256': hashlib.sha256(raw).hexdigest(),
                  'exact_scope_original_authority_line': scope_authority[0],
                  'recheck_original_authority_line': recheck_authority[0],
                  'main_exact_scope_line': scope_entry[0],
                  'main_fenced_recheck_line': recheck_entry[0],
                  'main_phase_write_line': phase_entry[0],
                  'caller_imported_or_executed': False,
                  'full_authority_chain_executed': False}, sort_keys=True))
