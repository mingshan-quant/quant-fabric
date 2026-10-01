"""Real frozen-material transport/validator qualification; no task or research."""
import argparse
import copy
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path('/opt/quant-fabric')
POLICY = '11_packages/research_supply/economic-loop-c01-governed-successor-06'
NAMES = ('research_development_operational_allocation.py', 'research_development_successor07.py',
    'research_proposal_interface.py', 'research_development_supply.py',
    'research_development_supply_contract.py', 'research_development_governance.py',
    'research_development_material_reopen.py', 'research_development_materializer.py',
    'research_material_projection.py', 'deterministic_hypothesis_dsl.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--candidate-dir')
    ap.add_argument('--legacy', action='store_true')
    args = ap.parse_args()
    candidate = Path(args.candidate_dir) if args.candidate_dir else ROOT / '10_scripts'
    sys.path[:0] = [str(candidate), str(ROOT / '10_scripts')]
    original = ROOT / POLICY
    protected = {str((original / p).relative_to(ROOT)): sha((original / p).read_bytes()) for p in (
        'policy.json', 'initial-material.json', 'registration-intent.json', 'publication.json',
        'requests/001/request.json', 'requests/001/decision.json',
        'requests/002/request.json', 'requests/002/decision.json')}
    if args.legacy:
        import research_development_supply as supply
        q = ROOT / POLICY
        for seq in ('001', '002'):
            request = json.loads((q / 'requests' / seq / 'request.json').read_bytes())
            assert (q / 'requests' / seq / 'decision.json').is_file()
            try:
                supply.validate_request(request['task'], ROOT, for_admission=False)
            except ValueError as exc:
                assert str(exc) == 'supply_request_already_resolved', str(exc)
            else:
                raise AssertionError('settled_request_not_rejected')
        assert protected == {rel: sha((ROOT / rel).read_bytes()) for rel in protected}
        print(json.dumps({'status': 'LEGACY_QUALIFIED', 'historical_requests_validated': 2,
            'settled_replay_rejected_after_custody_validation': True,
            'protected_hashes': protected, 'protected_unchanged': True,
            'economic_execution': False, 'model_call': False,
            'source_pins': {n: sha((ROOT / '10_scripts' / n).read_bytes()) for n in
                ('research_development_supply.py', 'research_development_operational_allocation.py')}}))
        return
    import research_proposal_interface as interface
    import research_development_supply_contract as contract
    from research_development_material_reopen import read_reference, initial_material
    import research_material_projection as projection
    import research_development_materializer as materializer
    policy = json.loads((original / 'policy.json').read_bytes())
    pins = {name: sha((candidate / name if (candidate / name).is_file() else ROOT / '10_scripts' / name).read_bytes())
            for name in NAMES}
    out = {'kind': 'BUILDER_OFFLINE_REAL_INPUT_NON_ECONOMIC_FIXTURE', 'source_pins': pins,
           'economic_execution': False, 'model_call': False, 'protected_hashes': protected}
    with tempfile.TemporaryDirectory(prefix='qf-r8-') as temporary:
        root = Path(temporary).resolve()
        def put(relative, raw):
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return {'path': str(relative), 'sha256': sha(raw)}
        copied = {}
        def obtain(ref):
            raw = read_reference(ROOT, ref)
            assert len(raw) <= 16 * 1024 * 1024
            if ref['path'] in copied:
                assert copied[ref['path']] == ref['sha256']
            else:
                put(ref['path'], raw)
                copied[ref['path']] = ref['sha256']
            return raw
        for name in NAMES:
            source = candidate / name if (candidate / name).is_file() else ROOT / '10_scripts' / name
            put('10_scripts/' + name, source.read_bytes())
        descriptor = json.loads((original / 'initial-material.json').read_bytes())
        obtain(policy['mission_source'])
        template = json.loads(obtain(policy['template']))
        obtain(template['materializer']['dsl_source'])
        for ref in descriptor['source_inputs'].values():
            obtain(ref)
        obtain(descriptor['specification_reference'])
        obtain(descriptor['projection_reference'])
        # Explicitly isolated namespace only. This object is not a new grant.
        fixture_policy = copy.deepcopy(policy)
        fixture_policy['proposal_interface'] = put('interface.json', contract.encoded(interface.interface_descriptor(root)))
        descriptor['policy_reference'] = put(POLICY + '/policy.json', contract.encoded(fixture_policy))
        descriptor['policy_sha256'] = contract.digest(fixture_policy)
        descriptor_ref = put(POLICY + '/initial-material.json', contract.encoded(descriptor))
        proof = initial_material(root, fixture_policy, descriptor_ref)
        request_proofs = []
        for sequence in (1, 2):
            request = json.loads((original / 'requests' / str(sequence).zfill(3) / 'request.json').read_bytes())
            observations = [r for r in request['task']['params']['input_artifact']['observations']
                            if r.get('kind') != 'frozen_material_projection']
            legacy = interface.build_request(ROOT, policy, sequence, request['context'], observations)
            assert legacy == request['task'], 'legacy_request_changed'
            context = copy.deepcopy(request['context'])
            context['material_initial'] = proof['context']
            context['material_projection'] = proof['projection']
            task = interface.build_request(root, fixture_policy, sequence, context, observations)
            assert task == interface.build_request(root, fixture_policy, sequence, context, observations)
            transport = projection.request_transport_proof(task)
            dsl, params, manifest, limits = interface.validator_inputs(root, fixture_policy, context)
            syntactic = interface.fixture(context['material_projection']['feature_scope'])
            interface.strict_validate(syntactic, dsl, params, manifest, limits)
            wrong = copy.deepcopy(syntactic); wrong['fee'] = .0005
            try:
                interface.strict_validate(wrong, dsl, params, manifest, limits)
                raise AssertionError('unknown_fields_accepted')
            except ValueError as exc:
                assert 'dsl_unknown_field' in str(exc)
            request_proofs.append({'sequence': sequence, 'legacy_request_identical': True,
                'new_request_replay_identical': True, 'transport': transport,
                'real_material_strict_preflight': True, 'unknown_field_rejected': True,
                'non_economic_fixture_not_dispatched': True})
        out.update(status='QUALIFIED', requests=request_proofs, copied_input_refs=copied,
            copied_input_bytes=sum((root / rel).stat().st_size for rel in copied),
            limitation='Tests syntax, actual frozen inputs and transport; no authority, model quality or economic outcome')
    assert protected == {rel: sha((ROOT / rel).read_bytes()) for rel in protected}, 'production_input_mutation'
    out['protected_unchanged'] = True
    print(json.dumps(out, sort_keys=True))


if __name__ == '__main__':
    main()
