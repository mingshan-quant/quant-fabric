"""Continue the existing Hermes disposition, without Builder signing."""
from pathlib import Path
import hashlib
import json
import subprocess

BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926')
TARGET = BASE / 'r71-integration/deployment-contract-r6'
OLD = TARGET / 'acceptor'
OUT = TARGET / 'acceptor-disposition-continuation'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, v):
    with p.open('x') as f:
        json.dump(v, f, ensure_ascii=False, indent=2)


assert sha(TARGET / 'frozen-manifest.json') == '398f34d54f58ff8c2dea3f54ebefa5a3d97ab23c577cd1dc5adeeb2e04b85445'
receipt = next(OLD.glob('capture/*/*/receipt.json'))
raw = json.loads(receipt.read_bytes())
assert raw['execution']['native_exit_code'] == 0 and raw['result_available']
OUT.mkdir(exist_ok=False)
save(OUT / 'delegation.json', {
    'authority': 'Existing Owner same-Mission independent acceptance and repair coordination',
    'scope': 'Complete prior Hermes R6 disposition after confirmed invocation/import defect',
    'prior_native_receipt': str(receipt), 'prior_receipt_sha256': sha(receipt),
    'no_new_owner_approval': True, 'no_native_permission_change': True,
    'no_production_mutation': True, 'tool_iterations_cap': 8, 'seconds_cap': 240})
request = OUT / 'request.txt'
request.write_text('''Continue your existing independent R6 review, not a new full audit. Previous native session 20260928_185303_e24d17 completed its scoped read-only checks and wrote actual findings, but exhausted14calls after invoking the signer incorrectly with Python -I and locating an archived Registry copy. Neither invocation entered signing; this is not an approval refusal. Preserve all previous failed calls and evidence. Do not repeat45file checks, source scans, database snapshots, or deployment. No production edits, allocation/dispatch/model calls, notifications or Main fence release. If native approval is denied, stop that action; do not change channels or permissions.

Your existing files are under ''' + str(OLD) + '''/ : p0-scope-snapshot.json, p1-evidence-snapshot.json, p2-limits-and-unresolved.json, hermes-r6-acceptor-receipt.json and capture/*/*/result.jsonl. Reuse your own valid checks, inspect relevant remaining findings only. Preserve notes about runtime loaded-code proof, exact manifest path scope and registration replay not independently rerun. No forced verdict: PARTIAL remains valid if those limit acceptance. Do not call engineering proposal rejection economic failure or rewrite its model output.

Actual CURRENT signer: /opt/quant-fabric/10_scripts/hub_canonical_accept.py. Actual CURRENT consumer: /opt/quant-fabric/10_scripts/canonical_delivery_registry.py. Use project interpreter /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B, with PYTHONPATH=/opt/quant-fabric/10_scripts; do not use -I, archived code or an alternative signing mechanism. First boundedly inspect these current entrypoint identities and existing per-target state. Existing canonical_delivery_registry_state.json deliveries contains the exact R6 manifest as NEW_UNREVIEWED, not the allocation registry. Manifest is ''' + str(TARGET / 'frozen-manifest.json') + ''' SHA398f34d54f58ff8c2dea3f54ebefa5a3d97ab23c577cd1dc5adeeb2e04b85445. Allocation identity is separate; inspect the path actually named by research_development_operational_allocation.py constants only if necessary, not a broad find.

Within8calls/240seconds reserve time to persist your actual disposition. If justified by your retained own P0/P1/P2, validate using --manifest PATH --p0 PATH --p1 PATH --p2 PATH --decision ACCEPTED_WITH_NOTES --validate-only. Then only YOU may sign your own applicable scope using the same original signer and your real notes, no --validate-only. A changed or insufficient finding must not be signed merely to finish. No Builder signing. Refresh the existing Registry with --refresh and inspect this exact manifest row. Nonzero may still have committed: inspect before any retry; no duplicate signature. Persist exact signature/hash, scope/limits and Registry receipt or specific remaining blocker under ''' + str(OUT) + '''. Native process exit0 is not signing or Registry acceptance. Do not summarize four unrelated scopes or spend the remaining budget restating the whole contract.
''', encoding='utf-8')
args = list(json.loads((OLD / 'invocation.json').read_bytes())['args'])
for i, value in enumerate(args):
    args[i] = value.replace(str(OLD), str(OUT)).replace('qf-contract-review-r6-20260928', 'qf-contract-disposition-r6-20260928')
for key, value in {'--run-id': 'deployment-contract-r6-disposition-20260928',
                   '--attempt-id': 'existing-review-import-correction',
                   '--authorization-ref': 'delegation-sha256:' + sha(OUT / 'delegation.json'),
                   '--timeout': '270', '--max-turns': '8', '--run-budget': '240',
                   '--query-file': str(request)}.items():
    args[args.index(key) + 1] = value
save(OUT / 'invocation.json', {'args': args, 'prior_session': raw['session_id'],
                             'no_approval_change': True, 'request_sha256': sha(request)})
p = subprocess.run(args, capture_output=True, text=True, timeout=20)
result = {'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr,
          'meaning': 'Submission only; not acceptance'}
save(OUT / 'launch-receipt.json', result)
print(json.dumps(result))
