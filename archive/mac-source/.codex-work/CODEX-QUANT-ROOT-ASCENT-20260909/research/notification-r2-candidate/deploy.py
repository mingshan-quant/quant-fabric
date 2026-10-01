"""Source-pinned notification correction; no job invocation or acceptance writes."""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE = MISSION / 'research/notification-r2-candidate'
LIVE = ROOT / '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py'
REL = LIVE.relative_to(ROOT)
BASE = '5d066bbd75de158151e2a95f1edbb05306991f901dc0a7c39aa17812122a924f'
PATCH = 'f995bfc7d38d08c57def00a71529684d3f9766ae7e79653b1a9e2407778a949e'
REGISTRY = '60bb74b00cbb574ef588708782092525a13961ce138512bb25cb2352d35ed0d8'
HELPER = MISSION / 'research/deploy_api_pin_guard.py'
assert hashlib.sha256(HELPER.read_bytes()).hexdigest() == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0, str(HELPER.parent))
from deploy_api_pin_guard import frozen, host_identity, install, metadata, record, require, sha


def target_value(data):
    for node in ast.parse(data).body:
        if isinstance(node, ast.Assign) and any(isinstance(x, ast.Name) and x.id == 'DEFAULT_TARGET' for x in node.targets):
            return ast.literal_eval(node.value)
    raise RuntimeError('missing_native_target')


def offline_probe(data):
    """Run native main with all I/O and registry redirected to isolated fixtures."""
    spec = importlib.util.spec_from_file_location('notification_offline', HERE / 'test_candidate.py')
    tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tests)
    original_source = tests.source
    tests.source = lambda path: data.decode() if path.name == LIVE.name else original_source(path)
    original = not any(isinstance(node, ast.FunctionDef) and node.name == 'send_confirmed' for node in ast.parse(data).body)
    outcomes = {}
    with tempfile.TemporaryDirectory(prefix='.deploy-probe-', dir=HERE) as directory:
        directory = Path(directory)
        quiet = tests.Rig(directory / 'quiet', original=original)
        outcomes['quiet_code'] = quiet.run()
        outcomes['quiet_sends'] = len(quiet.sent)
        outcomes['quiet_ack'] = quiet.refresh()['notified_delivery_identities']
        skipped = tests.Rig(directory / 'skipped', original=original)
        skipped.event()
        skipped.outcome = tests.SimpleNamespace(returncode=0, stdout='{"success":true,"skipped":true}', stderr='')
        outcomes['skipped_code'] = skipped.run()
        outcomes['skipped_notified'] = skipped.refresh()['notified_delivery_identities']
        ok = tests.Rig(directory / 'ok', original=original)
        ok.event()
        outcomes['confirmed_code'] = ok.run()
        outcomes['confirmed_notified'] = ok.refresh()['notified_delivery_identities']
        outcomes['accepted_count'] = ok.refresh()['canonical_accepted_count']
    return outcomes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--test-sha256', required=True)
    parser.add_argument('--harness-sha256', required=True)
    args = parser.parse_args()
    host = host_identity()
    require(sha((HERE / 'test_candidate.py').read_bytes()) == args.harness_sha256, 'harness_pin')
    proof = (HERE / 'test_results.json').read_bytes()
    require(sha(proof) == args.test_sha256 and json.loads(proof)['status'] == 'PASS', 'tests_required')
    require(sha((ROOT / '10_scripts/canonical_delivery_registry.py').read_bytes()) == REGISTRY, 'registry_changed')
    patch = HERE / 'candidate.patch'
    require(sha(patch.read_bytes()) == PATCH, 'patch_changed')
    require(not LIVE.is_symlink(), 'unexpected_target_symlink')
    alias = ROOT / '10_scripts/canonical_delivery_notification_dispatch.py'
    require(alias.is_symlink() and alias.resolve() == LIVE, 'alias_changed')
    old = LIVE.read_bytes()
    require(sha(old) == BASE, 'live_cas')
    with tempfile.TemporaryDirectory(prefix='.stage-', dir=HERE) as temporary:
        stage = Path(temporary)
        target = stage / REL
        target.parent.mkdir(parents=True)
        target.write_bytes(old)
        applied = subprocess.run(['patch', '-t', '-N', '-F', '0', '-p', '1', '-d', str(stage), '-i', str(patch)],
                                 capture_output=True, timeout=10)
        require(applied.returncode == 0 and not list(stage.rglob('*.rej')), 'exact_patch_failed')
        new = target.read_bytes()
        require(target_value(new) == target_value(old), 'recipient_changed')
        compile(new, str(LIVE), 'exec')
        before, after = offline_probe(old), offline_probe(new)
        require(after['quiet_code'] == 0 and after['quiet_sends'] == 0 and not after['quiet_ack'], 'quiet_regression')
        require(after['skipped_code'] == 1 and not after['skipped_notified'], 'false_send_ack')
        require(after['confirmed_code'] == 0 and after['confirmed_notified'] and after['accepted_count'] == 0, 'confirmation_regression')
        if not args.apply:
            print(json.dumps({'status':'PREVIEW', 'before_sha256':BASE, 'after_sha256':sha(new), 'before':before, 'after':after}))
            return
        with (ROOT / '14_ledgers/.canonical_delivery_notification_dispatch.lock').open('a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(sha(LIVE.read_bytes()) == BASE, 'concurrent_change')
            pre = HERE / ('preimage-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
            pre.mkdir(exist_ok=False)
            frozen(pre / LIVE.name, old)
            info = metadata(LIVE)
            record(pre / 'intent.json', {'host':host, 'target':str(LIVE), 'before_sha256':BASE,
                'after_sha256':sha(new), 'metadata':info, 'test_sha256':args.test_sha256, 'patch_sha256':PATCH})
            require(offline_probe((pre / LIVE.name).read_bytes()) == before, 'isolated_restore_failed')
            receipt = {'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909', 'host':host, 'target':str(LIVE),
                'before_sha256':BASE, 'after_sha256':sha(new), 'test_sha256':args.test_sha256,
                'before_behavior':before, 'candidate_behavior':after, 'rollback_behavior':before,
                'preimage':str(pre), 'real_sends':0, 'jobs_invoked':0, 'services_restarted':0,
                'builder_accepted':False, 'registry_code_changed':False,
                'rollback_procedure':'With original dispatch lock, CAS after_sha256; restore preimage using install and intent metadata; repeat isolated behavior probe. Never erase existing receipts.'}
            try:
                install(LIVE, new, info, expected_sha256=BASE)
                require(offline_probe(LIVE.read_bytes()) == after, 'installed_behavior_mismatch')
                receipt.update(status='DEPLOYED_BUILDER_CANDIDATE', timestamp=datetime.now(timezone.utc).isoformat())
                record(pre / 'receipt.json', receipt)
            except BaseException:
                if sha(LIVE.read_bytes()) == sha(new):
                    install(LIVE, old, info, expected_sha256=sha(new))
                receipt['status'] = 'FAILED_ROLLED_BACK'
                receipt['restored'] = offline_probe(LIVE.read_bytes()) == before
                record(pre / 'failure.json', receipt)
                raise
            print(json.dumps({'receipt':str(pre / 'receipt.json'), 'sha256':sha((pre / 'receipt.json').read_bytes()),
                              'status':receipt['status'], 'after_sha256':sha(new)}))


if __name__ == '__main__':
    main()
