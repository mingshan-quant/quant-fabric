"""Run a selected unsigned, keyless Mini paper arm under one Root observer."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import time

from executor.account_native_client import atomic, h, read_fixed, read_fixed_bytes
from executor.account_native_root import NativeAccountRoot
from executor.freqtrade_consumer import Consumer
from producer.nr_paper_outcome import retain_closed_round
from producer.nr_paper_process import _engine, _need, _raw, _time, core, read_stage, stage
from producer.nr_paper_runtime import (
    _access, _lease, _loaded_worker, _selected_worker, _selection_path,
    confirm_native_load, expired_native_binding, observe_native, prepare_native,
)
from executor.account_native_client import MINI_TEST_FT10_ENGINE, native_paper_engine, paper_run_id
from producer.paper_forward_comparison import PAPER_EXPERIMENT_STATE, PAPER_SHARED_STATE


_NO_FILL_STATUSES = ('canceled','cancelled','expired','rejected')


def _registry_readonly(consumer):
    path = Path(consumer.db)
    _need(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1,
          'custody_registry_path')
    conn = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.5)
    conn.execute('PRAGMA query_only=ON')
    conn.execute('PRAGMA trusted_schema=OFF')
    return conn


def _terminal_without_fill(controller, item, original, settled, snapshot):
    pair, oid = original['pair'],settled['order_id']
    orders = snapshot['orders']
    matching = [o for o in orders if o['ft_pair'] == pair and str(o['order_id']) == oid]
    _need(len(matching) <= 1,'custody_ambiguous_order')
    if not matching:
        local, native = controller.worker_row(item,original['client_order_id'])
        if (local is None or local['order_id'] != oid
                or local['body'] != {key:original[key] for key in local['body']}):
            return False
        return controller.terminal_cancel(item,local,native) is not None
    order, = matching
    if order['status'] not in _NO_FILL_STATUSES or order['ft_is_open'] != 0:
        return False
    trade_id = order['ft_trade_id']
    trades = [t for t in snapshot['trades'] if t['id'] == trade_id]
    if len(trades) != 1 or trades[0]['is_open'] != 0:
        return False
    try:
        amount = Decimal(str(order['amount']))
        return (amount.is_finite() and amount > 0 and Decimal(str(order['remaining'])) == amount
                and all(Decimal(str(o['filled'])) == 0 for o in orders if o['ft_trade_id'] == trade_id))
    except (InvalidOperation, KeyError):
        return False


def _settled_plans(consumer, controller, base, exported, *, snapshot_sha256):
    from executor.freqtrade_supervisor import collect_native

    directory = base/'state/paper_entry_plans'
    with closing(_registry_readonly(consumer)) as conn:
        settled = conn.execute("""SELECT body,receipt FROM account_gate_intents
            WHERE scope=? AND state='SETTLED'""", (controller.gate.scope,)).fetchall()
    if not settled:
        return []
    item = dict(state_path=base/'state',record=controller.record)
    snapshot = collect_native(item['state_path'],controller.record)
    _need(snapshot['snapshot_sha256'] == snapshot_sha256,'custody_settlement_snapshot_changed')
    by_plan = {}
    for body, receipt in settled:
        original, observed = json.loads(body), json.loads(receipt)
        _need(observed['source'] == 'ORIGINAL_NATIVE_ORDER_RECONCILIATION'
              and observed['reconciled'] is True and observed['terminal'] is True
              and observed['position_flat'] is True and observed['pending_orders'] == 0
              and observed['scope'] == controller.gate.scope
              and observed['intent_id'] == observed['client_order_id'] == original['client_order_id']
              and observed['run_id'] == original['run_id'] == controller.record['run_id']
              and observed['package_sha256'] == original['package_sha256'] == controller.record['package_sha256'],
              'custody_settlement_binding')
        if _terminal_without_fill(controller,item,original,observed,snapshot):
            continue
        _need(type(original.get('order_plan')) is dict and type(original.get('position_plan')) is dict,
              'custody_settled_plan_missing')
        key = core.digest([original['pair'], original['order_plan'], original['position_plan']])
        _need(key not in by_plan, 'custody_ambiguous_settlement')
        by_plan[key] = None
    if not by_plan:
        return []
    _need(directory.is_dir(), 'custody_settled_plan_missing')
    for path in directory.iterdir():
        if not re.fullmatch(r'[0-9a-f]{64}\.json', path.name):
            continue  # Excludes a worker's incomplete atomic output inode.
        raw = _raw(path)
        _need(core.digest(raw) == path.stem, 'custody_plan_pin')
        plan = json.loads(raw)
        key = core.digest([plan['pair'], plan['order_plan'], plan['position_plan']])
        if key in by_plan:
            _need(by_plan[key] is None, 'custody_ambiguous_plan')
            by_plan[key] = path.stem
    _need(all(by_plan.values()), 'custody_settled_plan_missing')
    return [digest for digest in by_plan.values() if digest not in exported]


def _complete_account(consumer, controller, report):
    with closing(_registry_readonly(consumer)) as conn:
        observation = controller.gate._state(conn)['observation']
    original = report['account_gate']
    return (original['scope'] == controller.gate.scope
            and original['scope_run_ids'] == [controller.record['run_id']]
            and original['live_enabled'] is False and observation['reconciled'] is True
            and observation['unknown_orders'] == 0
            and original['source_sha256'] == observation['source_sha256']
            and original['observed_at'] == observation['observed_at'])


def _reference_covers_gate(root, binding, public, now, deadline):
    from executor.current_commission import REGISTERED_RULE_FEES
    from producer.nr_paper_fees import _rates, check_spec

    spec = binding.get('paper_commission')
    if spec is None:
        return public['execution_commission_read'] is None
    cache = Path(spec['directory'])/'CURRENT.json'
    try:
        policy = check_spec(spec,public,root,require_mount=True)
        if not os.statvfs(cache).f_flag & os.ST_RDONLY:
            return False
        raw = read_fixed_bytes(cache,spec['owner_uid'],50000)
        for pair in binding['pairs']:
            quote, _ = _rates(raw,policy,pair,now.isoformat())
            end = policy['plan_valid_until'] if policy['mode'] == REGISTERED_RULE_FEES else policy['model_valid_until'][pair]
            if deadline > min(_time(quote['valid_until']),_time(end)):
                return False
        # Root may read directories and modes the real unprivileged worker cannot traverse.
        probe = ("import hashlib,os,sys\n"
                 "fd=os.open(sys.argv[1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)\n"
                 "sys.exit(hashlib.sha256(os.read(fd,50001)).hexdigest()!=sys.argv[2])\n")
        worker_read = subprocess.run([sys.executable,'-I','-B','-c',probe,str(cache),core.digest(raw)],
            user=binding['paper_worker_uid'],group=binding['paper_worker_gid'],extra_groups=[],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=2)
        return worker_read.returncode == 0
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, subprocess.TimeoutExpired):
        return False


def _signing_paper_engine(inputs, engine):
    if engine == MINI_TEST_FT10_ENGINE:
        return True
    evidence = read_fixed(inputs/'evidence.json', 0, limit=50000)
    return evidence['freqtrade_version'] == engine['freqtrade_version']


def custody_tick(consumer, binding, controller, *, pid, exported, quote_source=None):
    """Observe the same worker, retain its settled originals, and publish signed-side readiness."""
    _need(os.geteuid() == 0 and binding['mode'] == 'DRYRUN'
          and binding['account_gate_scope']['environment'] == 'TEST'
          and binding['account_gate_scope']['live_enabled'] is False, 'custody_TEST_only')
    observe_native(consumer, binding, controller, pid=pid, quote_source=quote_source)
    engine = native_paper_engine(binding)
    root = Path(consumer.directory)
    base = root/binding['package_sha256']
    gate = base/'control/entry_gate.json'
    notices = []
    with _lease(root/'single_bot.lock'):
        loaded = _loaded_worker(consumer, binding, pid)
        _need(read_fixed(_selection_path(consumer,binding),0) == _selected_worker(binding,loaded),
              'custody_unselected_process')
        prepared = read_fixed(base/'input/staged.json',0)
        _need(h(prepared) == binding['paper_stage_sha256'], 'custody_staged_identity')
        raw = read_fixed_bytes(gate,0,limit=50000)
        report = json.loads(raw)
        control_sha256 = core.digest(raw)
        _need((report['run_id'],report['package_sha256']) == (binding['run_id'],binding['package_sha256'])
              and report['paper_process'] == {'pid':pid,'start_ticks':loaded['process_start_ticks']},
              'custody_control_identity')
        for digest in _settled_plans(consumer,controller,base,exported,snapshot_sha256=report['snapshot_sha256']):
            try:
                locator = retain_closed_round(root, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                    public_config_sha256=prepared['public_config_sha256'], plan_sha256=digest,
                    control_sha256=control_sha256, engine_version=engine['freqtrade_version'])
            except (OSError, sqlite3.OperationalError, ValueError) as exc:
                notices.append(dict(plan_sha256=digest,state='INCOMPLETE',reason=str(exc)[:120]))
            else:
                if locator is None:
                    notices.append(dict(plan_sha256=digest,state='WAIT_ORIGINAL_SIGNAL_WINDOW'))
                else:
                    exported.add(digest)
                    notices.append(dict(locator,state='RETAINED'))
        now = datetime.now(timezone.utc)
        observed_at, valid_until = map(_time, (report['observed_at'], report['valid_until']))
        deadline = min(valid_until,_time(binding['expires_at']))
        if (report['reconciliation'] == 'PASS' and report['new_entries_allowed'] is True
                and observed_at <= now < deadline
                and 0 < (valid_until-observed_at).total_seconds() <= 15
                and _complete_account(consumer,controller,report)
                and _signing_paper_engine(base/'input', engine)):
            source = read_fixed_bytes(base/'input/public_config.json',0,limit=50000)
            _need(core.digest(source) == prepared['public_config_sha256'], 'custody_public_config')
            if not _reference_covers_gate(root,binding,json.loads(source),now,deadline):
                return report, notices
            ready = dict(schema_version=1,state='RUNNING_KEYLESS_TEST',run_id=binding['run_id'],
                package_sha256=binding['package_sha256'],prepared_sha256=prepared['prepared_sha256'],
                public_config_sha256=prepared['public_config_sha256'],control_sha256=control_sha256,
                observed_at=report['observed_at'],valid_until=report['valid_until'],
                engine=engine['freqtrade_version'],engine_image=engine['image'],dry_run=True,
                exchange_credentials_present=False)
            atomic(base/'control/shadow_ready.json',ready,mode=0o444)
        return report, notices


def _expired_and_flat(consumer, binding, controller, report):
    if (_time(report['observed_at']) < _time(binding['expires_at']) or report['reconciliation'] != 'PASS'
            or not _complete_account(consumer,controller,report)):
        return False
    from executor.freqtrade_supervisor import collect_native
    snapshot = collect_native(Path(consumer.directory)/binding['package_sha256']/'state',binding)
    if (snapshot['snapshot_sha256'] != report['snapshot_sha256']
            or any(trade['is_open'] != 0 for trade in snapshot['trades'])
            or any(order['ft_is_open'] != 0 or order['status'] not in ('closed',*_NO_FILL_STATUSES)
                   for order in snapshot['orders'])):
        return False
    with closing(_registry_readonly(consumer)) as conn:
        pending = conn.execute("""SELECT 1 FROM account_gate_intents WHERE scope=?
            AND state NOT IN ('SETTLED','REJECTED','EXPIRED','NO_CREATE') LIMIT 1""",
            (controller.gate.scope,)).fetchone()
    return pending is None


def run(consumer, binding, receipt):
    """Own a single dedicated TEST child until failure, authorized stop, or verified expiry and flat."""
    root = Path(consumer.directory)
    base = root/binding['package_sha256']
    uid,gid = binding['paper_worker_uid'],binding['paper_worker_gid']
    application = Path(__file__).resolve().parents[1]
    worker_env = dict(HOME=str(base/'state/user_data'), LANG='C.UTF-8', TZ='UTC', PATH='/usr/local/bin:/usr/bin:/bin',
        PYTHONPATH=os.pathsep.join(map(str,(application,Path('/freqtrade'),
             Path('/home/ftuser/.local/lib/python3.14/site-packages')))))
    argv = [sys.executable,'-B','-m','producer.nr_paper_runtime','--state-root',str(root)]
    for name in ('run_id','package_sha256','prepared_sha256','public_config_sha256'):
        argv += ['--'+name.replace('_','-'),receipt[name]]
    stop = False
    def requested(_signal,_frame):
        nonlocal stop
        stop = True

    def stop_child(worker):
        # The isolated Root has SETUID/SETGID for its child, without needing CAP_KILL.
        for kind, seconds in ((signal.SIGTERM,30),(signal.SIGKILL,5)):
            if worker.poll() is not None:
                return
            sent = subprocess.run([sys.executable,'-I','-B','-c',
                'import os,sys\nos.kill(int(sys.argv[1]),int(sys.argv[2]))',str(worker.pid),str(kind.value)],
                user=uid,group=gid,extra_groups=[],stdin=subprocess.DEVNULL,timeout=2)
            if sent.returncode and worker.poll() is None:
                raise RuntimeError('nr_paper_child_signal_failed')
            try:
                worker.wait(timeout=seconds)
                return
            except subprocess.TimeoutExpired:
                continue
        raise RuntimeError('nr_paper_child_stop_timeout')

    with _lease(base/'control/custody.lock'):
        ready = base/'control/shadow_ready.json'

        def clear_readiness():
            if ready.exists():
                ready.unlink()
                core.sync_directory(ready.parent)

        clear_readiness()
        previous = [signal.signal(sig,requested) for sig in (signal.SIGTERM,signal.SIGINT)]
        try:
            worker = subprocess.Popen(argv,cwd=application,env=worker_env,user=uid,group=gid,extra_groups=[],
                                      stdin=subprocess.DEVNULL)
            try:
                deadline = time.monotonic()+30
                last_load = 'waiting_for_own_process'
                while not stop and worker.poll() is None and time.monotonic()<deadline:
                    try:
                        confirm_native_load(consumer,binding,pid=worker.pid)
                    except (FileNotFoundError, BlockingIOError, ValueError) as error:
                        last_load = str(error)[:120]
                    else:
                        break
                    time.sleep(.25)
                else:
                    if stop:
                        return 0
                    raise RuntimeError('nr_paper_worker_not_loaded:'+last_load)
                controller = NativeAccountRoot(consumer,binding,worker_uid=uid)
                exported, last = set(), None
                while not stop and worker.poll() is None:
                    try:
                        report, notices = custody_tick(consumer,binding,controller,pid=worker.pid,exported=exported)
                        if _expired_and_flat(consumer,binding,controller,report) and not any(
                                row['state'] != 'RETAINED' for row in notices):
                            terminal = base/'control/expiry_flat.json'
                            if not os.path.lexists(terminal):
                                atomic(terminal,dict(schema_version=1,
                                    state='EXPIRED_FLAT',run_id=receipt['run_id'],package_sha256=receipt['package_sha256'],
                                    prepared_sha256=receipt['prepared_sha256'],observed_at=report['observed_at'],
                                    snapshot_sha256=report['snapshot_sha256']),mode=0o444)
                            return 0
                    except (OSError, ValueError, sqlite3.OperationalError) as exc:
                        notices = [{'state':'PAPER_OBSERVATION_INCOMPLETE','reason':str(exc)[:120]}]
                    if notices != last and notices:
                        print(json.dumps(notices,sort_keys=True),flush=True)
                    last = notices
                    # Refresh within the original 15-second observation validity.
                    for _ in range(5):
                        if stop or worker.poll() is not None:
                            break
                        time.sleep(1)
                if stop:
                    return 0
                raise RuntimeError('nr_paper_worker_exited:'+str(worker.returncode))
            finally:
                try:
                    clear_readiness()
                finally:
                    stop_child(worker)
        finally:
            for sig,handler in zip((signal.SIGTERM,signal.SIGINT),previous):
                signal.signal(sig,handler)


def paper_location(package, version):
    _need(version in ('2026.10', '2026.11'), 'custody_paper_engine')
    directory = PAPER_SHARED_STATE if version == '2026.10' else PAPER_EXPERIMENT_STATE
    return directory/package, paper_run_id(package, version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('request','prepared','paper-policy'):
        parser.add_argument('--'+name,type=Path,required=True)
    for name in ('prepared-sha256','paper-policy-sha256','source-commit'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--generated-return-replay',type=Path)
    parser.add_argument('--development',action='store_true')
    args = parser.parse_args()
    _need(os.geteuid() == 0 and re.fullmatch(r'[0-9a-f]{40}',args.source_commit),'custody_root_install')
    inputs = [args.request,args.prepared,args.paper_policy,Path(__file__)]
    if args.generated_return_replay is not None:
        inputs.append(args.generated_return_replay)
    for path in inputs:
        _need(path.resolve() == path and os.statvfs(path).f_flag & os.ST_RDONLY,'custody_readonly_inputs')
    pending = json.loads(_raw(args.request,40000))
    _need(set(pending) == {'unsigned_manifest','shadow_arm'},'custody_unsigned_request')
    _need(args.development == (pending['unsigned_manifest']['package_version']=='development-'+args.prepared_sha256)
          and (not args.development or args.generated_return_replay is None),'custody_development_selection')
    manifest = core.canonical(pending['unsigned_manifest'])
    package = core.digest(manifest)
    pin = _raw(args.paper_policy,12000)
    policy = json.loads(pin)
    _need(core.digest(pin) == args.paper_policy_sha256 and type(policy) is dict
          and set(policy) - {'paper_commission', 'entry_sizing', 'paper_engine'} == {'account_policy','simulation_wallet'}
          and ('paper_commission' not in policy or type(policy['paper_commission']) is dict),'custody_policy_pin')
    paper_engine = policy.pop('paper_engine', '2026.10')
    _engine(paper_engine)
    root, run_id = paper_location(package, paper_engine)
    directory = root.parent
    info = directory.parent.stat()
    _need(directory.parent.resolve() == directory.parent and directory.resolve() == directory and info.st_uid == 0
          and not info.st_mode & 0o022, 'custody_shared_volume_root')
    if paper_engine != '2026.10' and PAPER_SHARED_STATE.parent.exists():
        _need(not directory.parent.samefile(PAPER_SHARED_STATE.parent), 'custody_experiment_shared_volume')
    expired = datetime.now(timezone.utc) >= _time(pending['unsigned_manifest']['expires_at'])
    if expired:
        _need(core.digest(_raw(args.prepared)) == args.prepared_sha256,'custody_prepared_pin')
        receipt = read_stage(root,run_id=run_id,package_sha256=package,prepared_sha256=args.prepared_sha256,
                             allow_expired=True)
    else:
        directory.mkdir(mode=0o755,exist_ok=True)
        root.mkdir(mode=0o700,exist_ok=True)
        pairs = None if args.development else json.loads(_raw(args.prepared.parent/'config_fragment.json'))['pairs']
        receipt = stage(args.prepared,args.prepared_sha256,manifest,package,pairs=pairs,state_root=root,
                        run_id=run_id,account_policy=policy['account_policy'],
                        entry_sizing=policy.get('entry_sizing'),simulation_wallet=policy['simulation_wallet'],
                        paper_engine=paper_engine,generated_return_replay=args.generated_return_replay,
                        development=args.development)
    public = read_fixed(Path(receipt['input_dir'])/'public_config.json',0)
    _need(public['engine'] == paper_engine, 'custody_stage_engine')
    _need((public['execution_commission_read'] is None) == ('paper_commission' not in policy),
          'custody_commission_configuration')
    selected = pending['shadow_arm']
    _need(selected is None or _signing_paper_engine(Path(receipt['input_dir']), _engine(paper_engine)),
          'custody_experiment_cannot_sign')
    _need(selected is None or (selected['run_id'],selected['public_config_sha256']) ==
          (run_id,receipt['public_config_sha256']),'custody_signed_arm_changed')
    if expired:
        original = read_fixed(Path(receipt['input_dir'])/'binding.json',0,limit=32000)
        scope = original['account_gate_scope']
        _need(scope['source_commit'] == args.source_commit and scope['account_policy'] == policy['account_policy']
              and scope['simulation_wallet'] == str(policy['simulation_wallet'])
              and scope.get('entry_sizing') == policy.get('entry_sizing')
              and original.get('paper_commission') == policy.get('paper_commission')
              and (original['paper_worker_uid'],original['paper_worker_gid']) == (1000,1000),'custody_resume_binding')
        binding = expired_native_binding(receipt,restore_as=original)
        with _lease(root/'single_bot.lock'), _lease(Path(receipt['input_dir']).parent/'state/worker.lock'):
            consumer = Consumer(None,root)
            _access(consumer.db,0,binding['paper_worker_gid'],0o640)
    else:
        consumer,binding = prepare_native(receipt,source_commit=args.source_commit,worker_uid=1000,worker_gid=1000,**policy)
    raise SystemExit(run(consumer,binding,receipt))


if __name__ == '__main__':
    main()
