"""Read-only integration proof for the paid request and accepted runtime pins."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import traceback

ROOT = Path('/opt/quant-fabric')
POLICY_ID = 'economic-loop-c01-governed-successor-06'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--expect', choices=['qualified', 'reference_hash'], required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_development_supply as supply
    import research_development_operational_allocation as allocation
    import research_development_material_reopen as material
    import research_program_controller as controller
    from deterministic_hypothesis_dsl import validate_execution_contract
    from fresh_behavior_identity import behavior_dsl
    q = ROOT / '11_packages/research_supply' / POLICY_ID
    protected = [q / name for name in ('policy.json', 'registration-intent.json',
        'publication.json', 'initial-material.json', 'requests/001/request.json')]
    before = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    out = {'at_utc': datetime.now(timezone.utc).isoformat(), 'kind': 'READ_ONLY_BUILDER_INTEGRATION',
           'protected_hashes': before, 'sources': {
               Path(mod.__file__).stem: {'sha256': hashlib.sha256(Path(mod.__file__).read_bytes()).hexdigest()}
               for mod in (allocation, supply)}, 'economic_execution': False}
    original = material.read_reference

    def traced(root, ref):
        try:
            return original(root, ref)
        except ValueError:
            p = root / ref['path']
            out['rejected_reference'] = dict(ref, actual=hashlib.sha256(p.read_bytes()).hexdigest())
            raise

    material.read_reference = traced
    # allocation imported the reference function directly.
    allocation.read_reference = traced
    try:
        policy, registry = supply.policy_from_registry(ROOT, datetime.now(timezone.utc))
        assert policy['policy_id'] == POLICY_ID
        request = json.loads((q / 'requests/001/request.json').read_bytes())
        supply.validate_request(request['task'], ROOT, for_admission=False)
        active = [row for row in registry['programs'] if row.get('enabled')]
        assert len(active) == 1
        program = supply.load(supply.checked(ROOT, active[0]))
        selection, evidence = controller.program_runtime(program, ROOT)
        assert selection['status'] == 'BUDGET_COMPLETE'
        history = supply.canonical_request(ROOT, request['task']['task_id'], policy['canonical_floor'])
        received = supply.received_proposal(ROOT, request, history)
        assert received['status'] == 'RECEIVED'
        keys = supply.observed_execution_keys(ROOT, registry)
        behaviors = supply.observed_execution_keys(ROOT, registry, identity=behavior_dsl)
        projection = request['context']['material_projection']
        try:
            proposal = supply.normalize_proposal(received['model'], prior_keys=set(keys),
                validate_dsl=validate_execution_contract, feature_scope=projection['feature_scope'])
            if not proposal['abstain']:
                if supply.digest(behavior_dsl(proposal['execution_contract'])) in behaviors:
                    raise ValueError('duplicate_observed_behavior_requires_separate_governed_replication')
                if proposal.get('parent_lineage') and proposal['parent_lineage'] != request['context']['parent_lineage']:
                    raise ValueError('proposal_parent_mismatch')
            disposition = {'status': 'HONEST_ABSTAIN' if proposal['abstain'] else 'NORMALIZED',
                           'execution_key': proposal.get('execution_key')}
        except (ValueError, KeyError, TypeError) as exc:
            from research_proposal_feasibility import normalization_failure_record
            disposition = normalization_failure_record(exc)
            assert disposition['status'] == 'PROPOSAL_REJECTED'
        out.update(status='qualified', policy_id=policy['policy_id'], expires_at=policy['expires_at'],
            task_id=request['task']['task_id'], received_status=received['status'],
            source_reference=received['reference'], proposal_disposition=disposition,
            predecessor_status=selection['status'], previous_observed_count=len(keys),
            no_new_reservation=True, no_model_call=True, no_dispatch=True)
    except Exception as exc:
        out.update(status='reference_hash' if str(exc) == 'material_reopen:reference_hash' else 'unexpected_failure',
                   error=str(exc), traceback=traceback.format_exc())
    after = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    out['protected_unchanged'] = before == after
    out['expectation_met'] = out['status'] == args.expect and out['protected_unchanged']
    if args.expect == 'reference_hash':
        out['expectation_met'] &= out.get('rejected_reference', {}).get('path') == '10_scripts/research_development_supply.py'
    print(json.dumps(out, ensure_ascii=True, sort_keys=True))
    return 0 if out['expectation_met'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
