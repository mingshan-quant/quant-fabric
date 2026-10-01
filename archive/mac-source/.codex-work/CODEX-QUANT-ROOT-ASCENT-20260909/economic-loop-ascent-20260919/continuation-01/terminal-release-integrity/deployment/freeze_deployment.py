"""Freeze local operational tooling and the unsubmitted existing-consumer correction."""
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(path, value):
    raw = (json.dumps(value, indent=2, sort_keys=True)+'\n').encode()
    if path.exists():
        assert path.read_bytes() == raw, path
    else:
        with path.open('xb') as stream:
            stream.write(raw)


p0 = json.loads((D/'preflight-p0.json').read_bytes())
save(D/'natural-report-correction-candidate.json', {
    'status': 'CANDIDATE_ONLY_NOT_QUEUED_NOT_SENT',
    'report_id': 'qf-daily-20260920-bj0600', 'window_end': '2026-09-19T22:00:00+00:00',
    'historical_subjects': p0['natural_report'],
    'consumer': {'path': '/opt/quant-fabric/10_scripts/operating_report.py',
                 'sha256': p0['files']['10_scripts/operating_report.py']['sha256'],
                 'generate_api': {'revise': True, 'existing_only': True, 'publish_compat': False,
                                  'if_changed': False, 'end': '2026-09-19T22:00:00+00:00'},
                 'notification_api': 'request_correction(root,end,revision,expected_md_sha256); existing sender only'},
    'preconditions': ['Main-deployed reader matches revision2 candidate hash; native tests and read verified',
                      'no equivalent current/in-flight correction; preserve original seal and revision 0001',
                      'existing consumer implementation hash unchanged or Main reconciled',
                      'revised same-window separations verified; no retroactive economic/evidence fabrication'],
    'reason': 'Three pending_activation result receipts were rejected by a terminal-only reader, not caused by later release commits.',
    'semantics': 'Keep nonterminal receipts distinct; no terminal/economic count increment from staged updates.',
    'closed_fact_identity_note': 'Separations-only correction may require explicit revision; do not assume automatic if_changed detects it.',
    'missing_0605_delivery': 'SEPARATE_MAIN_BANACH_AUDIT_NOT_CLOSED_HERE',
    'independent_acceptance': False, 'economic_effect': False,
})
tests = json.loads((D/'local-runner-tests.json').read_bytes())
assert tests['tests'] == 16 and tests['errors'] == tests['failures'] == 0
paths = sorted(p for p in (D/'bundle').rglob('*') if p.is_file())
paths += [D/n for n in ['README.md','main_owned.py','native_transaction.py','native_behavior.py',
    'prepare_bundle.py','test_deployment.py','local-runner-tests.json','preflight-p0.json',
    'tls-health-readonly.json','natural-report-correction-candidate.json','freeze_deployment.py']]
save(D/'DEPLOYMENT_MANIFEST.json', {
    'status': 'MAIN_OWNED_TOOL_FROZEN_NOT_EXECUTED_ON_HUB',
    'revision2_manifest_sha256': '798fbbdf3f7c2964f94f19842783aa08146418ddb4d79a9d753ff215f3dbb133',
    'deployment_plan_sha256': sha(D/'bundle/deployment-plan.json'),
    'local_runner_tests': 16, 'native_test_suite': 36, 'native_hub_suite_executed_by_sidecar': False,
    'readonly_both_listener_health': True, 'production_transition': False,
    'full_live_rollback_exercised': False, 'canonical_writes': False,
    'files': [{'path': str(p.relative_to(D)), 'sha256': sha(p), 'bytes': p.stat().st_size} for p in paths],
})
print(json.dumps({'deployment_manifest_sha256': sha(D/'DEPLOYMENT_MANIFEST.json'),
                  'plan_sha256': sha(D/'bundle/deployment-plan.json'), 'files': len(paths)}, indent=2))
