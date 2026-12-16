"""Enrollment and startup for one isolated, unsigned Mini TEST worker."""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from executor.account_native_client import MINI_PAPER_PROFILE, atomic, h, native_paper_engine, paper_run_id, read_fixed, read_fixed_bytes
from executor.freqtrade_consumer import Consumer, _json, parameter_mode
from producer.nr_paper_process import (
    _check_stage, _engine, _loaded_fields, _need, _paper_minimum_opening, _private, _raw, _time,
    check_paper_opening, config_for_worker, core, read_stage,
)


def _access(path, uid, gid, mode, *, directory=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(path, flags | os.O_DIRECTORY if directory else flags)
    try:
        info = os.fstat(fd)
        _need((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
              and info.st_uid in (0, uid) and not info.st_mode & 0o022, 'runtime_access_identity')
        if (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (uid, gid, mode):
            return
        _need(info.st_uid == 0, 'existing_worker_access_changed')
        os.fchmod(fd, mode)
        os.fchown(fd, uid, gid)
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def _lease(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'a+b') as held:
        st = os.fstat(fd)
        _need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not st.st_mode & 0o022, 'worker_lease_inode')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield held


def _registry_rows(store, binding_path, binding, *, restore):
    journal = store.with_name(store.name+'-journal')
    recovery = restore and journal.exists()
    _need(store.resolve() == store and store.stat().st_uid == 0 and store.stat().st_nlink == 1
          and not store.stat().st_mode & 0o022, 'runtime_registry_identity')
    if recovery:
        info = journal.lstat()
        _need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1 and not info.st_mode & 0o022
              and read_fixed(binding_path,0,limit=32000) == binding, 'runtime_recovery_identity')
    # Only the existing Root writer, holding both leases, can perform SQLite's own rollback.
    with closing(sqlite3.connect(store.as_uri()+('?mode=rw' if recovery else '?mode=ro'),uri=True,timeout=.5)) as db:
        return db.execute('SELECT digest,run_id,status,record FROM runs LIMIT 2').fetchall()


def prepare_native(receipt, *, account_policy, simulation_wallet, source_commit, worker_uid, worker_gid, paper_commission=None, entry_sizing=None):
    """Prepare a private registry before the worker starts. A reopen keeps the same record."""
    _need(os.geteuid() == 0 and all(type(i) is int and 0 < i < 2**31 for i in (worker_uid, worker_gid))
          and re.fullmatch('[0-9a-f]{40}', source_commit), 'runtime_installer_identity')
    inputs, public = _check_stage(receipt)
    engine = _engine(public['engine'])
    opening = _paper_minimum_opening(entry_sizing, simulation_wallet)
    check_paper_opening(public, opening)
    base, root = inputs.parent, inputs.parent.parent
    _private(root)
    if paper_commission is not None:
        from producer.nr_paper_fees import check_spec
        check_spec(paper_commission, public, root, require_mount=True)
    run, package = receipt['run_id'], receipt['package_sha256']
    _need(run == paper_run_id(package, public['engine']), 'runtime_run_binding')
    state, control, store = base/'state', base/'control', root/'consumer.sqlite3'
    journal = root/'consumer.sqlite3-journal'
    _need(set(root.iterdir()) <= {base, store, journal, root/'single_bot.lock'}, 'dedicated_registry')
    _need(all(p == p.resolve() for p in (base, inputs, state, control, store, journal)), 'runtime_physical_paths')
    stage_files = {'params.json','config_fragment.json','evidence.json','unsigned.json','public_config.json','staged.json'}
    generated_files = {'loaded.json','binding.json','config.json','account_gate_config.json'}
    with _lease(root/'single_bot.lock'):
        present = {p.name for p in inputs.iterdir()}
        _need(stage_files|{'strategies'} <= present <= stage_files|generated_files|{'strategies'}
              and {p.name for p in (inputs/'strategies').iterdir()} == {'strategy.py'}, 'runtime_input_members')
        if 'loaded.json' in present:
            _need(_raw(inputs/'loaded.json') == core.canonical(_loaded_fields(receipt, public)), 'runtime_resolver_receipt')
        state.mkdir(mode=0o700, exist_ok=True)
        with _lease(state/'worker.lock'):
            cfg = config_for_worker(receipt, account_policy=account_policy, simulation_wallet=simulation_wallet,
                                    paper_commission=paper_commission)
            profile = dict(scope=MINI_PAPER_PROFILE, engine=engine)
            scope = dict(environment='TEST', exchange='binance', account_id=run.upper(), run_id=run,
                         package_sha256=package, live_enabled=False, legacy_run_ids=[],
                         execution_profile_sha256=h(profile), account_policy=account_policy,
                         signal_ttl_seconds=account_policy['signal_ttl_seconds'],
                         simulation_wallet=str(simulation_wallet), adapter_status='TEST_NATIVE_SHARED_BRIDGE_V2',
                         entry_mode='STRATEGY', source_commit=source_commit)
            scope.update(opening)
            params = _raw(inputs/'params.json')
            params_mode = parameter_mode(params, receipt['strategy_class'], _raw(inputs/'strategies/strategy.py'))
            _need(params_mode == 'DEFAULTS', 'runtime_parameter_mode')
            binding = dict(run_id=run, package_sha256=package, pairs=receipt['pairs'],
                           strategy_class=receipt['strategy_class'], strategy_sha256=public['strategy_sha256'],
                           mode='DRYRUN', freqtrade_version_required=public['engine'], execution_profile=profile,
                           execution_profile_sha256=h(profile), expires_at=receipt['expires_at'],
                           native_profile_sha256=h(profile),
                           params_mode=params_mode,
                           params_sha256=core.digest(params), config_sha256=core.digest(core.canonical(cfg)),
                           account_execution_role='ORIGINAL_STRATEGY', account_gate_scope=scope,
                           account_gate_config_sha256=h(scope), daily_support_sha256={},
                           paper_stage_sha256=h(receipt), paper_worker_uid=worker_uid, paper_worker_gid=worker_gid)
            if 'paper_development_request' in public:
                binding['paper_development_request'] = public['paper_development_request']
            if paper_commission is not None:
                binding['paper_commission'] = dict(paper_commission)
            if 'paper_rule' in public:
                from executor.current_commission import REGISTERED_RULE_FEES, read_policy
                from executor.position_policy import RULE_PROBE
                rule = public['paper_rule']
                _need(paper_commission is not None and scope['account_policy']['algorithm'] == RULE_PROBE
                      and scope['account_policy']['rule_probe'] == dict(plan_sha256=rule['plan_sha256'],
                                                                       strategy_sha256=public['strategy_sha256']),
                      'paper_rule_policy_binding')
                tariff = read_policy(public['execution_commission_read'], pairs=receipt['pairs'])
                _need(tariff['mode'] == REGISTERED_RULE_FEES and tariff['plan_sha256'] == rule['plan_sha256']
                      and tariff['plan_valid_until'] == rule['registered_rule']['end'], 'paper_rule_fee_binding')
                binding['paper_rule'] = rule
                binding['paper_rule_commission'] = tariff
            _need(not journal.exists() or store.exists(), 'runtime_recovery_identity')
            if store.exists():
                saved = _registry_rows(store,inputs/'binding.json',binding,restore=True)
                _need(not saved or (len(saved) == 1 and saved[0][:2] == (package, run)
                      and json.loads(saved[0][3]) == binding), 'runtime_registry_conflict')
            core.exclusive(inputs/'binding.json', _json(binding))
            core.exclusive(inputs/'config.json', core.canonical(cfg))
            core.exclusive(inputs/'account_gate_config.json', _json(scope))
            control.mkdir(mode=0o750, exist_ok=True)
            consumer = Consumer(None, root)
            with consumer.connect() as conn:
                conn.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?)',
                             (package, run, 'PREPARED', datetime.now(timezone.utc).isoformat(), _json(binding)))
            from executor.account_native_root import NativeAccountRoot
            NativeAccountRoot(consumer, binding, worker_uid=worker_uid)
            for directory in (root, base, inputs, inputs/'strategies', control):
                _access(directory, 0, worker_gid, 0o750, directory=True)
            for file in [*(inputs/name for name in sorted(stage_files|generated_files) if (inputs/name).exists()),
                         inputs/'strategies/strategy.py']:
                _access(file, 0, worker_gid, 0o440)
            _access(store, 0, worker_gid, 0o640)
            _access(state/'worker.lock', worker_uid, worker_gid, 0o600)
            _access(state/'nr_worker_config.json', worker_uid, worker_gid, 0o600)
            _access(state, worker_uid, worker_gid, 0o700, directory=True)
    return consumer, binding


