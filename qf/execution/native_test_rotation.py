"""Ordinary TEST rotation inside the existing native supervisor, never a timer.

Only a verified, unused package can replace a flat run. The old account,
receipt identities and feedback remain in their original databases.
"""
from contextlib import closing,nullcontext
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import cache
from pathlib import Path
from time import monotonic
import fcntl
import base64
import json
import logging
import sqlite3
import os
import re
import stat
import subprocess
import urllib.request

from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc
from executor.account_gate_v1 import stamp
from executor.live_first_entry_v1 import LiveEntryReceiptPending


PENDING_LIVE_RECEIPT = 'AWAITING_PROTECTED_LIVE_ENTRY_RECEIPT'
MARKET_NOT_TRADING = 'ContractError:native_rotation_market_not_trading'
MARKET_RECHECK_SECONDS = 300


def need(value, reason):
    if not value:
        raise ContractError('native_rotation_' + reason)


def check_retirement_cutover(event, admission, now):
    retirement = event['signed_retirement']
    need(utc(retirement['execute_at']) <= utc(now) < utc(retirement['expires_at'])
         and event['old'] == retirement['writer_package_sha256']
         and event['next'] == retirement['successor_package_sha256']
         and admission == retirement['successor_admission_sha256'], 'retirement_cutover_authority_expired')


def timestamp(value):
    t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def due(snapshot, started_at, now, expires_at=None):
    """The clock follows actual fills, not chat, feedback or parent restarts."""
    trades, orders = snapshot['trades'], snapshot['orders']
    if any(t['is_open'] for t in trades) or any(o['ft_is_open'] for o in orders):
        return None
    if expires_at is not None and now>=timestamp(expires_at):
        return 'EXPIRED_PACKAGE_FLAT'
    if snapshot['completed_rounds'] >= 3:
        return 'THREE_CLOSED_TRADES'
    latest = timestamp(started_at)
    for order in orders:
        if Decimal(str(order.get('filled') or 0)) <= 0:
            continue
        # SQLite's native Order dates are UTC, including timezone-less values.
        date = (order.get('order_filled_date') or order.get('order_update_date')
                or order.get('order_date'))
        need(date is not None, 'filled_order_time_missing')
        latest = max(latest, timestamp(date))
    return 'NO_FILL_72_HOURS' if now - latest >= timedelta(hours=72) else None


def runtime_configuration(record, plan, limits):
    """Protected local runtime data, not a renewed canary or producer claim."""
    live=record.get('mode')=='LIVE'
    value = {'schema': 'native_current_LIVE_runtime_v1'if live else'native_current_TEST_runtime_v1',
            'run_id': record['run_id'], 'package_sha256': record['package_sha256'],
            'plan_sha256': plan['plan_sha256'], 'uid': limits.uid, 'live': live}
    if 'live_net_worker_sha256' in plan:
        value['live_net_worker_sha256'] = plan['live_net_worker_sha256']
    return value


def atomic(path, raw, *, before=None, mode=0o600):
    """Single config publication also publishes its matching recovery policy."""
    path = Path(path)
    need(not path.is_symlink() and path.parent.resolve() == path.parent, 'physical_file')
    if before is not None:
        need(path.read_bytes() == before, 'configuration_CAS_changed')
    temporary = path.with_name('.' + path.name + '.rotation-next')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        if before is not None:
            need(path.read_bytes() == before, 'configuration_CAS_changed')
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        need(path.read_bytes() == raw, 'configuration_commit_unknown')
    finally:
        os.close(fd)


def save(path, value):
    atomic(path, canonical(value))


