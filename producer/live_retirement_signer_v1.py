"""Seal the Main-owned close-only request with the resident package signer."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat

import supply_core as supply
from contract_v1 import public_key_hex
try:
    import producer.signed_wire_contract_v1 as wire
except ModuleNotFoundError as error:
    if error.name != 'producer.signed_wire_contract_v1':
        raise
    import producer.contract_v1 as wire


SCHEMA = 'qf.live-retirement.v1'
PRODUCER = 'research-01'
REQUEST_NAME = 'live_retirement_request.json'
FIELDS = frozenset({
    'schema', 'producer_id', 'writer_run_id', 'writer_package_sha256', 'live_scope_sha256',
    'successor_package_sha256', 'successor_admission_sha256', 'issued_at', 'execute_at',
    'expires_at', 'revision', 'previous_retirement_sha256', 'order_type',
})
RUN_ID = re.compile(r'live-[0-9a-f]{32}\Z')
MAX_BYTES = 8192


def _document(path, owner):
    if path.resolve() != path:
        raise wire.ContractError('retirement_signer_physical_path')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner
                or info.st_nlink != 1 or info.st_mode & 0o022
                or not 0 < info.st_size <= MAX_BYTES):
            raise wire.ContractError('retirement_signer_document_boundary')
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) != info.st_size:
        raise wire.ContractError('retirement_signer_document_changed')
    value = wire.strict_json(raw, limit=MAX_BYTES)
    if raw not in (wire.canonical(value), wire.canonical(value) + b'\n'):
        raise wire.ContractError('retirement_signer_document_canonical')
    return value


def _check_payload(value):
    if (type(value) is not dict or set(value) != FIELDS
            or value['schema'] != SCHEMA or value['producer_id'] != PRODUCER
            or value['order_type'] != 'market' or type(value['revision']) is not int
            or not 1 <= value['revision'] <= 2**53 - 1
            or type(value['writer_run_id']) is not str or not RUN_ID.fullmatch(value['writer_run_id'])
            or value['writer_package_sha256'] == value['successor_package_sha256']):
        raise wire.ContractError('retirement_signer_close_only_scope')
    for key in ('writer_package_sha256', 'live_scope_sha256',
                'successor_package_sha256', 'successor_admission_sha256'):
        if type(value[key]) is not str or not wire.HEX64.fullmatch(value[key]):
            raise wire.ContractError('retirement_signer_digest')
    previous = value['previous_retirement_sha256']
    if (type(previous) is not str or (value['revision'] == 1 and previous != '')
            or (value['revision'] > 1 and not wire.HEX64.fullmatch(previous))):
        raise wire.ContractError('retirement_signer_revision')
    return tuple(wire.utc(value[key]) for key in ('issued_at', 'execute_at', 'expires_at'))


def _retained(path, signer):
    value = _document(path, os.geteuid())
    _check_payload(wire.unsigned(value))
    wire.verify(value, public_key_hex(signer.public_key()))
    supply.sync_file(path, wire.canonical(value))
    return value


def retain_request(root, signer):
    """Persist one immutable signature per live writer and revision for Main readback."""
    root = Path(root)
    request = root / 'config' / REQUEST_NAME
    if not os.path.lexists(request):
        return None
    config = request.parent.stat()
    if (config.st_uid != 0 or config.st_mode & 0o022
            or not os.statvfs(request.parent).f_flag & os.ST_RDONLY):
        raise wire.ContractError('retirement_signer_main_config_required')
    value = _document(request, 0)
    issued_at, execute_at, expires_at = _check_payload(value)
    run, revision = value['writer_run_id'], value['revision']
    directory = root / 'outbox' / 'live-retirements'
    path = directory / f'{run}.{revision}.json'
    if directory.resolve() != directory:
        raise wire.ContractError('retirement_signer_outbox_boundary')
    with supply.snapshot_writes(root, wait=False):
        if os.path.lexists(path):
            signed = _retained(path, signer)
            if wire.unsigned(signed) != value:
                raise wire.ContractError('retirement_signer_revision_conflict')
        else:
            control = supply.control(root)
            if control['pause_new'] or control['pause_upload']:
                return {'state': 'RETIREMENT_SIGNING_PAUSED'}
            now = datetime.now(timezone.utc)
            if not issued_at <= now < execute_at < expires_at:
                raise wire.ContractError('retirement_signer_time')
            if revision > 1:
                previous = _retained(directory / f'{run}.{revision - 1}.json', signer)
                if (wire.identity_hash(previous) != value['previous_retirement_sha256']
                        or previous['revision'] != revision - 1
                        or any(previous[key] != value[key] for key in
                               ('writer_run_id', 'writer_package_sha256', 'live_scope_sha256'))
                        or now >= wire.utc(previous['execute_at'])):
                    raise wire.ContractError('retirement_signer_previous_revision')
            signed = wire.sign(value, signer)
            supply.exclusive(path, wire.canonical(signed), single_link=True)
    return {'state': 'RETIREMENT_SIGNATURE_RETAINED', 'writer_run_id': run, 'revision': revision,
            'retirement_sha256': wire.identity_hash(signed), 'source_ref': str(path.relative_to(root))}
