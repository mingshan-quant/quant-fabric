"""Single attended integration, existing independent acceptance and finite CAS."""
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
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HUB = BASE / 'r71-integration'
TARGET = Path(__file__).resolve().parent
CONTROL = HUB / 'governance-site-r4/main-owner-proposal-r8-20260928'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode()
    if path.exists():
        assert path.read_bytes() == raw, 'existing artifact differs: ' + str(path)
        return
    with path.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())


def ref(path, expected=None):
    assert path.is_relative_to(ROOT) and path.resolve(strict=True) == path
    assert path.is_file() and path.stat().st_size <= 16777216
    digest = sha(path)
    assert expected is None or digest == expected, str(path)
    return {'path': str(path.relative_to(ROOT)), 'sha256': digest}


def verified():
    assert socket.gethostname() == 'cloud-hub-01'
    proof = json.loads((TARGET / 'window-01/final.stdout.json').read_bytes())
    assert proof['status'] == 'QUALIFIED' and proof['protected_unchanged']
    assert proof['economic_execution'] is False
    assert {n: sha(ROOT / '10_scripts' / n) for n in proof['source_pins']} == proof['source_pins']
    q = json.loads((TARGET / 'window-01/qualification.json').read_bytes())
    assert q['actual_rollback_tested'] and (TARGET / 'window-01/resumed.json').is_file()
    return proof


def prepare():
    proof = verified()
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_proposal_interface as interface
    import research_development_successor07 as successor
    predecessor = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-06'
    intent = json.loads((predecessor / 'registration-intent.json').read_bytes())
    policy = json.loads((predecessor / 'policy.json').read_bytes())
    gov = HUB / 'successor06-settlement-governance'
    native = successor.original_decision(ROOT, ref(gov / 'decision.json', successor.DECISION_SHA),
                                       ref(gov / 'receiving.json', successor.RECEIVING_SHA))
    interface_path = TARGET / 'proposal-interface.json'
    save(interface_path, interface.interface_descriptor(ROOT))
    authority = policy['operational_allocation']
    bindings = dict(decision=ref(gov / 'decision.json'), receiving=ref(gov / 'receiving.json'),
        predecessor_policy=ref(predecessor / 'policy.json', successor.PREDECESSOR_SHA),
        predecessor_envelope=authority['predecessor_envelope'], owner_source=authority['owner_source'],
        material=intent['bindings']['material'], proposal_interface=ref(interface_path),
        custody_references={'14_ledgers/research_development_supply_state.json':
            ref(TARGET / 'adapter/custody/research_development_supply_state.05b880ee.json',
                '05b880eeb240c02f86f9c56120fc3d3b4e12377d09a15a10785e2c3162757bf0')})
    successor.sources(ROOT, bindings, native)
    scope = {k: bindings[k] for k in ('decision', 'receiving', 'predecessor_policy',
                                     'material', 'proposal_interface')}
    scope.update(source_pins=proof['source_pins'], a1_qualification=ref(TARGET / 'window-01/final.stdout.json'))
    save(TARGET / 'prepared-bindings.json', bindings)
    save(TARGET / 'qualification-bindings.json', scope)
    print(json.dumps({'status': 'NATIVE_INPUTS_BOUND_NOT_REGISTERED', 'source_pins': proof['source_pins']}))


