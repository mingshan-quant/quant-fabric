"""Summarize observed independent consumption, not self-certification."""
import datetime
import hashlib
import json
from context import B, REMOTE, save, stage_files


def main():
    def load(name):
        return json.loads((B / name).read_bytes())
    identity = load('successor-frozen/identity.json')
    observation = sorted((B / 'operating-observations').glob('*.json'))
    observation = [p for p in observation if not p.name.endswith('.stage.json')][-1]
    live = json.loads(observation.read_bytes())
    rows = [r for r in live['delivery_registry_rows'] if r.get('canonical_accepted') is True]
    assert len(rows) == 1, 'Actual consumer receipt required; do not infer acceptance from exit or ACK'
    row = rows[0]
    assert row['event_type'] == 'CANONICAL_ACCEPTED'
    assert row['manifest_sha256'] == identity['manifest_sha256']
    expected = '6ae0f7c907bd6203014dce9d66d427747c150a368622bfd3a7320975dd499554'
    assert row['acceptance_evidence_sha256'] == expected
    local_receipt = B / 'acceptance-receipt' / row['acceptance_evidence_path'].rsplit('/', 1)[-1]
    assert hashlib.sha256(local_receipt.read_bytes()).hexdigest() == expected
    assert load('independent-review-03/decision.json')['decision'] == 'ACCEPTED_WITH_NOTES'
    cleanup = load('cold-retirement-accounting.json')
    initial = load('initial-p0.json')
    def ref(path):
        p = B / path; raw = p.read_bytes()
        return {'path': REMOTE + '/' + path, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    result = {
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'batch': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
        'recorded_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'fact_cutoff': live['at'],
        'builder': 'OpenAI Codex',
        'acceptance_status': 'HERMES_SCOPED_ACCEPTED_WITH_NOTES_AND_REGISTRY_CONSUMED',
        'acceptance_reference': row,
        'canonical_consumption': ref('canonical-consumption-proof.json'),
        'frozen_target': identity,
        'independent_reviewer': {'runtime': 'retained unchanged Hermes 0.21.2',
            'session': '20260920_022352_3294d7', 'normal_completed_session_recording_followup': True,
            'decision': ref('independent-review-03/decision.json'),
            'append_only_correction': ref('independent-review-03/ir03-correction-01.json'),
            'recording': ref('independent-review-03/ir03-recording-receipt.json'),
            'builder_did_not_sign': True},
        'economic_increment': {'development_negative_results': 2, 'independent_positive': 0,
            'independent_mechanism_count_claimed': 0, 'real_money_results': 0,
            'trial1_trades': 242, 'trial1_net_after_applicable_recorded_costs_usdt': '-55.38112419',
            'trial2_trades': 241, 'trial2_net_after_applicable_recorded_costs_usdt': '-50.98814109',
            'net_change_usdt': '4.39298310', 'notional_hours_ratio': '4.351564405626740854088357273',
            'first_result_to_automatic_successor_admission_seconds': '541.470003',
            'builder_manual_enqueues': 0, 'research_model_calls': 0,
            'grade': 'DEVELOPMENT_EXPOSED_NEGATIVE_NOT_INDEPENDENT_OOS',
            'source': ref('research-input/TWO-RUN-DEVELOPMENT-RESULT.json'),
            'limits': ['Arithmetic reconciliation is not independent historical funding coverage verification.',
                       'Less negative with greater capital-time exposure is not a positive edge.',
                       'The historical parent full-cost figure was not reconciled; no exact comparable net improvement against it is claimed.']},
        'hermes_runtime': '0.21.3 / v2026.9.14 / 345cd2b057a452236de401d3534b8502a7465e8d',
        'runtime_observation': ref(str(observation.relative_to(B))),
        'recovery': {'actual_isolated_preimage_restore': ref('hermes-upgrade/real-restore-drill/result.json'),
            'scope': 'Original supported native state behavior in isolation, not live production database rewind.',
            'previous_runnable_hermes_0_21_2_retained': True,
            'upgrade_interruption_seconds_approx': 208.64},
        'cleanup': {'source': ref('cold-retirement-accounting.json'),
            'two_old_active_trees_absent': True,
            'observed_available_gain_during_removal': cleanup['actual_available_gain_during_removal'],
            'approximate_net_after_cold_archive_and_receipts': cleanup['approximate_net_after_archive_and_receipts'],
            'batch_initial_available': initial['disk']['available'],
            'current_available': live['disk']['available'],
            'batch_available_delta': live['disk']['available'] - initial['disk']['available'],
            'caveat': cleanup['caveat'],
            'current_preimage_and_previous_runnable_baseline_retained': True},
        'knowledge_pre_closeout_proof': ref('google-pre-closeout-proof.json'),
        'current_closeout_publication': 'Await existing natural publisher and separate Google/Mac readbacks; do not infer from previous570.',
        'next_receiver_and_action': 'Hermes existing Mission governance has consumed the two negative development results. Existing research observer preserves PROGRAM_COMPLETE without refilling its spent allocation. Existing wheelb-propose job b284003b808f is scheduled at 2026-09-20T03:00:00+08:00; it can propose but does not itself prove new admission. Any next development requires a justified newly frozen bounded program/allocation under the already approved standing Mission, not another Owner message. No third economic trial is pending in this closed program.',
        'standing_consumer': ref('standing-research-governance-consumer.json'),
        'whole_mission_complete': False,
        'residuals': ['Natural next06:00/06:05 report cycle not yet observed; existing generator/delivery remain consumers.',
            'Long-duration sustained high-value operation not proved by two completed development trials.',
            'No independent positive economic confirmation, OOS or real profit.',
            'No next economic task has been admitted after the bounded two-trial program completed.',
            'Cold report SQL scanning may still time out honestly; state projection size is fixed, not all cold SQL latency.'],
        'authority_preserved': ['Root/pointer hashes unchanged', 'No live or capital activation',
            'No credential expansion', 'No old approval-timeout restart',
            'No removed Mac30m loop or second scheduler', 'Previous PARTIAL and frozen target retained'],
        'owner_action': 'NONE_FOR_THIS_BATCH_HANDOFF; no account/resource/native-permission request remains. Further durable research must use existing governed allocation, not be silently counted as already running.',
    }
    save('operational-closeout.json', result)
    save('operational-closeout-stage.json', stage_files([B / 'operational-closeout.json', B / 'cold-retirement-accounting.json']))
    print(json.dumps({'acceptance_status': result['acceptance_status'],
        'consumer_event': row['event_id'], 'cutoff': live['at'],
        'economic_increment': {'development_negative': 2, 'independent_positive': 0},
        'current_available': live['disk']['available']}, indent=2))


if __name__ == '__main__':
    main()
