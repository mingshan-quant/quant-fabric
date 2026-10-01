"""Main-only deterministic registration AFTER genuine scoped acceptance. No signer."""
import argparse
import importlib
import json
import os
from pathlib import Path
import socket
import sys
import types
sys.dont_write_bytecode = True
import handoff as H

HANDOFF_SHA = 'e91d33b159c813524a82df299ad5e989d3030d41438c0fc911f1a3e748a246b9'
ROOT = H.ROOT
HUB = ROOT / H.HUB_REL


def pinned_module(path, pin):
    raw = H.read(path, pin)
    module = types.ModuleType(path.stem)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def freeze(path, value):
    raw = value if isinstance(value, bytes) else H.encoded(value)
    if path.exists():
        H.require(H.read(path) == raw, 'existing_registration_artifact_changed:' + str(path))
    else:
        H.save(path, raw)
    sync(path.parent)
    return H.reference(ROOT, path)


def select_event(ledger, event_id, signature, sig_ref, identity):
    H.require(ledger.is_file() and ledger.resolve() == ledger, 'physical_registry_ledger')
    with ledger.open('rb') as stream:
        while True:
            raw = stream.readline(262145)
            H.require(len(raw) <= 262144 and stream.tell() <= 268435456, 'bounded_registry_lookup')
            H.require(raw, 'registry_event_not_found')
            if not raw.strip():
                continue
            row = H.decode(raw)
            if row.get('event_id') == event_id:
                break
    H.require(row.get('event_type') == row.get('status') == 'CANONICAL_ACCEPTED'
              and row.get('source') == 'signed_hub_acceptance_v3'
              and row.get('canonical_accepted') is True
              and row.get('canonical_revalidation_required') is False, 'canonical_event_required')
    H.require(all(row.get(k) == v == signature.get(k) for k, v in identity.items()), 'event_identity')
    H.require(row.get('acceptance_evidence_path') == str(ROOT / sig_ref['path'])
              and row.get('acceptance_evidence_sha256') == sig_ref['sha256']
              and row.get('canonical_decision') == signature['decision']
              and all(row.get(k) == signature[k] for k in ('reviewed_by', 'reviewed_at',
                  'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256')), 'event_signature')
    return raw


def apply(args):
    H.read(Path(H.__file__).resolve(), HANDOFF_SHA)
    manifest_path = args.manifest
    H.require(manifest_path.name == 'manifest.json' and manifest_path.resolve() == manifest_path
              and manifest_path.parent.parent == ROOT / H.OUTPUT_REL, 'original_manifest_scope')
    manifest = H.decode(H.read(manifest_path, args.manifest_sha256))
    prepared = H.decode(H.read(manifest_path.parent / 'prepared.json', args.prepared_sha256))
    H.require(prepared['manifest'] == H.reference(ROOT, manifest_path)
              and prepared['helper_sha256'] == HANDOFF_SHA, 'prepared_identity')
    site = pinned_module(HUB.parent / 'site_window_checked.py',
        '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd')
    fence = pinned_module(HUB / 'governance-final-r4/governance_window.py',
        '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563')
    with fence.existing_locks(site.LOCKS) as check:
        scope, files = H.validate(ROOT, prepared['inputs'])
        H.require(manifest['qualification_bindings'] == scope and manifest['files'] == files, 'frozen_input_drift')
        H.require(not site.active_tasks(), 'active_tasks')
        os.environ['QF_ROOT'] = str(ROOT)
        sys.path.insert(0, str(ROOT / '10_scripts'))
        F = importlib.import_module('research_development_finite_allocation')
        R = importlib.import_module('canonical_delivery_registry')
        H.require(Path(F.__file__) == ROOT / '10_scripts/research_development_finite_allocation.py'
                  and Path(R.__file__) == ROOT / '10_scripts/canonical_delivery_registry.py'
                  and Path(R.ROOT) == ROOT, 'loaded_root_identity')
        H.require(args.signature.parent == ROOT / '15_hub_acceptance', 'signature_authority_path')
        signature = H.decode(H.read(args.signature, args.signature_sha256))
        H.require(not R.acceptance_contract_errors(signature), 'original_signature_verification_failed')
        H.require(signature['manifest_path'] == str(manifest_path)
                  and signature['manifest_sha256'] == args.manifest_sha256
                  and signature['reviewed_by'] == 'cloud-hub-01 / Hermes'
                  and signature['active_root_sha256'] == R.root_sha256(), 'signature_scope')
        sig_ref = H.reference(ROOT, args.signature)
        identity = R.manifest_identity(manifest_path, root_binding=signature['active_root_sha256'])
        event_raw = select_event(ROOT / '14_ledgers/canonical_delivery_registry.jsonl',
                                 args.event_id, signature, sig_ref, identity)
        state = H.decode(H.read(ROOT / '14_ledgers/canonical_delivery_registry_state.json'))
        current = [r for r in state['deliveries'] if r.get('manifest_path') == str(manifest_path)]
        H.require(current == [H.decode(event_raw)], 'current_registry_state_mismatch')
        out = manifest_path.parent / 'registration-r1'
        H.require(out.resolve() == out, 'physical_output')
        out.mkdir(mode=0o700, exist_ok=True)
        sync(out.parent)
        event_ref = freeze(out / 'accepted-registry-event.json', event_raw)
        adapter_ref = freeze(out / 'accepted-receipt.json', dict(
            schema_version='proposal_interface_scoped_acceptance_v1', signature=sig_ref, registry_readback=event_ref))
        native = H.decode(H.checked_ref(ROOT, scope['decision']))
        qref = freeze(out / 'registration-qualification.json', dict(
            schema_version='versioned_finite_registration_qualification_v1', policy_id=native['policy']['policy_id'],
            **scope, adapter_qualification=adapter_ref))
        bindings = dict(decision=scope['decision'], receiving=scope['receiving'], qualification=qref)
        bref = freeze(out / 'registration-bindings.json', bindings)
        F.qualification(ROOT, bindings, F.read_decision(ROOT, bindings), live=True)
        check()
        freeze(out / 'registration-attempt.json', dict(bindings=bref, manifest=prepared['manifest'],
            signature=sig_ref, event_id=args.event_id, locks=[str(p) for p in site.LOCKS],
            meaning='ATTEMPT_NOT_SUCCESS_NO_AUTOMATIC_RETRY'))
        result = F.register(ROOT, bindings)  # Original supply/admission locks, CAS and same-input replay.
        print(json.dumps(result, sort_keys=True), flush=True)  # Preserve result even if receipt write fails.
        check()
        freeze(out / 'registered-receipt.json', {k: v for k, v in result.items() if k not in ('replay', 'registry_mutated')})
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('manifest', 'signature'):
        p.add_argument('--' + name, type=Path, required=True)
    for name in ('manifest-sha256', 'prepared-sha256', 'signature-sha256', 'event-id'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--apply', action='store_true', required=True)
    args = p.parse_args()
    H.require(socket.gethostname() == 'cloud-hub-01', 'hub_host_only')
    apply(args)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps(dict(status='FAILED_OR_UNKNOWN_NOT_ACCEPTANCE', error=str(exc),
            instruction='RETAIN_ALL_INPUTS_INTENTS_CLAIMS_AND_RECEIPTS; MAIN_INSPECT_BEFORE_SAME_INPUT_REPLAY')), file=sys.stderr)
        sys.exit(1)
