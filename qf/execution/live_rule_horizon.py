"""Read the signed-rule expiry horizon of the current Hub writer."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
from zoneinfo import ZoneInfo

from executor.account_gate_v1 import encoded, sha, stamp, utc
from executor.account_native_client import check_entry_control, net_activation_enabled, read_fixed, read_fixed_bytes
from executor.daily_probe_ctl import Blocked


def _horizon(revision, now):
    members = {}
    future = 0
    for rule in revision['rules']:
        package = rule['package_sha256']
        start, end = utc(rule['source_at']), utc(rule['expires_at'])
        if not sha(package) or package in members or end <= start:
            raise ValueError('RULE_MEMBER_BINDING')
        exit_only = rule.get('exit_only_carry') is True
        future += int(not exit_only and now < start)
        members[package] = (start, end, exit_only)

    active = [(start, end) for start, end, exit_only in members.values()
              if not exit_only and start <= now < end]
    if not active:
        return dict(status='NO_ACTIVE_RULES', active_rule_count=0, future_rule_count=future,
                    first_entry_expiry_at=None, all_active_rules_expire_by=None, next_renewal_due_at=None)
    expiry = min(end for _, end in active)
    renew = min(start + (end - start) * 2 / 3 for start, end in active)
    return dict(status='RENEWAL_DUE' if renew <= now else 'BEFORE_RENEWAL',
                active_rule_count=len(active), future_rule_count=future,
                first_entry_expiry_at=stamp(expiry),
                all_active_rules_expire_by=stamp(max(end for _, end in active)),
                next_renewal_due_at=stamp(renew))


def _read(directory, owner, clock):
    db = directory / 'consumer.sqlite3'
    info = db.lstat()
    if (directory.resolve() != directory or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != owner or info.st_mode & 0o022):
        raise ValueError('CONSUMER_DATABASE_UNBOUND')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=1)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        writers = conn.execute('''SELECT digest,run_id,record FROM runs WHERE status='RUNNING'
            AND json_extract(record,'$.mode')='LIVE' LIMIT 2''').fetchall()
        if len(writers) != 1:
            raise ValueError('SINGLE_LIVE_WRITER_REQUIRED')
        package, run, text = writers[0]
        writer = json.loads(text)
        account = writer['account_gate_scope']
        if (not sha(package) or writer['package_sha256'] != package or writer['run_id'] != run
                or account['environment'] != 'LIVE'):
            raise ValueError('WRITER_BINDING')
        scope = encoded([account['environment'], account['exchange'], account['account_id']])
        claim = conn.execute('''SELECT p.revision,p.revision_sha256,r.revision_sha256,r.body
            FROM live_rule_publications p LEFT JOIN live_rule_revisions r
              ON r.scope=p.scope AND r.revision=p.revision
            WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''', (scope, run)).fetchone()

    control = directory / package / 'control' / 'entry_gate.json'
    gate = read_fixed(control, owner, 50_000)
    now = clock()
    check_entry_control(writer, gate, now=now)
    if gate.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1' or not net_activation_enabled(control, owner, writer):
        raise ValueError('NET_RULES_NOT_ACTIVE')
    if claim is None:
        raise ValueError('NO_PUBLISHED_REVISION')
    sequence, pin, staged_pin, body = claim
    if not sha(pin) or pin != staged_pin or pin != gate.get('live_rule_revision_sha256') or not isinstance(body, str):
        raise ValueError('PUBLICATION_NOT_BOUND')
    raw = read_fixed_bytes(control.parent / 'rule-revisions' / (pin + '.json'), owner, 4_000_000)
    revision = json.loads(raw)
    if (body.encode() != raw or hashlib.sha256(raw).hexdigest() != pin or encoded(revision) != body
            or type(revision['schema_version']) is not int or revision['schema_version'] != 1
            or type(sequence) is not int or sequence < 1 or revision['revision'] != sequence
            or revision['writer_run_id'] != run or revision['writer_package_sha256'] != package
            or utc(revision['staged_at']) > now or not isinstance(revision['rules'], list)):
        raise ValueError('REVISION_NOT_BOUND')

    latest = read_fixed(control, owner, 50_000)
    now = clock()
    check_entry_control(writer, latest, now=now)
    if (latest.get('live_rule_revision_sha256') != pin
            or latest.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
            or not net_activation_enabled(control, owner, writer)):
        raise ValueError('PUBLICATION_MOVED')
    as_published = _horizon(revision, utc(latest['observed_at']))
    deadline = latest.get('live_rule_entry_until')
    if deadline is not None:
        deadline = stamp(utc(deadline))
    if deadline != as_published['first_entry_expiry_at']:
        raise ValueError('PUBLISHED_DEADLINE_MISMATCH')
    return dict(_horizon(revision, now), observed_at=stamp(now), run_id=run, revision=sequence,
                revision_sha256=pin, new_entries_allowed=latest.get('new_entries_allowed') is True,
                drawdown_halt=latest.get('drawdown_halt'), reconciliation=latest.get('reconciliation'))


def read_horizon(directory, *, owner=None, clock=lambda: datetime.now(timezone.utc)):
    """Return UNKNOWN on incomplete custody or an unstable publication."""
    directory = Path(directory).absolute()
    try:
        return _read(directory, os.geteuid() if owner is None else owner, clock)
    except Blocked as error:
        reason = str(error)
    except ValueError as error:
        reason = str(error) if str(error).isupper() else 'INVALID_SOURCE'
    except (OSError, sqlite3.Error, KeyError, TypeError, AttributeError, OverflowError):
        reason = 'SOURCE_UNAVAILABLE'
    return dict(status='UNKNOWN', reason=reason, observed_at=stamp(clock()))


def _watchdog(result):
    """Give Hermes a stable failure message for each renewal incident."""
    status = result['status']
    if status == 'BEFORE_RENEWAL':
        return 0
    if status == 'RENEWAL_DUE':
        expiry = utc(result['first_entry_expiry_at']).astimezone(ZoneInfo('Asia/Tokyo'))
        message = f"签名规则需要续期，首份授权到期 {expiry:%Y-%m-%d %H:%M:%S} JST"
    elif status == 'NO_ACTIVE_RULES':
        message = "当前发布已无允许新开的签名规则"
    else:
        reason = result.get('reason', 'UNKNOWN')
        reason = reason if reason.isidentifier() and len(reason) <= 64 else 'UNKNOWN'
        print(f"无法核对当前签名规则的到期时间 ({reason})", file=sys.stderr)
        return 2
    print(message, file=sys.stderr)
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Original live consumer directory')
    parser.add_argument('--watchdog', action='store_true', help='Emit a stable renewal incident for Hermes')
    args = parser.parse_args()
    result = read_horizon(args.directory)
    if args.watchdog:
        return _watchdog(result)
    print(encoded(result))
    return 2 if result['status'] == 'UNKNOWN' else 0


if __name__ == '__main__':
    raise SystemExit(main())