def review():
    verified()
    scope = json.loads((TARGET / 'qualification-bindings.json').read_bytes())
    manifest = TARGET / 'frozen-manifest.json'
    files = []
    for p in sorted(TARGET.rglob('*')):
        if not p.is_file() or p.is_symlink() or any(x in p.parts for x in ('acceptor', 'scratch', '__pycache__')):
            continue
        if p.name.startswith('._') or p.name in ('frozen-manifest.json', 'parent.stdout', 'parent.stderr'):
            continue
        assert p.stat().st_size < 2 * 1024 * 1024
        files.append({'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size})
    save(manifest, dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-proposal-interface-r8',
        mission='CODEX-QUANT-ROOT-ASCENT-20260909', builder='OpenAI Codex',
        frozen_at=datetime.now(timezone.utc).isoformat(), registry_role='CURRENT_FROZEN_DELIVERY',
        active_root_sha256='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
        scope='Opt-in proposal interface plus exact native successor07 consumption; four production modules',
        qualification_bindings=scope, independent_acceptance=False, economic_result_delta=0,
        limitations=['No claim of valid model output or positive economic outcome',
            'Finite07 adapter is not generic future allocation or unlimited authorization',
            'Legacy06 remains exhausted; outer fence must stay until qualified07 registration or rollback'], files=files))
    out = TARGET / 'acceptor'; out.mkdir()
    save(out / 'delegation.json', dict(schema='main_scoped_engineering_delegation_v1',
        authority='Owner same-Mission integration, repair and independent acceptance coordination',
        scope='Four-file R8 only, preserve accepted R4-R7 scopes',
        manifest=ref(manifest), tool_iterations_cap=18, seconds_cap=420,
        native_permission_changed=False, no_retry_after_native_permission_refusal=True))
    query = out / 'request.txt'
    query.write_text('''You are Hermes, independent acceptor for the FOUR-FILE R8 delta only. No production code edits, allocation, research, enqueue, notification or maintenance-fence release. Preserve your registered provider/model and native permission policy. At most18 tools/420s: deterministic bounded reads/replays, no full canonical DB scan or copy. Reserve final calls for your own P0/P1/P2, signed scoped disposition and Registry consumption.

Frozen manifest: ''' + str(manifest) + '\nSHA256: ' + sha(manifest) + '''

Independently inspect actual preimage/current diffs, window-01 baseline/candidate/restored/final behavior and resumed/drain evidence. The non-economic probe uses actual frozen06 material in network-isolated readonly bwrap with tmpfs; it never dispatches, spends a proposal or creates economic evidence. Reuse already accepted R4-R7. independent/ and adapter/review-hook* contain original defects and focused corrected review evidence, not self-acceptance.

A1 is explicit versioned proposal_interface opt-in: full typed grammar now names exact allowed fields and causal path lookback, a source-pinned strict validator preflights real material and transport before paid calls; returned contracts are checked before normalization. Legacy request bytes remain exact. Model rejection is NOT economic evidence; no old model response is repaired. Source/loaded identity faults raise InterfaceDrift and cannot be mislabeled as a model rejection. Graph reachability is not proof of narrative economic equivalence.

The adapter consumes your existing native07 decision and receiving byte-for-byte, with actual immutable06 terminal requests. Original source ledger custody was recovered exactly from retained native output (same619 bytes/SHA); live ledger is never backdated. One child, two proposals, one reserved economic run,2400 worker seconds, concurrency1,144h from registration. No refunds/refills, no revival of old tickets, no unbounded budget. Verify the original native authority and initial-material requirements, CAS/replay/expiry protections and recovery tests. This is a finite07 adapter, NOT a claim that future allocation coupling is generically solved.

New qualification hook validates genuine existing HMAC signature, exact signed manifest qualification_bindings, and exact historical CANONICAL_ACCEPTED event from the authoritative Registry ledger. Caller-created readback alone must fail. This hook only consumes acceptance; it never signs or changes acceptance criteria. Live-source checks remain separate from historical replay. Your scoped signature must bind this manifest including qualification_bindings; Main will construct references to your real signature and the actual consumed Registry row afterward. No synthetic fixture signature can qualify production. No authority is inferred from a key balance or Builder tests.

Outer Main fence is deliberately held: do not expose exhausted06 to changed supply code. Your acceptance, if justified, qualifies code and actual recovery only; Main subsequently invokes the same finite CAS register_successor07, independently verifies its receipt and only then releases. Reject/PARTIAL if necessary; do not force a pass. No full-Mission or economic acceptance. You may independently replay probe_r8.py via readonly/network-unshared bwrap --tmpfs /tmp using cloud-hub-api Python -I -B, no extra DB copy. Source pins in window-01/final.stdout.json must match current actual production.

Persist your independent P0/P1/P2 under ''' + str(out) + '''. Use unchanged /opt/quant-fabric/10_scripts/hub_canonical_accept.py validate-only then sign only a disposition you justify. Refresh existing canonical_delivery_registry.py, read the exact manifest row and retain your signature/consumption receipt. Tool count/exit0 are not acceptance. Output directory: ''' + str(out) + '\n', encoding='utf-8')
    old = HUB / 'deployment-contract-r6/acceptor'
    args = list(json.loads((old / 'invocation.json').read_bytes())['args'])
    for i, v in enumerate(args):
        v = v.replace(str(old), str(out)).replace('qf-contract-review-r6-20260928', 'qf-proposal-review-r8-20260928')
        args[i] = '--property=RuntimeMaxSec=480' if v.startswith('--property=RuntimeMaxSec=') else v
    values = {'--run-id': 'proposal-interface-r8-20260928', '--attempt-id': 'four-file-scoped-review',
        '--authorization-ref': 'delegation-sha256:' + sha(out / 'delegation.json'), '--timeout': '450',
        '--max-turns': '18', '--run-budget': '420', '--query-file': str(query)}
    for key, value in values.items():
        args[args.index(key) + 1] = value
    save(out / 'invocation.json', dict(args=args, manifest_sha256=sha(manifest), request_sha256=sha(query),
        production_edits_allowed=False, native_approval_policy_changed=False))
    p = subprocess.run(args, capture_output=True, text=True, timeout=20)
    receipt = dict(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr, meaning='submission_not_acceptance')
    save(out / 'launch-receipt.json', receipt); print(json.dumps(receipt))


def accepted():
    verified()
    manifest = TARGET / 'frozen-manifest.json'
    rows = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
    found = [r for r in rows if r.get('manifest_sha256') == sha(manifest)]
    assert len(found) == 1
    current = found[0]
    assert current['canonical_accepted'] is True and current['canonical_revalidation_required'] is False
    signature = Path(current['acceptance_evidence_path'])
    assert signature.parent == ROOT / '15_hub_acceptance' and sha(signature) == current['acceptance_evidence_sha256']
    sig = json.loads(signature.read_bytes())
    assert sig['manifest_sha256'] == sha(manifest) and sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
    # Export the actual historical consumption event, not the mutable projection.
    event = None
    with (ROOT / '14_ledgers/canonical_delivery_registry.jsonl').open() as f:
        for line in f:
            row = json.loads(line)
            if (row.get('event_type') == 'CANONICAL_ACCEPTED' and row.get('manifest_sha256') == sha(manifest)
                    and row.get('acceptance_evidence_sha256') == sha(signature)):
                assert event is None or event == row
                event = row
    assert event is not None
    save(TARGET / 'accepted-registry-event.json', event)
    save(TARGET / 'accepted-receipt.json', dict(schema_version='proposal_interface_scoped_acceptance_v1',
        signature=ref(signature), registry_readback=ref(TARGET / 'accepted-registry-event.json')))
    scope = json.loads((TARGET / 'qualification-bindings.json').read_bytes())
    q = dict(schema_version='successor07_registration_qualification_v1',
        policy_id='economic-loop-c01-governed-successor-07', **scope,
        adapter_qualification=ref(TARGET / 'accepted-receipt.json'))
    save(TARGET / 'registration-qualification.json', q)
    bindings = json.loads((TARGET / 'prepared-bindings.json').read_bytes())
    bindings['qualification_reference'] = ref(TARGET / 'registration-qualification.json')
    save(TARGET / 'registration-bindings.json', bindings)
    return bindings


def owner():
    value = json.loads((CONTROL / 'owner.json').read_bytes())
    assert value['window']['sha256'] == sha(TARGET / 'window.py')
    for lock in value['locks']:
        st = (Path('/proc') / str(value['pid']) / 'fd' / str(lock['fd'])).stat()
        assert (st.st_dev, st.st_ino) == (lock['dev'], lock['ino'])
    return value


def register():
    owner()
    bindings = accepted()
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_development_successor07 as successor
    result = successor.register_successor07(ROOT, bindings)
    save(TARGET / 'registration-result.json', result)
    print(json.dumps(result, ensure_ascii=False))


def resolve():
    verified(); current_owner = owner()
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_development_successor07 as successor
    policy = json.loads((ROOT / successor.POLICY_PATH).read_bytes())
    registry = json.loads((ROOT / '09_configs/research_programs_v1.json').read_bytes())
    successor.verify_operational_policy(ROOT, policy, registry, for_admission=True)
    receipt = ref(ROOT / successor.RECEIPT_PATH)
    helper = BASE / 'site_window_checked.py'
    assert sha(helper) == '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
    spec = importlib.util.spec_from_file_location('site', helper)
    site = importlib.util.module_from_spec(spec); spec.loader.exec_module(site)
    services = site.services()
    assert all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1 for v in services.values())
    assert not site.active_tasks()
    path = TARGET / 'main-final-resolution.json'
    save(path, dict(utc=datetime.now(timezone.utc).isoformat(), owner=current_owner, state='QUALIFIED_FINAL',
        services=services, registration_receipt=receipt, builder_self_acceptance=False, economic_execution=False))
    save(CONTROL / 'resolution.json', dict(owner=current_owner, action='RELEASE_AFTER_MAIN_RESOLUTION',
        state='QUALIFIED_FINAL', evidence=dict(path=str(path), sha256=sha(path))))
    os.kill(current_owner['pid'], signal.SIGUSR1)
    print(json.dumps({'resolution': str(path), 'sha256': sha(path)}))


