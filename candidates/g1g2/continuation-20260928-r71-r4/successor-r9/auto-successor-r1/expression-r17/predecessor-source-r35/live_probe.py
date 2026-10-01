"""Qualified loaded source check, then the unchanged R29 inert full probe."""
import hashlib
import importlib
import importlib.util
import contextlib
import io
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent

def main():
    import sys
    if sys.platform != 'linux' or not HERE.is_relative_to(ROOT):
        raise ValueError('actual_root_only_no_Mac_execution')
    import research_development_supply as S
    import research_supply_migration as M
    import research_supply_versions as V
    scope = S.load(HERE / 'review/consumer_migration_scope.json')
    policy = S.load(S.checked(ROOT, scope['policy']))
    if M.resolve(ROOT, policy) != scope:
        raise ValueError('current_scope')
    V.verify_current(ROOT, policy)
    S._proposal_interface(policy, ROOT)
    for name, pin in scope['replacement_source_pins'].items():
        module = importlib.import_module(name[:-3])
        if (getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) != pin
                or hashlib.sha256((ROOT / '10_scripts' / name).read_bytes()).hexdigest() != pin):
            raise ValueError('loaded_identity:' + name)
    import research_development_finite_allocation as F
    registry = S.load(ROOT / '09_configs/research_programs_v1.json')
    F.settled_predecessor(ROOT, scope['policy'], registry)
    spec = importlib.util.spec_from_file_location(
        '_full_offline_r35', HERE / 'full_probe.py')
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        probe.main()
    value = json.loads(output.getvalue())
    import research_program_controller as C
    program_path = ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json'
    if hashlib.sha256(program_path.read_bytes()).hexdigest() != '3b90634eb12dbfd0a4f5ff6a3bbe3dd5f99bf3deeafa45cb3a5327b134d306f2':
        raise ValueError('original_program_identity')
    selection, references = C.program_runtime(json.loads(program_path.read_bytes()), ROOT)
    if (selection.get('status') != 'BUDGET_COMPLETE' or references
            or selection.get('no_refund_or_automatic_budget_refill') is not True
            or selection.get('review_disposition', {}).get('sha256') !=
            'd502d4e7e7305997d2cfbd37eb0f7bab54ffd2a0f48991646b874681a974eb30'):
        raise ValueError('actual_original_review_terminal_gate')
    value['reviewed_terminal'] = selection
    value['economic_result_upgraded'] = False
    value['predecessor_custody_verified'] = True
    print(json.dumps(value))

if __name__ == '__main__':
    main()
