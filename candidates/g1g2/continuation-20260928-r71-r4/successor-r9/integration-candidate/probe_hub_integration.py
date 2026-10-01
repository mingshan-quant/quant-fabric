"""Main-run offline probe, NOT deployment. Production is read-only.

Derived from qualify_material_r9.py, SHA-256
5117aa8e185bc41f9e6ab8c869400a21ad56b5539bcc620f68ea8b9a9c7fdfdf.
Reuses its exact-source copy, initial-material rebuild and raw-return checks.
Adds real consumer routing only. No observer/registration/provider is called.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import resource
import socket
import sys
import tempfile
import time
from hashlib import sha256

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
POLICY = Path('11_packages/research_supply/economic-loop-c01-governed-successor-07')
POLICY_SHA = '7b50c3dc83e1cb8ff8ac1425a2e27a5696f664e9f0d36cc0ec43a9e3c7f379bc'
R9_SHA = '16bd4e5dd776d235503dcc5508d76822c365a7ca6907ef4b8ac2f26600dfdd30'
SUPPLY_SHA = 'cbe66c31c38a27f76ceedd3708d22066ecf671f0385b1d1807abc9c20a57ae66'


def sha(raw):
    return sha256(raw).hexdigest()


def require(ok, reason):
    if not ok:
        raise RuntimeError('integration_probe:' + reason)


def guard_for(scratch, counters):
    def within(path, dir_fd=None):
        if isinstance(path, int):
            path = os.readlink('/proc/self/fd/' + str(path))
        path = Path(os.fsdecode(path))
        if not path.is_absolute() and dir_fd not in (None, -1):
            path = Path(os.readlink('/proc/self/fd/' + str(dir_fd))) / path
        resolved = path.resolve()
        return resolved == scratch or scratch in resolved.parents

    def guard(event, args):
        if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.exec', 'os.fork'}:
            counters['blocked_external_attempts'] += 1
            raise PermissionError('probe forbids network/subprocess')
        writes = []
        if event == 'open':
            path, mode, flags = args
            if (mode and any(c in mode for c in 'wax+')) or flags & (1 | 2 | 64 | 512 | 1024):
                writes = [(path, None)]
        elif event in {'os.mkdir', 'os.remove', 'os.rmdir'}:
            writes = [(args[0], args[-1])]
        elif event in {'os.rename', 'os.link'}:
            writes = [(args[0], args[2]), (args[1], args[3])]
        elif event in {'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime'}:
            counters['blocked_write_attempts'] += 1
            raise PermissionError('probe forbids filesystem mutation primitive')
        if any(not within(path, fd) for path, fd in writes):
            counters['blocked_write_attempts'] += 1
            raise PermissionError('probe writes restricted to its scratch directory')
    return guard


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    require(socket.gethostname() == 'cloud-hub-01', 'wrong_host')
    require(not any(name in sys.modules for name in ('research_development_supply',
            'research_proposal_interface', 'research_material_contract')), 'fresh_process_required')
    started = time.monotonic()
    original = ROOT / POLICY
    require(sha((original / 'policy.json').read_bytes()) == POLICY_SHA, 'original_policy_changed')
    supply_path = HERE / '10_scripts/research_development_supply.py'
    r9_path = HERE / '10_scripts/research_material_contract.py'
    require(sha(supply_path.read_bytes()) == SUPPLY_SHA, 'candidate_supply_changed')
    require(sha(r9_path.read_bytes()) == R9_SHA, 'main_r9_changed')
    counters = {'blocked_external_attempts': 0, 'blocked_write_attempts': 0}
    with tempfile.TemporaryDirectory(prefix='.integration-probe-', dir=HERE) as tmp:
        root = Path(tmp).resolve()
        sys.addaudithook(guard_for(root, counters))
        # Baseline imports use actual production sources, never the reference copies.
        sys.path.insert(0, str(ROOT / '10_scripts'))
        import research_development_supply as original_supply
        import research_proposal_interface as legacy
        import research_material_projection as projection
        import research_development_material_reopen as reopen
        from research_development_supply_contract import encoded, digest
        candidate = load_module('research_material_contract', r9_path)
        protected_paths = [original / rel for rel in ('policy.json', 'initial-material.json',
            'publication.json', 'registration-intent.json', 'requests/001/request.json',
            'requests/001/decision.json', 'requests/002/request.json', 'requests/002/decision.json')]
        protected_paths += [ROOT / '10_scripts' / name for name in legacy.SOURCES]
        protected_paths += [ROOT / '09_configs/research_programs_v1.json', r9_path, supply_path]
        before = {str(path): sha(path.read_bytes()) for path in protected_paths}
        policy = json.loads((original / 'policy.json').read_bytes())
        requests = []
        for seq in (1, 2):
            request = json.loads((original / 'requests' / str(seq).zfill(3) / 'request.json').read_bytes())
            observations = [o for o in request['task']['params']['input_artifact']['observations']
                            if o.get('kind') != 'frozen_material_projection']
            require(encoded(candidate.build_request(ROOT, policy, seq, request['context'], observations))
                    == encoded(request['task']), 'legacy_bytes_changed')
            requests.append((seq, request, observations))
        copied = {}
        total = 0

        def put(rel, raw):
            path = root / rel
            require(path.resolve() == path and root in path.parents, 'scratch_reference_path')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return {'path': str(rel), 'sha256': sha(raw)}

        def obtain(ref):
            nonlocal total
            raw = reopen.read_reference(ROOT, ref)
            if ref['path'] not in copied:
                total += len(raw)
                require(total <= 64 * 1024 * 1024, 'isolated_copy_bound')
                put(ref['path'], raw)
                copied[ref['path']] = ref['sha256']
            else:
                require(copied[ref['path']] == ref['sha256'], 'copy_identity_conflict')
            return raw

        for name in candidate.SOURCES:
            source = {'research_development_supply.py': supply_path,
                      'research_material_contract.py': r9_path}.get(name, ROOT / '10_scripts' / name)
            put('10_scripts/' + name, source.read_bytes())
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
        # Actual canonical import of the isolated modified source, not a fake
        # __file__ or a monkeypatched validator. Baseline phase is already over.
        supply = load_module('research_development_supply', root / '10_scripts/research_development_supply.py')
        require(supply is not original_supply and supply._proposal_interface(isolated) is candidate,
                'consumer_not_r9')
        material_results = []
        for seq, request, observations in requests:
            context = copy.deepcopy(request['context'])
            context['material_initial'] = proof['context']
            context['material_projection'] = proof['projection']
            task = supply._proposal_interface(isolated).build_request(root, isolated, seq, context, observations)
            require(task == supply._proposal_interface(isolated).build_request(root, isolated, seq, context, observations),
                    'request_replay_changed')
            decision = json.loads((original / 'requests' / str(seq).zfill(3) / 'decision.json').read_bytes())
            source = decision['source_reference']
            raw_path = Path(source['path'])
            require(raw_path.parent == ROOT / '03_evidence/inbox', 'raw_source_path')
            raw = raw_path.read_bytes()
            require(sha(raw) == source['sha256'], 'raw_hash')
            try:
                supply._proposal_interface(isolated).validate_received(root, isolated, {'context': context}, json.loads(raw)['model_response'])
            except ValueError as exc:
                require(str(exc) == decision['reason'], 'original_rejection_changed')
            else:
                raise RuntimeError('integration_probe:rejected_graph_accepted')
            material_results.append({'sequence': seq, 'legacy_bytes_identical': True,
                'routed_module': supply._proposal_interface(isolated).__name__,
                'request_sha256': sha(encoded(task)), 'transport': projection.request_transport_proof(task),
                'original_raw_sha256': sha(raw), 'original_rejection': decision['reason']})
        coverage = candidate.verified_material(root, isolated, context)
        after = {str(path): sha(path.read_bytes()) for path in protected_paths}
        require(before == after, 'protected_bytes_changed')
        out = {'status': 'ISOLATED_INTEGRATION_PROBE_NOT_ACCEPTANCE', 'requests': material_results,
            'coverage': coverage, 'candidate_descriptor': candidate.descriptor(root),
            'protected_before': before, 'protected_after': after, 'copied_source_refs': copied,
            'isolated_input_copy_bytes': total, 'consumer_sha256': SUPPLY_SHA,
            'main_r9_sha256': R9_SHA, 'original_policy_sha256': POLICY_SHA,
            'registration': False, 'dispatch': False, 'provider_calls': 0,
            'full_observer_admission_qualified': False}
    require(not any(counters.values()), 'blocked_operation_attempted')
    out.update(counters=counters, seconds=time.monotonic()-started,
               peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    print(json.dumps(out, sort_keys=True))


if __name__ == '__main__':
    main()
