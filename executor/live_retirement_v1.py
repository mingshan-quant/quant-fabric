"""Verify a signed close-only handoff against the original live account book."""
from datetime import datetime, timezone
import json

from executor.account_native_client import read_fixed
from executor.account_native_root import ordinary_slot
from executor.execution_environment import entry_deadline, environment
from executor.position_policy import policy_for
from producer.contract_v1 import ContractError, HEX64, IDENTIFIER, canonical, identity_hash, sha256, utc, verify

RETIREMENT_SCHEMA = 'qf.live-retirement.v1'
FIELDS = {
    'schema', 'producer_id', 'writer_run_id', 'writer_package_sha256', 'live_scope_sha256',
    'successor_package_sha256', 'successor_admission_sha256', 'issued_at', 'execute_at',
    'expires_at', 'revision', 'previous_retirement_sha256', 'order_type', 'signature',
}


def live_scope_sha256(record):
    scope = record['account_gate_scope']
    return sha256(canonical([scope[key] for key in ('environment', 'exchange', 'account_id')]))


def verify_retirement(consumer, writer, signed, *, now=None):
    """Return the authorized handoff for a prepared successor. No order is created."""
    now = now or datetime.now(timezone.utc)
    if (type(signed) is not dict or set(signed) != FIELDS or signed['schema'] != RETIREMENT_SCHEMA
            or type(signed['producer_id']) is not str or not IDENTIFIER.fullmatch(signed['producer_id'])
            or type(signed['revision']) is not int or signed['revision'] < 1
            or signed['order_type'] != 'market'):
        raise ContractError('live_retirement_document')
    canonical(signed)
    for field in ('writer_package_sha256', 'live_scope_sha256',
                  'successor_package_sha256', 'successor_admission_sha256'):
        pin = signed[field]
        if type(pin) is not str or not HEX64.fullmatch(pin):
            raise ContractError('live_retirement_identity')
    previous = signed['previous_retirement_sha256']
    if (type(previous) is not str or (signed['revision'] == 1 and previous != '')
            or (signed['revision'] > 1 and not HEX64.fullmatch(previous))):
        raise ContractError('live_retirement_revision')
    issued, execute, limit = (utc(signed[key]) for key in ('issued_at', 'execute_at', 'expires_at'))
    if not issued <= now < limit or not issued <= execute < limit:
        raise ContractError('live_retirement_time')

    incumbent = consumer._authoritative(writer)
    if (environment(incumbent) != 'LIVE' or signed['writer_run_id'] != incumbent['run_id']
            or signed['writer_package_sha256'] != incumbent['package_sha256']
            or signed['live_scope_sha256'] != live_scope_sha256(incumbent)
            or signed['producer_id'] != incumbent['producer_id']
            or signed['successor_package_sha256'] == incumbent['package_sha256']):
        raise ContractError('live_retirement_writer_or_signing_scope')
    verify(signed, consumer.intake.key(signed['producer_id']))
    successor = signed['successor_package_sha256']
    with consumer.connect() as connection:
        connection.execute('BEGIN')
        ordinary_slot(consumer, incumbent, connection)
        present = connection.execute('SELECT status,record FROM runs WHERE digest=?',
                                     (incumbent['package_sha256'],)).fetchone()
        if not present or present[0] != 'RUNNING' or json.loads(present[1]) != incumbent:
            raise ContractError('live_retirement_writer_changed')
        admission = consumer.check_live_selection(successor, now=now,
            predecessor=incumbent['package_sha256'], connection=connection)
        if admission != signed['successor_admission_sha256']:
            raise ContractError('live_retirement_successor_admission_changed')
        candidate = json.loads(connection.execute('SELECT record FROM runs WHERE digest=?',
                                                   (successor,)).fetchone()[0])
        old_scope, new_scope = (item['account_gate_scope'] for item in (incumbent, candidate))
        settlement = ('environment', 'exchange', 'account_id', 'credentials_file',
                      'credentials_identity', 'live_switch_file', 'source_commit')
        if (any(old_scope[key] != new_scope[key] for key in settlement)
                or policy_for(old_scope) != policy_for(new_scope)
                or limit > entry_deadline(candidate)):
            raise ContractError('live_retirement_successor_scope_or_time')
    return {'retirement_sha256': identity_hash(signed), 'execute_at': signed['execute_at'],
            'expires_at': signed['expires_at'], 'revision': signed['revision'],
            'order_type': signed['order_type'],
            'previous_retirement_sha256': previous, 'writer_run_id': incumbent['run_id'],
            'writer_package_sha256': incumbent['package_sha256'],
            'successor_package_sha256': successor, 'successor_admission_sha256': admission}


def retirement_control(consumer, writer, control, *, now):
    """Observe the protected signed instruction and keep its accepted identity on restart."""
    run = writer['run_id']
    writer_digest = writer['package_sha256']
    path = consumer.directory / writer_digest / 'control/signed_retirement.json'
    with consumer.connect() as connection:
        exists = connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='live_retirement_revisions'").fetchone()
        prior = _latest_retirement(connection, run) if exists else None
    try:
        signed = read_fixed(path, consumer.db.stat().st_uid, 8192)
    except FileNotFoundError:
        if prior is None:
            return control
        signed = json.loads(prior[2])
    except (OSError, ValueError, TypeError):
        if prior is None:
            return dict(control, live_retirement_error='signed_retirement_unavailable')
        signed = json.loads(prior[2])
    try:
        plan = verify_retirement(consumer, writer, signed, now=now)
        pin, revision = plan['retirement_sha256'], plan['revision']
        if not prior or prior[:2] != (revision, pin):
            with consumer.connect() as connection:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute('''CREATE TABLE IF NOT EXISTS live_retirement_revisions (
                    writer_run_id TEXT NOT NULL, revision INTEGER NOT NULL, retirement_sha256 TEXT NOT NULL,
                    signed TEXT NOT NULL, execute_at TEXT NOT NULL, PRIMARY KEY(writer_run_id,revision))''')
                latest = _latest_retirement(connection, run)
                if not latest or latest[:2] != (revision, pin):
                    next_revision, parent = (latest[0] + 1, latest[1]) if latest else (1, '')
                    row = connection.execute('SELECT run_id,status FROM runs WHERE digest=?', (writer_digest,)).fetchone()
                    if (latest != prior or row != (run, 'RUNNING') or revision != next_revision
                            or plan['previous_retirement_sha256'] != parent
                            or (latest and now >= utc(latest[3]))):
                        raise ContractError('live_retirement_revision_changed')
                    connection.execute('INSERT INTO live_retirement_revisions VALUES (?,?,?,?,?)',
                                       (run, revision, pin, canonical(signed).decode(), plan['execute_at']))
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = dict(control, live_retirement_error=str(error) if isinstance(error, ContractError)
                      else 'signed_retirement_unavailable')
        if prior is None:
            return result
        if now >= utc(prior[3]):
            result['new_entries_allowed'] = False
        prior_signed = json.loads(prior[2])
        try:
            plan = verify_retirement(consumer, writer, prior_signed, now=now)
        except (OSError, ValueError, KeyError, TypeError):
            if now < utc(prior_signed['expires_at']):
                result['live_retirement_hold'] = True
            return result
        control = result
    result = dict(control, live_retirement=plan)
    if now >= utc(plan['execute_at']):
        result['new_entries_allowed'] = False
    return result


def _latest_retirement(connection, run):
    return connection.execute('''SELECT revision,retirement_sha256,signed,execute_at FROM live_retirement_revisions
        WHERE writer_run_id=? ORDER BY revision DESC LIMIT 1''', (run,)).fetchone()
