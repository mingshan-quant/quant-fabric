"""R12 frozen Source and exact fixture adapters, without production imports or IO."""
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath

FORWARD = 'evidence/daemon-R12-source-forward.json'
FORWARD_SHA = '720279f1177cc88e610cc932aacb5996fce117455b6d347706839bbfa86c5b50'
OPERATOR = 'tools/root_ops/original_daemon/R12/Root_R12_running_Source_adoption.Source.py'
WRAPPER = 'tools/root_ops/original_daemon/R12/Main_R12_original_daemon_finalstage_binding.Source.py'


def need(ok, reason):
    if not ok:
        raise ValueError('R12_Source:' + reason)


def checked(root, name, pin=None):
    rel = PurePosixPath(name)
    need(not rel.is_absolute() and '..' not in rel.parts, 'RELATIVE_MEMBER')
    p = root/name
    need(p.is_file() and not any(q.is_symlink() for q in (p, *p.parents)) and
         p.resolve().is_relative_to(root) and p.stat().st_size <= 524288, 'BOUNDED_REGULAR_MEMBER')
    raw = p.read_bytes()
    if pin is not None:
        need(len(raw) == pin['bytes'] and hashlib.sha256(raw).hexdigest() == pin['sha256'], 'MEMBER_WHOLE:' + name)
    return raw


