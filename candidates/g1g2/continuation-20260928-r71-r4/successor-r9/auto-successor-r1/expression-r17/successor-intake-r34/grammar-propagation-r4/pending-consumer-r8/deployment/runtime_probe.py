"""Verified-loader readonly original002 probe; never invokes observer or publication."""
import argparse
import ast
import importlib
import json
from pathlib import Path
# This report helper is NOT a Source24 module; execute only its exact owned bytes.
import hashlib
import types
_COMMON = Path(__file__).resolve().with_name('common.py')
if _COMMON.resolve() != _COMMON or not _COMMON.is_file() or _COMMON.stat().st_size > 2097152:
    raise ValueError('pending_owner_r8:physical_common')
_COMMON_BYTES = _COMMON.read_bytes()
if hashlib.sha256(_COMMON_BYTES).hexdigest() != '0877d9977c39d49300d6a92ad1ac344ba22aa7a8be71a8205a194435a69663a3':
    raise ValueError('pending_owner_r8:common_pin')
C = types.ModuleType('_pending_owner_r8_common')
C.__file__ = str(_COMMON)
exec(compile(_COMMON_BYTES, str(_COMMON), 'exec', dont_inherit=True), C.__dict__)


def probe(manifest_ref):
    C.require(C.ROOT/manifest_ref['path'] == C.HERE/'review/manifest.json', 'exact_probe_manifest')
    manifest = json.loads(C.checked(manifest_ref))
    C.gate(manifest, __import__('datetime').datetime.now(__import__('datetime').timezone.utc))
    C.files(manifest['files'])
    import research_development_supply as S
    import research_supply_migration as M
    import research_supply_versions as V
    import research_development_material_reopen as Reopen
    scope = manifest['consumer_migration_scope']
    policy = json.loads(C.checked(scope['policy']))
    before = C.raw(C.ROOT/'09_configs/research_programs_v1.json')
    snapshot = {rel:C.sha(C.raw(C.ROOT/rel)) for rel in manifest['history_unchanged']}
    C.require(snapshot == manifest['history_unchanged'], 'history_preimage')
    C.require(M.resolve(C.ROOT, policy) == scope, 'actual_old_signed_scope_unchanged')
    V.verify_current(C.ROOT, policy)
    for name, pin in scope['replacement_source_pins'].items():
        m = importlib.import_module(name[:-3])
        C.require(Path(m.__file__) == C.ROOT/'10_scripts'/name
            and getattr(m, '_QF_VERIFIED_SOURCE_SHA', None) == pin
            and C.sha(C.raw(Path(m.__file__))) == pin, 'original24_loaded_identity')
    policy, request, received = C.authenticated002(manifest)
    S.validate_request(request['task'], C.ROOT, for_admission=False, allow_resolved=True)
    material = Reopen.reconstruct(C.ROOT, policy, request)
    C.require(material['expression_capability'] == request['context']['expression_capability']
        and material['projection'] == request['context']['material_projection'], 'original002_reconstructed_identity')
    try:
        S._proposal_interface(policy, C.ROOT).validate_received(C.ROOT, policy, request, received['model'])
    except ValueError as error:
        C.require(str(error) == C.EXPECTED_ERROR, 'exact_original_forward_feature_rejection')
        rejection = str(error)
    else:
        raise ValueError('pending_owner_r8:invalid002_unexpectedly_accepted')
    # Adapter code is owner-qualified and exact-pinned, but we DERIVE ONLY.
    # The derived observer is not called, so no state, task, decision, or package write.
    adapter_ref = manifest['candidate_sources']['pending_decision_adapter.py']
    C.require(adapter_ref['sha256'] == C.ADAPTER_PIN and C.ROOT/adapter_ref['path'] ==
        C.OWN/'pending_decision_adapter.py', 'exact_owned_adapter')
    owner = C.module(C.ROOT/adapter_ref['path'], C.ADAPTER_PIN)
    original_function = S.observer_candidate
    original_globals = dict(vars(S))
    derived = owner.derive_observer(S)
    C.require(S.observer_candidate is original_function and dict(vars(S)) == original_globals
        and derived.__code__.co_filename == str(C.ROOT/adapter_ref['path'])
        and derived.__globals__ is not S.__dict__
        and '_QF_VERIFIED_SOURCE_SHA' not in derived.__globals__, 'truthful_owned_derivation_no_monkeypatch')
    tree = ast.parse(C.raw(C.ROOT/adapter_ref['path']))
    C.require(not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and n.func.attr == 'observer_candidate' for n in ast.walk(tree)),
              'adapter_has_no_direct_original_observer_call')
    C.require(C.raw(C.ROOT/'09_configs/research_programs_v1.json') == before, 'registry_postcheck')
    C.require({rel:C.sha(C.raw(C.ROOT/rel)) for rel in snapshot} == snapshot, 'history_postcheck')
    return dict(status='R8_ORIGINAL002_RECONSTRUCTION_AND_REJECTION_PASS',
        manifest=manifest_ref, request=manifest['pending_request'], source24_unchanged=True,
        rejection=rejection, original002_material_reconstructed=True,
        authentic_original_worker_custody=True, adapter_derived_not_invoked=True,
        history_unchanged=True, registry_unchanged=True, model_calls=0,
        economic_executions=0, dispatch=False, decision_written=False,
        future_receiver_authority='PENDING_NOT_CHANGED')


if __name__ == '__main__':
    C.actual_only()
    p = argparse.ArgumentParser()
    p.add_argument('--manifest-sha256', required=True)
    a = p.parse_args()
    print(json.dumps(probe(dict(path=str((C.HERE/'review/manifest.json').relative_to(C.ROOT)),
                               sha256=a.manifest_sha256))))
