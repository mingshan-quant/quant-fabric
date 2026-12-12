"""Prepare the existing five-file ZIP for a registered four-pair cost probe."""
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
import gzip
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile

import continuing_plan as C
from generated_return_risk import below_policy_limit, require_pinned_risk, scoped_policy_limit
import generated_return_replay as R
import supply_core as S
from producer import forward_paper_eligibility as E, generated_return_probe as G


def original_status_read(root, packet, scope, pairs, *, candidate_fee_stage=False):
    """For new proposals only: bind the public quote to the resident's authenticated read."""
    from refresh_hub_status import MAX_RESPONSE, _decode_gzip, _native_json
    import base64

    actor = S.load(root/'handoff/HANDOFF.json')['producer_id']
    pin = S.digest(packet)
    E._need(type(candidate_fee_stage) is bool, 'generated_return_fee_stage')
    state = 'native_execution_commission_candidate.json' if candidate_fee_stage else 'native_execution_commission.json'
    receipt = S.load(root/'state'/state, {})
    scope_key = S.digest(dict(scope=scope, producer_id=actor, template=dict(registered_rule_pairs=pairs)))
    source = root/'inbox/execution_commission'/(pin+'.json')
    E._need(receipt.get('scope_sha256')==scope_key and receipt.get('original_ref')==dict(bytes=len(packet),sha256=pin)
            and source.resolve()==source and source.is_file() and source.stat().st_size==len(packet)
            and source.read_bytes()==packet, 'generated_return_authenticated_fee_original_missing')
    wire = receipt.get('transport_ref') or {}
    proof = wire.get('proof') or {}
    encoding, wire_pin = proof.get('http_content_encoding'),wire.get('sha256')
    E._need(encoding in ('gzip','identity') and type(wire_pin)is str and re.fullmatch('[0-9a-f]{64}',wire_pin)
            and proof.get('http_wire_sha256')==wire_pin and proof.get('path')=='/api/research/status'
            and type(proof.get('request_sha256'))is str and re.fullmatch('[0-9a-f]{64}',proof['request_sha256']),
            'generated_return_authenticated_fee_transport_missing')
    suffix = '.http.gz' if encoding=='gzip' else '.http.json'
    path = root/'inbox/execution_commission'/(wire_pin+suffix)
    E._need(wire.get('path')==str(path.relative_to(root)) and path.resolve()==path and path.is_file()
            and 0<path.stat().st_size==wire.get('bytes')==proof.get('http_wire_bytes')<=MAX_RESPONSE,
            'generated_return_authenticated_fee_transport_missing')
    raw = path.read_bytes()
    E._need(S.digest(raw)==wire_pin, 'generated_return_authenticated_fee_transport_changed')
    doc = _native_json(_decode_gzip(raw) if encoding=='gzip' else raw)
    offer = doc.get('execution_commission_candidate' if candidate_fee_stage else 'execution_commission') or {}
    E._need(doc.get('producer_id')==actor and offer.get('state')=='AVAILABLE' and offer.get('sha256')==pin
            and offer.get('bytes')==len(packet) and offer.get('body_base64')==base64.b64encode(packet).decode(),
            'generated_return_authenticated_fee_transport_changed')
    return dict(path=wire['path'], sha256=wire_pin, bytes=len(raw), encoding=encoding)


def status_original(root, reference, fee_bytes, producer):
    from refresh_hub_status import _decode_gzip, _native_json
    import base64
    # The authenticated wire has one existing content-addressed location; the generic
    # outbox reader intentionally restricts every other reference to freeze/packages.
    encoding = reference['encoding']
    pin = reference['sha256']
    E._need(set(reference) == {'path','encoding','bytes','sha256'} and encoding in ('identity','gzip')
            and type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin),
            'generated_return_authenticated_fee_transport_changed')
    suffix = '.http.gz' if encoding=='gzip' else '.http.json'
    path = root/'inbox/execution_commission'/(pin+suffix)
    E._need(path.resolve()==path and path.is_file() and reference['path']==str(path.relative_to(root))
            and type(reference['bytes']) is int and 0<path.stat().st_size==reference['bytes']<=50000,
            'generated_return_authenticated_fee_transport_changed')
    raw = path.read_bytes()
    E._need(len(raw)==reference['bytes'] and S.digest(raw)==pin, 'generated_return_authenticated_fee_transport_changed')
    doc = _native_json(_decode_gzip(raw) if encoding == 'gzip' else raw)
    offers = [doc.get(name) or {} for name in ('execution_commission','execution_commission_candidate')]
    E._need(doc.get('producer_id') == producer and any(
            offer.get('state') == 'AVAILABLE' and offer.get('body_base64') == base64.b64encode(fee_bytes).decode()
            and (offer.get('sha256'), offer.get('bytes')) == (S.digest(fee_bytes), len(fee_bytes))
            for offer in offers),
            'generated_return_authenticated_fee_transport_changed')
    return doc


def refresh_paper_fee_from_candidate(root, scope, pairs, predecessor):
    """Keep the existing paper tariff current from the same authenticated status read."""
    import base64
    root=Path(root)
    _predecessor_fee_not_before(predecessor)
    E._need(predecessor.get('handoff')=='ACTIVE_CONFIRMED_V1','return_prepare_paper_fee_predecessor')
    leaf='freeze/forward/return-'+predecessor['checkpoint_id']+'/'
    marker=C._safe(root,leaf+'PREPARED.json')
    E._need(S.file_hash(marker)==predecessor['prepared_sha256'],'return_prepare_paper_fee_predecessor')
    metadata=S.load(marker)['publish_kwargs']['outbox_metadata']
    ref=metadata['deployment_ref']
    E._need(ref['path']==leaf+'deployment.json' and S.file_hash(C._safe(root,ref['path']))==ref['sha256'],
            'return_prepare_paper_fee_predecessor')
    prior=S.load(C._safe(root,ref['path']))['execution_commission_read']
    old_scope={k:prior[k] for k in ('account_scope','reader_source_commit')}
    E._need(old_scope['account_scope']==scope['account_scope'],'return_prepare_paper_fee_scope')
    candidate=root/'state/candidate_execution_commission/CURRENT.json'
    E._need(candidate.is_file() and 0<candidate.stat().st_size<=50000,'return_prepare_paper_fee_candidate')
    candidate_raw=candidate.read_bytes()
    reference=original_status_read(root,candidate_raw,scope,pairs,candidate_fee_stage=True)
    actor=S.load(root/'handoff/HANDOFF.json')['producer_id']
    doc=status_original(root,reference,candidate_raw,actor)
    # An explicitly supplied incumbent carrier is authoritative for this
    # refresh. Older projections bind the incumbent to the primary carrier.
    offer=doc.get('execution_commission_paper_incumbent',doc.get('execution_commission')) or {}
    E._need(type(offer)is dict and offer.get('state')=='AVAILABLE','return_prepare_paper_fee_unavailable')
    raw=base64.b64decode(offer['body_base64'],validate=True)
    E._need(len(raw)==offer['bytes']<=50000 and S.digest(raw)==offer['sha256'],
            'return_prepare_paper_fee_original')
    quote=json.loads(raw)
    reader=quote.get('reader_source_commit')
    E._need(reader==old_scope['reader_source_commit'],'return_prepare_paper_fee_scope')
    current_scope=dict(account_scope=scope['account_scope'],reader_source_commit=reader)
    parsed,gaps=R.checked_quote(raw,current_scope,actor,pairs,R._utc(S.now()))
    E._need(not gaps,'return_prepare_paper_fee_unavailable')
    destination=root/'state/paper_execution_commission/CURRENT.json'
    with S.lock(root/'state/.core-pack.lock',wait=False):
        if destination.is_file():
            existing=destination.read_bytes()
            try:
                previous=json.loads(existing)
                if (previous.get('reader_source_commit')==reader
                        and R._utc(previous['valid_until'])>=R._utc(parsed['valid_until'])
                        and not R.checked_quote(existing,current_scope,actor,pairs,R._utc(S.now()))[1]):
                    return 'RETAINED_CURRENT'
            except (ValueError,KeyError,TypeError):
                pass
        S.atomic_bytes(destination,raw,50000)
    return 'CURRENT_AUTHENTICATED'


