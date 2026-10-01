"""Complete only the existing independent review's persisted disposition."""
import hashlib
import json
import os
from pathlib import Path
import subprocess


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    h = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration')
    old = h / 'observed-history-r5b/acceptor-runtime-repaired'
    prior = json.loads((old / 'invocation.json').read_bytes())
    receipts = list(old.glob('capture/*/*/receipt.json'))
    assert len(receipts) == 1
    receipt = json.loads(receipts[0].read_bytes())
    session = '20260928_175418_8fc160'
    assert receipt['session_id'] == session
    assert receipt['execution']['reason'] == 'timeout' and receipt['result_available']
    assert isinstance(json.loads((old / 'phase2-result.json').read_bytes()), dict)
    assert 0 < (old / 'phase1b-result.json').stat().st_size < 32768
    manifest = old.parent / 'frozen-manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == 'b13ef3b667ecfc78ea4390667ac831dcb5274810184739ebae287fb6bd76d054'
    failed_wrapper = old / 'disposition-continuation/wrapper.stderr'
    assert failed_wrapper.read_text().strip() == 'native-run refused: a new attempt requires a distinct, newly authorized reference'
    out = old / 'remaining-disposition-authorized'
    out.mkdir(exist_ok=False)
    save(out / 'delegation.json', {
        'schema': 'main_scoped_engineering_delegation_v1',
        'authority': 'existing Owner G1G2 explicit same-contract independent-review and repair coordination delegation',
        'owner_turn': '01a0e6d7-13a7-7012-9b0b-993c4967f4f0',
        'scope': 'remaining own R5b P0/P1/P2 disposition and existing Registry consumption only',
        'previous_refusal': str(failed_wrapper),
        'previous_refusal_preserved': True,
        'not_a_new_owner_approval': True,
        'engineering_tool_iterations_cap': 12, 'engineering_seconds_cap': 240,
        'economic_allocation_changed': False, 'native_permissions_changed': False,
        'no_retry_after_native_approval_refusal': True,
    })
    request = out / 'request.txt'
    request.write_text('''Continue your SAME independent review 20260928_175418_8fc160, not a new all-system audit. Your last native result exists and says own source/replay/negative checks are complete but no signature or Registry consumption. Preserve the timeout and all findings. Original scope and protections remain unchanged. This is engineering review continuation under the existing Owner contract, not new research allocation.

Complete only the remaining disposition YOU identified: persist your own P0/P1/P2 based on your actual observations and raw tool results plus actual rollback/production identity evidence. Fresh raw inspection proves phase1-result.json and phase1b-result-run1/run2.json contain Traceback text, not valid JSON. phase1b-result.json is a multi-record stdout stream, not one JSON object; phase2-result.json is valid JSON. Preserve all raw files, parse each actual record only according to its structure, and do NOT count failed attempts as successful repeat runs. Main's three launch helpers stopped before any native continuation because they incorrectly required stdout files to be single JSON objects. No new native review has been launched by them. Keep your native raw tool results and use only successful observations for their actual scope. Leave original partial-findings timestamps unchanged and write an append-only correction with actual timestamps, not guessed historical times. Verify whether a signature or Registry side effect already exists before writing. Use unchanged hub_canonical_accept.py validate-only then your actual scoped verdict if qualified, then existing canonical_delivery_registry.py --refresh and read back only this target. Persist your final signed/disposition and receiving references. You may reject or remain partial with concrete evidence; Main cannot dictate your verdict. Do not repeat completed behavioral tests, entire source reads, or broad Registry scans. No production edits, new allocation, task enqueue, budget reset, notification or fence release.

Main will handle your N1-N4 findings; do not erase them. Your observation of stale/corrupt unrelated historic inputs is not blanket system acceptance. The paired-skip description must reflect your actual finding rather than Main's earlier wording. Keep the same explicit finite target, no economic acceptance. Current exact manifest is the absolute ../frozen-manifest.json from the original directory and its SHA remains b13ef3b667ecfc78ea4390667ac831dcb5274810184739ebae287fb6bd76d054.

Absolute original evidence directory: ''' + str(old) + '''
Absolute output directory: ''' + str(out) + '''

Use few deterministic batched terminal commands for own record construction and signing. At most12 tool iterations /240seconds; reserve time for your actual final status. Native refusal remains binding. In particular do not retry the refused overwrite of phase1_readonly_replay.py or route that edit elsewhere. The existing results already suffice to describe your completed checks. Registry may commit its state but fail to update a report outside this sandbox; inspect actual target/signature before retry and let the existing scheduler own its report. No scope expansion. Main alone resolves its attended outer fence.
''')
    args = list(prior['args'])
    unit = 'qf-history-disposition-scoped-r5b-20260928'
    for i, value in enumerate(args):
        if value.startswith('--unit='):
            args[i] = '--unit=' + unit
        elif value.startswith('--property=RuntimeDirectory='):
            args[i] = '--property=RuntimeDirectory=' + unit
        elif value.startswith('--property=RuntimeMaxSec='):
            args[i] = '--property=RuntimeMaxSec=300'
        elif value.startswith('--property=StandardOutput='):
            args[i] = '--property=StandardOutput=append:' + str(out / 'wrapper.stdout')
        elif value.startswith('--property=StandardError='):
            args[i] = '--property=StandardError=append:' + str(out / 'wrapper.stderr')
        elif value.startswith('TMPDIR='):
            args[i] = 'TMPDIR=/run/' + unit
        elif value.startswith('SQLITE_TMPDIR='):
            args[i] = 'SQLITE_TMPDIR=/run/' + unit
    for key, value in {'--attempt-id': 'remaining-scoped-disposition',
                       '--authorization-ref': 'delegation-sha256:' + hashlib.sha256((out / 'delegation.json').read_bytes()).hexdigest(), '--timeout': '270',
                       '--max-turns': '12', '--run-budget': '240', '--query-file': str(request)}.items():
        args[args.index(key) + 1] = value
    delimiter = args.index('--')
    args[delimiter:delimiter] = ['--session-id', session]
    args.extend(['--resume', session, '--no-restore-cwd'])
    save(out / 'invocation.json', {'args': args, 'unit': unit, 'prior_receipt': str(receipts[0]),
         'resume_session': session, 'request_sha256': hashlib.sha256(request.read_bytes()).hexdigest(),
         'criteria_changed': False, 'approval_policy_changed': False})
    proc = subprocess.run(args, capture_output=True, text=True, timeout=20)
    record = {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr,
              'meaning': 'scoped native continuation submission, not acceptance'}
    save(out / 'launch-receipt.json', record)
    print(json.dumps(record))
    return proc.returncode


if __name__ == '__main__':
    raise SystemExit(main())