def command(argv, *, timeout=45):
    result = subprocess.run(argv, capture_output=True, timeout=timeout,
                            env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C.UTF-8'})
    need(result.returncode == 0, 'command_result_unknown_inspect')
    return result


def rank_evidence(evidence):
    def profit(metrics):
        v=metrics.get('Absolute profit',metrics.get('profit_total_abs'))if type(metrics)is dict else None
        if type(v)not in(str,int,float):return Decimal('-Infinity')
        text=str(v).removesuffix(' USDT').strip()
        if not re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',text):return Decimal('-Infinity')
        return Decimal(text)
    doubled=profit(evidence.get('double_cost'))
    folds=evidence.get('walk_forward',[])
    positives=sum(profit(f.get('metrics'))>0 for f in folds if type(f)is dict)if type(folds)is list else 0
    return(doubled>0,positives,doubled)


def ranked_packages(consumer,*,live=False):
    from executor.intake_v1 import unpack
    with closing(consumer.intake.connect())as c:
        statuses="('VERIFIED','DRYRUN')"if live else"('VERIFIED')"
        rows=c.execute("SELECT digest,archive FROM packages WHERE status IN "+statuses+" AND length(archive)>0")
        choices=[]
        for digest,archive in rows:
            try:
                manifest,files=unpack(archive);evidence=json.loads(files['evidence.json'])
                key=rank_evidence(evidence)if live else()
                choices.append((key,utc(manifest['generated_at']),digest))
            except(ContractError,ValueError,KeyError,TypeError):continue
    return[digest for _,_,digest in sorted(choices,reverse=True)]


def _candidate(consumer, profile, now, rejected, *, execution_mode='DRYRUN',
               minimum_pairs=1, previous_profile=None, profile_sha256=None, predecessor=None,
               selected_digest=None):
    return next(_candidates(consumer,profile,now,rejected,execution_mode=execution_mode,
        minimum_pairs=minimum_pairs,previous_profile=previous_profile,profile_sha256=profile_sha256,
        predecessor=predecessor,selected_digest=selected_digest),None)


def _candidates(consumer, profile, now, rejected, *, execution_mode='DRYRUN',
                minimum_pairs=1, previous_profile=None, profile_sha256=None, predecessor=None,
                selected_digest=None, skip=(), prepare_custodied=None):
    """Active intake slots are bounded; history is not loaded or truncated."""
    live = execution_mode == 'LIVE'
    candidates=ranked_packages(consumer,live=live)
    if selected_digest is not None:
        candidates = [item for item in candidates if item == selected_digest]
    active = set(candidates)
    market_info = cache(_market_info)
    for digest in list(rejected):
        if digest not in active:del rejected[digest]
    for digest in candidates:
        if digest in skip:
            continue
        if digest in rejected:
            reason = rejected[digest]
            if type(reason) is dict:
                retry_at = reason.get('retry_at')
                if (reason.get('reason') != MARKET_NOT_TRADING or type(retry_at) is not int
                        or now.timestamp() < retry_at):
                    continue
            elif (reason != MARKET_NOT_TRADING
                    and (not live or reason != PENDING_LIVE_RECEIPT
                         or not os.path.lexists(consumer.live_entry_receipt_path(digest)))):
                continue
            # Market availability and receipt presence allow rechecking only.
            # The candidate still goes through the original preparation and admission.
            del rejected[digest]
        with consumer.connect() as c:
            old = c.execute('SELECT status,record FROM runs WHERE digest=?', (digest,)).fetchone()
        if old and old[0] != 'PREPARED':
            continue
        # Consumer.prepare repeats original manifest/key/content/time checks.
        try:
            from executor.intake_v1 import unpack
            with closing(consumer.intake.connect()) as c:
                row = c.execute('SELECT archive FROM packages WHERE digest=?', (digest,)).fetchone()
            if row is None or not row[0]:
                continue
            manifest, files = unpack(row[0])
            need(manifest.get('test') is True, 'only_TEST')
            need(utc(manifest['expires_at']) > now, 'expired_unused_TEST_package')
            pairs = json.loads(files['config_fragment.json'])['pairs']
            if len(pairs) < minimum_pairs:
                continue
            _market_possible(pairs, market_info)
            chosen_profile = profile
            pin = profile_sha256
            if previous_profile is not None and (old or live):
                from executor.native_prepare_profile import protected

                owner = consumer.db.stat().st_uid
                if old:
                    required_pin = json.loads(old[1]).get('native_profile_sha256')
                else:
                    # The configured publisher can admit a package before it has
                    # a prepared run. This pin only routes to an approved profile.
                    try:
                        consumer._receipt_directory(owner)
                        receipt = strict_json(protected(consumer.live_entry_receipt_path(digest),
                                                        owner=owner, maximum=8192))
                    except FileNotFoundError:
                        raise LiveEntryReceiptPending() from None
                    required_pin = receipt.get('profile_sha256') if type(receipt) is dict else None
                if old or required_pin != pin:
                    previous_raw = protected(previous_profile, owner=owner, maximum=16384)
                    if sha256(previous_raw) == required_pin:
                        chosen_profile = previous_profile
                        pin = required_pin
            args = {'native_profile_sha256': pin} if pin is not None else {}
            try:
                prepared = consumer.prepare(digest, now=now, native_profile=chosen_profile,
                                            execution_mode=execution_mode, **args)
            except ContractError as error:
                if (not old and live and prepare_custodied is not None
                        and str(error) == 'native_hub_engine_support_release_mismatch'):
                    prepare_custodied(digest, chosen_profile)
                raise
            need(prepared.get('new_entries_allowed') is True, 'expired_unused_TEST_package')
            if live:
                consumer.check_live_selection(digest, now=now, predecessor=predecessor)
            yield prepared
        except LiveEntryReceiptPending:
            rejected[digest] = PENDING_LIVE_RECEIPT
        except (ContractError, ValueError, KeyError, TypeError) as error:
            reason = type(error).__name__ + ':' + str(error)[:120]
            rejected[digest] = (dict(reason=reason, retry_at=int(now.timestamp()) + MARKET_RECHECK_SECONDS)
                                if reason == MARKET_NOT_TRADING else reason)


def _live_profiles(root, runtime_release):
    from executor.live_ctl import Controller
    from executor.native_prepare_profile import rotation_worker_profile

    configured = Path(Controller(root=root).deployment()['release_root']) / 'live-profile.json'
    selected, pin = rotation_worker_profile(configured, runtime_release, owner=os.geteuid())
    return selected, configured if selected != configured else None, pin


def _market_info():
    url = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
    with urllib.request.urlopen(url, timeout=5) as response:
        raw = response.read(8_000_001)
    # A bad shared observation defers the pass rather than rejecting its packages.
    if len(raw) > 8_000_000:
        raise OSError('native_rotation_public_metadata_size')
    try:
        symbols = json.loads(raw)['symbols']
    except (ValueError, KeyError, TypeError) as error:
        raise OSError('native_rotation_public_metadata_shape') from error
    if (type(symbols) is not list or not symbols
            or any(type(row) is not dict or type(row.get('symbol')) is not str
                   or type(row.get('status')) is not str for row in symbols)):
        raise OSError('native_rotation_public_metadata_shape')
    return symbols


def _market_possible(pairs, market_info):
    """Market eligibility only; the order planner checks actual funds/filters."""
    symbols = market_info()
    for pair in pairs:
        symbol = pair.split('/')[0] + pair.split('/')[1].split(':')[0]
        markets = [s for s in symbols if s['symbol'] == symbol]
        need(len(markets) == 1 and markets[0]['status'] == 'TRADING', 'market_not_trading')


def _prepare_state(supervisor, record):
    from executor import native_recovery_v1 as R
    base = supervisor.consumer.directory / record['package_sha256']
    state, image = base/'state', base/'state.ext4'
    if image.exists():
        # An interrupted, fully prepared candidate may be reused; no formatting,
        # deletion, replacement of a run or clearing of an unknown start.
        need(not any((state/name).exists() for name in
            ('trades.dryrun.sqlite', 'loaded_runtime.json', 'entry_attempts.sqlite3'))
            and not (base/'control/native_current_start_attempt.json').exists(),
            'prepared_state_has_execution')
        supervisor._quota(state)
        need((base/'input/qf_runtime_bootstrap.py').read_bytes() ==
             (Path(supervisor.limits.release_root)/'executor/freqtrade_bootstrap.py').read_bytes(),
             'prepared_bootstrap_changed')
        return
    need(not list(state.iterdir()), 'prepared_state_requires_inspection')
    size = supervisor.limits.state_bytes
    fd = os.open(image, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.ftruncate(fd, size); os.fsync(fd)
    finally:
        os.close(fd)
    command(['/usr/sbin/mkfs.ext4', '-q', '-F', '-m', '0', str(image)])
    name = R.mount_unit_name(str(state))
    unit = Path('/etc/systemd/system')/name
    need(not unit.exists(), 'existing_mount_requires_inspection')
    body = ('[Unit]\nDescription=Quant Fabric current TEST state\nBefore=qf-native-supervisor.service\n'
            '\n[Mount]\nWhat='+str(image)+'\nWhere='+str(state)+
            '\nType=ext4\nOptions=loop,nosuid,nodev,noexec\nTimeoutSec=30\n')
    atomic(unit, body.encode(), mode=0o644)
    requires = Path('/etc/systemd/system/qf-native-supervisor.service.requires')
    requires.mkdir(mode=0o755, exist_ok=True)
    os.symlink('../'+name, requires/name)
    fd = os.open(requires, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    command(['/usr/bin/systemctl', 'daemon-reload'])
    command(['/usr/bin/systemctl', 'start', name])
    need(os.path.ismount(state), 'host_state_mount_not_visible')
    os.chown(state, supervisor.limits.uid, supervisor.limits.uid); state.chmod(0o700)
    tmp = state/'tmp'; tmp.mkdir(mode=0o700)
    os.chown(tmp, supervisor.limits.uid, supervisor.limits.uid)
    (base/'control').mkdir(mode=0o755)
    bootstrap = Path(supervisor.limits.release_root)/'executor/freqtrade_bootstrap.py'
    atomic(base/'input/qf_runtime_bootstrap.py', bootstrap.read_bytes(), mode=0o444)
    from executor.freqtrade_supervisor import _atomic
    _atomic(base/'control/entry_gate.json', {'schema_version': 1,
        'package_sha256': record['package_sha256'], 'run_id': record['run_id'],
        'new_entries_allowed': False, 'reconciliation': 'UNKNOWN',
        'reason': 'PREPARED_WAIT_ORIGINAL_OBSERVER'})
    supervisor._quota(state)


def _policy(supervisor, cfg, record, plan, previous):
    from executor import native_recovery_v1 as R
    from executor.freqtrade_consumer import _json
    old = R.configuration_policy(previous)
    need(old is not None, 'existing_recovery_policy_missing')
    image = supervisor.consumer.directory/record['package_sha256']/'state.ext4'
    st = image.stat()
    history = {p['package_sha256']: p for p in old['historical_state_mounts']}
    # Ordinary account history is discovered through the existing SQL ledger
    # and persistent .mount requirements; it is not copied into every config.
    history.pop(record['package_sha256'], None)
    attempt = _json({'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE',
        'run_id': record['run_id'], 'package_sha256': record['package_sha256'],
        'plan_sha256': plan['plan_sha256'], 'preflight_sha256': sha256(_json(cfg['preflight']))})
    return dict(old, selected_package_sha256=record['package_sha256'],
        run_id=record['run_id'], record_sha256=sha256(R.encoded(record)),
        immutable_configuration_sha256=sha256(R.encoded(R.immutable_configuration(cfg))),
        original_boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
        original_start_attempt=R.pin(attempt), state_image_bytes=st.st_size,
        state_image_identity={'dev': st.st_dev, 'inode': st.st_ino},
        historical_state_mounts=list(history.values()),
        execution_release_root=supervisor.limits.release_root,
        execution_manifest_pin=R.pin((Path(supervisor.limits.release_root)/'SOURCE_MANIFEST.json').read_bytes()),
        execution_custody_pin=R.pin((Path(supervisor.limits.release_root)/'SOURCE_CUSTODY_RECEIPT.json').read_bytes()))


def transition_path(directory):
    return Path(directory)/'native_test_rotation.json'


def _live_selection_switch(controller, record):
    switch = controller.state()
    need(switch['manage_existing'] and switch.get('source_commit') == record['account_gate_scope']['source_commit'],
         'live_rotation_source')
    return switch


def sync_live_selection(consumer,digest):
    from executor import freqtrade_native_supervisor as N
    if N.EXECUTION_ENVIRONMENT!='LIVE':return
    from executor.live_ctl import Controller
    from executor.account_native_client import atomic as update
    controller=Controller()
    with controller.lock():
        with consumer.connect()as c:
            row=c.execute('SELECT record FROM runs WHERE digest=?',(digest,)).fetchone()
        need(row is not None,'live_selected_record_missing')
        following=json.loads(row[0]);switch=_live_selection_switch(controller,following)
        switch.update(package_sha256=digest,run_id=following['run_id'])
        update(controller.switch,switch);controller.worker_switch(switch)


def retain_failed_start_retirement(consumer,event):
    """Keep the original retirement protocol beside its run across later rotations."""
    if event.get('reason')!='FAILED_UNINITIALIZED_START' or 'retained_start_identity_sha256'not in event:return
    from executor import freqtrade_native_supervisor as N
    base=consumer.directory/event['old'];control=base/'control'
    with consumer.connect()as c:
        row=c.execute('SELECT record,status FROM runs WHERE digest=?',(event['old'],)).fetchone()
    need(row is not None and row[1]=='STOPPED','retirement_SQL_unknown')
    raw=row[0].encode()if isinstance(row[0],str)else row[0];record=json.loads(raw)
    need(sha256(raw)==event['retained_record_sha256'],'retirement_record_changed')
    def ref(body):return dict(bytes=len(body),sha256=sha256(body),raw_b64=base64.b64encode(body).decode())
    attempt=N._read(control/'native_current_start_attempt.json');fault=N._read(control/'native_supervisor_fault.json')
    venue=N._read(control/'failed_uninitialized_venue.json')
    need(sha256(attempt)==event['retained_attempt_sha256']and sha256(fault)==event['retained_fault_sha256']
         and sha256(venue)==event['venue_original']['sha256'],'retirement_original_changed')
    originals=dict(rotation=ref(canonical(dict(event,phase='SELECTED'))),attempt=ref(attempt),fault=ref(fault),venue=ref(venue))
    if 'initialized_journal'in event:
        from producer.macos_backup_v1 import hub_empty_native_journal
        journal=base/'state/entry_attempts.sqlite3';pin=event['initialized_journal']
        need(hub_empty_native_journal(journal,pin['owner'])==pin,'retirement_journal_changed')
        body=journal.read_bytes();need(sha256(body)==pin['sha256'],'retirement_journal_changed')
        originals['journal']=ref(body)
    packet=dict(schema='qf.backup-never-loaded-retirement.v1',kind=event['reason'],run_id=record['run_id'],
                package_sha256=event['old'],record_sha256=sha256(raw),originals=originals)
    path=control/'backup_never_loaded_retirement.json';body=canonical(packet)
    if path.exists():need(N._read(path)==body,'retirement_packet_changed')
    else:atomic(path,body)


def _completed_selection_has_same_net_writer(consumer, connection, event, after, actual):
    """Recognize a protected worker generation on the already-selected live run."""
    from executor import freqtrade_native_supervisor as N

    previous, current = strict_json(after), strict_json(actual)
    if not isinstance(previous, dict) or not isinstance(current, dict):
        return False
    if {k: v for k, v in previous.items() if k not in ('limits', 'preflight')} != {
            k: v for k, v in current.items() if k not in ('limits', 'preflight')}:
        return False
    original_proof, proof = previous.get('preflight', {}), current.get('preflight', {})
    if (not isinstance(original_proof, dict) or not isinstance(proof, dict)
            or not isinstance(proof.get('live_net_worker_sha256'), str)
            or not N.HEX.fullmatch(proof['live_net_worker_sha256'])
            or previous.get('selected_package_sha256') != event['next']
            or original_proof.get('schema') != 'native_current_LIVE_runtime_v1'
            or any(proof.get(key) != original_proof.get(key) for key in ('schema', 'run_id', 'package_sha256'))
            or proof.get('package_sha256') != event['next']):
        return False
    original_limits, limits = previous.get('limits', {}), current.get('limits', {})
    changed = {'release_root', 'collector_source_sha256', 'local_preflight_sha256', 'cpu_millis'}
    if (not isinstance(original_limits, dict) or not isinstance(limits, dict)
            or {k: v for k, v in original_limits.items() if k not in changed}
            != {k: v for k, v in limits.items() if k not in changed}):
        return False
    row = connection.execute('SELECT record FROM runs WHERE digest=?', (event['next'],)).fetchone()
    record = consumer._authoritative(json.loads(row[0]))
    if (record.get('run_id') != proof['run_id'] or record.get('package_sha256') != event['next']):
        return False
    supervisor = N._configured_supervisor(consumer, current)
    if original_limits.get('cpu_millis') != limits.get('cpu_millis'):
        supervisor._net_worker_artifacts(record, require_cpu_binding=True)
    supervisor._preflight(record, supervisor.plan(record), proof)
    return True


def finish_committed_selection(consumer, *, retiring_digest=None):
    """Recover the SQLite/rename boundary by reading it, never by re-stopping."""
    from executor import freqtrade_native_supervisor as N
    path = transition_path(consumer.directory)
    if not path.exists():
        return
    event = json.loads(N._read(path))
    if retiring_digest is not None and (event.get('old') != retiring_digest
            or event.get('reason') != 'SIGNED_RETIREMENT_FLAT'):
        return
    if event.get('phase') in ('STOP_INTENT', 'OLD_NEEDS_SAME_RUN_MANAGEMENT'):
        need(N._read(N.CONFIG) == base64.b64decode(event['before'], validate=True), 'old_selection_changed')
        save(path, dict(event, phase='WAIT_PACKAGE', stop_intent_recovered_to_same_run=True))
        return
    if event.get('phase') not in ('SELECTION_COMMIT_INTENT', 'SELECTED'):
        return
    before = base64.b64decode(event['before'], validate=True)
    after = base64.b64decode(event['after'], validate=True)
    actual = N._read(N.CONFIG)
    from executor.live_selection_v1 import selection_lock
    live = N.EXECUTION_ENVIRONMENT == 'LIVE'
    committed_proof = event.get('live_entry_admission_sha256')
    with (selection_lock(N.ROOT)if live else nullcontext()),consumer.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old = c.execute('SELECT status FROM runs WHERE digest=?', (event['old'],)).fetchone()
        new = c.execute('SELECT status FROM runs WHERE digest=?', (event['next'],)).fetchone()
        if (live and actual not in (before, after) and event['phase'] == 'SELECTED' and old == ('STOPPED',)
                and new is not None and new[0] in ('STARTING', 'RUNNING', 'UNVERIFIED')
                and _completed_selection_has_same_net_writer(consumer, c, event, after, actual)):
            if event.get('reason') == 'SIGNED_RETIREMENT_FLAT':
                check_retirement_cutover(event, committed_proof, event['retirement_committed_at'])
            return
        need(actual in (before, after), 'selection_unknown_changed')
        if live and old == ('STOPPED',) and event.get('reason') == 'SIGNED_RETIREMENT_FLAT':
            check_retirement_cutover(event, committed_proof, event['retirement_committed_at'])
        if actual == before:
            if old == ('STOPPED',) and new == ('PREPARED',):
                if live:
                    consumer.check_live_selection(event['next'], predecessor=event['old'], connection=c,
                                                  committed_proof_sha256=committed_proof)
                atomic(N.CONFIG, after, before=before)
            else:
                # The SQL transaction did not commit; leave the original run selected.
                need(old is not None and old[0] in ('RUNNING', 'STARTING', 'UNVERIFIED'),
                     'selection_SQL_unknown')
                save(path, dict(event, phase='WAIT_PACKAGE', SQL_rollback_resumed_same_run=True))
                return
        else:
            need(old == ('STOPPED',) and new is not None, 'selected_SQL_unknown')
            if live and new == ('PREPARED',):
                consumer.check_live_selection(event['next'], predecessor=event['old'], connection=c,
                                              committed_proof_sha256=committed_proof)
    if event['phase'] != 'SELECTED':
        save(path, dict(event, phase='SELECTED'))
    sync_live_selection(consumer,event['next'])
    retain_failed_start_retirement(consumer,dict(event,phase='SELECTED'))


def consider_uninitialized_failure(supervisor, record, local_preflight, *, now=None):
    """Retire an uninitialized, quiet LIVE failure through the original selection.

    Never reset its budget or reuse its start intent. Any initialized journal
    must be exactly the empty original LIVE initializer, retained unchanged.
    """
    from executor import freqtrade_native_supervisor as N
    from executor.native_recovery_v1 import _quiet
    from executor.live_account_v1 import LiveAccountRoot
    from executor.live_selection_v1 import selection_lock
    from producer.macos_backup_v1 import hub_empty_native_journal, Refusal
    now = now or datetime.now(timezone.utc)
    if (record.get('mode') != 'LIVE' or record.get('account_execution_role') != 'ORIGINAL_STRATEGY'
            or now.timestamp() < getattr(supervisor, '_rotation_retry_at', 0)):
        return None
    supervisor._rotation_retry_at = now.timestamp()+300
    base = supervisor.consumer.directory/record['package_sha256']
    def has_native_history():
        return any(os.path.lexists(str(base/'state'/name)+suffix)
                   for name in ('loaded_runtime.json', 'guardian_heartbeat.json', 'trades.live.sqlite', 'trades.dryrun.sqlite')
                   for suffix in ('', '-wal', '-shm', '-journal'))
    if has_native_history():return None
    journal=base/'state/entry_attempts.sqlite3'
    def empty_journal():
        if not os.path.lexists(journal):
            need(not any(os.path.lexists(str(journal)+s)for s in('-wal','-shm','-journal')),'failed_start_has_native_history')
            return None
        need(record['account_gate_scope'].get('entry_mode')=='STRATEGY','failed_start_not_strategy_initializer')
        return hub_empty_native_journal(journal,supervisor.limits.uid)
    try:journal_pin=empty_journal()
    except (Refusal,ValueError,TypeError,OSError):return None
    fs = os.statvfs(supervisor.consumer.directory)
    if fs.f_bavail*fs.f_frsize < supervisor.limits.state_bytes+8_000_000:return None
    fault_raw = N._read(base/'control/native_supervisor_fault.json')
    fault = json.loads(fault_raw)
    need(fault.get('run_id') == record['run_id'] and fault.get('start_branch_paused') is True
         and fault.get('start_failures', 0) >= 2
         and fault.get('start_identity_sha256') == N._start_identity(supervisor.limits, local_preflight),
         'failed_start_identity_changed')
    cfgraw = N._read(N.CONFIG); cfg = json.loads(cfgraw)
    need(cfg['selected_package_sha256'] == record['package_sha256'], 'selection_changed')

    def unused():
        _quiet(supervisor, record)
        supervisor._quota(base/'state')  # A missing mount cannot hide an old DB.
        need(not has_native_history(), 'failed_start_has_native_history')
        if N._read(base/'control/native_supervisor_fault.json')!=fault_raw:return None
        supervisor.consumer._authoritative(record)
        need(empty_journal()==journal_pin,'failed_start_journal_changed')
        attempt_raw = N._read(base/'control/native_current_start_attempt.json')
        attempt = json.loads(attempt_raw)
        need(attempt == {'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE',
             'run_id': record['run_id'], 'package_sha256': record['package_sha256'],
             'plan_sha256': local_preflight['plan_sha256'],
             'preflight_sha256': sha256(N._json(local_preflight))}, 'failed_start_attempt_changed')
        return sha256(attempt_raw)

    attempt_sha = unused()
    if attempt_sha is None:return None
    with supervisor.consumer.connect() as c:
        need(c.execute('SELECT status FROM runs WHERE digest=?', (record['package_sha256'],)).fetchone()
             == ('UNVERIFIED',), 'failed_start_slot_changed')
        need(c.execute('SELECT COUNT(*) FROM order_events WHERE run_id=?', (record['run_id'],)).fetchone()[0] == 0,
             'failed_start_has_order_history')
        old_record_db=c.execute('SELECT record FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone()[0]
        old_record_raw=old_record_db
        if isinstance(old_record_raw,str):old_record_raw=old_record_raw.encode()
    path = transition_path(supervisor.consumer.directory)
    prior = json.loads(N._read(path)) if path.exists() else {}
    rejected = prior.get('rejected', {}) if prior.get('old') == record['package_sha256'] else {}
    source = Path(__file__).resolve().parent.parent
    profile, previous_profile, profile_sha256 = _live_profiles(N.ROOT, source)
    prepared = _candidate(supervisor.consumer, profile, now, rejected,
                          execution_mode='LIVE', previous_profile=previous_profile,
                          profile_sha256=profile_sha256, predecessor=record['package_sha256'])
    if prepared is None:
        waiting = dict(old=record['package_sha256'], phase='WAIT_PACKAGE',
                       reason='FAILED_UNINITIALIZED_START', rejected=rejected)
        if waiting != prior:save(path, waiting)
        return None
    following = supervisor.consumer._authoritative(prepared)
    need(following['account_gate_scope'] == dict(record['account_gate_scope'],
         package_sha256=following['package_sha256'], run_id=following['run_id']),
         'failed_start_account_policy_changed')
    limits = replace(supervisor.limits, release_root=str(source),
                     collector_source_sha256=sha256((source/'executor/freqtrade_supervisor.py').read_bytes()))
    next_supervisor = N.NativeSupervisor(supervisor.consumer, limits)
    _prepare_state(next_supervisor, following)
    plan = next_supervisor.plan(following)
    proof = runtime_configuration(following, plan, limits)
    limits = replace(limits, local_preflight_sha256=sha256(N._json(proof)))
    nextcfg = dict(selected_package_sha256=following['package_sha256'], limits=asdict(limits), preflight=proof)
    if 'commission_source' in cfg:nextcfg['commission_source'] = cfg['commission_source']
    with open(supervisor.consumer.directory/'single_bot.lock', 'rb') as lock, selection_lock(N.ROOT):
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current_attempt=unused()
        if current_attempt is None:return None
        need(N._read(N.CONFIG) == cfgraw and current_attempt == attempt_sha, 'failed_start_CAS_changed')
        account = LiveAccountRoot(supervisor.consumer, record, worker_uid=supervisor.limits.uid)
        need(account.enabled(), 'live_failed_start_not_armed')
        def no_intents():
            with account.gate.tx() as c:
                need(c.execute("SELECT COUNT(*) FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",
                               (account.gate.scope,)).fetchone()[0] == 0, 'live_unsettled_intent_blocks_rotation')
                need(c.execute("SELECT COUNT(*) FROM account_gate_intents WHERE scope=? AND (json_extract(body,'$.run_id')=? OR json_extract(body,'$.package_sha256')=?)",
                               (account.gate.scope, record['run_id'], record['package_sha256'])).fetchone()[0] == 0,
                     'failed_start_has_intent_history')
        no_intents()
        reader = account.reader_factory(account.cfg['credentials_file'],
                                        credential_identity=account.cfg['credentials_identity'])
        conditional = reader.require_no_conditional_orders()
        venue = reader.snapshot()  # Original GET-only client; absence is not a zero.
        need(venue['modes_ok'] is True and not venue['positions'] and not venue['open_orders'],
             'live_failed_start_venue_not_flat')
        no_intents()
        current_attempt=unused()
        if current_attempt is None:return None
        need(current_attempt == attempt_sha and N._read(N.CONFIG) == cfgraw, 'failed_start_CAS_changed')
        venue_raw = N._json(dict(observed_at=venue['observed_at'], original_sources=reader.sources,
                                 conditional_orders_source=conditional))
        venue_path = base/'control/failed_uninitialized_venue.json'
        atomic(venue_path, venue_raw)
        event = dict(old=record['package_sha256'], next=following['package_sha256'],
                     reason='FAILED_UNINITIALIZED_START', at=now.isoformat(), phase='SELECTION_COMMIT_INTENT',
                     before=base64.b64encode(cfgraw).decode(), after=base64.b64encode(N._json(nextcfg)).decode(),
                     retained_attempt_sha256=attempt_sha, retained_fault_sha256=sha256(N._read(base/'control/native_supervisor_fault.json')),
                     retained_record_sha256=sha256(old_record_raw),
                     retained_start_identity_sha256=N._start_identity(supervisor.limits,local_preflight),
                     venue_original=dict(path=str(venue_path), bytes=len(venue_raw), sha256=sha256(venue_raw)))
        if journal_pin is not None:event['initialized_journal']=journal_pin
        with supervisor.consumer.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            event['live_entry_admission_sha256'] = supervisor.consumer.check_live_selection(
                following['package_sha256'], predecessor=record['package_sha256'], connection=c)
            save(path, event)
            changed = c.execute("UPDATE runs SET status='STOPPED' WHERE digest=? AND status='UNVERIFIED' AND record=?",
                                (record['package_sha256'],old_record_db)).rowcount
            need(changed == 1, 'failed_start_slot_changed')
        atomic(N.CONFIG, N._json(nextcfg), before=cfgraw)
        sync_live_selection(supervisor.consumer, following['package_sha256'])
        save(path, dict(event, phase='SELECTED'))
        retain_failed_start_retirement(supervisor.consumer,dict(event,phase='SELECTED'))
    return following, nextcfg


def _consider_held_test(supervisor, writer, observed, now):
    """At the three-close checkpoint, keep the existing TEST unit and all orders on A."""
    from executor import freqtrade_native_supervisor as N
    from executor.account_native_root import NativeAccountRoot
    snapshot, control = observed['native_snapshot'], observed['control']
    if (writer.get('mode')!='DRYRUN' or writer.get('params_mode')!='OFFICIAL_SIDECAR'
            or writer.get('daily_execution_role') or 'account_policy' in writer.get('account_gate_scope',{})
            or (snapshot['completed_rounds']<3 and now<timestamp(writer['expires_at']))
            or not any(t['is_open'] for t in snapshot['trades'])
            or any(o['ft_is_open'] for o in snapshot['orders']) or control.get('capacity_blocker')
            or getattr(supervisor,'_held_incompatible_writer',None)==writer['run_id']
            or now.timestamp()<getattr(supervisor,'_held_check_after',0)):
        return
    local=now.astimezone(timezone(timedelta(hours=9)))
    if (6,30)<=(local.hour,local.minute)<(7,30):return
    supervisor._held_check_after=now.timestamp()+5
    if getattr(supervisor,'_held_writer',None)!=writer['run_id']:
        supervisor._held_writer,supervisor._held_rejected=writer['run_id'],{}
    try:
        previous = control.get('account_gate', {}).get('entry_source')
        if previous is not None:
            need(isinstance(previous, dict), 'held_TEST_invalid_entry_source')
            if (previous.get('entry_authority_version') != 1
                    or previous.get('writer_run_id') != writer['run_id']
                    or now < timestamp(previous['expires_at'])):
                return
        # Public market preflight and candidate preparation precede the existing
        # account-slot lock. The authoritative selection is checked again below.
        profile=Path(__file__).resolve().parents[1]/'ordinary-test-profile.json'
        candidate=_candidate(supervisor.consumer,profile,now,supervisor._held_rejected)
        if candidate is None:return
        with open(supervisor.consumer.directory/'single_bot.lock','rb') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            need(json.loads(N._read(N.CONFIG))['selected_package_sha256']==writer['package_sha256'],
                 'selection_changed')
            account=NativeAccountRoot(supervisor.consumer,writer,worker_uid=supervisor.limits.uid)
            try:
                account.select_equivalent_entry(candidate, expected_previous=previous)
            except ContractError as err:
                if str(err)=='held_TEST_entry_recipe_changed':
                    supervisor._held_rejected[candidate['package_sha256']]=str(err)
                elif str(err)=='held_TEST_writer_support_changed':
                    supervisor._held_incompatible_writer=writer['run_id']
                    raise
                else:
                    raise
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as err:
        # A selection failure leaves the one existing writer/exit observer intact.
        reason=str(err) if isinstance(err,ContractError) else type(err).__name__
        if reason!=getattr(supervisor,'_held_selection_error',None):
            logging.getLogger(__name__).warning('Held TEST entry selection deferred: %s',reason)
            supervisor._held_selection_error=reason


def _next_market_network(supervisor, record, configuration, now):
    """An exact Root-supplied destination renewal for one retiring LIVE run."""
    from executor import freqtrade_native_supervisor as N

    if record["mode"] != "LIVE":
        return None
    path = N.CONFIG.with_name("native_next_network-" + record["package_sha256"] + ".json")
    if not os.path.lexists(path):
        return None
    raw = N._read(path, maximum=4096)
    value = json.loads(raw)
    need(isinstance(value, dict) and set(value) == {
        "run_id", "before_config_sha256", "hosts_sha256", "observed_at", "valid_until",
    }, "network_transition_fields")
    need(value["run_id"] == record["run_id"]
         and value["before_config_sha256"] == sha256(configuration), "network_transition_predecessor")
    observed, expires = utc(value["observed_at"]), utc(value["valid_until"])
    need(observed <= now < expires <= observed + timedelta(minutes=30), "network_transition_freshness")
    digest = value["hosts_sha256"]
    old = supervisor.limits
    need(isinstance(digest, str) and N.HEX.fullmatch(digest)
         and digest != old.hosts_sha256, "network_transition_hosts_identity")
    hosts = N.CONFIG.with_name("native-market-" + digest + ".hosts")

    def bindings(content):
        aliases, addresses = set(), set()
        for line in content.decode("ascii").splitlines():
            fields = line.partition("#")[0].split()
            if fields:
                need(len(fields) >= 2, "network_transition_hosts_shape")
                ip = N._public_ip(fields[0])
                need(ip.version == 4, "network_transition_hosts_ipv4")
                addresses.add(fields[0])
                aliases.update(fields[1:])
        return aliases, addresses

    before, _ = bindings(N._read(old.hosts_path))
    after, allowed = bindings(N._read(hosts))
    need(after == before, "network_transition_alias_scope")
    suffix = digest[:14].upper()
    limits = replace(old, hosts_path=str(hosts), hosts_sha256=digest,
                     allowed_binance_ips=tuple(sorted(allowed)),
                     ipv4_chain="QF_M4_" + suffix, ipv6_chain="QF_M6_" + suffix)
    need({limits.ipv4_chain, limits.ipv6_chain}.isdisjoint({old.ipv4_chain, old.ipv6_chain}),
         "network_transition_new_chain_required")
    limits.validate()
    N.NativeSupervisor(supervisor.consumer, limits)._network_files()
    return path, raw, expires, limits


def _market_network_current(network, next_supervisor, *, reserve_seconds=0):
    from executor import freqtrade_native_supervisor as N

    path, raw, expires, _ = network
    try:
        if datetime.now(timezone.utc) + timedelta(seconds=reserve_seconds) >= expires or N._read(path, maximum=4096) != raw:
            return False
        next_supervisor._network_files()
        return True
    except (OSError, ValueError):
        return False


def _dispatch_deferred_development(supervisor, controller, record, base, deferred):
    from executor.account_native_client import read_fixed
    from executor.native_development_custody import defer_retry, schedule_development

    gate_path = base / 'control/entry_gate.json'
    if not deferred or read_fixed(gate_path, os.geteuid(), 50_000).get('new_entries_allowed') is not True:
        return
    for package, selected in deferred:
        try:
            scheduled = schedule_development(supervisor, controller, record, package, selected)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            defer_retry(supervisor, package, monotonic())
            logging.getLogger(__name__).warning('native development dispatch package=%s error_type=%s',
                                                package, type(error).__name__)
            continue
        if scheduled:
            break


def _replenish_signed_net(supervisor, record, base, now):
    """Feed the existing signed-net writer without entering the stop/start path."""
    from executor import freqtrade_native_supervisor as N
    from executor.account_native_client import read_fixed
    from executor.live_account_v1 import LiveAccountRoot
    from executor.live_ctl import Controller
    from executor.live_selection_v1 import selection_lock

    if (getattr(supervisor, '_development_prepare', None) is not None
            or now.timestamp() < getattr(supervisor, '_rule_replenish_at', 0)):
        return
    supervisor._rule_replenish_at = now.timestamp()+30
    consumer = supervisor.consumer
    account = LiveAccountRoot(consumer,record,worker_uid=supervisor.limits.uid)
    if not account.enabled():
        return
    skip = account.previously_published_rules() | {record['package_sha256']}
    profile, previous, pin = _live_profiles(N.ROOT,Path(__file__).resolve().parent.parent)
    controller = Controller(root=N.ROOT)
    deferred = []
    candidates = [prepared['package_sha256'] for prepared in _candidates(consumer,profile,now,{},
        execution_mode='LIVE',previous_profile=previous,profile_sha256=pin,
        predecessor=record['package_sha256'],skip=skip,
        prepare_custodied=lambda package, selected: deferred.append((package, selected)))]
    if not candidates:
        _dispatch_deferred_development(supervisor, controller, record, base, deferred)
        return
    lock_fd = os.open(consumer.directory/'single_bot.lock',os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(lock_fd,'rb') as lock, controller.lock(blocking=False), selection_lock(N.ROOT):
        info = os.fstat(lock.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1
             and not info.st_mode & 0o022,'rule_original_single_bot_lock')
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        selected = controller.state()
        if (selected.get('phase') != 'ON' or selected.get('enabled') is not True
                or selected.get('run_id') != record['run_id']
                or selected.get('package_sha256') != record['package_sha256']):
            return
        path = transition_path(consumer.directory)
        prior = read_fixed(path,os.geteuid(),200_000) if path.exists() else {}
        if prior.get('old') == record['package_sha256'] and prior.get('phase') not in ('WAIT_PACKAGE','CANDIDATE_REJECTED'):
            return
        gate = read_fixed(base/'control/entry_gate.json',os.geteuid(),50_000)
        loaded = read_fixed(base/'state/loaded_runtime.json',supervisor.limits.uid,50_000)
        supervisor.check_loaded_process(record,loaded)
        if not all(loaded.get(key) is True for key in ('live_rule_input_reader_v1',
                   'live_rule_native_validation_v1','live_target_native_permit_v1')):
            return
        result = account.replenish_rule_inputs(gate, candidates, report_waiting=True)
    if result is not None and set(result.get('waiting_same_rule', ())) == set(candidates):
        _dispatch_deferred_development(supervisor, controller, record, base, deferred)


def consider(supervisor, record, observed, *, now=None):
    """Return a selected successor, or keep the exact current run unchanged."""
    from executor import freqtrade_native_supervisor as N
    from executor.freqtrade_consumer import _json
    from executor.freqtrade_supervisor import collect_native, risk_control, public_quotes, _atomic
    from executor.account_native_root import NativeAccountRoot
    now = now or datetime.now(timezone.utc)
    if now.timestamp() < getattr(supervisor, '_rotation_retry_at', 0):return None
    if (record.get('account_execution_role') != 'ORIGINAL_STRATEGY'
            or observed['control'].get('reconciliation') != 'PASS'):
        return None
    base = supervisor.consumer.directory/record['package_sha256']
    retirement = observed['control'].get('live_retirement') if record.get('mode') == 'LIVE' else None
    if record.get('mode') == 'LIVE' and retirement is None:
        from executor.account_native_client import net_activation_enabled

        if net_activation_enabled(base/'control/entry_gate.json',os.geteuid(),record):
            if not any(observed['control'].get(key) for key in
                       ('live_retirement_hold','live_retirement_error','capacity_blocker')):
                _replenish_signed_net(supervisor,record,base,now)
            return None
        if observed['control'].get('live_rule_execution') == 'SIGNED_NET_TARGET_V1':
            return None
    anchor = base/'control/native_rotation_clock.json'
    if not anchor.exists():
        loaded = json.loads(N._read(base/'state/loaded_runtime.json', owner=supervisor.limits.uid))
        save(anchor, {'run_id': record['run_id'], 'started_at': loaded['started_at']})
    clock = json.loads(N._read(anchor))
    need(clock['run_id'] == record['run_id'], 'clock_run_changed')
    reason = due(observed['native_snapshot'], clock['started_at'], now, record.get('expires_at'))
    snapshot = observed['native_snapshot']
    if record.get('mode') == 'LIVE' and retirement is None and observed['control'].get('live_retirement_hold') is True:
        return None
    if retirement:
        if (not utc(retirement['execute_at']) <= now < utc(retirement['expires_at'])
                or any(t['is_open'] for t in snapshot['trades'])
                or any(o['ft_is_open'] for o in snapshot['orders'])):
            return None
        reason = 'SIGNED_RETIREMENT_FLAT'
    first_multi = (reason is None and len(record.get('pairs', [])) == 1
        and not any(t['is_open'] for t in snapshot['trades'])
        and not any(o['ft_is_open'] for o in snapshot['orders']))
    if reason is None and not first_multi:
        _consider_held_test(supervisor, record, observed, now)
        return None
    if first_multi:
        reason = 'FIRST_MULTI_COIN_PACKAGE'
    local = now.astimezone(timezone(timedelta(hours=9)))
    if (local.hour, local.minute) >= (6, 30) and (local.hour, local.minute) < (7, 30):
        return None
    cfgraw = N._read(N.CONFIG); cfg = json.loads(cfgraw)
    need(cfg['selected_package_sha256'] == record['package_sha256'], 'selection_changed')
    path = transition_path(supervisor.consumer.directory)
    prior = json.loads(N._read(path)) if path.exists() else {}
    if prior.get('old') == record['package_sha256'] and prior.get('phase') not in ('WAIT_PACKAGE', 'CANDIDATE_REJECTED'):
        # Any actual send has a persistent intent. Inspect it before another send.
        return None
    rejected = prior.get('rejected', {}) if prior.get('old') == record['package_sha256'] else {}
    source_root = Path(__file__).resolve().parent.parent
    live=record['mode']=='LIVE'
    previous_profile = profile_sha256 = None
    if live:
        profile, previous_profile, profile_sha256 = _live_profiles(N.ROOT, source_root)
    else:
        profile = source_root / 'ordinary-test-profile.json'
    fs = os.statvfs(supervisor.consumer.directory)
    if observed['control'].get('capacity_blocker') or fs.f_bavail*fs.f_frsize < supervisor.limits.state_bytes+8_000_000:
        return None
    try:
        network = _next_market_network(supervisor, record, cfgraw, now)
    except (OSError, ValueError, KeyError, TypeError):
        # Defer before inspecting or rejecting a signed package. The existing
        # run keeps its original network and continues managing its account.
        supervisor._rotation_retry_at = now.timestamp() + 5
        return None
    prepared = _candidate(supervisor.consumer, profile, now, rejected, execution_mode=record['mode'],
                          minimum_pairs=2 if first_multi else 1, previous_profile=previous_profile,
                          profile_sha256=profile_sha256, predecessor=record['package_sha256'] if live else None,
                          selected_digest=retirement['successor_package_sha256'] if reason == 'SIGNED_RETIREMENT_FLAT' else None)
    if prepared is None:
        waiting = {'old': record['package_sha256'], 'phase': 'WAIT_PACKAGE', 'reason': reason,
                   'rejected': rejected}
        if waiting != prior:
            save(path, waiting)
        supervisor._rotation_retry_at = now.timestamp()+5
        return None
    following = supervisor.consumer._authoritative(prepared)
    if first_multi:
        need(len(following['pairs']) >= 2, 'first_multi_candidate')
    try:
        limits = replace(network[3] if network else supervisor.limits, release_root=str(source_root),
                         collector_source_sha256=sha256((source_root/'executor/freqtrade_supervisor.py').read_bytes()))
        next_supervisor = N.NativeSupervisor(supervisor.consumer, limits)
        _prepare_state(next_supervisor, following)
        plan = next_supervisor.plan(following)
        proof = runtime_configuration(following, plan, limits)
        limits = replace(limits, local_preflight_sha256=sha256(_json(proof)))
        nextcfg = {'selected_package_sha256': following['package_sha256'],
                   'limits': asdict(limits), 'preflight': proof}
        if 'commission_source'in cfg:nextcfg['commission_source']=cfg['commission_source']
        next_supervisor.limits = limits
        if not live:nextcfg['recovery_policy'] = _policy(next_supervisor, nextcfg, following, plan, cfg)
    except Exception as error:
        if network and not _market_network_current(network, N.NativeSupervisor(supervisor.consumer, network[3])):
            return None
        rejected[following['package_sha256']] = type(error).__name__
        save(path, {'old': record['package_sha256'], 'phase': 'CANDIDATE_REJECTED',
                    'reason': reason, 'rejected': rejected})
        return None
    unit = 'qf-native-'+record['run_id']+'.service'
    from executor.live_selection_v1 import selection_lock
    with open(supervisor.consumer.directory/'single_bot.lock', 'rb') as lock, (selection_lock(N.ROOT)if live else nullcontext()):
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if live and retirement is None and net_activation_enabled(base/'control/entry_gate.json',os.geteuid(),record):
            return None
        need(N._read(N.CONFIG) == cfgraw, 'selection_CAS_changed')
        stop_timeout = 120
        if network and not _market_network_current(network, next_supervisor, reserve_seconds=stop_timeout + 30):
            return None
        with supervisor.consumer.connect()as c:
            old_status=c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone()
        need(old_status==('RUNNING',)or not live and old_status==('UNVERIFIED',),'old_slot_CAS_changed')
        fresh = collect_native(base/'state', record)
        if ((not first_multi and reason != 'SIGNED_RETIREMENT_FLAT'
             and due(fresh, clock['started_at'], now, record.get('expires_at')) is None)
                or any(t['is_open'] for t in fresh['trades'])
                or any(o['ft_is_open'] for o in fresh['orders'])):
            return None
        if not live:need(observed['control']['account_gate']['live_enabled'] is False, 'money_must_be_OFF')
        else:
            from executor.live_account_v1 import LiveAccountRoot
            from executor.live_ctl import Controller
            from executor.position_policy import policy_for
            account=LiveAccountRoot(supervisor.consumer,record,worker_uid=supervisor.limits.uid)
            with account.gate.tx()as c:
                need(c.execute("SELECT COUNT(*) FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(account.gate.scope,)).fetchone()[0]==0,'live_unsettled_intent_blocks_rotation')
            # Leave the predecessor running if the verified successor cannot
            # stay eligible through the existing stop and reconciliation budget.
            try:
                old_scope, next_scope = (item['account_gate_scope'] for item in (record, following))
                scope_fields = ('environment', 'exchange', 'account_id', 'credentials_file',
                                'credentials_identity', 'live_switch_file', 'source_commit')
                need(all(old_scope[key] == next_scope[key] for key in scope_fields),
                     'live_account_scope_changed')
                need(policy_for(old_scope) == policy_for(next_scope), 'live_account_policy_changed')
                try:
                    switch = _live_selection_switch(Controller(root=N.ROOT), following)
                    need(switch.get('run_id') == record['run_id'] and
                         switch.get('package_sha256') == record['package_sha256'],
                         'live_rotation_switch_predecessor_changed')
                except (OSError, ValueError, KeyError) as error:
                    # A changing switch says nothing about the signed successor.
                    waiting = {'old': record['package_sha256'], 'phase': 'WAIT_PACKAGE', 'reason': reason,
                               'rejected': rejected, 'wait_detail': type(error).__name__ + ':' + str(error)[:120]}
                    if waiting != prior:
                        save(path, waiting)
                    supervisor._rotation_retry_at = now.timestamp() + 5
                    return None
                try:
                    reader = account.reader_factory(account.cfg['credentials_file'],
                                                    credential_identity=account.cfg['credentials_identity'])
                    conditional = reader.require_no_conditional_orders()
                except (OSError, ValueError, KeyError) as error:
                    # Keep the existing four-field WAIT_PACKAGE maintenance contract.
                    waiting = {'old': record['package_sha256'], 'phase': 'WAIT_PACKAGE',
                               'reason': reason, 'rejected': rejected}
                    if waiting != prior:
                        save(path, waiting)
                    detail = type(error).__name__ + ':' + str(error)[:120]
                    if getattr(supervisor, '_conditional_rotation_wait', None) != detail:
                        logging.getLogger(__name__).warning('LIVE rotation conditional orders unavailable: %s', detail)
                        supervisor._conditional_rotation_wait = detail
                    supervisor._rotation_retry_at = now.timestamp() + 30
                    return None
                supervisor._conditional_rotation_wait = None
                commit_by = datetime.now(timezone.utc) + timedelta(seconds=stop_timeout + 30)
                admission = supervisor.consumer.check_live_selection(following['package_sha256'], now=commit_by,
                                                                     predecessor=record['package_sha256'])
                if reason == 'SIGNED_RETIREMENT_FLAT':
                    check_retirement_cutover({'old': record['package_sha256'], 'next': following['package_sha256'],
                                              'signed_retirement': retirement}, admission, stamp(commit_by))
            except ContractError as error:
                rejected[following['package_sha256']] = (PENDING_LIVE_RECEIPT if isinstance(error, LiveEntryReceiptPending)
                                                         else type(error).__name__ + ':' + str(error)[:120])
                save(path, {'old': record['package_sha256'], 'phase': 'CANDIDATE_REJECTED',
                            'reason': reason, 'rejected': rejected})
                return None
        event = {'old': record['package_sha256'], 'next': following['package_sha256'],
                 'reason': reason, 'at': now.isoformat(), 'phase': 'STOP_INTENT',
                 'before': base64.b64encode(cfgraw).decode(),
                 'after': base64.b64encode(_json(nextcfg)).decode()}
        if live:event['conditional_orders_source'] = conditional
        if reason == 'SIGNED_RETIREMENT_FLAT':
            event['signed_retirement'] = retirement
        save(path, event)
        _atomic(base/'control/entry_gate.json', dict(observed['control'], new_entries_allowed=False))
        command(['/usr/bin/systemctl', 'stop', unit], timeout=stop_timeout)
        row = supervisor._inspect(unit)
        need(row is None or row.get('MainPID') in ('0', 0, None)
             and row.get('ActiveState') != 'active', 'old_writer_not_quiet')
        if old_status==('UNVERIFIED',):
            from executor.native_recovery_v1 import _quiet
            _quiet(supervisor,record)
        final = collect_native(base/'state', record)
        if any(t['is_open'] for t in final['trades']) or any(o['ft_is_open'] for o in final['orders']):
            save(path, dict(event, phase='OLD_NEEDS_SAME_RUN_MANAGEMENT'))
            raise ContractError('native_rotation_racing_fill_resume_same_run')
        if network:
            need(_market_network_current(network, next_supervisor), 'network_transition_changed_after_stop')
        quotes = public_quotes(record['pairs'])
        control = risk_control(final, quotes, record, observed['control'])
        if not live:
            need(control['reconciliation'] == 'PASS', 'final_reconciliation_failed')
            account = NativeAccountRoot(supervisor.consumer, record, worker_uid=supervisor.limits.uid)
        control['account_gate'] = account.update(final, control, public_quotes, quotes=quotes)
        need(control['reconciliation'] == 'PASS', 'final_reconciliation_failed')
        if live:
            with account.gate.tx()as c:
                need(c.execute("SELECT COUNT(*) FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(account.gate.scope,)).fetchone()[0]==0,'live_unsettled_intent_blocks_rotation')
        control['new_entries_allowed'] = False
        _atomic(base/'control/entry_gate.json', control)
        try:
            from executor.feedback_v1 import retain_result_snapshot
            retain_result_snapshot(base, record, final, control)
        except ImportError:
            pass  # The projection does not control the execution lifecycle.
        if network:
            need(_market_network_current(network, next_supervisor), 'network_transition_changed_before_feedback')
        # Persist the final same-run feedback before retiring its observer.
        if os.environ.get('QF_RESEARCH_FEEDBACK_V1') == '1':
            from executor.read_delivery_v1 import persist_feedback_snapshot
            persist_feedback_snapshot(supervisor.consumer, record, final, control)
        if network:
            need(_market_network_current(network, next_supervisor), 'network_transition_changed_before_commit')
        with supervisor.consumer.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if live:
                try:
                    admission = supervisor.consumer.check_live_selection(following['package_sha256'],
                        predecessor=record['package_sha256'], connection=c)
                    if reason == 'SIGNED_RETIREMENT_FLAT':
                        # Preserve the exact checked decision timestamp for SQL/rename recovery.
                        committed_at = stamp(datetime.now(timezone.utc))
                        check_retirement_cutover(event, admission, committed_at)
                        event['retirement_committed_at'] = committed_at
                except ContractError:
                    if reason != 'SIGNED_RETIREMENT_FLAT':
                        raise
                    supervisor._rotation_retry_at = datetime.now(timezone.utc).timestamp() + 30
                    save(path, dict(event, phase='WAIT_PACKAGE', signed_retirement_commit_refused=True))
                    return None
                event['live_entry_admission_sha256'] = admission
            save(path, dict(event, phase='SELECTION_COMMIT_INTENT'))
            changed = c.execute("UPDATE runs SET status='STOPPED' WHERE digest=? AND status=?",
                                (record['package_sha256'],old_status[0])).rowcount
            need(changed == 1, 'old_slot_CAS_changed')
        # Any crash here is reconciled by finish_committed_selection at startup.
        atomic(N.CONFIG, _json(nextcfg), before=cfgraw)
        if live:sync_live_selection(supervisor.consumer,following['package_sha256'])
        save(path, dict(event, phase='SELECTED'))
    return following, nextcfg