def _check_owner(db, owner):
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA query_only=ON')
    tables = dict(db.execute("SELECT name,type FROM sqlite_master WHERE name IN ('KeyValueStore','trades','orders')"))
    E._need(tables=={k:'table' for k in ('KeyValueStore','trades','orders')}, 'return_prepare_native_tables')
    value=db.execute("SELECT string_value FROM KeyValueStore WHERE key='qf_generated_return_owner'").fetchall()
    E._need([x[0] for x in value]==[owner], 'return_prepare_native_owner')


def _capture_book(config, inputs):
    path=Path(config['db_url'].removeprefix('sqlite:///'))
    E._need(re.fullmatch(r'/papers/return1h-[0-9a-f]{64}/trades\.dryrun\.sqlite',str(path))
            and path==path.resolve() and path.is_file() and os.statvfs(path).f_flag & os.ST_RDONLY
            and path.stat().st_nlink==1,'return_prepare_original_paper_book_unavailable')
    owner=inputs['paper_originals']['strategies/FORWARD.json']
    E._need(S.file_hash(path.parent/'config.json')==inputs['paper_originals']['config.json']
            and S.file_hash(path.parent/'strategies/FORWARD.json')==owner, 'return_prepare_paper_config_changed')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
        ver=db.execute('PRAGMA data_version').fetchone()
        db.execute('BEGIN')
        _check_owner(db,owner)
        E._need(0 < db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0]
                <=1_000_000,'return_prepare_original_snapshot_bound')
        snapshot=db.serialize()
        db.rollback()
        E._need(db.execute('PRAGMA data_version').fetchone()==ver, 'return_prepare_book_changed')
    return snapshot


def native_rows(snapshot, *, config, freeze, prepared_at):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'retained.sqlite'
        path.write_bytes(snapshot)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            _check_owner(db,config['qf_return_paper']['freeze_sha256'])
            db.row_factory=sqlite3.Row
            trades,orders=E._table_rows(db)
    ids={}
    start=R._utc(freeze['forward_start'])
    end=R._utc(prepared_at)
    for t in trades:
        E._need(type(t['id']) is int and t['id']>0 and t['id'] not in ids and
                t['strategy']==config['strategy'] and t['timeframe']==60 and t['is_short']==0 and
                t['pair'] in config['exchange']['pair_whitelist'] and t['stake_currency']=='USDT'
                and t['is_open'] in (0,1) and start<=R._utc(t['open_date'],native=True)<=end,
                'return_prepare_native_trade_binding')
        if not t['is_open']:
            E._need(R._utc(t['open_date'],native=True)<=R._utc(t['close_date'],native=True)<=end,
                    'return_prepare_native_trade_time')
            E._number(t['close_profit_abs'])
            E._number(t['fee_close_cost'])
        E._number(t['fee_open_cost'])
        E._number(t['funding_fees'])
        ids[t['id']]=t
    for o in orders:
        E._need(o['ft_trade_id'] in ids and o['ft_pair']==ids[o['ft_trade_id']]['pair']
                and o['ft_is_open'] in (0,1) and E._number(o['filled']) >= 0,
                'return_prepare_native_order_binding')
    return trades,orders


def window_drawdown(history, *, config, freeze, prepared_at, trades):
    """Read the original paper capture schema and calculate equity on every covered mark."""
    from producer.paper_forward_comparison import _boundary, _equity
    data = json.loads(history)
    observations = data.get('observations')
    start = R._utc(freeze['forward_start'])
    end = R._utc(prepared_at)
    last_closed = end.replace(second=0,microsecond=0) - timedelta(minutes=1)
    E._need(type(observations) is list and bool(observations) and start<=last_closed,
            'return_prepare_full_paper_equity_window_missing')
    db = Path(config['db_url'].removeprefix('sqlite:///'))
    arm = db.parent.name
    previous = None
    peak, worst = float(config['dry_run_wallet']), 0.
    for snap in observations:
        boundary = _boundary(snap)
        mark = R._utc(boundary['price_at'])
        as_of = R._utc(boundary['as_of'])
        E._need(start <= mark <= end and mark == mark.replace(second=0,microsecond=0)
                and mark <= as_of < mark+timedelta(minutes=2) and as_of<=end
                and mark == (start if previous is None else previous+timedelta(minutes=1)),
                'return_prepare_full_paper_equity_window_missing')
        E._need(set(snap['prices'])==set(config['exchange']['pair_whitelist']) and arm in snap['arms'],
                'return_prepare_equity_paper_identity')
        equity = _equity(snap,arm)
        E._need(equity['source_ref']==str(db) and equity['initial_wallet']==config['dry_run_wallet'],
                'return_prepare_equity_paper_identity')
        active = {t['id'] for t in trades if R._utc(t['open_date'],native=True)<=as_of
                  and (t['is_open'] or R._utc(t['close_date'],native=True)>as_of)}
        closed = (E._number(t['close_profit_abs']) for t in trades if not t['is_open']
                  and R._utc(t['close_date'],native=True)<=as_of)
        E._need({p['trade_id'] for p in equity['open_positions']}==active
                and equity['closed_profit_abs']==math.fsum(closed),
                'return_prepare_native_book_history_conflict')
        net = equity['net_equity']
        E._need(net>0,'return_prepare_paper_equity_nonpositive')
        peak = max(peak,net)
        worst = max(worst,1-net/peak)
        previous = mark
    E._need(previous >= last_closed, 'return_prepare_full_paper_equity_window_missing')
    return dict(scope='OWNED_NATIVE_PAPER_1M_MARKS',first=observations[0]['price_at'],
                last=observations[-1]['price_at'],marks=len(observations),drawdown_fraction=worst)


