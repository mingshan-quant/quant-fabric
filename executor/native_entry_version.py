"""Prepared entry data for one existing writer; no selection, grant or order.

Root can verify signed data against the writer's original frozen checkpoint
without changing its RUNNING record or old trades. This module does not open a gate. The original
Root/worker permit and actual strategy reader must consume the same identity
before any runtime can use it. Different execution/exit code still needs a new
writer at its existing safe turnover boundary.
"""
import ast
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math

from producer.contract_v1 import (ContractError, canonical, identity_hash, sha256,
                                  strict_json, utc, validate_manifest, verify)
from executor.intake_v1 import unpack, validate_contents, _json_data


DATA_NAMES = frozenset(('FROZEN_EXPORTS', 'COMMISSION_OBSERVATIONS', 'MODEL_VALID_UNTIL'))
STABLE_FIELDS = ('mode', 'strategy_class', 'freqtrade_version_required', 'params_sha256',
                 'params_mode', 'leverage_max',
                 'native_profile_sha256', 'daily_support_sha256',
                 'source_frozen_metadata', 'source_frozen_validator_sha256',
                 'execution_profile', 'execution_profile_sha256',
                 'account_execution_role', 'native_account_adapter_status')


def need(condition, reason):
    if not condition:
        raise ContractError('entry_version_' + reason)


