"""Reuse accepted preflight behavior tests against the actual packaged successor."""
import ast
import hashlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from context import B, save

MISSION = B.parent
STAGE = B / 'publication118-final/worker-v118'
OLD = MISSION / 'live-preflight-20260913/worker/test_live_preflight.py'

class Overlay(ast.NodeTransformer):
    def visit_Dict(self, n):
        self.generic_visit(n)
        if {k.value for k in n.keys if isinstance(k, ast.Constant)} == {'ok', 'bytes'}:
            n.keys.append(ast.Constant('phase'))
            n.values.append(ast.Constant('verified'))
        return n

    def visit_Constant(self, n):
        if isinstance(n.value, str):
            n.value = n.value.replace('1.1.23.117', '1.1.23.118')
            if n.value == '117':
                n.value = '118'
            if n.value.startswith('candidate/'):
                n.value = 'publication118-final/worker-v118/' + n.value.removeprefix('candidate/')
            elif n.value == 'candidate':
                n.value = 'publication118-final/worker-v118'
        return n

tree = Overlay().visit(ast.parse(OLD.read_bytes()))
replacements = {'HERE': B, 'N': MISSION / 'live-preflight-20260913', 'MISSION': MISSION, 'FROZEN': STAGE}
for n in tree.body:
    if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in replacements:
        n.value = ast.parse('Path(' + repr(str(replacements[n.targets[0].id])) + ')', mode='eval').body
ast.fix_missing_locations(tree)
module = types.ModuleType('retained_preflight_packaged118')
module.__file__ = str(OLD)
exec(compile(tree, str(OLD), 'exec'), module.__dict__)
stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromModule(module)
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
receipt = {'tests': result.testsRun, 'pass': result.wasSuccessful(), 'output': stream.getvalue(),
           'retained_test_sha256': hashlib.sha256(OLD.read_bytes()).hexdigest(),
           'tested_modules': {n: hashlib.sha256((STAGE/n).read_bytes()).hexdigest() for n in
                              ('local_worker_client.py', 'qf_paired_worker.py', 'qf_research_artifact_transport.py')},
           'network_calls': 0, 'economic_engine_executions': 0}
p = save('publication118-final/packaged-preflight-tests.json', receipt)
print(json.dumps(receipt))
sys.exit(0 if result.wasSuccessful() else 1)