def _equity_bytes(ref, saved):
    with gzip.GzipFile(fileobj=io.BytesIO(saved)) as stream:
        raw=stream.read(E.MAX_PRICE_SOURCE_BYTES+1)
    E._need(0<len(raw)==ref.get('logical_bytes')<=E.MAX_PRICE_SOURCE_BYTES
            and S.digest(raw)==ref.get('logical_sha256'),'return_prepare_equity_original_changed')
    return raw


def _risk_source(name, ref):
    source = Path(ref['path']).absolute()
    E._need(source == source.resolve() and source.is_file()
            and 0 < source.stat().st_size <= E.MAX_PRICE_SOURCE_BYTES, 'return_prepare_risk_source')
    blob = source.read_bytes()
    E._need(S.digest(blob) == ref['sha256'], 'return_prepare_equity_original_changed')
    if name == 'log' and blob.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
            blob = stream.read(E.MAX_PRICE_SOURCE_BYTES + 1)
        E._need(0 < len(blob) <= E.MAX_PRICE_SOURCE_BYTES, 'return_prepare_risk_source')
    return blob


def current_paper_log(registration_sha, *, directory=Path('/paper-trials/native_frozen_rounds')):
    """Read one atomic original from the Host's existing independent, read-only paper volume."""
    E._need(re.fullmatch('[0-9a-f]{64}',registration_sha),'return_prepare_original_registration')
    path = directory/('return-log-'+registration_sha+'.gz')
    E._need(directory==directory.resolve() and os.statvfs(directory).f_flag & os.ST_RDONLY
            and all(d.stat().st_uid==0 and not d.stat().st_mode & 0o022 for d in (directory,directory.parent)),
            'return_prepare_paper_source_not_protected')
    try:
        file=os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb')
    except FileNotFoundError:
        raise E.MissingOriginal('return_prepare_current_paper_observation_missing') from None
    with file:
        st=os.fstat(file.fileno())
        E._need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode & 0o022
                and 0<st.st_size<=1_000_000,'return_prepare_original_paper_log_owner')
        with gzip.GzipFile(fileobj=file) as stream:
            header=stream.readline(8193)
            E._need(len(header)<=8192 and header.endswith(b'\n'),'return_prepare_lifecycle_original_changed')
            raw=stream.read(E.MAX_PRICE_SOURCE_BYTES+1)
    witness=json.loads(header)
    E._need(0<len(raw)==witness.get('raw_size')<=E.MAX_PRICE_SOURCE_BYTES and S.digest(raw)==witness.get('sha256'),
            'return_prepare_lifecycle_original_changed')
    return {'observation':header.rstrip(b'\n'),'log':raw}


def _last_closed_minute(at):
    return at.replace(second=0, microsecond=0) - timedelta(minutes=1)


def _check_sampling_coverage(observation, sampling, prepared):
    # The native mark contract expects at least the last closed minute.
    # A process log certifies exposure only through its actual last record.
    end = R._utc(prepared)
    observed = R._utc(observation['last'])
    E._need(R._utc(sampling['start']) <= observed <= end < R._utc(sampling['end'])
            and observed >= _last_closed_minute(end),
            'return_prepare_current_paper_observation_missing')


def risk_window(raws, *, config, freeze, prepared_at, trades, orders, config_raw, registration_id):
    if set(raws)=={'equity'}:
        return window_drawdown(raws['equity'],config=config,freeze=freeze,prepared_at=prepared_at,trades=trades)
    from generated_return_risk import retained_book_bound
    E._need(set(raws) in ({'start','initial','observation','log'},{'start','initial','observation','log','prices','funding'}),
            'return_prepare_bound_originals_missing')
    return retained_book_bound(dict(raws,paper_config=config_raw,registration_id=registration_id),
                               config=config,freeze=freeze,prepared_at=prepared_at,trades=trades,orders=orders)


def _admission_end(sampling, fee, policy, *, per_entry_fees=False):
    deadlines = [sampling['end']]
    if not per_entry_fees:
        deadlines.append(fee['valid_until'])
    if policy.get('mode') == 'ROOT_REGISTERED_PROBE_V1':
        deadlines.append(policy['plan_valid_until'])
    return min(deadlines, key=R._utc)


def _predecessor_fee_not_before(predecessor):
    """Active handoff retains the original expiry; it never changes old package bytes."""
    fields={'checkpoint_id','prepared_sha256','manifest_sha256','receipt_sha256','expires_at'}
    E._need(type(predecessor) is dict and set(predecessor) in (fields,fields|{'handoff','not_before'})
            and all(isinstance(predecessor[k],str) and re.fullmatch('[0-9a-f]{64}',predecessor[k])
                    for k in ('checkpoint_id','prepared_sha256','manifest_sha256','receipt_sha256')),
            'return_prepare_predecessor_identity')
    expiry=R._utc(predecessor['expires_at'])
    if 'handoff' not in predecessor:
        return expiry
    E._need(predecessor['handoff']=='ACTIVE_CONFIRMED_V1', 'return_prepare_predecessor_identity')
    start=R._utc(predecessor['not_before'])
    E._need(start<expiry,'return_prepare_predecessor_identity')
    return start


