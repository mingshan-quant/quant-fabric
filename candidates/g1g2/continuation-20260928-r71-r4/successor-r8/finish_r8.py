"""Continue only the independent R8 disposition; never sign as Builder."""
from pathlib import Path
import hashlib
import json
import subprocess

TARGET = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/successor-r8/shadow04')
OLD = TARGET / 'acceptor'
OUT = TARGET / 'acceptor-disposition-continuation'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, v):
    with p.open('x') as f:
        json.dump(v, f, ensure_ascii=False, indent=2)


assert sha(TARGET / 'frozen-manifest.json') == 'dbe69d7a1ca35f2bcadba3dc469292579f95201184e87cc2b6fe4661716d3d58'
receipt = next(OLD.glob('capture/*/*/receipt.json'))
prior = json.loads(receipt.read_bytes())
assert prior['session_id'] == '20260928_214827_0c044a'
assert prior['execution']['raw_complete'] and prior['execution']['reason'] == 'exited'
assert prior['result_available'] and prior['execution']['native_exit_code'] == 1
OUT.mkdir(exist_ok=False)
save(OUT / 'delegation.json', dict(authority='Existing Owner same-Mission scoped disposition continuation',
    prior_receipt=str(receipt), prior_receipt_sha256=sha(receipt),
    scope='Finish retained Hermes R8 independent judgment, signing and exact Registry consumption only',
    no_production_code_or_allocation_changes=True, no_native_permission_change=True,
    tool_iterations_cap=6, seconds_cap=180))
request = OUT / 'request.txt'
request.write_text('''You are Hermes continuing your own scoped R8 acceptance. The preceding session 20260928_214827_0c044a ended after18tools with native exit1 and complete retained result, NOT a permission denial. Reuse its valid P0/P1/P2 and do NOT redo the audit. No code edits, research/allocation/dispatch, fence release or external notification. Preserve registered provider/model and all native permission rules; stop on an actual denial.

Frozen manifest: ''' + str(TARGET / 'frozen-manifest.json') + '''
SHA256 dbe69d7a1ca35f2bcadba3dc469292579f95201184e87cc2b6fe4661716d3d58.
Your original acceptor directory: ''' + str(OLD) + '''
Your retained result is alongside receipt: ''' + str(receipt) + '''
You already wrote acceptor-p0.json, acceptor-p1.json, acceptor-p2.json and your own /opt/quant-fabric/09_configs/hermes/cache/scratch/r8_sign.py. You reported all bounded checks complete, proposed a scoped disposition with5notes, but signing/Registry were NOT executed because tool budget expired. Do not call that final acceptance yet. Your first replay failure remains unresolved in cause despite4later exact matches; preserve the limitation, do not claim it was proved an invocation cause. A different/PARTIAL conclusion remains yours if necessary.

Within6tools/180seconds, inspect your retained decisive artifacts and your own signer script, check whether the exact manifest already has a signature to prevent duplication, then ONLY YOU may perform your justified disposition with unchanged hub_canonical_accept.py. Main does not sign. The existing signer's project interpreter/sys.path is necessary; do not use Python -I/-P for that CLI. Do not print any key. Preserve scope and unresolved evidence limitations. Signing, if justified, qualifies four modules and actual recovery only; not economic results, future unlimited allocations, or authority to release exhausted06.

Use the existing canonical_delivery_registry.py --refresh and read EXACT manifest_sha256 from /opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json, plus its matching CANONICAL_ACCEPTED event. Do NOT broadly enumerate/scan ledger files: the previous own r8_sign.py has a broad search after refresh, which is unnecessary. You may correct that receipt-collection part of your own scratch script without changing evaluator/signature criteria or disposition to manufacture a pass. If a command fails after submitting, inspect side effects before retrying; never duplicate a signature.

Save signature path/hash, actual signed scope, exact Registry event/row and native exit or precise remaining failure under ''' + str(OUT) + '''. You retain write access to your prior acceptor output for your existing own receipt only; do not alter P0/P1/P2 to pass. Avoid consuming this budget restating findings. Main will verify your real signature through the deployed hook and register only the already-authorized finite07 after genuine acceptance. No forced verdict, no self-acceptance by Builder.
''', encoding='utf-8')
args = list(json.loads((OLD / 'invocation.json').read_bytes())['args'])
for i, value in enumerate(args):
    args[i] = value.replace(str(OLD), str(OUT)).replace('qf-proposal-review-r8-20260928', 'qf-proposal-disposition-r8-20260928')
    if args[i].startswith('--property=ReadWritePaths='):
        args[i] += ' ' + str(OLD)
    if args[i].startswith('--property=RuntimeMaxSec='):
        args[i] = '--property=RuntimeMaxSec=240'
for key, value in {'--run-id': 'proposal-interface-r8-disposition-20260928',
    '--attempt-id': 'retained-review-sign-and-consume',
    '--authorization-ref': 'delegation-sha256:' + sha(OUT / 'delegation.json'),
    '--timeout': '210', '--max-turns': '6', '--run-budget': '180',
    '--query-file': str(request)}.items():
    args[args.index(key) + 1] = value
save(OUT / 'invocation.json', dict(args=args, prior_session=prior['session_id'],
    no_approval_change=True, request_sha256=sha(request)))
p = subprocess.run(args, capture_output=True, text=True, timeout=20)
result = dict(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr,
    meaning='Submission only, not acceptance')
save(OUT / 'launch-receipt.json', result)
print(json.dumps(result))