def validate(root):
    root = Path(root).resolve(strict=True)
    raw = checked(root, FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA, 'FROZEN_FORWARD')
    value = json.loads(raw)
    need(value['schema'] == 'R19_R12_Source_candidate_forward_v1' and value['Source_only'] is True and
         value['runtime_adoption_proven'] is False and value['Root_Windows_Drive_02_mutations_by_this_change'] is False and
         value['old_R10_R11_original_files_and_P1_preserved'] is True and
         value['source_review_reports_do_not_become_runtime_acceptance'] is True, 'SOURCE_NOT_RUNTIME')
    history = value['prior_R11_hook']
    need(history['disposition'] == 'HISTORICAL_RUNNING_R11_HOOK_HOLD_PREFLIGHT_NAMEERROR_NOT_RESEARCH_SUCCESS' and
         history['actual_Root_traceback_observed'] is False and history['actual_Root_observed_class'] == 'NameError' and
         history['local_actual_full_namespace_missing_name'] == 're', 'HISTORICAL_FAILURE_NOT_HIDDEN')
    refs = value['refs']
    bodies = {name: checked(root, name, pin) for name, pin in refs.items()}
    need(refs[OPERATOR] == dict(bytes=31169, sha256='70244bc61bd4ad14e4509a2ab123c0f82aac2a68507cbe2af3b14345f6af0c35') and
         refs[WRAPPER] == dict(bytes=21886, sha256='c0ce2429b4957c6a2559b892256cd1221801e4f46ed9438af8a92f2f81ce1504'), 'FINAL_FROZEN_OPERATOR_WRAPPER')
    for name, expected in [('operator-P1.original.json', 'PASS_FINITE_R12_OPERATOR_SOURCE_ONLY'),
                           ('wrapper-P1.original.json', 'PASS_FINITE_R12_THIN_WRAPPER_SOURCE_ONLY')]:
        proof = json.loads(bodies['evidence/daemon-R12/' + name])
        adoption_field = 'runtime_or_research_adoption_proven' if name.startswith('operator') else 'runtime_adoption_proven'
        need(proof['decision'].startswith(expected) and proof[adoption_field] is False, 'P1_SOURCE_SCOPE')
    transforms = json.loads(bodies['tests/source_fixtures/owned_v2/R12/CI_ADAPTER_TRANSFORMS.json'])
    need(transforms['private_Root_journal_or_configuration_copied'] is False and
         transforms['fixtures_are_synthetic_not_actual_Root_proof'] is True, 'SYNTHETIC_NOT_ROOT_PROOF')
    counts = {}
    for adapter in transforms['adapters']:
        text = bodies[adapter['original_path']].decode()
        for change in adapter['replacements']:
            need(text.count(change['before']) == change['count'], 'EXACT_DECLARED_TRANSFORM')
            text = text.replace(change['before'], change['after'])
        actual = bodies[adapter['adapter_path']]
        need(text.encode() == actual, 'NO_UNDECLARED_TEST_CHANGES')
        test_class = next(n for n in ast.parse(actual).body if isinstance(n, ast.ClassDef) and n.name == 'Tests')
        count = sum(isinstance(n, ast.FunctionDef) and n.name.startswith('test_') for n in test_class.body)
        counts[adapter['kind']] = count
    need(counts == {'operator24': 24, 'wrapper13': 13}, 'AUTHOR_METHODS_RETAINED')
    synthetic = [json.loads(bodies[name]) for name in value['fixture_inputs']]
    need(synthetic[1]['no_live_Root_proof'] is True and synthetic[2]['no_live_Root_proof'] is True and
         synthetic[2]['operator_result']['binding_sha256'] ==
         hashlib.sha256(bodies[value['fixture_inputs'][0]]).hexdigest(), 'FIXTURE_JOIN_AND_LABEL')
    full = value['final_k_hook']
    need(full['disposition'] == 'FROZEN_SOURCE_INDEPENDENT_P1_PASS_CANDIDATE_RUNTIME_ADOPTION_UNPROVEN' and
         full['target'] == 'runtime/hub/self_operating_daemon.py' and full['bytes'] == 191742 and
         full['sha256'] == 'd92ddf6e370056018fca705c60fc8b3d59584ab4fd7af3936545b3dbc262db2a' and
         full['stdlib_globals_injected'] is False, 'FINAL_HOOK_SOURCE_NOT_ADOPTION')
    hook_manifest = json.loads(bodies['evidence/daemon-R12/hook-manifest.original.json'])
    hook_p1 = json.loads(bodies['evidence/daemon-R12/hook-P1.original.json'])
    need(hook_manifest['status'] == 'SOURCE_ONLY_NOT_RUNTIME_GO' and
         hook_manifest['daemon']['sha256'] == full['sha256'] and
         hook_p1['status'] == 'PASS' and hook_p1['checks_passed'] == 121 and
         hook_p1['daemon']['sha256'] == full['sha256'], 'EXACT_COMPLETE_NAMESPACE_P1')
    fm = json.loads(bodies['tests/source_fixtures/owned_v2/R12/hook/FULL_MODULE_CI_ADAPTER_TRANSFORMS.json'])
    need(fm['stdlib_or_hook_globals_injected'] is False and fm['Root_actual_journal_or_private_configuration_copied'] is False,
         'FULL_MODULE_FIXTURE_SCOPE')
    for adapter in fm['adapters']:
        text = bodies[adapter['original_path']].decode()
        for change in adapter['replacements']:
            need(text.count(change['before']) == change['count'], 'EXACT_FULL_MODULE_ADAPTER_TRANSFORM')
            text = text.replace(change['before'], change['after'])
        need(text.encode() == bodies[adapter['adapter_path']], 'NO_UNDECLARED_FULL_MODULE_ADAPTER_CHANGES')
    custody = bodies['tools/root_ops/original_daemon/R12/APPROVED_CUSTODY_THREE_FUNCTIONS.Source.py']
    wrapper = ast.parse(bodies[WRAPPER])
    wrapped_custody = ast.literal_eval(next(n.value for n in wrapper.body if isinstance(n, ast.Assign) and
                                          any(isinstance(t, ast.Name) and t.id == 'CUSTODY' for t in n.targets)))
    need(ast.dump(ast.parse(custody), include_attributes=False) ==
         ast.dump(ast.parse(wrapped_custody), include_attributes=False), 'CUSTODY3_EXACT_AST')
    for name, body in bodies.items():
        if name.endswith('.py'):
            compile(body, '<R12 Source candidate only>', 'exec', dont_inherit=True)
    return dict(Source_only=True, runtime_GO=False, R11_disposition=history['disposition'], fixture_methods=37,
                rows=[dict(target=name, **refs[name]) for name in (OPERATOR, WRAPPER,
                    'tools/root_ops/original_daemon/historical/R10_hook_unadopted.Source.py',
                    'tools/root_ops/original_daemon/historical/R11_hook_NameError.Source.py')],
                overrides={full['target']: dict(target=full['target'], bytes=full['bytes'], sha256=full['sha256'])})


if __name__ == '__main__':
    print(json.dumps(validate(Path(__file__).resolve().parents[1]), sort_keys=True))