def verify_financial_evidence(root, deployment, validation, original, *, at):
    """Recompute the registered paper risk scope; an empty snapshot alone cannot establish window risk."""
    row, originals, _ = R.originals_for(root,deployment['generated_return_replay_ref'])
    engine = G.registered_probe_engine(row['result'])
    engine_binding = None if engine == E.LEGACY_CAPTURE_ENGINE else dict(capture=engine, reader_sdk=engine)
    E._need(validation.get('paper_engine') == engine_binding and deployment.get('freqtrade_version') == engine,
            'return_prepare_registered_engine')
    cfg=json.loads(originals['config.json'])
    fee=deployment['execution_fee_quote']
    ref=dict(path=fee['source_ref'],sha256=fee['sha256'])
    runtime_policy = deployment['execution_commission_read']
    if 'registered_probe_plan_ref' in deployment or runtime_policy.get('mode') == 'ROOT_REGISTERED_PROBE_V1':
        plan = deployment.get('registered_probe_plan_ref') or {}
        pins = {name:deployment['source_refs'][name]['sha256'] for name in ('strategy.py','params.json','config_fragment.json')}
        query = {key:runtime_policy[key] for key in ('account_scope','reader_source_commit')}
        prereg = original(deployment['prereg_ref'])
        E._need(json.loads(prereg) == row and runtime_policy == G.registered_fee_policy(
            original(plan),plan['sha256'],prereg,pins,query,deployment['producer_id']),
            'return_prepare_signed_fee_plan_binding')
    fee_document,gaps=R.checked_quote(original(ref),deployment['execution_commission_read'],deployment['producer_id'],
                                      row['result']['pairs'],at)
    E._need(not gaps and fee_document['valid_until']==fee['valid_until'], 'return_prepare_quote_no_longer_valid')
    predecessor = deployment.get('registered_predecessor')
    if predecessor is not None:
        E._need(runtime_policy.get('mode') == 'ROOT_REGISTERED_PROBE_V1'
                and deployment['freqtrade_version'] == '2026.11'
                and all(R._utc(source['received_at']) >= _predecessor_fee_not_before(predecessor)
                        for source in fee_document['original_sources']), 'return_prepare_successor_quote_not_new')
    risk_raw = original(deployment['risk_policy_ref'])
    status = status_original(root, deployment['policy_status_ref'], original(ref), deployment['producer_id'])
    scope_proof_ref = deployment.get('risk_scope_proof_ref')
    proof = json.loads(original(scope_proof_ref)) if scope_proof_ref else None
    limit = scoped_policy_limit(risk_raw, row, deployment['execution_commission_read'], status,
                                R._utc(deployment['prepared_at']), proof,
                                require_reconciled='paper_drawdown_policy_sha256' in validation)
    if 'paper_drawdown_policy_sha256' in validation:
        E._need(validation['paper_drawdown_policy_sha256'] == S.digest(risk_raw), 'return_prepare_signed_risk_binding')
    E._need(0<limit<1 and cfg['dry_run'] is True and cfg['stake_amount']>0
            and cfg['dry_run_wallet']==cfg['available_capital']>0, 'return_prepare_original_paper_budget')
    freeze=json.loads(originals['strategies/FORWARD.json'])
    snapshot=original(deployment['paper_book_ref'])
    trades,orders=native_rows(snapshot,config=cfg,freeze=freeze,prepared_at=deployment['prepared_at'])
    closed=sum(not t['is_open'] for t in trades)
    raws={k:_equity_bytes(ref,original(ref['source_ref'])) for k,ref in deployment['paper_risk_sources'].items()}
    observed=risk_window(raws,config=cfg,freeze=freeze,prepared_at=deployment['prepared_at'],
                         trades=trades,orders=orders,config_raw=originals['config.json'],registration_id=row['record_id'])
    _check_sampling_coverage(observed, row['result']['execution_cost_sampling'], deployment['prepared_at'])
    E._need(validation.get('paper_risk_window')==observed and below_policy_limit(observed['drawdown_fraction'], limit),
            'return_prepare_drawdown_or_window_changed')
    checks={'original_ledger':True,'raw_costs_and_risk_budget':True,'drawdown_within_original_limit':True,
            'sample_sufficient':False if closed==0 else 'UNKNOWN','net_positive':'UNKNOWN','beats_baseline':'UNKNOWN'}
    saved_limit = validation.get('paper_drawdown_limit')
    # Old checkpoints stored a numeric projection; the comparison above uses the pinned original.
    expected_limit = str(limit) if isinstance(limit, Decimal) and isinstance(saved_limit, str) else float(limit)
    E._need(validation.get('comparison_checks')==checks and validation.get('paper_drawdown_fraction')==observed['drawdown_fraction']
            and type(saved_limit) in (int, float, str) and saved_limit == expected_limit and validation.get('completed_paper_rounds')==closed,
            'return_prepare_validation_evidence')
    signing_fee = deployment.get('signing_fee_valid_until')
    if signing_fee is not None:
        E._need(engine == '2026.11' and runtime_policy.get('mode') == 'ROOT_REGISTERED_PROBE_V1'
                and 'registered_probe_plan_ref' in deployment and signing_fee == fee['valid_until']
                and R._utc(deployment['prepared_at']) < R._utc(signing_fee), 'return_prepare_signing_fee_deadline')
    end = _admission_end(row['result']['execution_cost_sampling'], fee, runtime_policy,
                         per_entry_fees=signing_fee is not None)
    E._need(R._utc(deployment['not_after'])==R._utc(end), 'return_prepare_original_expiry')


def checkpoint_id(version, registration_sha, rendered_sha, commission_scope, risk_sha, predecessor=None):
    if commission_scope.get('mode') == 'ROOT_REGISTERED_PROBE_V1':
        commission_scope = {k:commission_scope[k] for k in ('account_scope','reader_source_commit','plan_sha256')}
    identity = [G.STRATEGY_CLASS, version, registration_sha, rendered_sha, commission_scope, risk_sha]
    if predecessor is not None:
        _predecessor_fee_not_before(predecessor)
        identity.append(predecessor)
    return S.digest(identity)


def _require_absent_delivery(root, package, *, pending_checkpoint=None):
    """An interrupted signing transaction or a preserved outbox attempt keeps its identity."""
    package_dir = C._safe(root, 'packages/' + package)
    archive = package_dir.with_suffix('.zip')
    shadow = C._safe(root, f'freeze/forward_signing/{package}.json')
    for path in (package_dir, archive, archive.with_suffix('.zip.part'),
                 C._safe(root, f'outbox/{package}.queued'), shadow):
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        if path == shadow and pending_checkpoint and pending_checkpoint.is_file():
            import pack_new
            request = pack_new._shadow_signing_record(shadow)
            manifest = request['unsigned_manifest']
            record = S.load(pending_checkpoint)
            frozen = record['publish_kwargs']
            sources = frozen['outbox_metadata']['source_refs']
            if (request['shadow_arm'] is None and frozen['package_id'] == package
                    and record['body_sha256'] == S.digest({k:v for k,v in record.items() if k != 'body_sha256'})
                    and manifest.get('test') is True and manifest.get('strategy_class') == G.STRATEGY_CLASS
                    and all(manifest.get(k) == frozen[k] for k in ('strategy_class','producer_id','package_version'))
                    and set(sources) == set(pack_new.FILES)
                    and manifest.get('files') == {k:{f:ref[f] for f in ('bytes','sha256')} for k,ref in sources.items()}):
                # No arm was persisted, so publish_frozen could not yet have called sign().
                # It rechecks the entire unsigned manifest before looking up the original Root arm.
                continue
        raise E.MissingOriginal('return_prepare_original_delivery_inspect')

    # publish_frozen stages signed bytes in packages/<id>.<random> before its rename.
    # A prior delivery repair keeps outbox/recovery/<id>.<digest>.json.
    for relative in ('packages', 'outbox/recovery'):
        try:
            entries = os.scandir(C._safe(root, relative))
        except FileNotFoundError:
            continue
        with entries:
            E._need(not any(entry.name.startswith(package + '.') for entry in entries),
                    'return_prepare_original_delivery_inspect')