def expired_native_binding(receipt, *, restore_as=None):
    """Reopen an original RUNNING TEST book for exits under its unchanged expiry."""
    inputs = Path(receipt['input_dir'])
    root = inputs.parent.parent
    binding_path = inputs/'binding.json'
    record = read_fixed(binding_path,0,limit=32000)
    scope = record['account_gate_scope']
    public = read_fixed_bytes(inputs/'public_config.json', 0, 32000)
    _need(core.digest(public) == receipt['public_config_sha256'], 'expired_paper_public_config')
    config = json.loads(public)
    engine = native_paper_engine(record)
    _need(config['engine'] == engine['freqtrade_version']
          and receipt['registered_image'] == engine['image'], 'expired_paper_engine')
    check_paper_opening(config, scope)
    native = inputs.parent/'state/trades.dryrun.sqlite'
    _need(record['mode'] == 'DRYRUN' and scope['environment'] == 'TEST'
          and scope['live_enabled'] is False and scope['legacy_run_ids'] == []
          and record['paper_stage_sha256'] == h(receipt)
          and all(record[k] == receipt[k] for k in ('run_id','package_sha256','expires_at','pairs'))
          and native.is_file() and native.resolve() == native, 'expired_registered_book')
    store = root/'consumer.sqlite3'
    if restore_as is None:
        rows = _registry_rows(store,binding_path,record,restore=False)
    else:
        installer, worker = root/'single_bot.lock', native.with_name('worker.lock')
        _need(os.geteuid() == 0 and restore_as == record and installer.is_file()
              and worker.is_file(), 'expired_book_recovery_identity')
        with _lease(installer), _lease(worker):
            rows = _registry_rows(store,binding_path,record,restore=True)
    _need(rows == [(record['package_sha256'],record['run_id'],'RUNNING',_json(record))], 'expired_registered_book')
    return record


