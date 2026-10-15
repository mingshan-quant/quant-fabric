"""Main-only staged-tool replacement; never a Gateway cutover or DB operation."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import stat

OLD = {
    'control_support.py': 'ac6226cf458674260cb3a508f322a768e708dd3c89918b1e61a2af610cc36855',
    'cgroup_v1.py': 'a368a9259ef7f92381fd2722e047bc79f7d5c56c4d04f8b371b86292dfb063fd',
    'SOURCE_PINS.json': '47abb406b5be834e7ea2e8ea61e68fec653d5425d12f131ed52b23101eb84fe7',
    'RUNTIME_PINS.json': 'c8996a3a9f7e8ddd24abbe5d9d16d747bef1437f9a29daa6d6b97da181f1f0e9',
    'DELIVERY_FREEZE.json': 'fc7d37e908bbc46c0acc7394a9050ca2b5694e7c5dbf3b8f6d5d9729a7ddb159',
}
PREFIX = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
TARGET = Path(PREFIX + '/r10-r2-business-continuation-20261010/continuation-20261015/mandate-1qsr-actual-continuation-r1/hermes0221-upgrade-r1/cutover-definition-r1')
WRITER = Path(PREFIX + '/factory-governance-sop219-20261009/hermes-upgrade-candidate/production-transaction-R2/transaction.lock')

def need(ok, why):
    if not ok: raise ValueError(why)

def digest(raw): return hashlib.sha256(raw).hexdigest()

def read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and not s.st_mode & 0o022 and s.st_size <= 131072, 'small_regular_private_file_required')
        raw = os.read(fd, 131073)
        need(len(raw) == s.st_size and os.fstat(fd) == s, 'file_changed_during_read')
        return raw
    finally: os.close(fd)

def write_new(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def update(target, payload, expected_freeze, before_replace=None):
    """Caller holds the original cooperative writer lock and suspends tool invocations."""
    raw = {n: read(payload / n) for n in OLD}
    need(digest(raw['DELIVERY_FREEZE.json']) == expected_freeze, 'new_freeze_hash_mismatch')
    freeze = json.loads(raw['DELIVERY_FREEZE.json'])
    for n in OLD:
        if n == 'DELIVERY_FREEZE.json': continue
        need(freeze['files'][n] == dict(bytes=len(raw[n]), sha256=digest(raw[n])), 'new_payload_pin_mismatch:' + n)
    hashes = {n: digest(v) for n, v in raw.items()}
    archive = target / 'f3-preimage'
    intent = target / 'f3-staged-update.intent.json'
    receipt = target / 'f3-staged-update.result.json'
    planned = dict(old_sha256=OLD, new_sha256=hashes, scope='STAGED_TOOLS_ONLY_NO_GATEWAY_OR_DB')
    if intent.exists():
        need(json.loads(read(intent)) == planned, 'different_update_intent_preserved')
        need(all(digest(read(archive / n)) == h for n, h in OLD.items()), 'preserved_preimage_mismatch')
    else:
        need(all(digest(read(target / n)) == h for n, h in OLD.items()), 'original_five_hash_CAS_required')
        archive.mkdir(mode=0o700, exist_ok=True)
        need(not archive.is_symlink(), 'archive_alias_refused')
        for n, h in OLD.items():
            original = read(target / n)
            need(digest(original) == h, 'original_changed_before_capture:' + n)
            if (archive / n).exists(): need(read(archive / n) == original, 'existing_preimage_preserved:' + n)
            else: write_new(archive / n, original)
        write_new(intent, json.dumps(planned, sort_keys=True).encode())
    # Mixed OLD/NEW is accepted only with this exact durable intent and all five originals.
    for n in OLD:
        need(digest(read(target / n)) in (OLD[n], hashes[n]), 'staged_file_drift:' + n)
    for n in ('control_support.py', 'RUNTIME_PINS.json', 'DELIVERY_FREEZE.json'):
        path = target / n
        current = digest(read(path))
        if current == hashes[n]: continue
        need(current == OLD[n], 'old_file_CAS_required:' + n)
        temporary = target / ('.f3-update-' + n)
        if temporary.exists(): need(read(temporary) == raw[n], 'different_temporary_preserved')
        else: write_new(temporary, raw[n])
        if before_replace: before_replace(n)
        need(digest(read(path)) == OLD[n], 'old_file_changed_before_replace:' + n)
        os.replace(temporary, path)
        directory = os.open(target, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
        need(digest(read(path)) == hashes[n], 'new_postimage_mismatch:' + n)
    need(all(digest(read(target / n)) == h for n, h in hashes.items()), 'new_five_hash_mismatch')
    result = dict(planned, originals_preserved=True, Gateway_control_executed=False, DB_opened=False)
    if receipt.exists(): need(json.loads(read(receipt)) == result, 'different_result_preserved')
    else: write_new(receipt, json.dumps(result, sort_keys=True).encode())
    return result

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--payload', type=Path, required=True)
    p.add_argument('--expected-freeze', required=True)
    p.add_argument('--main-quiescent-staged-tools', action='store_true')
    a = p.parse_args()
    need(a.main_quiescent_staged_tools and os.geteuid() == 0, 'Main_quiescent_staged_tools_ack_required')
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('20s_bound')))
    signal.alarm(20)
    lock = os.open(WRITER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        need(stat.S_ISREG(os.fstat(lock).st_mode), 'original_writer_lock_required')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),
                              result=update(TARGET, a.payload, a.expected_freeze))))
    finally: os.close(lock)

if __name__ == '__main__': main()
