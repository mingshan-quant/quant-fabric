"""One-shot native finalization handoff; no signing or research registration here."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
RUN = BASE / 'deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01'
OLD = RUN / 'acceptor'
OUT = RUN / 'finalization-r1'
UNIT = 'qf-r9-finalization-20260929-01'
PINS = {
    RUN / 'manifest.json': 'a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2',
    OLD / 'independent-acceptance-r1/p0.json': 'a99f4f7d122fc4ed2a96487fc8b2238bb8417a5f60e47eb83dbd7feb54576619',
    OLD / 'independent-acceptance-r1/p1.json': 'ae51211d3e78e75a189c9c813ffe22d78947098a0d193913fed72f53afde48e7',
    OLD / 'independent-acceptance-r1/p2.json': '085063f05c92ad7f38e51ada0136c597a9aa9d80bc8b3af74eca0619c9f8cde7',
    ROOT / '10_scripts/hub_canonical_accept.py': 'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d',
    BASE / 'native-capture-r4/native_run.py': '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    raw = value.encode() if isinstance(value, str) else (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return sha(raw)


def main():
    assert sys.argv[1:] in ([], ['--launch'])
    assert socket.gethostname() == 'cloud-hub-01'
    assert not OUT.exists(), 'finalization already prepared; inspect, never duplicate'
    for path, expected in PINS.items():
        assert path.resolve() == path and path.stat().st_size < 8388608
        assert sha(path.read_bytes()) == expected, str(path)
    state = subprocess.run(['systemctl', 'show', 'qf-r9-accept-main-r9-accept-20260929-01.service', '--property=ActiveState', '--value'], capture_output=True, text=True, check=True).stdout.strip()
    assert state == 'failed', state
    captures = list(OLD.glob('capture/*/*/receipt.json'))
    assert len(captures) == 1
    capture = json.loads(captures[0].read_bytes())
    assert capture['execution']['native_exit_code'] == 1 and capture['execution']['raw_complete'] is True
    assert capture['execution']['reason'] == 'exited'
    assert capture['session_id'] == '20260929_084919_1b795c'
    terminal = captures[0].parent / 'result.jsonl'
    assert sha(terminal.read_bytes()) == 'da8b9da943b54b7a5a5619ec1be848e0b010dd554c04850c458f4377fe6b54fc'
    old = json.loads((OLD / 'invocation.json').read_bytes())
    args = old['args']
    assert args[0] == 'systemd-run'
    OUT.mkdir()
    request = f'''Continue the SAME scoped independent acceptance, not a new implementation or full-Mission audit.
You are Hermes independent Acceptor, not Codex Builder. Prior independent native session 20260929_084919_1b795c completed verification and persisted P0/P1/P2, then hit its turn cap BEFORE signing. No native permission refusal was observed. Do not repeat its tests or modify those original records. If new contradiction or real permission refusal appears, persist an honest partial/reject and stop the affected action, never bypass it.

Exact frozen manifest: {RUN / 'manifest.json'}
Expected SHA256: {PINS[RUN / 'manifest.json']}
Prior native terminal result: {terminal}
Read prior independent P0/P1/P2 COMPLETELY (small files), confirm their hashes and the original signer validation; decide whether their ACCEPTED_WITH_NOTES disposition remains justified. The Builder does not dictate your verdict.
Pinned inputs: {json.dumps({str(k): v for k, v in PINS.items()}, sort_keys=True)}

This continuation is ONLY final disposition/signing/Registry consumption for this exact scope. Preserve all retained limitations: no whole-Mission acceptance, no positive economic result, no future-autonomy proof, no new resource inference. Original native correction and packed artifacts remain immutable. Do not select or alter caps, IDs, time windows, provider/model, tools, policies or budgets. Do not register research policy or dispatch any task. Do not call Jev, external messaging or network tools. Never read or print secrets/keys. The original signer may internally use its established key as designed.

If warranted, use the UNCHANGED original entrypoint:
PYTHONPATH={ROOT / '10_scripts'} {ROOT / '06_services/cloud-hub-api/venv/bin/python'} -B {ROOT / '10_scripts/hub_canonical_accept.py'} --manifest {RUN / 'manifest.json'} --p0 {OLD / 'independent-acceptance-r1/p0.json'} --p1 {OLD / 'independent-acceptance-r1/p1.json'} --p2 {OLD / 'independent-acceptance-r1/p2.json'} --decision ACCEPTED_WITH_NOTES
First validate-only against the same bytes, then genuine signing only if justified. Retain native outputs and signatures under {OUT}. Do not manufacture a signature or copy an old acceptance. Check for already-existing genuine acceptance for this identity before signing, and reuse exact matching acceptance if present. Registry was previously NEW_UNREVIEWED, not accepted.
After a genuine signature, invoke the unchanged canonical_delivery_registry.py --refresh once. Retain the exact matching immutable Registry event and a bounded readback of the matching delivery; never call a full-library recursive search. Explicitly distinguish independent disposition, real signature, Registry event, research registration (not done here) and economic execution (not done here).
Write a small finalization receipt in {OUT}, referencing prior session, manifest, input hashes, actual signer outputs, signature path/hash and actual Registry event/readback path/hash. Persist this before final model text. Allowed writes only own output and the ORIGINAL signer/Registry's established outputs, not original review/production source.
Use deterministic bounded hash/JSON processing and at most twelve turns / 240 seconds. Prefer two or three precise terminal calls over many repeated reads. If time or turns expire, save the exact completed and outstanding side effects. Do not claim final completion from helper exit code.
'''
    request_sha = save(OUT / 'request.txt', request)
    record = dict(schema='scoped_acceptance_finalization_delegation_v1', at_utc=datetime.now(timezone.utc).isoformat(), scope='original independent verdict finalization only', prior_session=capture['session_id'], prior_receipt=dict(path=str(captures[0]), sha256=sha(captures[0].read_bytes())), pins={str(k): v for k, v in PINS.items()}, request_sha256=request_sha, no_permission_expansion=True, no_research_registration=True)
    record_sha = save(OUT / 'delegation.json', record)
    previous_unit = 'qf-r9-accept-main-r9-accept-20260929-01'
    args = [a.replace(str(OLD), str(OUT)).replace(previous_unit, UNIT) for a in args]
    for key, value in {'--run-id': 'main-r9-finalization-20260929-01', '--attempt-id': 'same-review-finalization-only', '--authorization-ref': 'delegation-sha256:' + record_sha, '--timeout': '270', '--max-turns': '12', '--run-budget': '240'}.items():
        args[args.index(key) + 1] = value
    args = ['--property=RuntimeMaxSec=300' if a.startswith('--property=RuntimeMaxSec=') else a for a in args]
    save(OUT / 'invocation.json', dict(args=args, prior_invocation_sha256=sha((OLD / 'invocation.json').read_bytes()), request_sha256=request_sha))
    print(json.dumps(dict(status='PREPARED_NOT_SIGNED', output=str(OUT), request_sha256=request_sha)))
    if '--launch' in sys.argv:
        save(OUT / 'launch-intent.json', dict(at_utc=datetime.now(timezone.utc).isoformat(), unit=UNIT, invocation_sha256=sha((OUT / 'invocation.json').read_bytes())))
        run = subprocess.run(args, capture_output=True, text=True, timeout=20)
        save(OUT / 'launch-receipt.json', dict(exit_code=run.returncode, stdout=run.stdout, stderr=run.stderr, at_utc=datetime.now(timezone.utc).isoformat(), submitted_only=True))
        print(json.dumps(dict(submission_exit=run.returncode, unit=UNIT)))
        raise SystemExit(run.returncode)


if __name__ == '__main__':
    main()