def read_native_stage(state_root, **pins):
    receipt = read_stage(state_root,allow_expired=True,**pins)
    if datetime.now(timezone.utc) >= _time(receipt['expires_at']):
        expired_native_binding(receipt)
    return receipt


@contextmanager
def native_worker(receipt):
    """Enter the existing worker hooks under the sole configured non-root UID."""
    from executor.account_native_ordinary import prepare_ordinary_bridge
    from executor.freqtrade_bootstrap import EntryGuard, install_hooks, process_start_ticks

    inputs = Path(receipt['input_dir'])
    _need(read_native_stage(inputs.parent.parent,run_id=receipt['run_id'],package_sha256=receipt['package_sha256'],
                            prepared_sha256=receipt['prepared_sha256'],
                            public_config_sha256=receipt['public_config_sha256']) == receipt, 'stage_changed')
    base = inputs.parent
    state, gate = base/'state', base/'control/entry_gate.json'
    binding = read_fixed(inputs/'binding.json', 0, limit=32000)
    scope = binding['account_gate_scope']
    check_paper_opening(read_fixed(inputs/'public_config.json', 0), scope)
    worker_uid, worker_gid = binding['paper_worker_uid'], binding['paper_worker_gid']
    _need(os.geteuid() == worker_uid != 0 and os.getegid() == worker_gid != 0
          and scope['environment'] == 'TEST' and scope['live_enabled'] is False
          and binding['mode'] == 'DRYRUN' and binding['paper_stage_sha256'] == h(receipt), 'worker_identity')
    cfg = _raw(inputs/'config.json')
    _need(core.digest(cfg) == binding['config_sha256'], 'worker_config_pin')
    with _lease(state/'worker.lock') as lock:
        user_data = state/'user_data'
        user_data.mkdir(mode=0o700, exist_ok=True)
        process = dict(pid=os.getpid(), start_ticks=process_start_ticks())
        guard = EntryGuard(binding, gate, state, paper_process=process)
        ordinary = prepare_ordinary_bridge(binding, guard, lock, input_root=inputs, control_owner=0)
        install_hooks(binding, guard, ordinary=ordinary, paper_stage=receipt)
        yield binding


