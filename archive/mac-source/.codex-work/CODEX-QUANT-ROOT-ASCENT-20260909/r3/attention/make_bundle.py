"""Generate local-only hash-bound handoff metadata and unified patch."""
import ast
import difflib
import hashlib
import json
import subprocess
from pathlib import Path

base = Path(__file__).resolve().parent
evidence = json.loads((base / 'evidence/hub-readonly.json').read_text())
targets = {
    'owner_attention_gate.py': '/opt/quant-fabric/10_scripts/owner_attention_gate.py',
    'worker_sleep_sentinel.sh': '/opt/quant-fabric/10_scripts/worker_sleep_sentinel.sh',
    'evolution_sentinel.sh': '/opt/quant-fabric/09_configs/hermes/scripts/evolution_sentinel.sh',
}
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

changes = []
diffs = []
for name, target in targets.items():
    before, after = base / 'preimage' / name, base / 'candidate' / name
    assert sha(before) == evidence['source_hashes'][target], target
    if name.endswith('.py'):
        ast.parse(after.read_text())
    else:
        subprocess.run(['bash', '-n', str(after)], check=True)
    changes.append(dict(target=target, preimage_sha256=sha(before), candidate_sha256=sha(after)))
    path = target.removeprefix('/opt/quant-fabric/')
    diffs.extend(difflib.unified_diff(before.read_text().splitlines(True), after.read_text().splitlines(True),
                                    fromfile='a/' + path, tofile='b/' + path))
(base / 'attention.patch').write_text(''.join(diffs))

disabled_policy = {
    'bef7bacec462': 'KEEP_DISABLED. Legacy model bridge, local lane. Original pause reason UNKNOWN. Require current authorized task consumer, model/budget scope and duplicate-dispatch review before any reenable.',
    '349b8150a0c1': 'KEEP_DISABLED. Legacy factory-state producer, local lane. Original pause reason UNKNOWN. Require current Root consumer and prove it cannot overwrite current state or duplicate the daily producer.',
    '8b9e9eaeca3d': 'KEEP_DISABLED / REENABLE_BLOCKED. Owner-origin CFB absorber wrapper already references the gate but executes the 0644 Python file directly. Must use the interpreter, propagate non-10 failures, and verify active evidence ownership, dedup and current consumers before considering reenable.',
    '78ddeaf33489': 'KEEP_DISABLED. Explicit pause reason: superseded_by_active_root_v9_no_current_v9_consumer. Do not revive the old ED_1 observer or deleted r2 loop. A new applicable consumer and independent scope review are prerequisites.',
}
classes = {
    'fa3182fe5911': 'DAILY_DIRECT_UNCHANGED_OTHER_AGENT',
    '563b243b25f1': 'OWNER_GATE_09_WRAPPER_TO_10_CORE',
    'a0d694f41de7': 'OWNER_GATE_EVOLUTION_ALERT_ONLY',
    'd7c1113abe6a': 'OWNER_GATE_RANKING_ALERT_ONLY',
    '40c9f5ae2eaa': 'OWNER_GATE_INTERNAL_PROJECTION_QUIET',
    'd786d873fc34': 'LOCAL_CRON_WITH_INTERNAL_QQ_DISPATCH_R2_FROZEN_UNCHANGED',
}
for job in evidence['jobs']:
    job['classification'] = classes.get(job['id'], 'LOCAL_LANE_NO_OWNER_CRON_DELIVERY')
    if not job['enabled']:
        job['classification'] = 'DISABLED'
        job['reenable_policy'] = disabled_policy[job['id']]
inventory = dict(observed_at=evidence['observed_at'], jobs=evidence['jobs'],
                 current_owner_delivery_jobs=5, enabled_internal_dispatchers=1,
                 disabled_jobs=len(disabled_policy),
                 note='Static inventory of installed Hermes jobs and targeted root cron inspection, not a whole-system sender proof.')
(base / 'evidence/path-inventory.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + '\n')
manifest = dict(status='LOCAL_CANDIDATE_BUILDER_TESTED_NOT_DEPLOYED',
                registry_role='PACKAGE_MANIFEST_DEPENDENCY', register_as_current=False,
                supersedes_r2=False,
                mission='CODEX-QUANT-ROOT-ASCENT-20260909', phase='R3 attention only',
                target_identity=evidence['target_identity'], observed_at=evidence['observed_at'],
                installed_hermes_commit=evidence['installed_commit'], changed_files=changes,
                patch_sha256=sha(base / 'attention.patch'),
                forbidden_actions_performed=[], formal_acceptance=False,
                tests={'candidate': '26 passed', 'preimage': '26 run; 13 expected failures and 1 unsupported-emit CLI error',
                       'python_ast': 'PASS', 'bash_n': 'PASS',
                       'native_queue_diagnostic': '6 passed; GAP_REPRODUCED, not a retry-fix acceptance',
                       'failure_truth_reader': '15 passed; original 26 gate tests unchanged and passing',
                       'transport': 'NO NEW SENDS; existing consumer receipts read only; installed function bodies tested with mocked transport boundary'},
                transport_retry_status='NATIVE_PENDING_ONLY_NO_FAILED_UNKNOWN_AUTO_REPLAY',
                failure_truth_reader={'function': 'owner_attention_gate.read_owner_delivery_failures',
                                      'schema': 'owner_native_delivery_failures_v1',
                                      'api': 'READER_API.md',
                                      'status': 'LOCAL_TESTED_AND_IN_MEMORY_HUB_READ_ONLY_VERIFIED',
                                      'consumer_integration_owner': 'Carson reporting_snapshot / main knowledge'},
                protected_unchanged={p: h for p, h in evidence['source_hashes'].items()
                                     if p.endswith('canonical_delivery_notification_dispatch.py')},
                evidence_sha256={p.name: sha(p) for p in sorted((base / 'evidence').glob('*')) if p.is_file()},
                local_source_sha256={p.name: sha(p) for p in (base / 'test_attention.py', base / 'probe_readonly.py', base / 'make_bundle.py',
                    base / 'test_native_delivery_retry.py', base / 'probe_retry_readonly.py', base / 'TRANSPORT_RETRY_INTEGRATION.md',
                    base / 'test_delivery_reader.py', base / 'READER_API.md')},
                handoff_owner='Main task owns Hub deployment, knowledge publication and independent acceptance')
(base / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'status': manifest['status'], 'changed_files': changes, 'tests': manifest['tests']}, indent=2))
