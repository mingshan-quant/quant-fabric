"""Builder-only read-only replay; original reviewer artifact is never edited."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE / 'verifier.original.H64.py'
PIN = '2747bb80637b14ade46d2731f25e7e26db66121998dd11640be0549bebadd73a'

class CorrectOwnedPath(ast.NodeTransformer):
    count = 0
    def visit_BinOp(self, node):
        self.generic_visit(node)
        if (isinstance(node.op, ast.Div) and isinstance(node.left, ast.Name)
                and node.left.id == 'R4' and isinstance(node.right, ast.Constant)
                and node.right.value == 'receiver-freeze-r2/active-config.preimage.json'):
            self.count += 1
            node.left = ast.Attribute(value=ast.Name(id='R4', ctx=ast.Load()),
                                      attr='parent', ctx=ast.Load())
        return node

body = ORIGINAL.read_bytes()
if hashlib.sha256(body).hexdigest() != PIN:
    raise ValueError('diagnostic:original_review_source_changed')
tree = ast.parse(body, filename=str(ORIGINAL))
fix = CorrectOwnedPath()
tree = fix.visit(tree)
if fix.count != 2:
    raise ValueError('diagnostic:exact_two_path_occurrences')
ast.fix_missing_locations(tree)
namespace = {'__name__': '__builder_readonly_reviewer_diagnostic__',
             '__file__': str(ORIGINAL)}
try:
    exec(compile(tree, str(ORIGINAL), 'exec', dont_inherit=True), namespace)
except SystemExit as result:
    code = result.code
    if code not in (0, 1):
        raise
    print(json.dumps({'builder_only': True, 'independent_acceptance': False,
        'original_reviewer_source_sha256': PIN, 'path_corrections': fix.count,
        'original_actor_artifact_modified': False, 'signature_written': False,
        'paid_calls': 0, 'replayed_probe_exit': code}))
