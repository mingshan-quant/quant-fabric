#!/usr/bin/env python3
"""Classify captured notification evidence without executing scheduler or authority."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
JOB = 'd786d873fc34'
SOURCE_PIN = '5d066bbd75de158151e2a95f1edbb05306991f901dc0a7c39aa17812122a924f'
NATIVE_PINS = {
    'scheduler.py': '58f3ee95e068214fbc5f6f37c01eb10717009a7c00f552a75475ff42d5031692',
    'scheduler_script.py': 'd423f0db67d83aa1ac82419913e1a316eaea300deda8a53ec0012810f3761950',
    '_parser.py': '8f6573f8bc211208ae884e9ca21987240abd28bc3312c7189f323286dfc29a21',
}


def verify_sources():
    for name, expected in NATIVE_PINS.items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError('NATIVE_SOURCE_REBASE_REQUIRED')


def diagnose(failure, context):
    if not all(doc.get('host_identity_verified') and doc.get('hub_writes') == 0
               for doc in (failure, context)):
        raise ValueError('READ_ONLY_IDENTITY_EVIDENCE_REQUIRED')
    job = failure['job']
    if (job.get('id') != JOB or job.get('name') != 'codex-window-and-delivery-observer'
            or job.get('no_agent') is not True):
        raise ValueError('JOB_CONTRACT_CHANGED')
    if failure['notification_source']['sha256'] != SOURCE_PIN:
        raise ValueError('NOTIFICATION_SOURCE_REBASE_REQUIRED')
    if failure['scheduler']['sha256'] != NATIVE_PINS['scheduler.py']:
        raise ValueError('NATIVE_SOURCE_REBASE_REQUIRED')
    if (context['criteria']['sha256'] != '4a52042c9e874e595f5b5ee678aa5c1867c9723d3a44b435452f744c84f62956'
            or context['criteria']['contract']['delivery_scope'] != 'V9-R2 COMPATIBILITY REPAIR ONLY'):
        raise ValueError('CRITERIA_SCOPE_REBASE_REQUIRED')
    pattern = re.compile(
        r"Job '" + JOB + r"': Restart-safe cron worker dispatch failed: "
        r'cron external worker exited before ownership acknowledgement \(exit (\d+)\)')
    events = []
    for row in context['journal']['messages']:
        found = pattern.search(row['message'])
        if found:
            events.append({'time_us': row['time_us'], 'exit_code': int(found.group(1))})
    if not events:
        raise ValueError('PRE_ACK_FAILURE_NOT_EVIDENCED')
    completed = [r for r in failure['execution_history'] if r['status'] == 'completed']
    last_run = datetime.fromisoformat(job['last_run_at']).timestamp()
    newest_failure = max(int(row['time_us']) for row in events) / 1_000_000
    correlated_completion = any(
        abs(datetime.fromisoformat(row['finished_at']).timestamp() - last_run) < 2
        for row in completed)
    recovered = bool(job.get('last_status') == 'ok' and job.get('failure_streak') == 0
                     and correlated_completion and last_run > newest_failure)
    return {
        'schema_version': 'notification_diagnosis_v1',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'role': 'BUILDER_NOT_ACCEPTOR',
        'failure_stage': 'NATIVE_EXTERNAL_WORKER_BEFORE_OWNERSHIP_ACK',
        'matching_failures': events,
        'notification_source_sha256': SOURCE_PIN,
        'notification_body_failure_evidenced': False,
        'inner_cause': 'NOT_RECOVERABLE_FROM_CAPTURED_LOGS_CHILD_STDIO_DEVNULL',
        'natural_recovery_observed': recovered,
        'latest_observed_run': job.get('last_run_at'),
        'latest_notification_report': failure.get('latest_notification_report'),
        'recovery_causally_attributed_to_our_repair': False,
        'pending_delivery_transport_success_proven': False,
        'notification_production_patch_recommended_for_this_failure': False,
        'current_criteria_scope': context['criteria']['contract']['delivery_scope'],
        'generic_s1_canonical_acceptance_eligible_under_current_criteria': False,
        'hub_writes': 0, 'scheduler_invocations': 0, 'signer_invocations': 0,
        'observation_times': [failure['checked_at'], context['checked_at']],
    }


def main():
    verify_sources()
    failure = json.loads((HERE / 'failure_snapshot.json').read_text())
    context = json.loads((HERE / 'context_snapshot.json').read_text())
    result = diagnose(failure, context)
    (HERE / 'diagnosis.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
