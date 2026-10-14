"""Narrow forward binding of the accepted API transaction, without new grants."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/governance-receiving-20261009-r1/r10-r2-20261010/api-finite-effect-20261014'
ORIGINAL_SHA = 'bf993b6da5014dbf122341180b599823b2ffe31fec4f07f854f5315f86c4b594'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def configure(directory):
    raw = (directory / 'original_transaction.py').read_bytes()
    if sha(raw) != ORIGINAL_SHA:
        raise ValueError('original_transaction_identity')
    original = types.ModuleType('accepted_api_transaction')
    original.__file__ = str(directory / 'original_transaction.py')
    sys.modules[original.__name__] = original
    exec(compile(raw, original.__file__, 'exec', dont_inherit=True), original.__dict__)
    receipt = json.loads((directory / 'RUN_CANDIDATE_RECEIPT.json').read_bytes())
    old_api_owner = json.loads((directory / 'preimages/consumer_owner_scope.json').read_bytes())
    owners = receipt['owners']
    new_api_owner = json.loads((directory / owners['API_and_daemon_next']['local']).read_bytes())
    mapping = {
        'run.sh': ROOT / '06_services/cloud-hub-api/run.sh',
        'run-tls.sh': ROOT / '06_services/cloud-hub-api/run-tls.sh',
        'observer.cron': Path('/etc/cron.d/quant-fabric-research-observer'),
        'daemon-next.conf': Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'),
    }
    original.BASE = directory
    original.OLD_OWNER = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/api-inventory-b24b1729a4c3ad818827202929281d5c75bb2be26ea76d2d4e23f1742f969858/consumer_owner_scope.json'
    original.OLD_OWNER_SHA = owners['API_and_daemon_next']['preimage_sha256']
    original.NEW_OWNER = Path(owners['API_and_daemon_next']['path'])
    original.NEW_OWNER_SHA = owners['API_and_daemon_next']['sha256']
    original.OLD_MAIN_SHA = receipt['old_main_sha256']
    original.NEW_MAIN_SHA = receipt['new_main_sha256']
    original.LAUNCHERS = tuple((mapping[r['name']], r['name'], r['before_sha256'], r['after_sha256']) for r in receipt['launchers'])
    old_profile = json.loads((directory / 'preimages/profile.json').read_bytes())
    new_profile = json.loads((directory / 'run/profile.json').read_bytes())

    def api_binding(index, new):
        profile = new_profile if new else old_profile
        d = ROOT / profile['source_directory']
        owner = owners['API_and_daemon_next']
        original_owner = str(original.OLD_OWNER)
        tls = index == 1
        use_uvicorn = new or tls
        entry = str(ROOT / '06_services/cloud-hub-api/venv/bin/uvicorn') if use_uvicorn else str(original.MAIN)
        pin = '27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2' if use_uvicorn else original.OLD_MAIN_SHA
        args = ['main:app', '--host', '127.0.0.1', '--port', '18443' if tls else '18081'] if use_uvicorn else []
        if tls:
            args.extend(['--ssl-keyfile', str(ROOT / '09_configs/cloud-hub-api/tls/server.key'),
                         '--ssl-certfile', str(ROOT / '09_configs/cloud-hub-api/tls/server.pem')])
        if use_uvicorn:
            args.extend(['--no-server-header', '--log-level', 'info'])
        return {'--root': str(ROOT), '--profile': str(d.parent / 'profile.json'),
                '--profile-sha256': receipt['profile_sha256'] if new else sha((directory / 'preimages/profile.json').read_bytes()),
                '--owner-scope': owner['path'] if new else original_owner,
                '--owner-scope-sha256': owner['sha256'] if new else owner['preimage_sha256'],
                '--entry': entry, '--entry-sha256': pin, 'tail': args}

    original.api_binding = api_binding

    class Host(original.Host):
        def proc_binding(self, unit):
            if unit['Id'] == original.DAEMON:
                return super().proc_binding(unit)
            original.require(unit['Id'] in original.APIS, 'api_process_allowlist')
            pid = int(unit.get('MainPID', '0'))
            original.require(pid > 0, 'api_missing_pid')
            argv = original.read(Path('/proc') / str(pid) / 'cmdline', 16384).rstrip(b'\0').decode().split('\0')
            profile_path = argv[argv.index('--profile') + 1] if '--profile' in argv else ''
            expected_boot = str(Path(profile_path).parent / 'runtime/research_run_bootstrap.py')
            original.require(expected_boot in argv, 'api_bootstrap_identity')
            keys = ('--root', '--profile', '--profile-sha256', '--owner-scope', '--owner-scope-sha256', '--entry', '--entry-sha256')
            original.require(all(argv.count(k) == 1 and argv.index(k) + 1 < len(argv) for k in keys), 'api_binding_arguments')
            result = {k: argv[argv.index(k) + 1] for k in keys}
            result['tail'] = argv[argv.index('--') + 1:] if '--' in argv else []
            return result

    class Transaction(original.Transaction):
        def preflight(self):
            super().preflight()
            # Leave the measured 64-second heartbeat cycle available for the
            # cold API start; the original 90-second freshness gate stays intact.
            deadline = self.clock() + 75
            previous = None
            while self.clock() <= deadline:
                observed = self.host.workers()
                original.require(self.clock() <= deadline, 'fresh_heartbeat_cut_unavailable_no_stop')
                age = self.wall() - original.timestamp(observed['timestamp'])
                if observed['timestamp'] != previous:
                    self.journal.event('heartbeat_cut_candidate', timestamp=observed['timestamp'], age_seconds=age)
                    previous = observed['timestamp']
                if 0 <= age <= 4:
                    self.initial_heartbeat = observed
                    self.journal.event('heartbeat_cut_ready_observation', timestamp=observed['timestamp'], age_seconds=age,
                                       original_freshness_seconds=90, new_tasks_dispatched=False)
                    original.require(self.clock() <= deadline and
                                     0 <= self.wall() - original.timestamp(observed['timestamp']) <= 4,
                                     'fresh_heartbeat_cut_unavailable_no_stop')
                    return
                self.sleep(2)
            raise original.Refuse('fresh_heartbeat_cut_unavailable_no_stop')

        def closure(self, owner, main_sha):
            super().closure(owner, main_sha)
            new = main_sha == original.NEW_MAIN_SHA
            profile = new_profile if new else old_profile
            profile_path = ROOT / profile['source_directory']
            profile_pin = receipt['profile_sha256'] if new else sha((directory / 'preimages/profile.json').read_bytes())
            live_profile = json.loads(original.checked(profile_path.parent / 'profile.json', profile_pin))
            original.require(live_profile == profile, 'RUN_profile_changed')
            pins = {n: p for group in profile['profiles'].values() for n, p in group.items()}
            original.require(all(1 <= len(v) <= 32 for v in profile['profiles'].values()), 'RUN_role_bound')
            total = sum(len(original.checked(profile_path / n, p)) for n, p in pins.items())
            original.require(total <= 4194304, 'RUN_total_bound')
            observer = owners['observer']
            old_observer = json.loads((directory / 'preimages/observer_owner_scope.json').read_bytes())
            live_owner = json.loads(original.checked(Path(observer['path']), observer['sha256'])) if new else old_observer
            for name, pin in live_owner['entrypoints'].items():
                original.checked(Path(name), pin)
            for binding in live_owner['import_modules'].values():
                original.checked(Path(binding['path']), binding['sha256'])

    payloads = {original.MAIN: original.checked(directory / 'main.py', original.NEW_MAIN_SHA)}
    payloads.update({mapping[r['name']]: original.checked(directory / 'launchers' / r['name'], r['after_sha256']) for r in receipt['launchers']})
    return original, Host, Transaction, old_api_owner, new_api_owner, payloads, receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--review-sha256', required=True)
    parser.add_argument('--attempt', choices=('attempt-002',), required=True)
    args = parser.parse_args()
    if sys.platform != 'linux' or os.geteuid() != 0 or Path(__file__).absolute().parent != BASE:
        raise ValueError('exact_hub_location_required')
    original, Host, Transaction, old, new, payloads, receipt = configure(BASE)
    review = json.loads(original.checked(args.review, args.review_sha256))
    original.require(review.get('verdict') == 'LIMITED_API_PRODUCER_TRANSACTION_GO' and review.get('blocking_findings') == [], 'independent_qualification_required')
    expected = {'deployer_sha256': sha(Path(__file__).read_bytes()), 'candidate_main_sha256': receipt['new_main_sha256'],
                'candidate_profile_sha256': receipt['profile_sha256'], 'candidate_receipt_sha256': sha((BASE / 'RUN_CANDIDATE_RECEIPT.json').read_bytes()),
                'original_transaction_sha256': ORIGINAL_SHA}
    original.require(review.get('bindings') == expected and review.get('reviewer_participated_in_implementation') is False,
                     'exact_independent_binding_required')
    journal = original.Journal(BASE / args.attempt)
    host = Host(journal)
    status = Transaction(host, journal, old, new, payloads).run()
    print(json.dumps({'status': status, 'journal': str(journal.directory), 'formal_Hermes_acceptance': False}))
    return 0 if status == 'API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART' else 2


if __name__ == '__main__':
    raise SystemExit(main())
