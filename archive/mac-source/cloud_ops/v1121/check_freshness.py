#!/usr/bin/env python3
"""Check L01/L02 evidence freshness and write alerts if stale."""
import datetime
import json
import os
import glob

# ── Current time ──────────────────────────────────────────────
now = datetime.datetime.utcnow()
now_iso = now.strftime('%Y-%m-%dT%H:%M:%SZ')
print(f"[CHECK] Current UTC time: {now_iso}")

# ── Scan inbox for L01 / L02 evidence files ──────────────────
inbox = '/opt/quant-fabric/03_evidence/inbox'

l01_files = sorted(glob.glob(os.path.join(inbox, '*local-01*')), reverse=True)
l02_files = sorted(glob.glob(os.path.join(inbox, '*local-02*')), reverse=True)

print(f"[CHECK] local-01 files found: {len(l01_files)}")
print(f"[CHECK] local-02 files found: {len(l02_files)}")

def parse_evidence_timestamp(filename):
    """Extract datetime from filename prefix YYYY-MM-DDTHH-MM-SS."""
    basename = os.path.basename(filename)
    # Format: 2026-05-23T14-35-56_local-01_...
    ts_part = basename.split('_')[0]  # "2026-05-23T14-35-56"
    ts_normalized = ts_part.replace('-', '-', 2)  # keep first two hyphens for date
    # The format is YYYY-MM-DDTHH-MM-SS  (with hyphens in time)
    # Replace hyphens in time part with colons
    date_part, time_part = ts_normalized.split('T')
    time_part_colon = time_part.replace('-', ':')
    full_ts = f"{date_part}T{time_part_colon}Z"
    return datetime.datetime.strptime(full_ts, '%Y-%m-%dT%H:%M:%SZ')

# Get most recent evidence for each worker
l01_latest = l01_files[0] if l01_files else None
l02_latest = l02_files[0] if l02_files else None

l01_ts = parse_evidence_timestamp(l01_latest) if l01_latest else None
l02_ts = parse_evidence_timestamp(l02_latest) if l02_latest else None

l01_age_hours = None
l02_age_hours = None

if l01_ts:
    l01_age = now - l01_ts
    l01_age_hours = l01_age.total_seconds() / 3600
    print(f"[CHECK] local-01 latest: {l01_latest}")
    print(f"[CHECK] local-01 age: {l01_age_hours:.1f} hours")
else:
    print("[CHECK] local-01: NO EVIDENCE FOUND")

if l02_ts:
    l02_age = now - l02_ts
    l02_age_hours = l02_age.total_seconds() / 3600
    print(f"[CHECK] local-02 latest: {l02_latest}")
    print(f"[CHECK] local-02 age: {l02_age_hours:.1f} hours")
else:
    print("[CHECK] local-02: NO EVIDENCE FOUND")

# ── Determine alert status ───────────────────────────────────
alerts = []
for worker, label, age_h in [
    ('local-01', l01_latest, l01_age_hours),
    ('local-02', l02_latest, l02_age_hours),
]:
    if age_h is None:
        alerts.append({'worker': worker, 'severity': 'critical', 'age_hours': None,
                       'message': f'{worker}: no evidence files found at all'})
    elif age_h > 24:
        alerts.append({'worker': worker, 'severity': 'critical', 'age_hours': round(age_h, 2),
                       'message': f'{worker}: evidence stale {age_h:.1f}h (>24h CRITICAL)'})
    elif age_h > 6:
        alerts.append({'worker': worker, 'severity': 'warning', 'age_hours': round(age_h, 2),
                       'message': f'{worker}: evidence stale {age_h:.1f}h (>6h WARNING)'})

needs_alert = len(alerts) > 0
needs_incident = any(a['severity'] == 'critical' for a in alerts)

print(f"\n[RESULT] Alerts triggered: {len(alerts)}")
print(f"[RESULT] Incident needed: {needs_incident}")