def _loaded_worker(consumer, binding, pid):
    _need(os.geteuid() == 0 and type(pid) is int and pid > 1 and binding['mode'] == 'DRYRUN'
          and binding['account_gate_scope']['environment'] == 'TEST', 'load_process')
    engine = native_paper_engine(binding)
    state = Path(consumer.directory)/binding['package_sha256']/'state'
    uid = binding['paper_worker_uid']
    loaded = read_fixed(state/'loaded_runtime.json', uid, limit=32000)
    proc = Path('/proc')/str(pid)
    stat_fields = (proc/'stat').read_text().rsplit(')', 1)[1].split()
    status = {key: fields.split() for key, _, fields in (row.partition(':') for row in (proc/'status').read_text().splitlines())}
    gid = binding['paper_worker_gid']
    lock = (state/'worker.lock').lstat()
    _need(stat.S_ISREG(lock.st_mode) and lock.st_nlink == 1 and (lock.st_uid,lock.st_gid) == (uid,gid),
          'load_lease_inode')
    lock_id = (os.major(lock.st_dev), os.minor(lock.st_dev), lock.st_ino)
    owns_lock = False
    for row in Path('/proc/locks').read_text().splitlines():
        fields = row.split()
        if fields[1:5] == ['FLOCK','ADVISORY','WRITE',str(pid)]:
            major, minor, inode = fields[5].split(':')
            if (int(major,16),int(minor,16),int(inode)) == lock_id:
                owns_lock = True
                break
    _need(owns_lock and status['Uid'] == [str(uid)]*4 and status['Gid'] == [str(gid)]*4
          and stat_fields[0] not in ('Z','X','x','T','t') and loaded['pid'] == pid
          and loaded['process_start_ticks'] == int(stat_fields[19])
          and all(loaded[k] == binding[k] for k in ('run_id','package_sha256','strategy_sha256','params_sha256',
                                                    'execution_profile_sha256','pairs'))
          and loaded['account_gate_config_sha256'] == binding['account_gate_config_sha256']
          and loaded['engine_platform'] == engine['platform'] and loaded['engine_image'] == engine['image']
          and loaded['freqtrade_version'] == engine['freqtrade_version'] and loaded['dry_run'] is True
          and ('paper_rule' not in binding
               or (loaded.get('paper_rule_sha256') == h(binding['paper_rule'])
                   and loaded.get('paper_rule_commission_sha256') == h(binding['paper_rule_commission'])))
          and (binding.get('paper_commission') is None or loaded.get('paper_commission_sha256') == h(binding['paper_commission']))
          and loaded['exchange_credentials_present'] is False, 'load_process_binding')
    return loaded


def _selection_path(consumer, binding):
    return Path(consumer.directory)/binding['package_sha256']/'control/worker_selected.json'


def _selected_worker(binding, loaded):
    return dict(record_sha256=h(binding), pid=loaded['pid'], start_ticks=loaded['process_start_ticks'],
                load_sha256=h(loaded))


