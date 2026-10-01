"""Restore the original native runtime's session custody in its bounded sandbox."""
import hashlib
import json
import os
from pathlib import Path
import subprocess


def save(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())


def main():
    h = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration')
    target = h / 'observed-history-r5b'
    old = target / 'acceptor'
    receipts = list(old.glob('capture/*/*/receipt.json'))
    assert len(receipts) == 1
    receipt = json.loads(receipts[0].read_bytes())
    assert receipt['execution']['native_exit_code'] == 1 and not receipt['result_available']
    err = (receipts[0].parent / 'stderr.raw').read_text()
    assert 'state.db is not writable' in err and 'active_sessions.lock' in err
    raw = (receipts[0].parent / 'stdout.raw').read_text()
    assert 'tool_call' not in raw
    manifest = target / 'frozen-manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == 'b13ef3b667ecfc78ea4390667ac831dcb5274810184739ebae287fb6bd76d054'
    original = json.loads((h / 'governance-acceptor-r4/invocation.json').read_bytes())
    original_rw = next(x for x in original['args'] if x.startswith('--property=ReadWritePaths='))
    assert '/opt/quant-fabric/09_configs ' in original_rw
    old_invocation = json.loads((old / 'invocation.json').read_bytes())
    args = list(old_invocation['args'])
    out = target / 'acceptor-runtime-repaired'
    out.mkdir(exist_ok=False)
    text = (old / 'request.txt').read_text().replace(str(old), str(out))
    text += '\nThe prior new review exited before any tool call because Main accidentally omitted the existing Hermes home from the launcher sandbox. Its raw failure remains in ../acceptor. This is a fresh scoped review, not a revival of a stopped approval session. The existing native approvals and original governed model are unchanged. The session directory is now writable within the earlier approved 09_configs scope; production code remains read-only. Do not repair config/permissions yourself. This launcher correction is separately evidenced and is not a production-source or economic-criteria change.\n'
    request = out / 'request.txt'
    with request.open('x') as f:
        f.write(text)
    unit = 'qf-history-review-runtime-repaired-20260928'
    for i, value in enumerate(args):
        if value.startswith('--unit='):
            args[i] = '--unit=' + unit
        elif value.startswith('--property=RuntimeDirectory='):
            args[i] = '--property=RuntimeDirectory=' + unit
        elif value.startswith('--property=ReadWritePaths='):
            args[i] = value.replace(str(old), str(out)) + ' /opt/quant-fabric/09_configs/hermes'
        elif value.startswith('--property=StandardOutput='):
            args[i] = '--property=StandardOutput=append:' + str(out / 'wrapper.stdout')
        elif value.startswith('--property=StandardError='):
            args[i] = '--property=StandardError=append:' + str(out / 'wrapper.stderr')
        elif value.startswith('TMPDIR='):
            args[i] = 'TMPDIR=/run/' + unit
        elif value.startswith('SQLITE_TMPDIR='):
            args[i] = 'SQLITE_TMPDIR=/run/' + unit
    for key, value in {'--state-dir': str(out / 'capture'), '--attempt-id': 'session-custody-config-repaired',
                       '--query-file': str(request)}.items():
        args[args.index(key) + 1] = value
    save(out / 'invocation.json', {'args': args, 'unit': unit,
         'prior_failure_receipt': str(receipts[0]), 'prior_failure_sha256': hashlib.sha256(receipts[0].read_bytes()).hexdigest(),
         'source': str(Path(__file__)), 'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         'original_authorized_runtime': str(h / 'governance-acceptor-r4/invocation.json'),
         'native_approval_policy_changed': False, 'frozen_target_changed': False})
    p = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr,
              'meaning': 'submission, not independent acceptance'}
    save(out / 'launch-receipt.json', result)
    print(json.dumps(result))
    return p.returncode


if __name__ == '__main__':
    raise SystemExit(main())