if not needs_alert:
    print("[RESULT] All evidence fresh. No alerts needed.")
    alert_json_path = '/opt/quant-fabric/04_reports/freshness_alert.json'
    alert_doc = {
        'alert_type': 'freshness',
        'timestamp': now_iso,
        'status': 'ok',
        'checks': {
            'local-01': {
                'latest_file': l01_latest,
                'age_hours': round(l01_age_hours, 2) if l01_age_hours is not None else None,
                'status': 'missing' if l01_age_hours is None else 'fresh',
            },
            'local-02': {
                'latest_file': l02_latest,
                'age_hours': round(l02_age_hours, 2) if l02_age_hours is not None else None,
                'status': 'missing' if l02_age_hours is None else 'fresh',
            },
        },
        'alerts': [],
        'aggregate_severity': 'OK',
        'assessment': 'All worker evidence is fresh. No recovery task required.',
    }
    with open(alert_json_path, 'w') as f:
        json.dump(alert_doc, f, indent=2)
    print(f"[WRITE] Wrote {alert_json_path}")
    print("[SILENT]")
else:
    for a in alerts:
        print(f"[ALERT] {a['message']}")

    # ── Write experiment_pool.jsonl alert entry ──────────────
    pool_path = '/opt/quant-fabric/14_ledgers/experiment_pool.jsonl'
    pool_entry = {
        'event': 'freshness_alert',
        'timestamp': now_iso,
        'checks': {
            'local-01': {
                'latest_file': l01_latest,
                'age_hours': round(l01_age_hours, 2) if l01_age_hours is not None else None,
            },
            'local-02': {
                'latest_file': l02_latest,
                'age_hours': round(l02_age_hours, 2) if l02_age_hours is not None else None,
            },
        },
        'alerts': alerts,
        'needs_incident': needs_incident,
    }
    with open(pool_path, 'a') as f:
        f.write(json.dumps(pool_entry) + '\n')
    print(f"[WRITE] Appended alert to {pool_path}")

    # ── Write freshness_alert.json ───────────────────────────
    alert_json_path = '/opt/quant-fabric/04_reports/freshness_alert.json'
    alert_doc = {
        'alert_type': 'freshness',
        'timestamp': now_iso,
        'status': 'alert' if needs_alert else 'ok',
        'checks': {
            'local-01': {
                'latest_file': l01_latest,
                'age_hours': round(l01_age_hours, 2) if l01_age_hours is not None else None,
                'status': 'stale' if (l01_age_hours is not None and l01_age_hours > 6) else ('missing' if l01_age_hours is None else 'fresh'),
            },
            'local-02': {
                'latest_file': l02_latest,
                'age_hours': round(l02_age_hours, 2) if l02_age_hours is not None else None,
                'status': 'stale' if (l02_age_hours is not None and l02_age_hours > 6) else ('missing' if l02_age_hours is None else 'fresh'),
            },
        },
        'alerts': alerts,
    }
    with open(alert_json_path, 'w') as f:
        json.dump(alert_doc, f, indent=2)
    print(f"[WRITE] Wrote {alert_json_path}")

    # ── Write freshness_incident.md if any critical (>24h) ──
    if needs_incident:
        incident_path = '/opt/quant-fabric/04_reports/freshness_incident.md'
        critical_alerts = [a for a in alerts if a['severity'] == 'critical']
        md_lines = [
            f'# Freshness Incident Report',
            f'',
            f'**Generated:** {now_iso}',
            f'**Severity:** CRITICAL — evidence stale > 24 hours',
            f'',
            f'## Affected Workers',
            f'',
        ]
        for a in critical_alerts:
            md_lines.append(f'- **{a["worker"]}**: {a["age_hours"]} hours since last evidence')
        md_lines.extend([
            f'',
            f'## Details',
            f'',
            f'| Worker | Latest Evidence | Age (hours) |',
            f'|--------|----------------|-------------|',
        ])
        for w, label, age_h in [
            ('local-01', l01_latest, l01_age_hours),
            ('local-02', l02_latest, l02_age_hours),
        ]:
            md_lines.append(f'| {w} | {label or "NONE"} | {round(age_h, 1) if age_h is not None else "N/A"} |')
        md_lines.extend([
            f'',
            f'## Action Required',
            f'',
            f'1. Investigate worker connectivity and health',
            f'2. Check worker node status',
            f'3. Restart evidence pipeline if needed',
            f'4. Verify ft-bridge and hermes-agent operation',
        ])
        with open(incident_path, 'w') as f:
            f.write('\n'.join(md_lines) + '\n')
        print(f"[WRITE] Wrote {incident_path}")

print("\n[DONE] Freshness check complete.")