def _unsigned_expiry_reason(not_after, last, at):
    if at >= R._utc(not_after):
        return 'return_prepare_checkpoint_expired'
    if R._utc(last) < _last_closed_minute(at):
        return 'return_prepare_frozen_paper_observation_expired'
    return None


def _unsigned_replacement(root, directory, checkpoint, version, producer, inputs, original, *, allow_replacement):
    """Resolve the next identity only after the original never reached its signing request."""
    marker = directory/'PREPARED.json'
    if not marker.is_file():
        return None, False
    record = S.load(marker)
    kw = record['publish_kwargs']
    meta = kw['outbox_metadata']
    deployment = json.loads(original(meta['deployment_ref']))
    deadline = deployment.get('signing_fee_valid_until')
    now = R._utc(S.now())
    receipt = directory/'UNSIGNED_REPLACEMENT.json'
    recorded = os.path.lexists(receipt)
    eligible = (deadline is not None and deployment['freqtrade_version'] == '2026.11'
                and deployment['execution_commission_read']['mode'] == 'ROOT_REGISTERED_PROBE_V1')
    E._need(eligible or not recorded, 'return_prepare_checkpoint_conflict')
    if not eligible or not recorded and not R._utc(deadline) <= now < R._utc(deployment['not_after']):
        return None, False
    package = producer+'-forward-'+checkpoint[:32]
    E._need(record['body_sha256'] == S.digest({k:v for k,v in record.items() if k != 'body_sha256'})
            and kw['package_id'] == package and kw['producer_id'] == producer
            and kw['package_version'] == version and deployment['checkpoint_id'] == meta['checkpoint_id'] == checkpoint
            and deployment['prereg_ref'] == meta['prereg_ref']
            and meta['prereg_ref']['sha256'] == inputs['prereg_sha256'], 'return_prepare_checkpoint_conflict')
    base = dict(package_id=package, checkpoint_id=checkpoint, prepared_sha256=S.file_hash(marker), original_version=version,
                failed_signing_deadline=deadline, reason='return_prepare_checkpoint_expired')
    try:
        _require_absent_delivery(root, package)
    except E.MissingOriginal:
        E._need(not recorded, 'return_prepare_original_delivery_inspect')
        return None, False
    # The manifest intake identity is capped at 96 ASCII characters.
    next_version = 'retry-'+S.digest(base)
    decision = dict(base, next_version=next_version)
    if recorded:
        E._need(S.load(receipt) == decision, 'return_prepare_checkpoint_conflict')
        S.sync_file(receipt, S.canonical(decision))
        return decision, False
    if not allow_replacement:
        return None, False
    fee = inputs.get('execution_fee_quote')
    if fee is None:
        return None, True
    if R._utc(fee['valid_until']) <= now or R._utc(fee['valid_until']) <= R._utc(deadline):
        return None, False
    validation = json.loads(original(meta['validation_ref']))
    verify_financial_evidence(root, deployment, validation, original, at=R._utc(deployment['prepared_at']))
    status_original(root, inputs['policy_status_ref'],
        original(dict(path=fee['source_ref'], sha256=fee['sha256'])), producer)
    S.exclusive(receipt, S.canonical(decision), single_link=True)
    return decision, False


def _later_flat_observation(frozen, originals, inputs, original, when):
    """Establish current coverage for this exact empty-book checkpoint and its original paper."""
    deployment, validation = frozen
    previous = validation['paper_risk_window']
    E._need(previous.get('trade_count') == previous.get('native_orders') == previous['drawdown_fraction'] == 0
            and set(deployment['paper_risk_sources']) >= {'start', 'initial', 'observation', 'log'},
            'return_prepare_signing_original_not_flat')
    config = json.loads(originals['config.json'])
    freeze = json.loads(originals['strategies/FORWARD.json'])
    snapshot = _capture_book(config, inputs)
    trades, orders = native_rows(snapshot, config=config, freeze=freeze, prepared_at=when.isoformat())
    E._need(not trades and not orders, 'return_prepare_signing_book_changed')
    fresh = current_paper_log(inputs['prereg_sha256'])
    retained = deployment['paper_risk_sources']
    def unpack(name):
        ref = retained[name]
        return _equity_bytes(ref, original(ref['source_ref']))
    # The extension must contain every byte of the original owner's history.
    E._need(fresh['log'].startswith(unpack('log')), 'return_prepare_signing_log_origin_changed')
    observed = risk_window(dict(fresh, start=unpack('start'), initial=unpack('initial')),
                           config=config, freeze=freeze, prepared_at=when.isoformat(), trades=trades, orders=orders,
                           config_raw=originals['config.json'], registration_id=inputs['origin_trial_record_id'])
    _check_sampling_coverage(observed, inputs['sampling_window'], when.isoformat())
    E._need(R._utc(observed['last']) > R._utc(previous['last'])
            and dict(observed, last=previous['last']) == previous,
            'return_prepare_signing_risk_changed')
    return observed, dict(fresh, book=snapshot)


def _signing_fee_original(root, deployment, inputs, original, when):
    frozen, current = deployment['execution_fee_quote'], inputs['execution_fee_quote']
    if current == frozen:
        return None
    # This is still the original unsigned manifest and its original deadline.
    # A renewed status may carry newer bytes with exactly the same tariff.
    deadline = deployment.get('signing_fee_valid_until')
    scope = deployment['execution_commission_read']
    E._need(scope.get('mode') == 'ROOT_REGISTERED_PROBE_V1'
            and deadline is not None and when < R._utc(deadline), 'return_prepare_signing_quote_changed')
    old_raw = original(dict(path=frozen['source_ref'], sha256=frozen['sha256']))
    new_raw = original(dict(path=current['source_ref'], sha256=current['sha256']))
    pairs = inputs['pairs']
    actor = deployment['producer_id']
    doc, gaps = R.checked_quote(new_raw, scope, actor, pairs, when)
    E._need(not gaps and doc['valid_until'] == current['valid_until']
            and R._utc(current['valid_until']) >= R._utc(deadline)
            and all(R.F._commission_tariff_roles(old_raw,pair) == R.F._commission_tariff_roles(new_raw,pair)
                    for pair in pairs), 'return_prepare_signing_quote_changed')
    status_original(root, inputs['policy_status_ref'], new_raw, actor)
    return new_raw


