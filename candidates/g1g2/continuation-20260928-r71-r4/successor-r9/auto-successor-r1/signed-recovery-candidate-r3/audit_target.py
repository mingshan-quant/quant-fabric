"""Read-only historic target audit. No imports of the target runtime."""
import json
import subprocess

REMOTE = r'''
import hashlib, json, pathlib, stat, subprocess, datetime
root = pathlib.Path('/opt/quant-fabric')
event = '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
state = root / '09_configs/research_settlement_receiver_state' / event / 'repairs'
def read(p):
    p = pathlib.Path(p)
    assert p.resolve() == p and stat.S_ISREG(p.stat().st_mode)
    b = p.read_bytes()
    assert len(b) <= 8388608
    return b
def ref(p):
    b = read(p)
    s = pathlib.Path(p).stat()
    return dict(path=str(p), bytes=len(b), sha256=hashlib.sha256(b).hexdigest(),
                uid=s.st_uid, mode=oct(stat.S_IMODE(s.st_mode)))
result = dict(authority='READ_ONLY_OBSERVATION_NOT_PROVENANCE', event_id=event, attempts=[],
              observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
for role in ('repair-r1', 'qualification-remainder-r1'):
    attempt = state / role / 'native-attempts/acceptor'
    invocation = json.loads(read(attempt / 'invocation.json'))
    args = invocation['args']
    cap = pathlib.Path(args[args.index('--state-dir') + 1])
    out = cap.parent
    intent = json.loads(read(attempt / 'launch-intent.json'))
    item = dict(role=role, attempt=str(attempt), out=str(out),
                invocation=ref(attempt / 'invocation.json'), launch_intent=ref(attempt / 'launch-intent.json'),
                intent=intent, native_argv=args[args.index('--') + 1:],
                sandbox=[a for a in args if a.startswith('--property=')], captures=[])
    for p in sorted(cap.glob('*/*/receipt.json')):
        receipt = json.loads(read(p))
        folder = p.parent
        raw = read(folder / 'stdout.raw')
        rows = [json.loads(line) for line in raw.splitlines()]
        manifest = json.loads(read(folder / 'manifest.json'))
        signer = []
        for n, row in enumerate(rows):
            if row.get('type') == 'tool_use' and row.get('name') == 'terminal' and 'hub_canonical_accept.py' in str(row.get('input')):
                signer.append(dict(index=n, row=row))
                if n + 1 < len(rows):
                    signer.append(dict(index=n+1, row=rows[n+1]))
        files = [ref(folder / name) for name in ('stdout.raw', 'stderr.raw', 'manifest.json',
                  'receipt.json', 'execution.json', 'process.json', 'result.jsonl') if (folder / name).exists()]
        signatures = []
        for n,row in enumerate(rows):
            if row.get('type') != 'tool_result' or row.get('name') != 'terminal':
                continue
            try:
                payload = json.loads(row['output'])
            except (ValueError,TypeError,KeyError):
                continue
            for line in str(payload.get('output','')).splitlines():
                try:
                    recorded = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(recorded,dict) or recorded.get('status') != 'HUB_ACCEPTANCE_RECORDED':
                    continue
                p_sig = pathlib.Path(recorded['acceptance_path'])
                assert p_sig.parent == root / '15_hub_acceptance'
                sig_ref = ref(p_sig)
                sig = json.loads(read(p_sig))
                signatures.append(dict(tool_result_index=n, recorded=recorded,
                    signature=sig_ref, hash_matches=recorded['acceptance_sha256']==sig_ref['sha256'],
                    signature_metadata={k:sig.get(k) for k in ('delivery_identity','decision','reviewed_at','reviewed_by','manifest_sha256')},
                    crypto_verified=False))
        item['captures'].append(dict(files=files, receipt=receipt, manifest=manifest,
                                    first_row=rows[0], last_type=rows[-1].get('type'),
                                    init_indices=[n for n,r in enumerate(rows) if r.get('subtype')=='init'],
                                    signer_records=signer, original_signature_observations=signatures))
    item['witness_present'] = (attempt / 'trusted-capture/complete.json').exists()
    wrapper = [a for a in args[:args.index('--')] if a.endswith('native_run.py')]
    item['native_wrapper'] = [ref(p) for p in wrapper]
    for p in wrapper:
        source = read(p).decode()
        item['wrapper_popen_and_writes'] = [line.strip() for line in source.splitlines()
            if 'subprocess.Popen' in line or 'streams[key.data].write' in line or
            'manifest["input"]' in line or 'execution = execute(' in line]
    unit = intent['unit'] + '.service'
    observed = subprocess.run(['systemctl', 'show', unit, '--property=InvocationID',
            '--property=MainPID', '--property=User', '--property=NoNewPrivileges',
            '--property=ActiveState', '--property=ReadWritePaths'], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, universal_newlines=True, timeout=10)
    item['current_unit_observation_not_launch_proof'] = dict(returncode=observed.returncode,
            fields=dict(line.split('=',1) for line in observed.stdout.splitlines() if '=' in line))
    item['protected_capture_binding_present'] = (attempt / 'capture-binding.json').exists()
    result['attempts'].append(item)
runner = root / '10_scripts/research_settlement_runner.py'
result['live_runner'] = ref(runner)
print(json.dumps(result, sort_keys=True))
'''

def audit():
    result = subprocess.run(['ssh', '-p', '443', '-o', 'BatchMode=yes', '-o',
                             'ConnectTimeout=12', 'cloud-hub-01', 'python3', '-'],
                            input=REMOTE, text=True, capture_output=True, timeout=60, check=True)
    return json.loads(result.stdout)

if __name__ == '__main__':
    print(json.dumps(audit(), sort_keys=True, indent=2))
