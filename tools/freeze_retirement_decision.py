"""Persist a Hermes-reviewed proposal; this helper does not sign or execute."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from stage_versioned_loader_candidate import append_exact, read
from prepare_retirement_review import BASE, ROOT, encode, ref


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--qualification', type=Path, required=True)
    parser.add_argument('--hermes-decision-evidence', type=Path, required=True)
    args = parser.parse_args()
    q = ROOT / BASE / 'loader-retirement-r1/qualification/current-20261003-r1'
    if args.qualification != q or args.hermes_decision_evidence.resolve() != args.hermes_decision_evidence or ROOT not in args.hermes_decision_evidence.parents:
        raise ValueError('fixed_qualification_or_evidence')
    decision = json.loads(read(args.hermes_decision_evidence))
    if decision.get('reviewer') != 'cloud-hub-01 / Hermes' or decision.get('decision') != 'APPROVE_EXACT_ZERO_ECONOMIC_RETIREMENT' or decision.get('scope') != 'SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1':
        raise ValueError('hermes_applicable_decision')
    proposal = json.loads(read(q / 'resource-proposal.json'))
    if proposal['status'] != 'PROPOSED_NOT_AUTHORIZED':
        raise ValueError('proposal_only')
    now = datetime.now(timezone.utc)
    resource = dict(proposal, status='AUTHORIZED', issued_by='cloud-hub-01 / Hermes',
        created_at=now.isoformat(), expires_at=(now+timedelta(hours=4)).isoformat(),
        decision_evidence=ref(args.hermes_decision_evidence.relative_to(ROOT)))
    append_exact(q / 'resource-decision.json', encode(resource))
    inputs = json.loads(read(q / 'binding-inputs.json'))
    scope = {key: resource[key] for key in ('candidate', 'original_qualification', 'event_id', 'targets', 'actions', 'config_before_sha256', 'config_after_sha256', 'rollback_intent')}
    scope.update(engine=inputs['engine'], loader_binding=inputs['loader_binding'],
        resource_decision=ref((q / 'resource-decision.json').relative_to(ROOT)), resource_snapshot=resource)
    refs = [inputs['candidate'], inputs['engine'], inputs['loader_binding'], scope['resource_decision'], resource['decision_evidence']]
    manifest = dict(manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/exact-r14-retirement-20261003-r1',
        builder='OpenAI Codex / Codex Cloud', scope='SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1',
        registry_role='CURRENT_FROZEN_DELIVERY', production_execution=True,
        transport_release=False, economic_allocation=False, resource_reuse=False, new_allocation=False,
        active_root_sha256=inputs['root']['sha256'], candidate_sources={'loader_retirement_r1': inputs['candidate']},
        loader_retirement_r1=scope, files=[dict(item, bytes=len(read(ROOT / item['path']))) for item in refs])
    append_exact(q / 'manifest.json', encode(manifest))
    print(json.dumps(dict(status='HERMES_DECISION_FROZEN_NOT_SIGNATURE', manifest=str(q / 'manifest.json'),
        manifest_sha256=hashlib.sha256(read(q / 'manifest.json')).hexdigest(),
        production_executed=False, registry_consumed=False)))


if __name__ == '__main__':
    main()
