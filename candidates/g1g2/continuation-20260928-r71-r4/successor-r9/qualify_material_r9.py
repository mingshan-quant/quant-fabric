"""Bounded offline qualification using real frozen 07 inputs. No dispatch."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import resource
import socket
import sys
import tempfile
import time

ROOT = Path('/opt/quant-fabric')
POLICY = Path('11_packages/research_supply/economic-loop-c01-governed-successor-07')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    started = time.monotonic()
    sys.path[:0] = [str(Path(__file__).parent), str(ROOT / '10_scripts')]
    import research_material_contract as candidate
    import research_proposal_interface as legacy
    import research_material_projection as projection
    import research_development_material_reopen as reopen
    from research_development_supply_contract import encoded, digest
    original = ROOT / POLICY
    protected = {str((original / rel).relative_to(ROOT)): sha((original / rel).read_bytes())
                 for rel in ('policy.json', 'initial-material.json', 'publication.json',
                             'requests/001/request.json', 'requests/001/decision.json',
                             'requests/002/request.json', 'requests/002/decision.json')}
    policy = json.loads((original / 'policy.json').read_bytes())
    out = {'schema_version': 'material_contract_real_source_qualification_v1',
           'at_utc': datetime.now(timezone.utc).isoformat(),
           'builder_only': True, 'model_call': False, 'economic_execution': False,
           'production_changed': False, 'protected_before': protected, 'requests': []}
    with tempfile.TemporaryDirectory(prefix='qf-r9-material-', dir=Path(__file__).parent) as tmp:
        root = Path(tmp).resolve()
        def put(rel, raw):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return {'path': str(rel), 'sha256': sha(raw)}
        copied = {}
        total = 0
        def obtain(ref):
            nonlocal total
            raw = reopen.read_reference(ROOT, ref)
            if ref['path'] not in copied:
                total += len(raw)
                assert total <= 64 * 1024 * 1024, 'isolated_copy_bound'
                put(ref['path'], raw)
                copied[ref['path']] = ref['sha256']
            else:
                assert copied[ref['path']] == ref['sha256']
            return raw
        for name in candidate.SOURCES:
            p = Path(__file__).parent / name if name == 'research_material_contract.py' else ROOT / '10_scripts' / name
            put('10_scripts/' + name, p.read_bytes())
        descriptor = json.loads((original / 'initial-material.json').read_bytes())
        obtain(policy['mission_source'])
        obtain(descriptor['authority_reference'])
        template = json.loads(obtain(policy['template']))
        obtain(template['materializer']['dsl_source'])
        for ref in descriptor['source_inputs'].values():
            obtain(ref)
        obtain(descriptor['specification_reference'])
        obtain(descriptor['projection_reference'])
        isolated = copy.deepcopy(policy)
        isolated['proposal_interface'] = put('interface.json', encoded(legacy.interface_descriptor(root)))
        isolated['material_contract'] = put('material-contract.json', encoded(candidate.descriptor(root)))
        descriptor['policy_reference'] = put(POLICY / 'policy.json', encoded(isolated))
        descriptor['policy_sha256'] = digest(isolated)
        descriptor_ref = put(POLICY / 'initial-material.json', encoded(descriptor))
        proof = reopen.initial_material(root, isolated, descriptor_ref)
        for seq in (1, 2):
            request = json.loads((original / 'requests' / str(seq).zfill(3) / 'request.json').read_bytes())
            observations = [o for o in request['task']['params']['input_artifact']['observations']
                            if o.get('kind') != 'frozen_material_projection']
            assert encoded(candidate.build_request(ROOT, policy, seq, request['context'], observations)) == encoded(request['task'])
            context = copy.deepcopy(request['context'])
            context['material_initial'] = proof['context']
            context['material_projection'] = proof['projection']
            task = candidate.build_request(root, isolated, seq, context, observations)
            assert task == candidate.build_request(root, isolated, seq, context, observations)
            source = json.loads((original / 'requests' / str(seq).zfill(3) / 'decision.json').read_bytes())['source_reference']
            source_path = Path(source['path'])
            assert source_path.parent == ROOT / '03_evidence/inbox'
            raw = source_path.read_bytes()
            assert sha(raw) == source['sha256']
            model = json.loads(raw)['model_response']
            try:
                candidate.validate_received(root, isolated, {'context': context}, model)
            except ValueError as exc:
                original_error = str(exc)
                assert original_error.startswith('proposal_interface:declared_features_not_executed:')
            else:
                raise AssertionError('frozen_rejected_model_was_accepted')
            out['requests'].append({'sequence': seq, 'legacy_bytes_identical': True,
                'new_replay_identical': True, 'new_request_sha256': sha(encoded(task)),
                'transport': projection.request_transport_proof(task),
                'original_raw_sha256': sha(raw), 'original_rejection_preserved': original_error})
        out['coverage'] = candidate.verified_material(root, isolated, context)
        out['candidate_descriptor'] = candidate.descriptor(root)
        out['copied_source_refs'] = copied
        out['isolated_input_copy_bytes'] = total
        component = descriptor['source_inputs']['bundle']
        target = root / component['path']
        before = target.read_bytes()
        target.write_bytes(before + b'X')
        try:
            candidate.build_request(root, isolated, 2, context, observations)
        except legacy.InterfaceDrift as exc:
            assert 'reference_hash' in str(exc)
            out['mutated_source_rejected_before_request'] = str(exc)
        else:
            raise AssertionError('mutated_source_accepted')
        target.write_bytes(before)
        out['restored_request_identical'] = candidate.build_request(root, isolated, 2, context, observations) == task
    out['protected_after'] = {rel: sha((ROOT / rel).read_bytes()) for rel in protected}
    assert out['protected_after'] == protected, 'production_bytes_changed'
    out.update(status='BUILDER_QUALIFIED_NOT_ACCEPTED', seconds=time.monotonic()-started,
               peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               limitation='No new source, authority, model quality, production integration or economic result is proved')
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
