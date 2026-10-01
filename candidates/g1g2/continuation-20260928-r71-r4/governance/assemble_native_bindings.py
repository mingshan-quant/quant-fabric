#!/usr/bin/env python3
"""Freeze references to existing native facts; no allocation or state change."""
import hashlib
import json
import os
from pathlib import Path
import socket

ROOT = Path('/opt/quant-fabric')
HB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OLD = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation'


def ref(path, expected=None):
    path = Path(path)
    assert path.is_relative_to(ROOT) and path.resolve(strict=True) == path
    assert path.is_file() and path.stat().st_size <= 16777216
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert expected is None or expected == digest, 'changed input: ' + str(path)
    return {'path': str(path.relative_to(ROOT)), 'sha256': digest}


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    verified = json.loads((HB / 'governance-site-r4/material-staged-verify.stdout.json').read_bytes())
    assert verified['status'] == 'VERIFIED_STAGED_NOT_REGISTERED' and not verified['blockers']
    material = verified['material_bindings']
    for name in ('acceptor-p0.json', 'acceptor-p1.json', 'acceptor-p2.json'):
        material['qualification_references'].append(ref(HB / 'material-acceptor-r4' / name))
    decision = ref(HB / 'governance/decision.json', '3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132')
    native = json.loads((ROOT / decision['path']).read_bytes())
    settlements = [ref(OLD / 'governance-correction/decision.json',
                       '14b9924b99e1ff441959e9f90de6dd360d9e8200baa89a4df0bebc13b5f3bbbf')]
    policies = sorted((ROOT / '11_packages/research_supply').glob('*/policy.json'))
    assert len(policies) <= 128
    terminal_counts = {}
    for path in policies:
        policy = json.loads(path.read_bytes())
        if not all(policy.get(k) == native[v] for k, v in [('owner_contract', 'mission'), ('batch_id', 'batch'), ('continuation', 'continuation')]):
            continue
        decisions = sorted(path.parent.glob('requests/*/decision.json'))
        assert len(decisions) <= 16
        for record in decisions:
            value = json.loads(record.read_bytes())
            status = value.get('status')
            assert status in {'PROGRAM_PUBLISHED', 'PROPOSAL_REJECTED', 'HONEST_ABSTAIN', 'EXECUTION_FAILURE'}, (record, status)
            settlements.append(ref(record))
            terminal_counts[status] = terminal_counts.get(status, 0) + 1
    assert len(settlements) > 1
    value = dict(decision=decision,
        receiving=ref(HB / 'governance/receiving.json', '46f1a514a238e7671e4f743c926008d4471cb2a01fb18362200d4f6be312a1ea'),
        owner_source=ref(OLD / 'OWNER.received.txt', '17a978966deabb85f2bf33a8aed9c89071a11941a3ae5e81d0b657530335c0e6'),
        predecessor_policy=ref(ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-05/policy.json', 'fe8458b74d9b17f9786c306af91d3ba422d1007bfa2d3412e3d511218f835218'),
        predecessor_envelope=ref(OLD / 'parent-allocation/envelope.json', 'e1f03c8fdd33eebd057263f415bcc93b0ed26a903203b699de5d0328aa4044f1'),
        blocker_record=ref(ROOT / native['facts']['F4_successor05_line']['blocker_record']['path']),
        settlement_references=settlements, material=material)
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    out = HB / 'governance-site-r4/native-bindings-r4.json'
    with out.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    print(json.dumps({'status': 'SOURCE_REFERENCES_FROZEN_NOT_ALLOCATION_NOT_ACCEPTANCE',
        'bindings': ref(out), 'retained_decision_counts': terminal_counts,
        'qualification_meaning': 'Original builder and independent observations; formal signature is separately required',
        'no_old_charges_rewritten': True, 'registration_performed': False}))


if __name__ == '__main__':
    main()