def confirm_native_load(consumer, binding, *, pid):
    """Promote the same record only after the spawned worker's actual load is visible."""
    with _lease(Path(consumer.directory)/'single_bot.lock'):
        loaded = _loaded_worker(consumer, binding, pid)
        _need(0 <= (datetime.now(timezone.utc)-_time(loaded['started_at'])).total_seconds() <= 30, 'load_time')
        with consumer.connect() as conn:
            row = conn.execute('SELECT run_id,status,record FROM runs WHERE digest=?',
                               (binding['package_sha256'],)).fetchone()
            _need(row and row[0] == binding['run_id'] and row[1] in ('PREPARED','RUNNING')
                  and json.loads(row[2]) == binding, 'load_registry_binding')
            atomic(_selection_path(consumer, binding), _selected_worker(binding, loaded), mode=0o440)
            if row[1] == 'PREPARED':
                conn.execute("UPDATE runs SET status='RUNNING' WHERE digest=? AND status='PREPARED'",
                             (binding['package_sha256'],))
    return loaded


def observe_native(consumer, binding, controller, *, pid, quote_source=None, capture_plan=None):
    """Publish one Root observation; a selected settled view can be retained in this tick."""
    with _lease(Path(consumer.directory)/'single_bot.lock'):
        return _observe_native(consumer, binding, controller, pid, quote_source, capture_plan)


def _observe_native(consumer, binding, controller, pid, quote_source, capture_plan):
    from executor.account_native_root import NativeAccountRoot
    from executor.freqtrade_supervisor import collect_native, public_quotes, risk_control

    _need(type(controller) is NativeAccountRoot and controller.consumer is consumer
          and controller.record == binding, 'observer_binding')
    with consumer.connect() as conn:
        row = conn.execute('SELECT status,record FROM runs WHERE digest=?', (binding['package_sha256'],)).fetchone()
    _need(row == ('RUNNING', _json(binding)), 'observer_registry_binding')
    loaded = _loaded_worker(consumer, binding, pid)
    _need(read_fixed(_selection_path(consumer,binding),0) == _selected_worker(binding, loaded), 'observer_unselected_worker')
    base = Path(consumer.directory)/binding['package_sha256']
    path = base/'control/entry_gate.json'
    prior = read_fixed(path, 0, limit=50000) if path.exists() else None
    quotes = (public_quotes if quote_source is None else quote_source)(binding['pairs'])
    # The TEST account observer expects decimal text even when a real public quote uses Decimal.
    quotes = {pair: {**quote, 'mark': str(quote['mark'])} if isinstance(quote['mark'], Decimal) else quote
              for pair, quote in quotes.items()}
    snapshot = collect_native(base/'state', binding)
    view = risk_control(snapshot, quotes, binding, prior)
    _need(_loaded_worker(consumer, binding, pid) == loaded, 'observer_process_changed')
    account = controller.update(snapshot, view, lambda pairs:{p:quotes[p] for p in pairs}, quotes=quotes)
    process = dict(pid=pid, start_ticks=loaded['process_start_ticks'])
    original = dict(view, account_gate=account, paper_process=process)
    if 'paper_development_request' in binding:
        from producer.nr_paper_portfolio import remember_planning_gate

        remember_planning_gate(path.parent, original, binding['account_gate_scope']['signal_ttl_seconds'])
    atomic(path, original, mode=0o444)
    if capture_plan is None:
        return account, None
    from producer.nr_paper_outcome import retain_closed_round
    stage = json.loads(_raw(base/'input/staged.json'))
    _need(h(stage) == binding['paper_stage_sha256'], 'observer_stage_binding')
    locator = retain_closed_round(consumer.directory, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                                  public_config_sha256=stage['public_config_sha256'], plan_sha256=capture_plan,
                                  control_sha256=core.file_hash(path),
                                  engine_version=binding['freqtrade_version_required'])
    return account, locator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('run-id', 'package-sha256', 'prepared-sha256', 'public-config-sha256'):
        parser.add_argument('--'+arg, required=True)
    parser.add_argument('--state-root', type=Path, required=True)
    args = parser.parse_args()
    receipt = read_native_stage(args.state_root, run_id=args.run_id, package_sha256=args.package_sha256,
                                prepared_sha256=args.prepared_sha256, public_config_sha256=args.public_config_sha256)
    with native_worker(receipt):
        from freqtrade.main import main as official_main
        official_main(['trade', '--dry-run', '--config', str(Path(receipt['input_dir'])/'config.json')])


if __name__ == '__main__':
    main()
