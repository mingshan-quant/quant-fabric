"""Main's finite R6 handoff; independent verdict is never fabricated here."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HUB = BASE / 'r71-integration'
TARGET = HUB / 'deployment-contract-r6'
CONTROL = HUB / 'governance-site-r4/main-owner-contract-r6-20260928'
PIN = '57863d35ad40b7f6bc963460e284cf5b1a7ed6ebe6ea257ef4a4338035dcbcb3'
NAME = 'research_development_operational_allocation.py'
WINDOW = '6477a5698ce77e036d50e3f9731c9ae40c8a83f5da83e67810a0aa39ca7df9c1'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())


def verified():
    assert socket.gethostname() == 'cloud-hub-01'
    assert sha(ROOT / '10_scripts' / NAME) == PIN
    assert sha(TARGET / 'window.py') == WINDOW
    q = json.loads((TARGET / 'window-01/qualification.json').read_bytes())
    assert q['actual_rollback_tested'] and q['after'] == {NAME: PIN}
    assert (TARGET / 'window-01/resumed.json').is_file()
    return q


def review():
    verified()
    manifest = TARGET / 'frozen-manifest.json'
    files = []
    for path in sorted(TARGET.rglob('*')):
        if not path.is_file() or path.is_symlink() or 'acceptor' in path.parts:
            continue
        if path.name in ('parent.stdout', 'parent.stderr', 'frozen-manifest.json'):
            continue
        assert path.stat().st_size < 2 * 1024 * 1024
        files.append({'path': str(path), 'sha256': sha(path), 'bytes': path.stat().st_size,
                      'role': 'RUNTIME_PIN_COMPATIBILITY_DEPLOYMENT_AND_RECOVERY'})
    save(manifest, {'schema_version': 'qf_scoped_builder_delivery_v1',
        'manifest_id': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-contract-r6',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'builder': 'OpenAI Codex',
        'frozen_at': datetime.now(timezone.utc).isoformat(), 'registry_role': 'CURRENT_FROZEN_DELIVERY',
        'scope': 'One-file exact accepted supply pin migration; no allocation or proposal rewrite',
        'active_root_sha256': '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
        'constraints': ['No economic acceptance', 'No new registration, dispatch or model retry'],
        'independent_acceptance': False, 'economic_result_delta': 0, 'files': files})
    out = TARGET / 'acceptor'
    out.mkdir(exist_ok=False)
    delegation = {'schema': 'main_scoped_engineering_delegation_v1',
        'authority': 'Owner explicit same-Mission integration repair and independent acceptance coordination',
        'scope': 'R6 single-file deployment contract delta only; preserve accepted R4/R5b scopes',
        'manifest': {'path': str(manifest), 'sha256': sha(manifest)},
        'tool_iterations_cap': 14, 'seconds_cap': 300,
        'not_new_owner_approval': True, 'native_permission_changed': False,
        'no_retry_after_native_permission_refusal': True}
    save(out / 'delegation.json', delegation)
    request = out / 'request.txt'
    request.write_text('''You are the independent Hermes acceptor for a ONE-FILE deployment contract correction, within the existing Mission. Do not repair production, issue research allocation, enqueue, notify, read protected outcomes or release Main's fence. Preserve your existing provider/model configuration and actual native permission mechanism. Native refusal remains binding. Use at most14 tool calls/300seconds; deterministic bounded file/JSON inspection, not full history/database scans. Reserve time for your own signed disposition and existing Registry refresh/readback.

Target: ''' + str(manifest) + '\nSHA256: ' + sha(manifest) + '''
Production research_development_operational_allocation.py is pinned to 57863d35ad40b7f6bc963460e284cf5b1a7ed6ebe6ea257ef4a4338035dcbcb3. The ONLY production change is MATERIAL_PINS[research_development_supply.py] from fa8a5124... to 2f3d4938..., the latter already formally independently accepted R5b and Registry-consumed. Read the exact preimage/current diff and existing signature yourself. Do not infer acceptance from Builder tests.

Raw scope: this pin previously rejected the existing paid successor-06 idea-01 before consumption. Current policy, registration-intent, publication, initial-material and request are immutable and must retain their hashes in window receipts. Old registered quota/expiry/consumption must not reset. R6 does not accept two versions; old and unknown bytes still fail closed. Distinguish disk pin from loaded modules: fresh consumer process PIDs are in resumed.json.

Read window-01 baseline/candidate/restored/final outputs plus drain/preimages/resumed. Actual restore/reapply was performed. Shadow01 failed because read-only WAL anchor was absent; shadow02 reached the genuine proposal schema rejection but its Builder assertion was too narrow. Both failures are preserved, not counted as passes. Shadow03 and final probe match real supply normalization behavior: PROPOSAL_REJECTED execution_contract_schema_invalid is an honest development-model result, NOT economic evidence and NOT software acceptance failure. Do not rewrite the paid model output to make it valid. The same proposal and all protected input hashes must match before/after. Probe covers this one request, not all historical policy paths.

Perform your own limited positive/negative validation for exact pin, unknown/mutated rejection, registration replay preserving quota/expiry and the one-line delta. You may use tests/independent tests as inputs but must read their relevant logic/negative tests, not simply repeat totals. Production is read-only in your sandbox. Any own scratch test goes in your output or TMPDIR and has no network/notification effects. No whole DB copy.

Persist your own P0/P1/P2 and actual scoped verdict. Use unchanged /opt/quant-fabric/10_scripts/hub_canonical_accept.py validate-only then sign only your actual decision if justified; preserve PARTIAL/REJECT when applicable. Refresh existing canonical_delivery_registry.py and read only this manifest row. Save signature path/hash, Registry consumption, unresolved findings and raw command results. No broad acceptance, self-described tool success or R5b signature substituted for R6. Output directory: ''' + str(out) + '\n', encoding='utf-8')
    old = HUB / 'observed-history-r5b/acceptor-runtime-repaired'
    args = list(json.loads((old / 'invocation.json').read_bytes())['args'])
    unit = 'qf-contract-review-r6-20260928'
    for i, value in enumerate(args):
        value = value.replace(str(old), str(out))
        value = value.replace('qf-history-review-runtime-repaired-20260928', unit)
        if value.startswith('--property=RuntimeMaxSec='):
            value = '--property=RuntimeMaxSec=360'
        args[i] = value
    for key, value in {'--run-id': 'deployment-contract-r6-20260928', '--attempt-id': 'one-file-scoped-review',
        '--authorization-ref': 'delegation-sha256:' + sha(out / 'delegation.json'), '--timeout': '330',
        '--max-turns': '14', '--run-budget': '300', '--query-file': str(request)}.items():
        args[args.index(key) + 1] = value
    save(out / 'invocation.json', {'args': args, 'manifest_sha256': sha(manifest),
        'request_sha256': sha(request), 'production_edits_allowed': False, 'native_approval_policy_changed': False})
    p = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr,
              'meaning': 'actual submission only; NOT acceptance'}
    save(out / 'launch-receipt.json', result)
    print(json.dumps(result))


def resolve():
    verified()
    manifest = TARGET / 'frozen-manifest.json'
    rows = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
    matches = [row for row in rows if row.get('manifest_sha256') == sha(manifest)]
    assert len(matches) == 1
    row = matches[0]
    assert row['canonical_accepted'] is True and row['canonical_revalidation_required'] is False
    assert row['canonical_decision'] in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
    signature = Path(row['acceptance_evidence_path'])
    assert signature.parent == ROOT / '15_hub_acceptance' and sha(signature) == row['acceptance_evidence_sha256']
    sig = json.loads(signature.read_bytes())
    assert sig['manifest_sha256'] == sha(manifest) and sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
    owner = json.loads((CONTROL / 'owner.json').read_bytes())
    assert owner['window']['sha256'] == WINDOW
    for lock in owner['locks']:
        st = (Path('/proc') / str(owner['pid']) / 'fd' / str(lock['fd'])).stat()
        assert (st.st_dev, st.st_ino) == (lock['dev'], lock['ino'])
    helper = BASE / 'site_window_checked.py'
    assert sha(helper) == '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
    spec = importlib.util.spec_from_file_location('site_helper', helper)
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    services = site.services()
    assert all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1 for v in services.values())
    assert not site.active_tasks()
    receipt = TARGET / 'main-final-resolution.json'
    save(receipt, {'utc': datetime.now(timezone.utc).isoformat(), 'owner': owner, 'state': 'QUALIFIED_FINAL',
        'production_pin': PIN, 'services': services, 'registry_readback': row,
        'signature_sha256': sha(signature), 'builder_self_acceptance': False, 'economic_acceptance': False})
    save(CONTROL / 'resolution.json', {'owner': owner, 'action': 'RELEASE_AFTER_MAIN_RESOLUTION',
        'state': 'QUALIFIED_FINAL', 'evidence': {'path': str(receipt), 'sha256': sha(receipt)}})
    os.kill(owner['pid'], signal.SIGUSR1)
    print(json.dumps({'resolution': str(receipt), 'sha256': sha(receipt), 'signal_pid': owner['pid']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['review', 'resolve'])
    arg = parser.parse_args()
    review() if arg.action == 'review' else resolve()
