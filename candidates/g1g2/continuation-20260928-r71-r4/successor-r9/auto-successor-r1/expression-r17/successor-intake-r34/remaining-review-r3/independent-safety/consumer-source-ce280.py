"""Consume a genuine residual Hermes verdict through the unchanged registrar."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import types
import sys

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
EVENT = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'
TARGET = PARENT / 'receiver-freeze-r2/runs' / EVENT / 'receiver-source-r34/qualification/manifest.json'
PIN = '8393ccf3eb537e4ded14371088e164dcf89bf6d1726278ca7fdadc0438898eaf'
ADAPTER_PIN = 'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'

def require(ok, reason):
    if not ok:
        raise ValueError('residual_consumer:' + reason)

def load(path, pin):
    require(path.resolve() == path and path.stat().st_size <= 2097152, 'physical_source')
    source = path.read_bytes()
    require(hashlib.sha256(source).hexdigest() == pin, 'source_identity')
    value = types.ModuleType('_residual_original_adapter')
    value.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value

def main():
    require(hashlib.sha256(TARGET.read_bytes()).hexdigest() == PIN, 'original_manifest')
    adapter = load(PARENT / 'qualification_adapter34.py', ADAPTER_PIN)
    h, _ = adapter._module(ROOT / adapter.IDENTITY_PATH, adapter.IDENTITY_SHA).original(ROOT)
    manifest = h.decode(h.read(TARGET))
    runtime = adapter._runtime(ROOT, ROOT / manifest['inputs']['engineering_manifest']['path'])
    h, _, _, registry, _, _ = runtime
    proof = h.decode(h.read(HERE / 'native/capture-proof.json'))
    execution = proof['execution']
    require(execution['reason'] == 'exited' and execution['raw_complete'] is True
            and execution['native_exit_code'] in (0, 1) and execution.get('error') is None
            and execution.get('wrapper_signal') is None, 'actual_terminal_only_never_timeout')
    require(proof['binding']['task_id'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
            and proof['binding']['run_id'] == 'successor11-remaining-facts-r3-qual'
            and proof['binding']['authorization_ref'] == 'manifest-sha256:' + PIN,
            'exact_scoped_review')
    for ref in proof['files'].values():
        h.checked_ref(ROOT, ref)
    sig, event_raw = adapter._accepted(h, registry, ROOT, TARGET)
    signed = h.decode(h.checked_ref(ROOT, sig))
    require(signed['manifest_sha256'] == PIN and signed['reviewed_by'] == 'cloud-hub-01 / Hermes',
            'original_hermes_signature')
    for layer in ('p0', 'p1', 'p2'):
        snapshot = Path(signed[layer + '_snapshot_path'])
        require(snapshot.parent == ROOT / '15_hub_acceptance/review_snapshots',
                'original_signer_snapshot_scope')
        snapshot_ref = dict(path=str(snapshot.relative_to(ROOT)),
                            sha256=signed[layer + '_snapshot_sha256'])
        snapshot_bytes = h.checked_ref(ROOT, snapshot_ref)
        require(snapshot_bytes == h.read(HERE / 'native' / (layer.upper() + '.json')),
                'genuine_new_review_snapshot:' + layer)
    state = ROOT / '09_configs/research_settlement_receiver_state/scoped-review-successor11-residual'
    intent = h.decode(h.read(state / 'native-attempts/acceptor/launch-intent.json'))
    resource = h.decode(h.checked_ref(ROOT, intent['resource_revision']))
    require(resource['limits']['global_total'] == 56 and resource['limits']['additional_calls'] == 1,
            'preserved_debits')
    require(datetime.fromisoformat(signed['reviewed_at']) >= datetime.fromisoformat(intent['at']),
            'signature_after_actual_debit')
    event = h.decode(event_raw)
    before = dict(signature=sig, registry_event_id=event['event_id'],
        manifest=h.reference(ROOT, TARGET), capture=proof['files']['receipt'],
        resource=intent['resource_revision'], consumer_source=h.reference(ROOT, Path(__file__)),
        builder_signing=False, old55_preserved=True, manual_economic_enqueue=False)
    adapter._freeze(h, ROOT, HERE / 'consumption-intent.json', before)
    # This original adapter owns its existing two write fences, live predicate
    # checks, HMAC/Registry validation, CAS, monotonic claims and replay readback.
    result = adapter.register(ROOT, TARGET, ROOT / sig['path'], event['event_id'])
    after = dict(at_utc=datetime.now(timezone.utc).isoformat(), **before,
        registrar_result=result, economic_execution=False,
        next_consumer='existing observer_candidate_bridge, Worker API/lease/result',
        actual_new_research_unproven=True)
    adapter._freeze(h, ROOT, HERE / 'consumption-receipt.json', after)
    print(json.dumps(after, ensure_ascii=False))

if __name__ == '__main__':
    main()
