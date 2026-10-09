"""Create-only manifest and exact staging plan for the local168 delivery."""
import ast
import json
from pathlib import Path
import prepare as p

HERE = Path(__file__).resolve().parent
HUB = '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009'


def main():
    result = json.loads(p.read(HERE/'built/BUILD_RESULT.json'))
    tests = json.loads(p.read(HERE/'FINAL_TEST_RESULTS.json'))
    p.need(tests['passed'] is True and tests['tests'] == 18, 'directed_tests_required')
    pub = (HERE/'publisher/publish_worker168.py').read_bytes()
    # Extract the existing literal review contract without importing/calling publisher.
    tree = ast.parse(pub)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'review_binding')
    expected = next(n.value for n in fn.body if isinstance(n, ast.Assign)
                    and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'expected')
    keys = [ast.literal_eval(k) for k in expected.keys]
    p.save('publisher/REVIEW_FIELD_INDEX.json', p.encode({'status': 'REQUIREMENTS_ONLY_NOT_ACCEPTANCE',
        'required_exact_fields': keys, 'extra_required_source_review_sha256': p.REVIEW,
        'consumer': 'publish_worker168.py:review_binding'}))
    caller_names = ('d_once.py', 'collect.py', 'INPUT.json', 'DEPENDENCIES.json',
                    'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py')
    # This review requirement is deliberately outside the prebinding source manifest.
    p.save('caller-unbound/REVIEW_REQUIREMENTS.NOT_ACCEPTED.json', p.encode({
        'status': 'NOT_ISSUED_NOT_READY_GENERATION', 'required_verdict': 'QUALIFIED_EXACT_WORKER168_D_READONLY_ONCE',
        'task_id': p.TASK, 'reviewer_thread_id': 'ACTUAL_NON_MAIN_INDEPENDENT_REVIEWER_REQUIRED',
        'blocking_findings_required': [], 'files': {n: 'ACTUAL_BOUND_FILE_SHA256_REQUIRED' for n in caller_names},
        'Provider_authorized': False, 'research_grant': False, 'Hermes_signature': False, 'resource_grant': False,
        'not_a_review_or_grant': True}))
    staging = []
    for name in ('publish_worker168.py', 'binding-delta-MANIFEST.json', 'review/source-results.json'):
        src = 'publisher/'+name
        raw = p.read(HERE/src)
        staging.append({'source': src, 'bytes': len(raw), 'sha256': p.sha(raw),
                        'destination': HUB+'/worker168-publisher/'+name})
    for name in (p.PACKAGE, p.PACKAGE.replace('.zip', '_manifest.json')):
        src = 'built/prepared/'+name
        raw = p.read(HERE/src)
        staging.append({'source': src, 'bytes': len(raw), 'sha256': p.sha(raw),
                        'destination': HUB+'/worker168-publisher/'+name})
    p.save('STAGING_INDEX.json', p.encode({'status': 'PLAN_ONLY_NOT_STAGED_NOT_PUBLISHED',
        'create_only': True, 'files_available_now': staging,
        'actual_publisher_review_not_created_here': HUB+'/worker168-publisher/review/results.json',
        'caller_bound_destination': HUB+'/worker168-d-once', 'caller_files_after_actual_activation': list(caller_names),
        'actual_caller_review_not_created_here': HUB+'/worker168-d-once/REVIEW.json',
        'helper': 'bind_activation.py', 'generation': None,
        'original_readonly_dependencies': json.loads(p.read(HERE/'caller-unbound/DEPENDENCIES.json')),
        'no_production_command_executed': True, 'no_canonical_version_occupancy_claim': True}))
    p.save('RESULT.json', p.encode({**result, 'author_conclusion': 'LIMITED_LOCAL_INTEGRATION_CANDIDATE_READY_FOR_REVIEW',
        'independent_package_or_publisher_acceptance': False, 'tests': tests,
        'collector_complete_capture_bytes': 32*1024*1024, 'worker_complete_submission_bytes': 512*1024,
        'task_id': p.TASK, 'caller_status': 'NOT_READY_GENERATION',
        'publisher_sha256': p.sha(pub), 'activation_helper_sha256': p.sha(p.read(HERE/'bind_activation.py'))}))
    files = {}
    for path in sorted(HERE.rglob('*')):
        relative = path.relative_to(HERE).as_posix()
        if not path.is_file() or relative == 'MANIFEST.json' or relative.startswith('test-work/'):
            continue
        p.need('__pycache__' not in path.parts and not path.is_symlink(), 'unexpected_generated_or_symlink')
        files[relative] = p.read(path)
    rows = p.rows(files)
    raw = p.encode({'schema': 'worker168_root_diagnostic_complete_delivery_v1',
        'status': 'FROZEN_NOT_PUBLISHED_NOT_NATIVE_OBSERVED', 'files': rows,
        'file_count': len(rows), 'total_bytes': sum(r['bytes'] for r in rows),
        'generation': None, 'Provider_calls': 0, 'production_writes': 0})
    p.save('MANIFEST.json', raw)
    print(json.dumps({'manifest_sha256': p.sha(raw), 'file_count': len(rows),
        'total_bytes': sum(r['bytes'] for r in rows), 'publisher_sha256': p.sha(pub)}, indent=2))


if __name__ == '__main__':
    main()
