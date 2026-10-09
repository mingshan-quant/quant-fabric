"""Main's sourced adoption record; not an independent signature or resource grant."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

B = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate')
D = B / 'main-window-20261009'
PY = '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
IDENTITY = 'Main/019e40ff-ce83-7791-9a83-5768cfa08586; integration adoption of scoped independent opinions only'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(name, value):
    with (D / name).open('x') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())


def load_window():
    p = B / 'revisions/window-W3/maintenance_window.py'
    assert sha(p) == 'b8dda0b99d6f06a9db3c58d3ce6e05e3ac1923ed34df508adb2faf1c088f213d'
    spec = importlib.util.spec_from_file_location('window', p)
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    return w


def start():
    w = load_window()
    audit = w.audit()
    w.require_quiet(audit)
    save('DRAINED.actual.json', audit)
    assert not (B / 'production-transaction-R2/journal.json').exists()
    with (D / 'keeper.log').open('xb') as log:
        p = subprocess.Popen([PY, '-B', str(B / 'revisions/window-W3/main_fence_keeper.py'), '--seconds', '1800'],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        save('KEEPER.started.json', {'pid': p.pid, 'started_epoch': time.time(), 'main': IDENTITY})
    time.sleep(2)
    assert p.poll() is None
    assert w.FENCE.read_text().strip() == str(p.pid)
    print(json.dumps({'keeper_pid': p.pid, 'drained': True}))


def adopt():
    w = load_window()
    audit = w.audit()
    w.require_quiet(audit)
    preflight = json.loads((D / 'PREFLIGHT.actual.json').read_text())
    assert set(preflight) == {'candidate', 'baseline'}
    evidence = []
    root = B / 'main-independent-inputs'
    manifest = json.loads((root / 'manifest.json').read_text())
    for row in manifest['files']:
        p = root / row['path']
        assert sha(p) == row['sha256'] and p.stat().st_size == row['bytes']
        evidence.append({'path': str(p), 'sha256': sha(p), 'scope': 'Original scoped opinion; historical W2 HOLD preserved, superseded only by W3 delta'})
    decision = json.loads((root / 'W3_DECISION.json').read_text())
    assert decision['verdict'] == 'QUALIFIED_W3_BOUNDED_WINDOW_CLEANUP_OBSERVER_LAYOUT_DELTA'
    assert not decision['blocking_findings'] and decision['implementation_author'] is False
    for name in ('W3_DECISION.json', 'W3_REVIEW.md'):
        evidence.append({'path': str(root / name), 'sha256': sha(root / name)})
    check = json.loads((D / 'CONSUMERS-S1.actual.json').read_text())
    assert all(x['after'] for x in check['files']) and check['cron_after']
    evidence.append({'path': str(D / 'CONSUMERS-S1.actual.json'), 'sha256': sha(D / 'CONSUMERS-S1.actual.json')})
    for name in ('S1_DECISION.json', 'S1_REVIEW.md'):
        evidence.append({'path': str(root / name), 'sha256': sha(root / name)})
    pid = json.loads((D / 'KEEPER.started.json').read_text())['pid']
    assert w.FENCE.read_text().strip() == str(pid) and Path('/proc', str(pid)).exists()
    assert time.time() - w.FENCE.stat().st_mtime < 60
    review = dict(preflight)
    review.update(independent_review_approved=True, representative_migration_accepted=True,
                  affected_consumers_reviewed=True, recovery_accepted=True,
                  qq_guard_disposition_accepted=True, reviewer=IDENTITY, evidence=evidence,
                  approved_epoch=time.time(), maintenance_pid=pid,
                  limits=['No production-health, paid-governance, Registry or economic acceptance implied',
                          'No rewind over later business writes; use known-generation recovery only'])
    save('MAIN_REVIEW.actual.json', review)
    permit = json.loads((B / 'revisions/window-W3/MAIN_WINDOW.template.json').read_text())
    w.verify_files(permit['consumer_sha256'], permit['consumer_aliases'])
    permit.update(main_identity=IDENTITY, evidence=evidence, expires_epoch=time.time()+1200,
                  review_sha256=sha(D / 'MAIN_REVIEW.actual.json'),
                  named_manual_entrypoints_paused=['google_api.py', 'gws_bridge.py', 'oauth_prepare_google_drive.py',
                    'land_google_client_secret.py', 'cron_registry_purifier.py', 'canonical_delivery_notification_dispatch.py',
                    'qf_knowledge_publication.consumer.tick', 'model_actual_usage_reconciler.py'],
                  consumer_handoff='DUAL_GENERATION_BINDINGS_VERIFIED')
    save('MAIN_WINDOW.actual.json', permit)
    save('ADOPTION.actual.json', {'main': IDENTITY, 'epoch': time.time(), 'independent_signature_created': False,
          'service_drain': audit, 'review_sha256': sha(D / 'MAIN_REVIEW.actual.json'),
          'window_sha256': sha(D / 'MAIN_WINDOW.actual.json')})
    print(json.dumps({'adopted_scope': 'W3/R4/C1/P1 qualified maintenance only', 'keeper_pid': pid,
                      'paid_calls': 0, 'research_grant': False}))


def execute():
    w = load_window()
    w.require_quiet(w.audit())
    assert not (B / 'production-transaction-R2/journal.json').exists()
    assert not (D / 'WINDOW.started.json').exists()
    env = dict(os.environ)
    for key in ('HERMES_RUNTIME_DIR', 'HERMES_INSTALL_ROOT', 'PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
        env.pop(key, None)
    with (D / 'WINDOW.log').open('xb') as log:
        p = subprocess.Popen([PY, '-B', str(B / 'revisions/window-W3/maintenance_window.py'),
             'snapshot-cutover', '--seconds', '600', '--execute',
             '--review', str(D / 'MAIN_REVIEW.actual.json'), '--window', str(D / 'MAIN_WINDOW.actual.json')],
             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=env)
        save('WINDOW.started.json', {'pid': p.pid, 'started_epoch': time.time(), 'main': IDENTITY,
                                   'code_sha256': sha(B / 'revisions/window-W3/maintenance_window.py'),
                                   'maximum_phase_seconds': 600, 'success_claimed': False})
    print(json.dumps({'window_pid': p.pid, 'status': 'STARTED_NOT_COMPLETED'}))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['start', 'adopt', 'execute'])
    a = p.parse_args()
    assert os.geteuid() == 0 and Path(__file__).resolve().parent == D
    {'start': start, 'adopt': adopt, 'execute': execute}[a.action]()
