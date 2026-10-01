"""Offline exact Main-input reconstruction; no selection or runtime publication."""
import argparse
import base64
import copy
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True


def verify(inputs, material_candidate):
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here/'candidate'), str(material_candidate)]
    import research_development_supply_contract as contract
    import research_material_projection as projection
    import research_development_material_reopen as reopen
    capture = json.loads((inputs/'source-capture.json').read_bytes())
    descriptor = json.loads((inputs/'reopen-descriptor.json').read_bytes())
    spec = json.loads((inputs/'specification.json').read_bytes())
    old_view = json.loads((inputs/'projection.json').read_bytes())
    with tempfile.TemporaryDirectory(prefix='qf-main-material-proof-') as tmp:
        root = Path(tmp).resolve()
        def put(rel, raw):
            path = root/rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
        for rel, entry in capture['files'].items():
            raw = base64.b64decode(entry['base64'], validate=True)
            if contract.sha(raw) != entry['sha256']: raise ValueError('capture_identity')
            put(rel, raw)
        # Authority/template custody was independently captured with the old request.
        old_capture = json.loads(sorted((here/'captures').glob('*.json'))[-1].read_bytes())
        for rel, entry in old_capture['files'].items():
            if not (root/rel).exists():
                raw = base64.b64decode(entry['base64'], validate=True)
                if contract.sha(raw) != entry['sha256']: raise ValueError('capture_identity')
                put(rel, raw)
        view = projection.build_material_projection(*(reopen.read_reference(root, descriptor['source_inputs'][k])
                     for k in ('bundle', 'manifest', 'task')), spec)
        # This is a temporary prospective successor, NOT the published descriptor.
        prospective = copy.deepcopy(descriptor)
        prospective['projection_reference']['sha256'] = contract.sha(contract.encoded(view))
        prospective['material_fingerprint'] = projection.material_fingerprint(view)
        put(prospective['projection_reference']['path'], contract.encoded(view))
        put(prospective['specification_reference']['path'], (inputs/'specification.json').read_bytes())
        rel = '04_reports/offline-prospective-descriptor.json'
        raw = contract.encoded(prospective); put(rel, raw)
        ref = {'path': rel, 'sha256': contract.sha(raw)}
        policy = reopen.json_reference(root, prospective['policy_reference'])
        proof = reopen.resolve(root, policy, ref)
        prior = proof['prior_request']
        context = copy.deepcopy(prior['context'])
        # The existing compact_context carries this exact decision projection.
        context['previous_proposals'] = [{'status': proof['prior_decision']['status'], 'reason': None,
                                          'hypothesis': None, 'execution_key': None}]
        context.update(material_reopen=proof['context'], material_projection=view)
        template = reopen.json_reference(root, policy['template'])
        task = contract.model_request(policy, prospective['target_sequence'], context, template['model_observations'])
        transport = projection.request_transport_proof(task)
        legacy_size = len(task['params']['research_request'])+len(json.dumps(task['params']['input_artifact'], separators=(',', ':')))
        return {'status': 'OFFLINE_MAIN_SOURCE_RECONSTRUCTION_NOT_DISPATCH', 'source_capture_at': capture['at'],
            'main_descriptor_sha256': contract.sha((inputs/'reopen-descriptor.json').read_bytes()),
            'main_projection_sha256': contract.sha((inputs/'projection.json').read_bytes()),
            'successor_needed': view != old_view, 'recomputed_projection_sha256': contract.sha(contract.encoded(view)),
            'recomputed_material_fingerprint': projection.material_fingerprint(view),
            'same_ohlcv': view['ohlcv'] == old_view['ohlcv'], 'bars': len(view['ohlcv']['rows']),
            'transport': transport, 'legacy_combined_characters': legacy_size,
            'v3_bypasses_only_legacy_6200_gate': legacy_size > 6200,
            'actual_frozen_request': False, 'live_compact_context_must_be_rechecked_by_main_adapter': True,
            'policy_bytes_unchanged': True, 'temporary_files_only': True,
            'source_hashes': {p.name:contract.sha(p.read_bytes()) for p in list((here/'candidate').glob('*.py'))+list(material_candidate.glob('*.py'))}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--material-candidate', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.inputs.resolve(), args.material_candidate.resolve()), indent=2, sort_keys=True))
