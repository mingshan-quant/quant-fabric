"""Cold-archive consumed, immutable journal segments; retain active journals."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import batch_cleanup as b

BASE = Path(__file__).resolve().parent
FOLDER = BASE / 'transactions' / 'consumed-closed-journals'


def command(args, timeout=20):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f'{args[0]} failed with {p.returncode}')
    return p.stdout


def header(path):
    raw = command(['journalctl', '--header', '--file='+str(path)])
    d = dict(line.split(': ', 1) for line in raw.splitlines() if ': ' in line)
    assert d['State'] == 'ARCHIVED', str(path)
    return {'path': str(path), 'sequence_id': d['Sequential Number ID'],
            'tail': int(d['Tail Sequential Number'].split()[0]),
            'header_sha256': hashlib.sha256(raw.encode()).hexdigest()}


def cursor():
    raw = Path('/var/lib/rsyslog/imjournal.state').read_text().strip()
    fields = dict(x.split('=', 1) for x in raw.split(';'))
    return {'sequence_id': fields['s'], 'sequence': int(fields['i'], 16),
            'raw_sha256': hashlib.sha256(raw.encode()).hexdigest()}


def consumed(c, headers):
    for h in headers:
        assert c['sequence_id'] == h['sequence_id'], 'sequence identity mismatch'
        assert c['sequence'] > h['tail'], 'unconsumed journal tail'


def readers(paths):
    found = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name) == os.getpid():
            continue
        try:
            exe = os.readlink(proc/'exe')
            values = [(proc/'maps').read_text(errors='replace')]
            for fd in (proc/'fd').iterdir():
                try:
                    values.append(os.readlink(fd))
                except FileNotFoundError:
                    pass
            hits = [str(p) for p in paths if any(str(p) in v for v in values)]
            if hits:
                found.append({'pid': int(proc.name), 'exe': exe, 'paths': hits})
        except (FileNotFoundError, ProcessLookupError):
            continue
    return found


def execute():
    os.umask(0o077)
    os.nice(10)
    lock = (BASE/'capacity.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert (BASE/'phase-b-result.json').exists(), 'wait for phase B'
    before = b.fs()
    candidates = sorted(Path('/var/log/journal').glob('*/*@*.journal'))
    initial_readers = readers(candidates)
    # Never remove the most recently sealed segment held by journald itself.
    excluded = set()
    for r in initial_readers:
        if r['exe'] == '/usr/lib/systemd/systemd-journald':
            excluded.update(r['paths'])
        else:
            assert r['exe'] == '/usr/sbin/rsyslogd', r
    targets = [p for p in candidates if str(p) not in excluded]
    assert targets and len(targets) <= 30
    hs = [header(p) for p in targets]
    c = cursor()
    consumed(c, hs)
    items, protected = b.inventory(targets)
    assert not protected
    FOLDER.mkdir(parents=True, mode=0o700)
    manifest = {'at': b.now(), 'before': before, 'items': items,
                'headers': hs, 'cursor_before': c, 'readers': initial_readers,
                'retained_journald_segments': sorted(excluded),
                'decision': 'LOSSLESS_COLD_ARCHIVE_OF_ALREADY_CONSUMED_CLOSED_JOURNALS',
                'consumer_proof': 'journal-reader-proof.json'}
    b.put(FOLDER/'pre-delete-manifest.json', manifest)
    archive = FOLDER/'content.tar.gz'
    b.make_archive(archive, items)
    verified = b.verify_archive(archive, items, FOLDER/'restore-drill')
    archive_sha = b.digest(archive)
    b.put(FOLDER/'restore-verification.json', {'at': b.now(),
          'archive_sha256': archive_sha, **verified})
    b.verify_identity(items)
    consumed(cursor(), [header(p) for p in targets])
    for r in readers(targets):
        assert r['exe'] == '/usr/sbin/rsyslogd', r
    before_smoke = b.smoke()
    assert command(['systemctl', 'is-active', 'rsyslog.service']).strip() == 'active'
    assert command(['systemctl', 'is-active', 'systemd-journald.service']).strip() == 'active'
    marker = 'qf-capacity-retained-journal-recovery-'+str(os.getpid())
    stopped_at = b.now()
    started = time.monotonic()
    removal = None
    try:
        command(['systemctl', 'stop', 'rsyslog.service'])
        persisted_cursor = cursor()
        consumed(persisted_cursor, hs)
        b.process_guard(targets)
        # Journald remains live while rsyslog releases read-only historical maps.
        command(['logger', '-t', 'qf-capacity-recovery', '--', marker])
        removal = b.retire(items)
    finally:
        command(['systemctl', 'start', 'rsyslog.service'])
    interruption = round(time.monotonic()-started, 3)
    assert command(['systemctl', 'is-active', 'rsyslog.service']).strip() == 'active'
    found = False
    for _ in range(20):
        with Path('/var/log/messages').open('rb') as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size-512*1024))
            found = marker.encode() in f.read()
        if found:
            break
        time.sleep(1)
    journal = command(['journalctl', '-t', 'qf-capacity-recovery', '-n', '4', '--no-pager', '-o', 'cat'])
    receipt = {'at': b.now(), 'archive': str(archive), 'archive_sha256': archive_sha,
               'archive_allocated_bytes': archive.stat().st_blocks*512,
               'verification': verified, 'before': before, 'after': b.fs(),
               'before_smoke': before_smoke, 'after_smoke': b.smoke(),
               'rsyslog_stop_at': stopped_at, 'rsyslog_transition_seconds': interruption,
               'persisted_cursor_before_retire': persisted_cursor,
               'during_pause_marker_in_journal': marker in journal,
               'during_pause_marker_consumed_by_rsyslog': found,
               'marker': marker, 'removed': removal,
               'active_journal_and_journald_untouched': True}
    b.put(FOLDER/'receipt.json', receipt)
    assert found and marker in journal, 'logging functional recovery not proven'
    b.put(BASE/'phase-c-result.json', receipt)
    print(json.dumps({'at': b.now(), 'after': receipt['after'], 'restored_journals': len(items),
                      'transition_seconds': interruption, 'recovery': found}), flush=True)


if __name__ == '__main__':
    try:
        execute()
    except Exception as e:
        b.put(BASE/('journal-failure-'+str(os.getpid())+'.json'),
              {'at': b.now(), 'type': type(e).__name__, 'error': str(e), 'after': b.fs()})
        raise