def data_bytes(value):
    """Numerical data uses finite floats; the manifest encoder forbids them."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def projection(source):
    """Read only literal data; retain every other AST node in the template."""
    need(type(source) is bytes and 0 < len(source) <= 50_000, 'source_bound')
    try:
        tree = ast.parse(source)
    except (SyntaxError, UnicodeError):
        raise ContractError('entry_version_source_syntax') from None
    values, body = {}, []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        names = {n.id for target in targets for n in ast.walk(target)
                 if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        if names & DATA_NAMES:
            need(len(targets) == 1 and isinstance(targets[0], ast.Name)
                 and names <= DATA_NAMES and not names & values.keys(), 'literal_declaration')
            try:
                values[targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                raise ContractError('entry_version_literal_required') from None
        else:
            body.append(node)
    need(values.keys() == DATA_NAMES, 'frozen_data_required')
    # canonical rejects NaN/Infinity anywhere in model or cost data.
    try:
        need(len(data_bytes(values)) <= 40_000, 'data_bound')
    except (TypeError, ValueError):
        raise ContractError('entry_version_data_encoding') from None
    template = ast.dump(ast.Module(body=body, type_ignores=[]), include_attributes=False)
    return sha256(template.encode()), values


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _checkpoint(model):
    """A renamed export is not a new independently trained checkpoint."""
    files = model.get('native_files')
    need(type(files) is dict and set(files) == {'model', 'features', 'labels', 'metadata'},
         'checkpoint_files')
    hashes = []
    for key in sorted(files):
        row = files[key]
        value = row.get('sha256') if type(row) is dict else None
        need(type(value) is str and len(value) == 64
             and all(c in '0123456789abcdef' for c in value), 'checkpoint_hash')
        hashes.append(value)
    return (model.get('trained_timestamp'), *hashes)


def _data_time(value):
    need(type(value) is str and len(value) <= 64, 'data_time')
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ContractError('entry_version_data_time') from None
    need(result.tzinfo is not None, 'data_time_zone')
    return result


def _data_clocks(data, pairs, *, at, end):
    models, costs, limits = (data[k] for k in
                            ('FROZEN_EXPORTS', 'COMMISSION_OBSERVATIONS', 'MODEL_VALID_UNTIL'))
    need(all(type(v) is dict and set(v) == set(pairs) for v in (models, costs, limits)),
         'data_pairs')
    for pair in pairs:
        model = models[pair]
        need(type(model) is dict and model.get('schema') == 'QF_RIDGE_AFFINE_V1'
             and model.get('algorithm') == 'sklearn.Ridge'
             and model.get('pair') == pair and model.get('input_dtype') == 'float64'
             and model.get('output_dtype') == 'float64', 'numerical_contract')
        body = {k: v for k, v in model.items() if k != 'export_sha256'}
        # Existing exported Ridge checksum uses the original spaced JSON encoding.
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, allow_nan=False).encode()).hexdigest()
        need(model.get('export_sha256') == digest, 'model_checksum')
        trained = model.get('trained_timestamp')
        need(type(trained) is int and 0 < trained <= at.timestamp()
             and at < _data_time(limits[pair]) and end <= _data_time(limits[pair]), 'model_clock')
        need(type(model.get('model_version')) is str
             and model['model_version'].endswith('_' + str(trained)), 'model_version')
        _checkpoint(model)
        need(model.get('features') == ['%-return_1m', '%-return_5m', '%-return_15m',
             '%-return_60m', '%-range', '%-body', '%-relative_volume']
             and model.get('targets') == ['&-return_5m', '&-return_15m', '&-return_60m', '&-return_240m']
             and model.get('support') == [True] * 7
             and all(type(v) is bool for v in model['support']), 'feature_contract')
        coefficients, intercept = model.get('coefficients'), model.get('intercept')
        need(type(coefficients) is list and len(coefficients) == 4
             and all(type(row) is list and len(row) == 7 and all(map(_finite, row))
                     for row in coefficients)
             and type(intercept) is list and len(intercept) == 4
             and all(map(_finite, intercept)), 'numeric_shape')
        for name, size in (('feature_scaler', 7), ('label_scaler', 4)):
            scaler = model.get(name, {})
            need(type(scaler) is dict and type(scaler.get('clip')) is bool
                 and scaler.get('inverse_clips') is False, 'scaler_contract')
            bounds = scaler.get('feature_range')
            need(type(bounds) is list and len(bounds) == 2 and all(map(_finite, bounds))
                 and bounds[0] < bounds[1], 'scaler_range')
            for key in ('scale', 'min'):
                values = scaler.get(key)
                need(type(values) is list and len(values) == size and all(map(_finite, values))
                     and (key != 'scale' or min(values) > 0), 'scaler_values')
        fee = costs[pair].get('60') if type(costs[pair]) is dict else None
        need(type(fee) is dict and fee.get('complete') is True
             and type(fee.get('source_ref')) is str and fee['source_ref']
             and _data_time(fee['observed_at']) <= at < _data_time(fee['valid_until'])
             and end <= _data_time(fee['valid_until']), 'fee_clock')
        for side in ('long', 'short'):
            row = fee.get(side, {})
            need(type(row) is dict and all(_finite(row.get(k)) and 0 <= row[k] <= 1
                 for k in ('entry_fee_rate', 'exit_fee_rate')), 'fee_rates')


def _signed(consumer, digest, record, *, at):
    with closing(consumer.intake.connect()) as c:
        row = c.execute('SELECT status,manifest,archive FROM packages WHERE digest=?',
                        (digest,)).fetchone()
    need(row is not None and row[0] in ('VERIFIED', 'DRYRUN') and row[2], 'verified_archive_required')
    manifest, files = unpack(row[2])
    validate_manifest(manifest, now=at)
    need(canonical(manifest) == row[1] and identity_hash(manifest) == digest, 'manifest_binding')
    verify(manifest, consumer.intake.key(manifest['producer_id']))
    validate_contents(manifest, files)
    for key in ('producer_id', 'strategy_class', 'expires_at'):
        need(record[key] == manifest[key], 'prepared_manifest_binding')
    need(record['strategy_sha256'] == sha256(files['strategy.py'])
         and record['params_sha256'] == sha256(files['params.json'])
         and record['pairs'] == strict_json(files['config_fragment.json'])['pairs'],
         'prepared_payload_binding')
    consumer._check_prepared(record)
    return manifest, files


def prepared_entry_data(consumer, writer, candidate_digest, *, now=None):
    """Verify original evidence, keeping candidate PREPARED and writer immutable.

    The returned material is NOT an account permit or live adoption. Root must
    still bind activation time, its current fee/account source, original writer
    and each request; workers must independently check the published material.
    No database/file write is performed, and no candidate code is imported.
    """
    now = now or datetime.now(timezone.utc)
    need(now.tzinfo is not None, 'aware_clock')
    def bindings():
        # One SELECT gives both identities the same SQLite read snapshot.
        with consumer.connect() as c:
            return {r[0]: r[1:] for r in c.execute(
                'SELECT digest,status,prepared_at,record FROM runs WHERE digest IN (?,?)',
                (writer['package_sha256'], candidate_digest))}
    initial = bindings()
    old, new = initial.get(writer['package_sha256']), initial.get(candidate_digest)
    need(old is not None and old[0] == 'RUNNING' and _json_data(old[2]) == writer,
         'original_running_writer_required')
    need(candidate_digest != writer['package_sha256'] and new is not None
         and new[0] == 'PREPARED', 'distinct_prepared_candidate_required')
    candidate = _json_data(new[2])
    need(candidate['package_sha256'] == candidate_digest, 'candidate_digest')
    need(all(writer.get(k) == candidate.get(k) for k in STABLE_FIELDS), 'execution_contract_changed')
    need(set(candidate['pairs']) <= set(writer['pairs']), 'pair_not_in_existing_writer')
    scope = lambda r: {k: v for k, v in r.get('account_gate_scope', {}).items()
                       if k not in ('run_id', 'package_sha256')}
    need(scope(writer) == scope(candidate), 'account_contract_changed')
    _, old_files = _signed(consumer, writer['package_sha256'], writer, at=utc(old[1]))
    manifest, files = _signed(consumer, candidate_digest, candidate, at=now)
    def execution_config(record):
        from executor.native_prepare_profile import protected
        path = consumer.directory / record['package_sha256'] / 'input/config.json'
        raw = protected(path, owner=consumer.db.stat().st_uid, maximum=50_000)
        config = _json_data(raw)
        need(config['exchange']['pair_whitelist'] == record['pairs'], 'prepared_pairs')
        config['exchange']['pair_whitelist'] = []
        return config
    need(execution_config(writer) == execution_config(candidate), 'engine_config_changed')
    old_template, original_data = projection(old_files['strategy.py'])
    template, data = projection(files['strategy.py'])
    need(old_template == template, 'execution_template_changed')
    # The signed trading subset need not duplicate or delete the full export
    # maps in its source. Only its selected pairs can become entry data.
    need(all(type(data[k]) is dict and set(candidate['pairs']) <= set(data[k])
             for k in DATA_NAMES), 'data_pairs')
    data = {k: {p: data[k][p] for p in candidate['pairs']} for k in DATA_NAMES}
    end = utc(manifest['expires_at'])
    need(utc(new[1]) <= now < end, 'candidate_clock')
    _data_clocks(data, candidate['pairs'], at=now, end=end)
    for pair in candidate['pairs']:
        original = original_data['FROZEN_EXPORTS'][pair]
        current = data['FROZEN_EXPORTS'][pair]
        # New checkpoints keep their original ordinary prepare/select path.
        # This refresh has no independent training-origin reader yet: do not
        # let a new manifest or metadata rename manufacture a new lifetime.
        need(_checkpoint(original) == _checkpoint(current), 'model_origin_required')
        need(original == current, 'checkpoint_projection_changed')
        need(_data_time(data['MODEL_VALID_UNTIL'][pair])
             <= _data_time(original_data['MODEL_VALID_UNTIL'][pair]), 'model_lifetime_extension')
    need(bindings() == initial, 'original_binding_changed_during_read')
    identity = dict(schema_version=1, kind='FROZEN_ENTRY_DATA_V1',
        writer_run_id=writer['run_id'], writer_package_sha256=writer['package_sha256'],
        candidate_run_id=candidate['run_id'], candidate_package_sha256=candidate_digest,
        pairs=list(candidate['pairs']), producer_id=candidate['producer_id'],
        receipt_id=candidate['receipt_id'],
        strategy_sha256=candidate['strategy_sha256'], template_sha256=template,
        params_sha256=candidate['params_sha256'], config_sha256=candidate['config_sha256'],
        execution_source_commit=writer.get('account_gate_scope', {}).get('source_commit'),
        prepared_at=new[1], valid_until=manifest['expires_at'],
        candidate_record_sha256=sha256(data_bytes(candidate)), data_sha256=sha256(data_bytes(data)))
    return dict(identity=identity, data=data, model_changed=False,
                scope_changed=candidate['pairs'] != writer['pairs'],
                evidence_scope='PREPARED_SIGNATURE_SNAPSHOT_NOT_PERMIT')


def publish_entry_data(consumer, writer, candidate_digest, *, now):
    """Root-only original control mount; no selection, grant or worker start.

    The next closed candle is the earliest usable signal. Re-publishing the
    same candidate preserves this boundary rather than refreshing old signals.
    This is deliberately not invoked by the current supervisor yet.
    """
    from datetime import timedelta
    from executor.account_native_client import read_fixed,entry_publication_path
    material = prepared_entry_data(consumer, writer, candidate_digest, now=now)
    control = consumer.directory / writer['package_sha256'] / 'control'
    path = entry_publication_path(control,material['identity'])
    directory=path.parent
    if not directory.exists():directory.mkdir(mode=0o755)
    import stat
    st=directory.lstat()
    need(directory.resolve()==directory and stat.S_ISDIR(st.st_mode)
         and st.st_uid==consumer.db.stat().st_uid and not st.st_mode&0o022,
         'physical_root_projection_directory')
    owner = consumer.db.stat().st_uid
    effective = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    identity = dict(material['identity'], effective_after=effective.isoformat().replace('+00:00', 'Z'))
    if path.exists():
        previous = read_fixed(path, owner, 50_000)
        prior = previous.get('identity', {})
        if prior.get('candidate_package_sha256') == candidate_digest:
            identity['effective_after'] = prior.get('effective_after')
            need(identity == prior and previous.get('data') == material['data'], 'published_identity_changed')
            need(current_entry_data(consumer,writer,now=now,identity=identity)==previous,'publication_changed_during_read')
            return previous
    need(effective < utc(identity['valid_until']), 'activation_after_expiry')
    value = dict(schema_version=1, identity=identity, data=material['data'])
    # Same original atomic+directory-fsync writer; the existing mount is read-only
    # to the worker. No candidate Python or writable path is imported.
    from executor.account_native_client import atomic_bytes
    atomic_bytes(path, data_bytes(value), mode=0o444, maximum=50_000)
    return value


def current_entry_data(consumer, writer, *, now, identity=None):
    """Re-read the protected original and original signed archive, not a summary."""
    from executor.account_native_client import read_fixed,entry_publication_path
    control = consumer.directory / writer['package_sha256'] / 'control'
    if identity is None:
        identity=read_fixed(control/'entry_gate.json',consumer.db.stat().st_uid,50_000).get('entry_version')
    path = entry_publication_path(control,identity)
    value = read_fixed(path, consumer.db.stat().st_uid, 50_000)
    need(type(value) is dict and set(value) == {'schema_version', 'identity', 'data'}
         and type(value['schema_version']) is int and value['schema_version'] == 1,
         'published_schema')
    need(value['identity']==identity,'requested_material_identity')
    identity = value['identity']
    need(type(identity) is dict, 'published_identity')
    material = prepared_entry_data(consumer, writer, identity.get('candidate_package_sha256'), now=now)
    effective = _data_time(identity.get('effective_after'))
    need(_data_time(material['identity']['prepared_at']) <= effective
         < utc(material['identity']['valid_until']) and effective.second == 0
         and effective.microsecond == 0, 'activation_clock')
    need(identity == dict(material['identity'], effective_after=identity['effective_after'])
         and value['data'] == material['data'], 'published_material_changed')
    return value


def check_entry_intent(consumer, writer, connection, body, now):
    """Called inside the ORIGINAL Root reservation/revalidation transaction."""
    from executor.account_native_client import check_entry_identity
    value = current_entry_data(consumer, writer, now=now,identity=body.get('entry_version'))
    identity = value['identity']
    need(body.get('entry_version') == identity, 'intent_active_identity')
    check_entry_identity(writer, identity, body['pair'], body['signal_at'], now=now)
    # Recheck in the very transaction about to reserve/dispatch, not just the
    # independent read snapshot used for signature/material verification.
    candidate = connection.execute('SELECT status,record FROM runs WHERE digest=?',
                                  (identity['candidate_package_sha256'],)).fetchone()
    need(candidate is not None and candidate[0] == 'PREPARED'
         and sha256(data_bytes(_json_data(candidate[1]))) == identity['candidate_record_sha256'],
         'candidate_changed_in_account_transaction')
    return identity