def _save_signing_observation(directory, prepared_sha, status_ref, observed, evidence, when):
    """Pin the additional signing facts separately; the manifest and Root paper retain their original bytes."""
    refs = {}
    for name, raw in evidence.items():
        pin = S.digest(raw)
        packed = gzip.compress(raw,mtime=0)
        E._need(len(packed) <= 1_000_000, 'return_prepare_signing_original_bound')
        S.exclusive(directory/(pin+'.gz'), packed, single_link=True)
        refs[name] = dict(sha256=pin, packed_sha256=S.digest(packed), bytes=len(raw))
    record = dict(prepared_sha256=prepared_sha, at=when.isoformat(), sources=refs, policy_status_ref=status_ref,
                  earlier_observation='return_prepare_frozen_paper_observation_expired', observed=observed)
    S.exclusive(directory/(S.digest(record)+'.json'), S.canonical(record), single_link=True)


def prepare_package(root, registration, originals, inputs, probe, commission_scope, version, risk_settings,
                    *, recover_only=False, allow_replacement=False):
    E._need(type(version)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,179}',version),'return_prepare_version')
    producer=S.load(root/'handoff/HANDOFF.json')['producer_id']
    E._need(type(producer)is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,100}',producer),'return_prepare_producer')
    pin = E.registered_drawdown_policy_digest(json.loads(registration)['result']['promotion'],
                                               risk_settings['risk_original_sha256'])
    plan_ref = risk_settings.get('registered_probe_plan_ref')
    key_scope = commission_scope
    if plan_ref is not None:
        E._need(type(plan_ref) is dict and set(plan_ref)=={'sha256','path'}
                and isinstance(plan_ref['sha256'],str) and re.fullmatch('[0-9a-f]{64}',plan_ref['sha256']),
                'return_prepare_original_probe_plan_ref')
        key_scope = dict(commission_scope,plan_sha256=plan_ref['sha256'])
    predecessor = inputs.get('registered_predecessor')
    independent_paper = risk_settings.get('paper_log_source') == 'ROOT_ORIGINAL_CONTAINER_V1'
    def original(ref):
        path=C._safe(root,ref['path'])
        E._need(path.stat().st_size<=1_000_000,'return_prepare_original_bound')
        raw=path.read_bytes()
        E._need(S.digest(raw)==ref['sha256'] and len(raw)==ref.get('bytes',len(raw)),'return_prepare_source_changed')
        return raw
    with S.lock(root/'state/.core-pack.lock',wait=False):
        replacements = []
        while True:
            checkpoint=checkpoint_id(version,inputs['prereg_sha256'],inputs['rendered_sha256'],key_scope,pin,predecessor)
            package=producer+'-forward-'+checkpoint[:32]
            relative='freeze/forward/return-'+checkpoint+'/'
            directory=C._safe(root,relative)
            marker=directory/'PREPARED.json'
            if not independent_paper:
                break
            replacement, needs_quote = _unsigned_replacement(root, directory, checkpoint, version,
                                                              producer, inputs, original,
                                                              allow_replacement=allow_replacement)
            if needs_quote and recover_only:
                return None
            if replacement is None:
                break
            replacements.append(replacement)
            version = replacement['next_version']
        native_manifest=root/'packages'/package/'manifest.json'
        if recover_only and not native_manifest.is_file():
            pending_checkpoint = marker if G.registered_probe_engine(json.loads(registration)['result']) == '2026.11' else None
            _require_absent_delivery(root, package, pending_checkpoint=pending_checkpoint)
            if not marker.is_file():
                E._need(not directory.exists(), 'return_prepare_frozen_marker_missing')
                return None
        if not native_manifest.is_file():
            E._need(plan_ref is not None, 'return_prepare_original_probe_plan_required')
        needs_current_risk = 'drawdown_policy_sha256' not in json.loads(registration)['result']['promotion']
        scope_proof_ref = risk_settings.get('risk_scope_proof')
        if not native_manifest.is_file() and needs_current_risk:
            require_pinned_risk(root, inputs['prereg_sha256'], pin, scope_proof_ref)
        if not marker.exists():
            E._need(not native_manifest.exists() and not (root/'outbox'/(package+'.queued')).exists(),
                    'return_prepare_frozen_marker_missing')
            risk_path=Path(risk_settings['risk_path']).absolute()
            E._need(risk_path.resolve()==risk_path and risk_path.is_file() and 0<risk_path.stat().st_size<=50000,
                    'return_prepare_risk_original')
            scope_proof = _risk_source('risk_scope_proof', scope_proof_ref) if needs_current_risk else None
            E._need(scope_proof is None or len(scope_proof) <= 50_000, 'return_prepare_risk_proof_size')
            risk=risk_path.read_bytes()
            E.verify_drawdown_policy_digest(risk_settings['risk_original_sha256'],S.digest(risk))
            if 'equity_history_path' in risk_settings:
                references={'equity':dict(path=risk_settings['equity_history_path'],
                                          sha256=risk_settings['equity_history_original_sha256'])}
            else:
                references=risk_settings.get('paper_bound_originals')
            E._need(type(references) is dict and bool(references),'return_prepare_full_paper_equity_window_missing')
            config=json.loads(originals['config.json'])
            snapshot=_capture_book(config,inputs)
            now=S.now()
            originals_risk={}
            if 'paper_log_source' in risk_settings:
                E._need(risk_settings['paper_log_source']=='ROOT_ORIGINAL_CONTAINER_V1'
                        and G.registered_probe_engine(json.loads(registration)['result'])=='2026.11'
                        and set(references) in ({'start','initial'},{'start','initial','prices','funding'}),
                        'return_prepare_paper_source_contract')
                originals_risk=current_paper_log(inputs['prereg_sha256'])
            for name,ref in references.items():
                E._need(name in ('equity','start','initial','observation','log','prices','funding')
                        and set(ref)=={'path','sha256'},'return_prepare_risk_source')
                originals_risk[name]=_risk_source(name, ref)
            compressed={name:gzip.compress(raw,mtime=0) for name,raw in originals_risk.items()}
            E._need(all(len(raw)<=1_000_000 for raw in compressed.values()),'return_prepare_equity_archive_size')
            freeze=json.loads(originals['strategies/FORWARD.json'])
            trades,orders=native_rows(snapshot,config=config,freeze=freeze,prepared_at=now)
            closed=sum(not t['is_open'] for t in trades)
            window=risk_window(originals_risk,config=config,freeze=freeze,prepared_at=now,trades=trades,orders=orders,
                               config_raw=originals['config.json'],registration_id=inputs['origin_trial_record_id'])
            _check_sampling_coverage(window, inputs['sampling_window'], now)
            with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
                stage=Path(temp)
                def staged(name,raw):
                    S.exclusive(stage/name,raw)
                    return dict(path=relative+name,bytes=len(raw),sha256=S.digest(raw))
                def document(name,value):return staged(name,S.canonical(value))
                row=json.loads(registration)
                trial=row['result'];fee=inputs['execution_fee_quote']
                if predecessor is not None:
                    document_fee = json.loads(original(dict(path=fee['source_ref'],sha256=fee['sha256'])))
                    E._need(all(R._utc(source['received_at']) >= _predecessor_fee_not_before(predecessor)
                                for source in document_fee['original_sources']), 'return_prepare_successor_quote_not_new')
                status_ref = inputs['policy_status_ref']
                status = status_original(root, status_ref, original(dict(path=fee['source_ref'],sha256=fee['sha256'])), producer)
                limit = scoped_policy_limit(risk, row, commission_scope, status, R._utc(now),
                                            json.loads(scope_proof) if scope_proof else None,
                                            pending_drawdown=window['drawdown_fraction'])
                prereg=staged('prereg.json',registration)
                prereg['record_digest_algorithm']='FREQAI_DEFAULT_JSON_V1'
                _,_,source=R.originals_for(root,inputs['generated_return_replay_ref'])
                files={'strategy.py':source,'params.json':b'{}\n','config_fragment.json':S.canonical(
                    dict(pairs=trial['pairs'],timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE'))}
                plan_path = Path(plan_ref['path']).absolute()
                E._need(plan_path == plan_path.resolve() and plan_path.is_file()
                        and 0 < plan_path.stat().st_size <= 50000,'return_prepare_original_probe_plan_ref')
                plan_raw = plan_path.read_bytes()
                bound_fee_policy = G.registered_fee_policy(plan_raw,plan_ref['sha256'],registration,
                    {k:S.digest(v) for k,v in files.items()},commission_scope,producer)
                payload={k:staged(k,v) for k,v in files.items()}
                per_entry_fees = (G.registered_probe_engine(trial) == '2026.11' and independent_paper
                                  and bound_fee_policy['mode'] == 'ROOT_REGISTERED_PROBE_V1')
                end = _admission_end(inputs['sampling_window'], fee, bound_fee_policy, per_entry_fees=per_entry_fees)
                E._need(R._utc(now) < R._utc(end), 'return_prepare_checkpoint_expired')
                identity=dict(experiment_id=row['experiment_id'],origin_trial_record_id=row['record_id'])
                checks=dict(original_ledger=True,raw_costs_and_risk_budget=True,drawdown_within_original_limit=True,
                            sample_sufficient=False if closed==0 else 'UNKNOWN',net_positive='UNKNOWN',beats_baseline='UNKNOWN')
                validation=dict(identity,kind=E.PROBE_KIND,decision='TEST',economic_qualification='NOT_GRANTED',counts_as_trial=False,
                                execution_probe=probe,comparison_checks=checks,net_after_cost_positive='UNKNOWN',
                                beats_same_input_rule_baseline='UNKNOWN',completed_paper_rounds=closed,paper_drawdown_fraction=window['drawdown_fraction'],paper_risk_window=window,
                                paper_drawdown_limit=str(limit) if isinstance(limit, Decimal) else limit, paper_drawdown_policy_sha256=S.digest(risk))
                engine = G.registered_probe_engine(trial)
                if engine != E.LEGACY_CAPTURE_ENGINE:
                    validation['paper_engine'] = dict(capture=engine, reader_sdk=engine)
                valid_ref=document('validation.json',validation)
                deployment=dict(identity,producer_id=producer,checkpoint_id=checkpoint,not_after=end,
                    strategy_class=G.STRATEGY_CLASS,timeframe='1h',freqtrade_version=engine,source_refs=payload,
                    generated_return_replay_ref=inputs['generated_return_replay_ref'],execution_commission_read=bound_fee_policy,
                    registered_probe_plan_ref=staged('probe-plan.json',plan_raw),prereg_ref=prereg,
                    execution_fee_quote=fee,risk_policy_ref=staged('risk.json',risk),
                    paper_book_ref=staged('paper.sqlite',snapshot),prepared_at=now,policy_status_ref=status_ref,
                    risk_scope_proof_ref=staged('risk-scope.json',scope_proof) if scope_proof is not None else None,
                    paper_risk_sources={k:dict(source_ref=staged(k+'.gz',packed),logical_sha256=S.digest(originals_risk[k]),
                                               logical_bytes=len(originals_risk[k])) for k,packed in compressed.items()})
                if per_entry_fees:
                    deployment['signing_fee_valid_until'] = fee['valid_until']
                if predecessor is not None:
                    deployment['registered_predecessor'] = predecessor
                dep_ref=document('deployment.json',deployment)
                refs=dict(prereg_ref=prereg,validation_ref=valid_ref,deployment_ref=dep_ref)
                files['evidence.json']=S.canonical(dict(identity,decision='TEST',qualification=E.PROBE_KIND,formal_qualification='NOT_GRANTED',
                    freqtrade_version=engine,timeframe='1h',trade_count=closed,profit='UNKNOWN',max_drawdown='UNKNOWN',
                    double_cost='UNKNOWN',walk_forward='UNKNOWN',lookahead='UNKNOWN',recursive='UNKNOWN',
                    fee_basis=fee['sha256'],funding_basis='UNKNOWN',data_interval='NO_FILLED_SAMPLE' if closed==0 else 'PAPER_ORIGINALS_ONLY',
                    data_sha256=inputs['paper_originals']['strategies/FORWARD.json'],generated_at=now,
                    paper_drawdown_policy_sha256=deployment['risk_policy_ref']['sha256'],
                    execution_probe=probe,comparison_checks=checks,forward_refs=dict(refs,source_refs=payload),
                    execution_fee_basis=fee['sha256'],execution_commission_read=bound_fee_policy,
                    generated_return_replay_ref=inputs['generated_return_replay_ref'],
                    **({'active_handoff_predecessor':predecessor}
                       if predecessor is not None and predecessor.get('handoff') == 'ACTIVE_CONFIRMED_V1' else {})))
                refs['source_refs']=dict(payload,**{'evidence.json':staged('evidence.json',files['evidence.json'])})
                kwargs=dict(package_id=package,producer_id=producer,package_version=version,strategy_class=G.STRATEGY_CLASS,
                    not_after=end,outbox_metadata=dict(identity,kind='NATIVE_FORWARD_PAPER_TEST_PACKAGE',
                        producer_id=producer,checkpoint_id=checkpoint,not_after=end,timeframe='1h',strategy_class=G.STRATEGY_CLASS,**refs))
                body=dict(schema_version=1,publish_kwargs=kwargs)
                document('PREPARED.json',dict(body,body_sha256=S.digest(body)))
                os.rename(stage,directory)
                S.sync_directory(directory.parent)
        rec=S.load(marker);kwargs=rec['publish_kwargs'];meta=kwargs['outbox_metadata']
        E._need(S.digest({k:v for k,v in rec.items() if k!='body_sha256'})==rec['body_sha256']
                and kwargs['package_id']==package and kwargs['producer_id']==producer,'return_prepare_checkpoint_conflict')
        deployment=json.loads(original(meta['deployment_ref']))
        E._need(deployment.get('registered_predecessor') == predecessor and deployment['checkpoint_id']==checkpoint and deployment['generated_return_replay_ref']==inputs['generated_return_replay_ref']
                and deployment['risk_policy_ref']['sha256']==risk_settings['risk_original_sha256'],'return_prepare_checkpoint_conflict')
        files={k:original(ref) for k,ref in meta['source_refs'].items()}
        signed=native_manifest.is_file()
        at=R._utc(deployment['prepared_at'] if signed else S.now())
        validation = json.loads(original(meta['validation_ref']))
        risk_pin = json.loads(files['evidence.json']).get('paper_drawdown_policy_sha256')
        # Historical signed bytes remain readable. Never sign an unbound checkpoint.
        if not signed or risk_pin is not None:
            E._need(risk_pin == deployment['risk_policy_ref']['sha256'] == validation.get('paper_drawdown_policy_sha256'),
                    'return_prepare_signed_risk_binding')
        signing_end = min((deployment['not_after'], deployment.get('signing_fee_valid_until',deployment['not_after'])), key=R._utc)
        if recover_only and not signed:
            reason = _unsigned_expiry_reason(signing_end, validation['paper_risk_window']['last'], at)
            if reason is None:
                return None  # The original account observation or quote can still be refreshed.
            E._need(rec.get('schema_version') == 1 and kwargs.get('package_version') == version
                    and kwargs.get('strategy_class') == meta.get('strategy_class') == G.STRATEGY_CLASS
                    and meta.get('checkpoint_id') == checkpoint and meta.get('prereg_ref') == deployment['prereg_ref']
                    and kwargs['not_after'] == meta['not_after'] == deployment['not_after']
                    and set(files) == {'strategy.py', 'params.json', 'config_fragment.json', 'evidence.json'}
                    and all(deployment['source_refs'][k] == meta['source_refs'][k] for k in files if k != 'evidence.json'),
                    'return_prepare_checkpoint_conflict')
            # Recompute the immutable originals at formation, not against a quote that has since expired.
            verify_financial_evidence(root, deployment, validation, original, at=R._utc(deployment['prepared_at']))
            if independent_paper and reason == 'return_prepare_frozen_paper_observation_expired':
                failure = directory/'SIGNING_SAMPLE_EXPIRED.json'
                bound = dict(reason=reason, package_id=package, prepared_sha256=S.file_hash(marker),
                             original_last=validation['paper_risk_window']['last'])
                if not failure.exists() or S.load(failure) != bound:
                    S.exclusive(failure, S.canonical(bound), single_link=True)
                # Resume only these unsigned bytes, after reading the current quote, account and paper.
                return None
            return dict(state='EXPIRED_UNSIGNED', package_id=package, publish_kwargs=None,
                        packages=0, reused=True, missing=[reason], rule_inputs=inputs)
        verify_financial_evidence(root,deployment,validation,original,at=at)
        E._need(signed or at<R._utc(signing_end),'return_prepare_checkpoint_expired')
        if not signed and needs_current_risk:
            E._need(deployment['risk_scope_proof_ref']['sha256'] == scope_proof_ref['sha256'],
                    'return_prepare_readonly_risk_binding_changed')
            # Between an unsigned checkpoint and publication the authoritative
            # selection may have changed even though its original tariff did not.
            cfee = inputs['execution_fee_quote']
            current_status = status_original(root, inputs['policy_status_ref'],
                original(dict(path=cfee['source_ref'],sha256=cfee['sha256'])), producer)
            current_policy = original(deployment['risk_policy_ref'])
            current_proof = json.loads(original(deployment['risk_scope_proof_ref']))
        checked = {}
        def check_unsigned(when, *, renewable=False):
            E._need(when < R._utc(signing_end), 'return_prepare_checkpoint_expired')
            observed = checked.get('observed',validation['paper_risk_window'])
            _check_sampling_coverage(observed, inputs['sampling_window'], when.isoformat())
            if needs_current_risk:
                scoped_policy_limit(current_policy, json.loads(registration), commission_scope, current_status,
                                    when, current_proof, pending_drawdown=observed['drawdown_fraction'] if renewable else None)

        def observe_unsigned(when, *, sealing=False):
            observed = validation['paper_risk_window']
            evidence = None
            if independent_paper and _unsigned_expiry_reason(signing_end,observed['last'],when) == 'return_prepare_frozen_paper_observation_expired':
                paired_fee = _signing_fee_original(root,deployment,inputs,original,when)
                observed, evidence = _later_flat_observation((deployment,validation),originals,inputs,original,when)
                if paired_fee is not None:
                    evidence['renewed_fee'] = paired_fee
            checked['observed'] = observed
            check_unsigned(when, renewable=not sealing)
            if evidence is not None and sealing:
                _save_signing_observation(C._safe(root,relative+'signing-observations'), S.file_hash(marker),
                                          inputs['policy_status_ref'],observed,evidence,when)
        if not signed:
            observe_unsigned(at)
        def before_arm(when):
            observe_unsigned(when, sealing=True)
        return dict(before_arm=before_arm if independent_paper and not signed else None,
                    before_sign=None if signed else check_unsigned, state='PREPARED_SIGNED_RECOVERY' if signed else 'PREPARED_UNSIGNED',missing=[],packages=1,
                    publish_kwargs=dict(kwargs,files=files),rule_inputs=dict(inputs,execution_fee_quote=deployment['execution_fee_quote']),
                    unsigned_replacements=replacements, reused=signed)
