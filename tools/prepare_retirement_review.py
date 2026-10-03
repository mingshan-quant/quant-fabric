"""Build an unsigned exact retirement review, never authorize or execute it."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from stage_versioned_loader_candidate import append_exact, read


ROOT = Path('/opt/quant-fabric')
BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4')
ENTRY = BASE / 'loader-retirement-r1/retire_r14_versioned.py'
ENTRY_PIN = 'c772bbcc3c8a4eb7775f122b313b7807dbb8d3cb6877ae3b09a0d6258f48729c'
EVENT = 'a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
OWNED = BASE / 'receiver-terminal-r14'
CONTROL = Path('09_configs/research_settlement_receiver_state') / EVENT


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + '\n').encode()


def ref(path):
    return {'path': str(path), 'sha256': hashlib.sha256(read(ROOT / path)).hexdigest()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--custody', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if ROOT.resolve() != ROOT or ROOT not in args.custody.parents or args.output != ROOT / ENTRY.parent / 'qualification/current-20261003-r1':
        raise ValueError('fixed_directories')
    definition = json.loads(read(args.custody / 'delivery-definition.json'))
    if definition['commit'] != '540132000de5fa270582d0e2c7b7d741f13362cb' or definition['production_execution'] is not False:
        raise ValueError('candidate_identity')
    for row in definition['files']:
        path = Path(row['path'])
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('relative_source')
        # The custody leaf contains only retirement files; shared accepted files
        # are checked at their unchanged installed location instead.
        if '/loader-integration-r1/' in row['path']:
            body = read(ROOT / BASE / 'loader-integration-r1' / path.name)
        else:
            body = read(args.custody / path.name)
        if len(body) != row['size_bytes'] or hashlib.sha256(body).hexdigest() != row['sha256']:
            raise ValueError('payload_identity:' + path.name)
    args.output.mkdir(parents=True, exist_ok=True)
    target = ROOT / ENTRY
    target.parent.mkdir(parents=True, exist_ok=True)
    append_exact(target, read(args.custody / ENTRY.name))
    if ref(ENTRY)['sha256'] != ENTRY_PIN:
        raise ValueError('entry_pin')
    before = read(ROOT / '09_configs/research_settlement_receiver.json')
    config = json.loads(before)
    if config.get('enabled') is not True or config.get('receiving_epoch', {}).get('epoch_id') != 'successor11-terminal-r7-20261001':
        raise ValueError('exact_expended_epoch')
    # Match the frozen engine's canonical encoding, not this document formatter.
    after = encode(dict(config, enabled=False))
    root_ref = ref(Path('00_root_seed/distributed_quant_self_operating_root_v9.txt'))
    qual = {
        'manifest': ref(BASE / 'closure-r14/qualification/manifest.json'),
        'signature': ref(Path('15_hub_acceptance/8bc32883fa5ec9e03338d5d58cda1389291a4a372f334798e6515378ef0621cb.253ad12b41224134977579a4102e71ce.json')),
        'registry_event_id': '138770fa49f7069198b1ca21ef66c89c80981658807749dd4178c59267960fb5',
    }
    now = datetime.now(timezone.utc)
    resource = dict(schema_version='source24_exact_r14_retirement_resource_v1',
        mission='CODEX-QUANT-ROOT-ASCENT-20260909', issued_by='BUILDER_PROPOSAL_NOT_HERMES',
        status='PROPOSED_NOT_AUTHORIZED', resource_id='exact-r14-retirement-20261003-r1',
        active_root_sha256=root_ref['sha256'], event_id=EVENT, candidate=ref(ENTRY),
        original_qualification=qual, actions=['RETIRE_EXHAUSTED_EXACT_EPOCH', 'ROLLBACK_OWNED_CONFIG_ONLY'],
        targets=dict(active_config='09_configs/research_settlement_receiver.json', owned=str(OWNED),
            registration=str(CONTROL / 'registration-result.json'), completion=str(CONTROL / 'completion.json')),
        config_before_sha256=hashlib.sha256(before).hexdigest(), config_after_sha256=hashlib.sha256(after).hexdigest(),
        rollback_intent=None, created_at=now.isoformat(), expires_at=(now+timedelta(hours=4)).isoformat(),
        limits=dict(retirements=1, owned_config_rollbacks=1, paid_calls=0, Worker_runs=0),
        resource_reuse=False, new_allocation=False, refill=False, refund=False, economic_allocation=False,
        transport_release=False, automatic_retry=False)
    append_exact(args.output / 'resource-proposal.json', encode(resource))
    append_exact(args.output / 'binding-inputs.json', encode(dict(candidate=ref(ENTRY),
        engine=ref(BASE / 'loader-integration-r1/prewrite_r14.py'),
        loader_binding=ref(BASE / 'loader-integration-r1/loader-binding-manifest.json'),
        original_qualification=qual, event_id=EVENT, root=root_ref)))
    print(json.dumps(dict(status='UNSIGNED_REVIEW_PREPARED', output=str(args.output),
        resource_authorized=False, production_execution=False)))


if __name__ == '__main__':
    main()
