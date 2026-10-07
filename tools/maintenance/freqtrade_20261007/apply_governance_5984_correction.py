"""Exact accepted-5984 projection repair only. Inert unless --apply is explicit."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import argparse
import fcntl
import hashlib
import inspect
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import types
import uuid

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007'
MAIN = ROOT / '06_services/cloud-hub-api/main.py'
KERNEL = ROOT / '10_scripts/v8_canonical_kernel.py'
BOOT = ROOT / '10_scripts/research_consumer_bootstrap.py'
OWNER = BASE / 'api-guard-binding-r3/consumer_owner_scope.json'
TASK_CLAIM_LOCK = ROOT / '14_ledgers/task_claim.lock'
API_SHA = '41702f5c628ea7e0a83c9a26ed2d0662a454952c99b7e59959c96028e4ff7a94'
KERNEL_SHA = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
HELPER_SHA = '6eab5e831e7fc3fbcdd34424cdffabf885b5565bf717e984dc5bd773f17310ae'
ORIGINALS_SHA = 'f693605959cdc564470cf5a62500e30e75c3bbac0a58cd9a8b06b9b47b4f8238'
OWNER_SHA = 'e52f802b83a40fc79d4a254ef6ae79405d1cc5d3214c2370bc1773da2135580e'
BOOT_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
REVIEWER_THREAD = '01a11563-6f50-7451-8616-fcbd7a270391'


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def read(path, limit=262144):
    path = Path(path)
    need(path.is_absolute() and path.resolve() == path, 'physical_path_required')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= limit, 'bounded_regular_file_required')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        need(len(raw) <= limit, 'read_bound')
        return raw
    finally:
        os.close(fd)


def checked(path, pin):
    raw = read(path)
    need(sha(raw) == pin, 'source_hash_mismatch')
    return raw


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def preserve(path, value):
    need(path.resolve() == path, 'receipt_path_not_physical')
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(canonical(value) + b'\n')
        stream.flush()
        os.fsync(stream.fileno())
    sync_dir(path.parent)


@contextmanager
def claim_lock(path):
    need(path.resolve() == path, 'claim_lock_not_physical')
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'claim_lock_not_regular')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        need(path.stat().st_ino == st.st_ino, 'claim_lock_replaced')
        yield
    finally:
        os.close(fd)


def load_checked(path, pin, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(checked(path, pin), str(path), 'exec', dont_inherit=True), module.__dict__)
    return module


def deployed_api():
    """No API import or endpoint call: checked source and BOTH loaded launch bindings."""
    checked(MAIN, API_SHA)
    checked(BOOT, BOOT_SHA)
    owner = json.loads(checked(OWNER, OWNER_SHA))
    need(owner['entrypoints'][str(MAIN)] == owner['import_modules']['main']['sha256'] == API_SHA,
         'owner_main_binding')
    identities = {}
    for unit in ('cloud-hub-api.service', 'cloud-hub-api-tls.service'):
        result = subprocess.run(['systemctl', 'show', unit, '--no-pager', '--property=MainPID',
                                 '--property=ActiveState', '--property=SubState'],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False)
        need(result.returncode == 0 and len(result.stdout) < 8192, 'api_unit_unavailable')
        props = dict(line.split('=', 1) for line in result.stdout.decode().splitlines() if '=' in line)
        pid = props.get('MainPID', '')
        need(pid.isdigit() and int(pid) > 0 and props.get('ActiveState') == 'active'
             and props.get('SubState') == 'running', 'api_not_running')
        argv = read(Path('/proc') / pid / 'cmdline', 16384).rstrip(b'\0').split(b'\0')
        def option(name):
            key = name.encode()
            need(argv.count(key) == 1 and argv.index(key) + 1 < len(argv), 'api_argument_missing_or_duplicate')
            return argv[argv.index(key) + 1].decode()
        need(str(BOOT).encode() in argv and option('--owner-scope') == str(OWNER)
             and option('--owner-scope-sha256') == OWNER_SHA, 'api_loaded_old_owner')
        entry = MAIN if unit == 'cloud-hub-api.service' else ROOT / '06_services/cloud-hub-api/venv/bin/uvicorn'
        need(option('--entry') == str(entry), 'api_entry_mismatch')
        identities[unit] = {'pid': int(pid), 'owner_sha256': OWNER_SHA, 'api_sha256': API_SHA}
    return identities


def freeze_review(raw, expected_sha, wrapper_sha):
    need(sha(raw) == expected_sha, 'review_hash_mismatch')
    review = json.loads(raw)
    expected = {'schema': 'qf_governance_5984_correction_writer_review_v1', 'verdict': 'PASS',
                'independent': True, 'wrapper_sha256': wrapper_sha,
                'reviewer_thread_id': REVIEWER_THREAD,
                'helper_sha256': HELPER_SHA, 'kernel_sha256': KERNEL_SHA,
                'canonical_originals_sha256': ORIGINALS_SHA, 'required_deployed_api_sha256': API_SHA,
                'scope': 'restore_previously_accepted_5984_terminal_projection_only'}
    need(all(review.get(k) == v for k, v in expected.items()), 'independent_review_binding_mismatch')
    need(isinstance(review.get('reviewer'), str) and review['reviewer'].strip(), 'reviewer_identity_required')
    return review


def stable_intent(directory, helper, originals, review_sha, wrapper_sha, corrected_at):
    accepted = originals['5984']['raw_utf8'].encode('utf-8')
    current = originals['5987']['raw_utf8'].encode('utf-8')
    helper.originals(accepted, current)
    path = directory / 'intent.json'
    stored = json.loads(read(path)) if path.exists() else None
    stamp = stored['corrected_at'] if stored else corrected_at
    prepared = helper.prepare(accepted, current, corrected_at=stamp)
    intent = {'schema': 'governance_5984_correction_intent_v1', 'command_id': helper.COMMAND_ID,
              'corrected_at': stamp, 'prepared_sha256': sha(canonical(prepared)),
              'wrapper_sha256': wrapper_sha, 'review_sha256': review_sha,
              'helper_sha256': HELPER_SHA, 'kernel_sha256': KERNEL_SHA,
              'canonical_originals_sha256': ORIGINALS_SHA, 'api_sha256': API_SHA}
    if stored is None:
        preserve(path, intent)
    else:
        need(stored == intent, 'persistent_intent_conflict')
    return prepared


class PendingCorrection(ValueError):
    def __init__(self, receipt):
        super().__init__('accepted_correction_pending_projection_manual_resolution_required')
        self.receipt = receipt


def existing_correction(kernel, prepared, root):
    """Read only under the caller's claim lock; never replay pending projections."""
    dbpath = root / '14_ledgers/v8_canonical_core.sqlite3'
    need(dbpath.resolve() == dbpath and dbpath.is_file(), 'canonical_database_required')
    with closing(sqlite3.connect(dbpath.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        command = db.execute('SELECT * FROM commands WHERE command_id=?',
                             (prepared['command_id'],)).fetchone()
        if command is None:
            return None
        document = kernel._command_document(
            prepared['command_type'], [(Path(prepared['ledger_path']), prepared['record'])],
            prepared['metadata'])
        raw = canonical(document)
        need(command['command_type'] == prepared['command_type']
             and command['payload_json'].encode() == raw
             and command['payload_sha256'] == sha(raw), 'stored_command_mismatch')
        commit = db.execute('SELECT * FROM commits WHERE command_id=?',
                            (prepared['command_id'],)).fetchone()
        need(commit is not None, 'stored_commit_missing')
        rows = db.execute('SELECT * FROM outbox WHERE commit_seq=? ORDER BY ordinal LIMIT 2',
                          (commit['commit_seq'],)).fetchall()
        need(len(rows) == 1, 'stored_projection_count_mismatch')
        row = rows[0]
        projected = json.loads(row['payload_json'])
        epoch = projected.get('_v8_writer_epoch')
        need(isinstance(epoch, str) and bool(epoch), 'stored_epoch_missing')
        record_sha = sha(canonical(prepared['record']))
        expected = dict(prepared['record'], _v8_command_id=prepared['command_id'],
                        _v8_commit_seq=commit['commit_seq'],
                        _v8_commit_sha256=commit['commit_sha256'], _v8_projection_ordinal=0,
                        _v8_payload_sha256=record_sha, _v8_writer_epoch=epoch)
        need(commit['commit_sha256'] == sha(canonical({
            'command_id': prepared['command_id'], 'payload_sha256': sha(raw), 'writer_epoch': epoch}))
             and row['outbox_id'] == str(commit['commit_seq']) + ':0' and row['ordinal'] == 0
             and row['ledger_path'] == prepared['ledger_path']
             and row['payload_sha256'] == record_sha
             and row['payload_json'].encode() == canonical(expected), 'stored_projection_mismatch')
        receipt = {'command_id': prepared['command_id'], 'commit_seq': commit['commit_seq'],
                   'commit_sha256': commit['commit_sha256'], 'idempotent': True}
        if row['projected_at'] is None or command['status'] != 'projected' or not command['projected_at']:
            # Even a still-current pending correction is not automatically projected.
            # A claim may have advanced since acceptance; retain it for scoped recovery.
            raise PendingCorrection(receipt)
        return dict(receipt, projection={'projected': 0, 'recovered': 0, 'errors': []},
                    replay_state='ALREADY_PROJECTED_NOOP')


def submit_exact(kernel, helper, prepared, root):
    need(prepared['command_id'] == helper.COMMAND_ID and prepared['ledger_path'] == helper.LEDGER,
         'fixed_correction_required')
    existing = existing_correction(kernel, prepared, root)
    if existing is not None:
        return existing
    # Actual pinned kernel uses precommit_check, not pre_commit.
    args = (prepared['command_id'], prepared['command_type'], [(Path(helper.LEDGER), prepared['record'])])
    kwargs = {'root': root, 'metadata': prepared['metadata'], 'precommit_check': helper.guard_precommit}
    inspect.signature(kernel.submit_command).bind(*args, **kwargs)
    return kernel.submit_command(*args, **kwargs)


def apply_once(base, review_path, review_sha):
    directory = base / 'governance-5984-correction-writer'
    need(directory.resolve() == directory, 'receipt_directory_not_physical')
    directory.mkdir(mode=0o700, exist_ok=True)
    sync_dir(directory.parent)
    attempt = uuid.uuid4().hex
    wrapper_sha = sha(read(Path(__file__).resolve()))
    outcome = {'status': 'FAILED_OR_OUTCOME_UNCERTAIN', 'wrapper_sha256': wrapper_sha,
               'new_execution': False, 'new_result_acceptance': False}
    preserve(directory / (attempt + '.intent.json'), {**outcome, 'requested_at': datetime.now(timezone.utc).isoformat(),
                                                    'review_sha256': review_sha, 'required_api_sha256': API_SHA})
    try:
        need(review_path.parent == base, 'review_must_be_in_evidence_directory')
        freeze_review(read(review_path), review_sha, wrapper_sha)
        helper = load_checked(base / 'prepare_governance_5984_correction.py', HELPER_SHA, 'governance_correction_pure')
        originals = json.loads(checked(base / 'governance-5984-5985-5987-canonical-projections.json', ORIGINALS_SHA))
        kernel = load_checked(KERNEL, KERNEL_SHA, 'governance_correction_canonical_kernel')
        with claim_lock(TASK_CLAIM_LOCK):
            outcome['deployed_api'] = deployed_api()
            prepared = stable_intent(directory, helper, originals, review_sha, wrapper_sha,
                                     datetime.now(timezone.utc).isoformat())
            # Completed replays never enter kernel projection; pending ones fail closed.
            receipt = submit_exact(kernel, helper, prepared, ROOT)
            outcome.update(status='CANONICAL_CORRECTION_SUBMITTED', command_id=prepared['command_id'],
                           commit_seq=receipt['commit_seq'], commit_sha256=receipt['commit_sha256'],
                           idempotent=receipt['idempotent'], projection=receipt['projection'])
            if 'replay_state' in receipt:
                outcome['replay_state'] = receipt['replay_state']
    except PendingCorrection as exc:
        outcome.update(exc.receipt, status='ACCEPTED_PENDING_PROJECTION_PRESERVED',
                       automatic_projection_refused=True, unresolved_projection=True,
                       error_type=type(exc).__name__)
        raise
    except BaseException as exc:
        outcome['error_type'] = type(exc).__name__
        raise
    finally:
        outcome['finished_at'] = datetime.now(timezone.utc).isoformat()
        preserve(directory / (attempt + '.result.json'), outcome)
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--review-sha256', required=True)
    args = parser.parse_args()
    need(args.apply, 'explicit_apply_required')
    need(sys.platform == 'linux' and os.geteuid() == 0 and Path(__file__).resolve().parent == BASE,
         'exact_hub_location_required')
    outcome = apply_once(BASE, args.review, args.review_sha256)
    print(json.dumps({k: outcome[k] for k in ('status', 'command_id', 'commit_seq', 'commit_sha256', 'idempotent')}))


if __name__ == '__main__':
    main()