def restore():
    current_owner = owner()
    # A committed 07 transition must be resumed, not silently rewound.
    predecessor = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-06'
    registry = json.loads((ROOT / '09_configs/research_programs_v1.json').read_bytes())
    old_receipt = json.loads((predecessor / 'publication.json').read_bytes())
    old_intent = json.loads((predecessor / 'registration-intent.json').read_bytes())
    assert registry['development_supply'] == json.loads(old_intent['registry_after'])['development_supply']
    assert not (ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-07/publication.json').exists()
    spec = importlib.util.spec_from_file_location('r8_window', TARGET / 'window.py')
    window = importlib.util.module_from_spec(spec); spec.loader.exec_module(window)
    args = json.loads((TARGET / 'apply-arguments.json').read_bytes())
    H = window.load_module(args[args.index('--site-helper') + 1],
        '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd', 'site')
    D = window.load_module(args[args.index('--primitives') + 1],
        'a44355da1b4e573d9d09beadff3b195288e1bd2b9692b7c1438215b7ca26cb96', 'primitives')
    G = window.load_module(args[args.index('--fence-helper') + 1],
        '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563', 'fence')
    out = TARGET / 'emergency-restore'; out.mkdir(mode=0o700)
    H.systemctl('stop', *H.UNITS, timeout=90)
    assert all(v['ActiveState'] == 'inactive' and v['MainPID'] == '0' for v in H.services().values())
    before = json.loads((TARGET / 'window-01/before.json').read_bytes())
    assert not H.active_tasks() and not H.consumers(set(before['consumers']))
    with G.existing_locks([ROOT / '14_ledgers/.research_development_supply.lock',
                           ROOT / '14_ledgers/.research_program_admission.lock']):
        for name, pin in before['pins'].items():
            target = ROOT / '10_scripts' / name
            if not target.exists():
                assert pin is None
                continue
            current_raw, current = D.read(target)
            assert current['sha256'] in (pin, before['candidate_pins'][name])
            if pin is None:
                os.rename(target, out / name); D.fsync_dir(target.parent); D.fsync_dir(out)
            elif current['sha256'] != pin:
                original, meta = D.read(TARGET / 'window-01' / ('preimage-' + name), pin)
                stage = out / ('restore-' + name)
                after = D.write_new(stage, original, meta)
                D.switch(ROOT, out, name, current, after, stage)
        p = subprocess.run(['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
            '--tmpfs', '/tmp', '--unshare-net', H.PYTHON, '-I', '-B', str(TARGET / 'probe_r8.py'), '--legacy'],
            capture_output=True, text=True, timeout=60)
        save(out / 'behavior.json', dict(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr))
        assert p.returncode == 0 and json.loads(p.stdout)['status'] == 'LEGACY_QUALIFIED'
    H.systemctl('start', *reversed(H.UNITS), timeout=90)
    state = H.services(); assert all(v['ActiveState'] == 'active' for v in state.values())
    save(out / 'resolution-evidence.json', dict(owner=current_owner, state='COHERENT_BASELINE', services=state,
        no_quota_or_economic_changes=True, retained_registry_receipt=old_receipt))
    path = out / 'resolution-evidence.json'
    save(CONTROL / 'resolution.json', dict(owner=current_owner, action='RELEASE_AFTER_MAIN_RESOLUTION',
        state='COHERENT_BASELINE', evidence=dict(path=str(path), sha256=sha(path))))
    os.kill(current_owner['pid'], signal.SIGUSR1)
    print(json.dumps({'status': 'COHERENT_BASELINE', 'evidence': ref(path)}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('action', choices=['prepare', 'review', 'register', 'resolve', 'restore'])
    action = p.parse_args().action
    globals()[action]()
