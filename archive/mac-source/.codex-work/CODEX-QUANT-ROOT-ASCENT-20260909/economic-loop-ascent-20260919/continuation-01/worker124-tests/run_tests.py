"""Produce model-free builder evidence and a candidate-only custody manifest."""
import ast
import difflib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import platform
import sys
import unittest

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
C = B.parent
sys.path.insert(0, str(B))
SOURCE = C/'worker124-repair/deepseek_harness_canary.py'
PREIMAGE = B/'preimage/deepseek_harness_canary.py'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
inventory = json.loads((B/'preimage/inventory.json').read_text())
current = {str(p.relative_to(SOURCE.parent)): sha(p) for p in sorted(SOURCE.parent.rglob('*')) if p.is_file()}
changed = [k for k in sorted(inventory.keys() | current.keys()) if inventory.get(k) != current.get(k)]
assert 'deepseek_harness_canary.py' in changed
assert set(changed) <= {'deepseek_harness_canary.py', 'local_worker_client.py'}, changed
external_changes = [p for p in changed if p != 'deepseek_harness_canary.py']
compile(SOURCE.read_bytes(), str(SOURCE), 'exec')
suite = unittest.defaultTestLoader.discover(str(B), pattern='test_*.py')
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
assert not result.expectedFailures and not result.skipped
import test_transport as transport
spec = importlib.util.spec_from_file_location('preimage123_negative_control', PREIMAGE)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
new = transport.h
negative_output = io.StringIO()
try:
    transport.h = old
    negative_suite = unittest.TestSuite(transport.TransportTests(name) for name in (
        'test_gap_real_research_failure_must_preserve_selected_launcher_identity',
        'test_gap_changed_launcher_between_prepare_and_launch_must_prevent_model',
        'test_gap_injection_env_rejected_before_profile_process'))
    negative = unittest.TextTestRunner(stream=negative_output, verbosity=2).run(negative_suite)
finally:
    transport.h = new
negative_detected = len(negative.failures) + len(negative.errors) == 3
def functions(path):
    return {n.name: ast.dump(n) for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef)}
before, after = functions(PREIMAGE), functions(SOURCE)
changed_functions = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
assert changed_functions == sorted(['_research_process_environment', '_research_bound_installation',
                                  'prepare_research_profile', 'real_research_command', 'real_research',
                                  'research_profile_attestation', 'main'])
evidence = {'schema': 'worker124_builder_transport_tests_v1', 'builder_only': True,
            'source_sha256': sha(SOURCE), 'preimage123_sha256': sha(PREIMAGE),
            'runtime': platform.python_version(), 'platform': platform.system(),
            'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
            'expected_failures': len(result.expectedFailures), 'skipped': len(result.skipped),
            'stdout': output.getvalue(), 'preimage_negative_control': {
                'tests': negative.testsRun, 'defects_detected': negative_detected,
                'failures': len(negative.failures), 'errors': len(negative.errors),
                'stdout': negative_output.getvalue()},
            'changed_files': ['deepseek_harness_canary.py'], 'changed_functions': changed_functions,
            'external_collaborator_changes_observed': {p: {'before': inventory[p], 'now': current[p]} for p in external_changes},
            'unchanged_other_files': len(current)-len(changed),
            'launcher_grammar_ast_unchanged': before['_routing_launcher_spec'] == after['_routing_launcher_spec'],
            'copied_release123_receipt': 'UNCHANGED_HISTORICAL_NOT_CURRENT124',
            'paid_model_calls': 0, 'network_calls': 0, 'windows_target_run': False,
            'build_or_publication_or_deployment': False,
            'limitations': ['Synthetic Windows filesystem and stubbed model boundary; no actual target execution.',
                            'Native healthy protocol fixtures mock composition; Windows launcher binding is tested end to end with process stubs.',
                            'Immediate prelaunch identity revalidation, not atomic protection against hostile concurrent file replacement.',
                            'Unknown actual Windows wrapper remains unreviewed and fails closed.']}
(B/'test-results.json').write_text(json.dumps(evidence, indent=2)+'\n')
(B/'helper.diff').write_text(''.join(difflib.unified_diff(PREIMAGE.read_text().splitlines(True), SOURCE.read_text().splitlines(True), fromfile='preimage123/deepseek_harness_canary.py', tofile='worker124-repair/deepseek_harness_canary.py')))
records = {str(p.relative_to(C)): {'sha256': sha(p), 'bytes': p.stat().st_size}
           for p in sorted(B.rglob('*')) if p.is_file() and p.name != 'MANIFEST.json'}
records[str(SOURCE.relative_to(C))] = {'sha256': sha(SOURCE), 'bytes': SOURCE.stat().st_size}
manifest = {'schema': 'worker124_repair_candidate_manifest_v1', 'status': 'BUILDER_TESTED_CANDIDATE_ONLY',
            'package_release': 'NOT_BUILT_NOT_PUBLISHED', 'files': records,
            'all_tests_passed': result.wasSuccessful() and negative_detected}
(B/'MANIFEST.json').write_text(json.dumps(manifest, indent=2, sort_keys=True)+'\n')
print(json.dumps({'tests': result.testsRun, 'all_tests_passed': manifest['all_tests_passed'],
                  'source_sha256': sha(SOURCE), 'manifest_sha256': sha(B/'MANIFEST.json'),
                  'evidence_sha256': sha(B/'test-results.json')}, indent=2))
sys.exit(0 if manifest['all_tests_passed'] else 1)
