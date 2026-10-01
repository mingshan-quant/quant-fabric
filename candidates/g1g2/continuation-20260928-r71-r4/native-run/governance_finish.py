"""Resume the exhausted native review once, preserving its own completed checks."""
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
    old = h / 'governance-acceptor-r4'
    prior = json.loads((old / 'invocation.json').read_bytes())
    receipts = list(old.glob('capture/*/*/receipt.json'))
    assert len(receipts) == 1
    receipt = json.loads(receipts[0].read_bytes())
    session = '20260928_164605_b96af1'
    assert receipt['session_id'] == session and receipt['execution']['native_exit_code'] == 1
    assert receipt['execution']['reason'] == 'exited' and receipt['result_available']
    assert (old / 'acceptor-p0.json').is_file() and (old / 'acceptor-p1.json').is_file()
    capture = h / 'native-capture-r4/native_run.py'
    assert hashlib.sha256(capture.read_bytes()).hexdigest() == '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
    out = old / 'disposition-continuation'
    out.mkdir(exist_ok=False)
    request = out / 'request.txt'
    request.write_text('''Continue YOUR SAME review session 20260928_164605_b96af1. Prior failure was tool-iteration exhaustion, not an approval rejection. Reuse your already completed 45 tool calls and own acceptor-p0.json / acceptor-p1.json in the parent directory. Do not restart inspection, reread all source files, or reproduce accepted material tests. No independent finding has been signed yet according to your own final result. Original criteria, native protections, scope and resource decision remain unchanged.

Finish only what your prior final response explicitly left undone: your own P2 and scoped finding; unchanged signer validate-only then, if your independent verdict is qualified, one real scoped signature; Registry refresh and target readback; then separately consume the EXISTING original successor-06 decision through register_successor06 with the previously verified native-bindings-r4.json. Preserve all old consumption and original finite limits. You may decline with an actual evidence-backed defect. Do not invent an acceptance requirement or claim success from helper exit. Do not repeat a committed signature or registry mutation; read receipts if an operation returns nonzero. Main still owns release of the attended outer fence, not you.

The exact deployed manifest is unchanged: ../frozen-governance-r4-manifest.json relative to the original governance-acceptor-r4 directory, SHA256 8f0abcde6011cbf3362de35add761411c55d897bb74aa144110be49acb83ecea. Use its absolute path from your prior request. Keep your P0/P1 as historical fresh observations, adding only an actual changed observation if necessary. Persist P2/finding and actual action receipts in this disposition-continuation directory. Your previous own evidence, notes, exact signer commands and the integration entry are in your resumed context; do not spend this continuation rediscovering them.

Use a few deterministic batched terminal actions for arithmetic/hash/receipt inspection and the actual operations, not dozens of short read_file calls. This continuation allows at most12 tool iterations and240seconds. Reserve time to persist your own final disposition and receiving/blocker before finishing. Native approval refusal must be preserved; no bypass, no permission changes, no new economic task, no external notifications. Signature and allocation registration are distinct. No broad audit or new resource decision. This is same-contract completion, not a new Mission or an instruction to accept.
''')
    args = list(prior['args'])
    unit = 'qf-governance-disposition-r4-20260928'
    args[args.index('--unit=' + prior['unit'])] = '--unit=' + unit
    for i, value in enumerate(args):
        if value.startswith('--property=RuntimeDirectory='):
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
    for key, value in {'--attempt-id': 'resume-own-p0-p1-disposition',
                       '--authorization-ref': 'owner-g1g2-same-contract-remaining-disposition',
                       '--timeout': '270', '--max-turns': '12', '--run-budget': '240',
                       '--query-file': str(request)}.items():
        args[args.index(key) + 1] = value
    args.extend(['--resume', session])
    save(out / 'invocation.json', {'args': args, 'source_invocation': str(old / 'invocation.json'),
         'previous_receipt': str(receipts[0]), 'resume_session': session,
         'request_sha256': hashlib.sha256(request.read_bytes()).hexdigest(),
         'criteria_changed': False, 'approval_policy_changed': False})
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    record = {'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
              'meaning': 'native continuation submission only, not acceptance'}
    save(out / 'launch-receipt.json', record)
    print(json.dumps(record))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
