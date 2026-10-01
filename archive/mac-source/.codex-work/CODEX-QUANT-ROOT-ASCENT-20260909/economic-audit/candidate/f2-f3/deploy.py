#!/usr/bin/env python3
"""Main-owned F2/F3 pair deployment. Default: read-only check, never absorption.

Atomic to the three discovered, locked scheduled consumers, not an atomic
two-path filesystem transaction. Main must exclude ad-hoc/unlocked launches.
No scheduler, controller, canonical, or production Evidence writes. SIGKILL or
host loss cannot run rollback: durable preimages remain for Main recovery.
Run with the existing Hub API venv Python (3.11), not system Python 3.6.
"""
import argparse
import base64
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import types


HERE = Path(__file__).resolve().parent
LIVE = Path('/opt/quant-fabric/10_scripts')
HELPER = 'development_economic_interpretation.py'
ABSORBER = 'evidence_index_bnb_min_backtest_absorber.py'
BASE = {
    HELPER: '42127c3ef93f09c986bfbec737da5eabe0af839de0b3d71ddd9fe8b75881e8fc',
    ABSORBER: '74d17c3ceeb9e89a4ced402c56e55f5fb94a6e835235ba844f7121cd8c13878a',
}
NEW = {
    HELPER: '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
    ABSORBER: 'e8daca45455d7000d212da2ddd8888bff6149b684e2b6796eb8aec401857815a',
}
CALLERS = {
    'observer_candidate_bridge.py': '3f7b39fe246542469673d1d1b4610b0358f66bdf061700f36b96dde65fd79229',
    'hub_cognitive_observer.py': 'b8636b13f7269527cd4ecf47d7896b3ee4d2650f3be7222db36d9dde55983774',
    'daily_report.sh': '863e3ef78ae1c74b3759ff4c021b97d30303de5e4cb2ea13fb08d4be73f1b343',
    'daily_report_v5_drilldown.sh': 'cb2254b4785a1a3fcf60706e84cd3d7633c55de1eebfa03b697da89a77dc4707',
}
LOCK_NAMES = ('quant-fabric-research-observer.lock',
              'quant-fabric-canonical-control-cycle.lock',
              'quant-fabric-daily-report-v6.lock')
PROBE_LIMIT = 1024 * 1024  # Measured fixture is smaller; checked after each run.
RECEIPT_LIMIT = 65536
METADATA_KEYS = ('mode', 'uid', 'gid', 'atime_ns', 'mtime_ns', 'xattrs')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def plain_path(path):
    path = Path(path).absolute()
    for component in (path, *path.parents):
        require(not component.is_symlink(), 'symlink refused: ' + str(component))
    return path


def xattr_names(path):
    if hasattr(os, 'listxattr'):
        return os.listxattr(path, follow_symlinks=False)
    require(sys.platform == 'darwin', 'extended attribute API required')
    return subprocess.check_output(['/usr/bin/xattr', str(path)], text=True).splitlines()


def xattr_read(path, key):
    if hasattr(os, 'getxattr'):
        return os.getxattr(path, key, follow_symlinks=False)
    return bytes.fromhex(subprocess.check_output(['/usr/bin/xattr', '-px', key, str(path)], text=True))


def xattr_write(path, key, value):
    if hasattr(os, 'setxattr'):
        os.setxattr(path, key, value, follow_symlinks=False)
    else:
        subprocess.run(['/usr/bin/xattr', '-wx', key, value.hex(), str(path)], check=True, capture_output=True)


def xattr_remove(path, key):
    if hasattr(os, 'removexattr'):
        os.removexattr(path, key, follow_symlinks=False)
    else:
        subprocess.run(['/usr/bin/xattr', '-d', key, str(path)], check=True, capture_output=True)


def snapshot(path):
    path = plain_path(path)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    # Root on Linux can avoid changing the saved atime merely by auditing it.
    flags |= getattr(os, 'O_NOATIME', 0) if os.geteuid() == 0 else 0
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, 'regular unlinked file required')
        require(before.st_size <= 1024 * 1024, 'unexpected source size')
        with os.fdopen(os.dup(fd), 'rb') as handle:
            raw = handle.read(1024 * 1024 + 1)
        after = os.fstat(fd)
        require((before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'source changed during read')
        attrs = {key: base64.b64encode(xattr_read(path, key)).decode() for key in xattr_names(path)}
        return {'raw': raw, 'sha256': sha(raw), 'size': len(raw),
                'mode': stat.S_IMODE(before.st_mode), 'uid': before.st_uid, 'gid': before.st_gid,
                'atime_ns': before.st_atime_ns, 'mtime_ns': before.st_mtime_ns, 'xattrs': attrs,
                'device': before.st_dev, 'inode': before.st_ino, 'ctime_ns': before.st_ctime_ns}
    finally:
        os.close(fd)


def pair(directory, hashes):
    result = {name: snapshot(Path(directory) / name) for name in hashes}
    for name, expected in hashes.items():
        require(result[name]['sha256'] == expected, 'CAS/source mismatch: ' + name)
        compile(result[name]['raw'], name, 'exec', dont_inherit=True)
    return result


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fsync_file(path):
    with path.open('rb') as handle:
        os.fsync(handle.fileno())


def set_metadata(path, data):
    current = path.stat()
    if (current.st_uid, current.st_gid) != (data['uid'], data['gid']):
        os.chown(path, data['uid'], data['gid'], follow_symlinks=False)
    os.chmod(path, data['mode'], follow_symlinks=False)
    for key in xattr_names(path):
        if key not in data['xattrs']:
            xattr_remove(path, key)
    for key, value in data['xattrs'].items():
        xattr_write(path, key, base64.b64decode(value))
    os.utime(path, ns=(data['atime_ns'], data['mtime_ns']), follow_symlinks=False)


def create_file(path, raw, metadata=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(os.dup(fd), 'wb') as handle:
            handle.write(raw)
            handle.flush()
        if metadata:
            set_metadata(path, metadata)
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_file(path, raw, metadata):
    fd, temporary = tempfile.mkstemp(prefix='.f2-f3-', dir=path.parent)
    os.close(fd)
    temporary = Path(temporary)
    try:
        with temporary.open('wb') as handle:
            handle.write(raw)
            handle.flush()
            set_metadata(temporary, metadata)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def consumer_locks(paths):
    """Existing inodes only; NB acquisition unwinds, never waits in a lock cycle."""
    handles, seen = [], set()
    try:
        for path in sorted(map(plain_path, paths)):
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                os.close(fd)
                raise RuntimeError('nonregular consumer lock')
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                os.close(fd)
                continue
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                os.close(fd)
                raise
            handles.append(fd)
            seen.add(identity)
        yield
    finally:
        for fd in reversed(handles):
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


def discover_locks(scripts=LIVE, lock_root=Path('/run/lock'),
                   schedulers=(Path('/etc/cron.d'), Path('/var/spool/cron'), Path('/etc/systemd/system'))):
    """Pin audited call chains, then reject changed/extra scheduled entry points."""
    for name, expected in CALLERS.items():
        require(sha((scripts / name).read_bytes()) == expected, 'consumer topology drift: ' + name)
    rows = []
    tokens = tuple(CALLERS) + (ABSORBER,)
    for parent in schedulers:
        for path in parent.rglob('*'):
            if not path.is_file():
                continue
            try:
                lines = path.read_text().splitlines()
            except UnicodeError:
                continue
            for line in lines:
                line = line.strip()
                if line and not line.startswith('#') and any(token in line for token in tokens):
                    rows.append(line)
    expected = (
        '4-59/10 * * * * root flock -n /run/lock/quant-fabric-research-observer.lock nice -n 15 '
        '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python '
        '/opt/quant-fabric/10_scripts/observer_candidate_bridge.py >> /opt/quant-fabric/05_logs/cron/research_observer.log 2>&1',
        '*/30 * * * * /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python '
        '/opt/quant-fabric/10_scripts/hub_cognitive_observer.py >> /opt/quant-fabric/05_logs/cron/hub_cognitive_observer.log 2>&1',
        '0 6 * * * /opt/quant-fabric/10_scripts/daily_report.sh >> /opt/quant-fabric/05_logs/cron/daily_report.log 2>&1',
    )
    require(sorted(rows) == sorted(expected), 'unknown or changed consumer schedule; re-audit before apply')
    paths = [plain_path(lock_root / name) for name in LOCK_NAMES]
    require(all(path.is_file() for path in paths), 'missing existing consumer lock; do not create substitute')
    return paths


def no_active_unlocked_consumers(proc=Path('/proc')):
    require(proc.is_dir(), 'Linux process audit required for live apply')
    names = set(CALLERS) | {ABSORBER}
    active = []
    for path in proc.glob('[0-9]*/cmdline'):
        if int(path.parent.name) == os.getpid():
            continue
        try:
            args = path.read_bytes().split(b'\0')
        except FileNotFoundError:
            continue
        if any(Path(os.fsdecode(arg)).name in names for arg in args if arg):
            active.append(path.parent.name)
    require(not active, 'consumer process still present after locks, PIDs: ' + ','.join(active))


def allocation(raw_sizes, block):
    return sum(((size + block - 1) // block) * block for size in raw_sizes)


def capacity(target, archive_parent, old, new):
    require(target.stat().st_dev == archive_parent.stat().st_dev, 'archive must use target filesystem')
    block = os.statvfs(target).f_frsize or 4096
    metadata = json_bytes({n: {k: v for k, v in s.items() if k != 'raw'} for n, s in old.items()})
    require(len(metadata) < RECEIPT_LIMIT, 'preimage metadata exceeds bounded allowance')
    # Preimages + both staged replacements + two bounded replay trees + receipts/dirs.
    required = allocation([s['size'] for s in old.values()] + [s['size'] for s in new.values()], block)
    required += 2 * PROBE_LIMIT + 2 * RECEIPT_LIMIT + 32 * block
    free = shutil.disk_usage(target).free
    require(free >= required, 'insufficient capacity: need %d, free %d' % (required, free))
    return {'free_bytes': free, 'required_peak_allowance_bytes': required,
            'old_source_bytes': sum(s['size'] for s in old.values()),
            'new_source_bytes': sum(s['size'] for s in new.values()),
            'source_growth_bytes': sum(s['size'] for s in new.values()) - sum(s['size'] for s in old.values()),
            'preimage_metadata_bytes': len(metadata), 'probe_allowance_bytes_each': PROBE_LIMIT}


def assert_same_pair(target, before):
    current = pair(target, {n: s['sha256'] for n, s in before.items()})
    for name in before:
        # Reading may change atime on unprivileged/local filesystems.
        for key in ('device', 'inode', 'ctime_ns', 'mtime_ns', 'mode', 'uid', 'gid', 'xattrs'):
            require(current[name][key] == before[name][key], 'CAS metadata drift: ' + name + ':' + key)


def run_probe(target, old_source, phase, parent):
    with tempfile.TemporaryDirectory(prefix='f2-f3-probe-', dir=parent) as directory:
        root = Path(directory)
        result = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                 '--isolated-probe', str(target), str(old_source), phase, str(root)],
                                capture_output=True, text=True, timeout=30, close_fds=True,
                                env={'PATH': os.defpath, 'PYTHONDONTWRITEBYTECODE': '1',
                                     'QF_ROOT': str(root), 'HOME': str(root)}, cwd=root)
        require(result.returncode == 0, 'isolated %s probe failed: %s %s' %
                (phase, result.stdout[-4000:], result.stderr[-4000:]))
        output = json.loads(result.stdout)
        require(output.get('status') == 'PASS' and output.get('phase') == phase, 'probe receipt invalid')
        output['fixture_bytes'] = sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        require(output['fixture_bytes'] <= PROBE_LIMIT, 'probe exceeded bounded fixture allowance')
        return output


class DeploymentFailure(RuntimeError):
    def __init__(self, report):
        self.report = report
        super().__init__(json.dumps(report, sort_keys=True))


def deploy_pair(target, source, archive_parent, locks, *, apply=False,
                quiescence=lambda: None, probe=run_probe, checkpoint=lambda stage: None):
    """Injectable only for isolated tests; CLI fixes the production destination."""
    target, source, archive_parent = map(plain_path, (target, source, archive_parent))
    require(target.is_dir() and source.is_dir() and archive_parent.is_dir(), 'existing directories required')
    require(not (archive_parent == target or target in archive_parent.parents), 'archive must not be in scripts')
    # The sole live CLI supplies a stage directory outside all production ledgers.
    for forbidden in ('03_evidence', '14_ledgers'):
        require(forbidden not in archive_parent.parts, 'archive in production data path forbidden')
    new = pair(source, NEW)
    old = pair(target, BASE)
    report = {'status': 'CHECKED_NOT_APPLIED', 'base_sha256': BASE, 'new_sha256': NEW,
              'capacity': capacity(target, archive_parent, old, new),
              'locks': list(map(str, locks)), 'absorber_own_lock': 'per-ledger append locks only; not acquired',
              'atomicity': 'scheduled-consumer lock atomic; not host-crash atomic',
              'restoration': 'exact bytes, mode, uid/gid, atime/mtime, xattrs; rename cannot restore inode/ctime',
              'production_evidence_writes': False, 'canonical_writes': False, 'formal_acceptance': False}
    if not apply:
        return report
    with consumer_locks(locks):
        quiescence()
        assert_same_pair(target, old)
        pair(source, NEW)
        report['capacity'] = capacity(target, archive_parent, old, new)
        archive = Path(tempfile.mkdtemp(prefix='f2-f3-preimage-', dir=archive_parent))
        report['preimage'] = str(archive)
        before = archive / 'before'
        before.mkdir(mode=0o700)
        metadata = {n: {k: v for k, v in s.items() if k != 'raw'} for n, s in old.items()}
        for name, saved in old.items():
            create_file(before / name, saved['raw'])
        create_file(archive / 'PREIMAGE.json', json_bytes(metadata))
        fsync_dir(before)
        fsync_dir(archive)
        fsync_dir(archive_parent)
        pair(before, BASE)
        require(json.loads((archive / 'PREIMAGE.json').read_bytes()) == metadata, 'preimage manifest roundtrip')
        switched = False
        try:
            checkpoint('preimage_complete')
            report['before_probe'] = probe(target, before, 'old', archive)
            checkpoint('before_switch')
            assert_same_pair(target, old)
            quiescence()
            # Both replacement files are durable before the first rename.
            staged = archive / 'staged'
            staged.mkdir(mode=0o700)
            for name in BASE:
                create_file(staged / name, new[name]['raw'], old[name])
            fsync_dir(staged)
            for name in BASE:
                switched = True  # Even an exception immediately after rename must roll back.
                os.replace(staged / name, target / name)
                fsync_dir(target)
                checkpoint('switched:' + name)
            pair(target, NEW)
            report['after_probe'] = probe(target, before, 'new', archive)
            checkpoint('after_probe')
            pair(target, NEW)
            report.update(status='DEPLOYED', completed_at=datetime.now(timezone.utc).isoformat())
            receipt = json_bytes(report)
            require(len(receipt) <= RECEIPT_LIMIT, 'receipt too large')
            create_file(archive / 'DEPLOYED.json', receipt)
            fsync_dir(archive)
            return report
        except BaseException as original:
            report['original_failure'] = type(original).__name__ + ': ' + str(original)
            errors = []
            if switched:
                # Continue restoring the other file even if one restore fails.
                for name, saved in old.items():
                    try:
                        replace_file(target / name, saved['raw'], saved)
                    except BaseException as exc:
                        errors.append('restore ' + name + ': ' + repr(exc))
                try:
                    restored = pair(target, BASE)
                    for name in BASE:
                        for key in METADATA_KEYS:
                            require(restored[name][key] == old[name][key], 'restored metadata mismatch: ' + name + ':' + key)
                    report['restored_probe'] = probe(target, before, 'old', archive)
                    # Unprivileged probe reads may update atime; restore it again.
                    for name in BASE:
                        set_metadata(target / name, old[name])
                        fsync_file(target / name)
                    fsync_dir(target)
                except BaseException as exc:
                    errors.append('restored behavior/identity: ' + repr(exc))
            report['rollback_errors'] = errors
            report['status'] = 'ROLLBACK_FAILED' if errors else ('ROLLED_BACK' if switched else 'ABORTED_BEFORE_SWITCH')
            try:
                create_file(archive / 'FAILED.json', json_bytes(report))
                fsync_dir(archive)
            except BaseException as exc:
                report['receipt_failure'] = repr(exc)
            raise DeploymentFailure(report) from original


# Exact real producer output for Boole's invented funded-short fixture. This is
# synthetic arithmetic, not a Worker execution or independent economic evidence.
CASHFLOW_JSON = r'''{"accounting_basis":"economic_price_legs_not_futures_wallet_debits","builder_side":true,"canonical_sha256":"ce60de35af23aaf420a4180dd7e25376864d879152ed6fa15314727d1f668a87","complete":true,"contract":{"amount_semantics":"freqtrade_base_currency","evidence_class":"development","fee_rate_per_leg":"0.001","freqtrade_version":"2026.8","market_type":"futures","max_trades":10000,"position_model":"single_entry_single_exit","preregistered_stress":{"additional_fee_rate":"0.0005","adverse_funding_rate_once":"0.0001","close_slippage_rate":"0.002","open_slippage_rate":"0.002","registration_id":"independent-synthetic-preregistered"},"schema":"cashflow_evidence_v1","slippage":{"close_rate":"0.001","open_rate":"0.001"},"stake_currency":"USDT"},"contract_sha256":"a0513ed189e12b9258f1e2c2f5f6bdfaef7bd735f5919999eb1dd626db9aba14","count":{"declared":1,"emitted":1,"observed":1,"transactions":5},"errors":[],"evidence_class":"development","funding_basis":"native_signed_trade_aggregate_positive_income_added_once","implementation_version":"1.0.0","independent_acceptance":false,"input_sha256":"89f427b26fa22e4996e99ee9f094719fb526a89ad85eb6618e1c4d0e9d552608","legacy_fields_preserved":true,"legacy_risk_estimates_authoritative_for_cashflows":false,"live_trading_authorized":false,"native_profit_abs_tolerance":"0.0000001","native_profit_total_abs":"19.82","oos_promotion_eligible":false,"preregistration_verification":"task_assertion_only_not_independently_verified","reconciliation":{"aggregate_agrees":true,"all_trades_agree":true,"native_aggregate_delta":"0"},"schema":"cashflow_evidence_v1","slippage_basis":"task_assumed_adverse_rate_times_exported_leg_notional_not_measured_slippage","source":{"bt_fileutils_sha256":"459c18b724b46789309973ab6cf0ff8aa8ddf571310967d8b7a0930c5626bf2a","commit":"9f10e357a93c1dcf10c2a2b367659214d89c073e","exchange_sha256":"7789f81eb7420bdfa8f3fe108f624351c04e34a53b007b0f2b6f0b4dc35a2d21","optimize_reports_sha256":"6ae98213facc41065248aa1415328bba37237ba2627f391bde7d84eb699febf6","repository":"https://github.com/freqtrade/freqtrade","tag":"2026.8","trade_model_sha256":"c884ff5ae0009c2f9ebc6c0fb9c8cbf297fdcb416f5b48ff6486a4727bc60f9d"},"status":"VALID","strategy":"SyntheticAccounting","stress_basis":"alternative_to_baseline_slippage_incremental_costs_from_native_net","totals":{"close_notional":"180","fee_close":"0.18","fee_open":"0.2","fees":"0.38","funding_pnl":"0.2","native_profit_abs":"19.82","native_reconciliation_delta":"0","net_after_slippage":"19.44","open_notional":"200","price_pnl":"20","reconstructed_net_profit":"19.82","slippage_close":"0.18","slippage_cost":"0.38","slippage_open":"0.2","stress_additional_fee":"0.19","stress_adverse_funding":"0.02","stress_net":"18.85","stress_slippage_close":"0.36","stress_slippage_open":"0.4"},"trades":[{"amount_base":"2","amount_semantics":"freqtrade_base_currency_no_contract_or_leverage_multiplier","close_notional":"180","close_rate":"90","close_timestamp":5000,"contract_size":null,"direction":"short","fee_close":"0.18","fee_close_rate":"0.001","fee_open":"0.2","fee_open_rate":"0.001","funding_cashflow":"0.2","gross_price_pnl":"20","leverage":"4","native_profit_abs":"19.82","native_reconciliation_delta":"0","native_reconciliation_ok":true,"net_after_slippage":"19.44","open_notional":"200","open_rate":"100","open_timestamp":1000,"pair":"BNB/USDT:USDT","reconstructed_net_profit":"19.82","slippage_close":"0.18","slippage_open":"0.2","stake_amount":"50","stress_additional_fee":"0.19","stress_adverse_funding":"0.02","stress_net":"18.85","stress_slippage_close":"0.36","stress_slippage_open":"0.4","trade_index":0}],"transactions":[{"cashflow":"200","currency":"USDT","kind":"open_price","timestamp":1000,"trade_index":0},{"cashflow":"-0.2","currency":"USDT","kind":"open_fee","timestamp":1000,"trade_index":0},{"cashflow":"-180","currency":"USDT","kind":"close_price","timestamp":5000,"trade_index":0},{"cashflow":"-0.18","currency":"USDT","kind":"close_fee","timestamp":5000,"trade_index":0},{"cashflow":"0.2","currency":"USDT","kind":"funding_aggregate","timestamp":null,"trade_index":0}],"valid":true,"validity_scope":"arithmetic_reconciliation_not_historical_funding_data_completeness"}'''


def fixture():
    cash = json.loads(CASHFLOW_JSON)
    params = {'require_trade_cashflows': True, 'research_only': True, 'candidate_stage': 'development',
              'strategy_class': 'SyntheticAccounting', 'fee': '0.001', 'slippage_assumption': '0.001',
              'stake_amount': 50, 'market_type': 'futures', 'leverage': 4,
              'cashflow_evidence_contract': cash['contract'], 'candidate_id': 'synthetic',
              'task_family': 'asset_strategy_family_artifact_v1', 'pair': 'BNB/USDT:USDT', 'timeframe': '1h',
              'success_gates': {'minimum_trades': 1, 'minimum_slippage_stress_net': '19.5'}}
    structured = {'strategy': 'SyntheticAccounting', 'pair': params['pair'], 'timeframe': '1h',
                  'result_file': 'synthetic-backtest.zip', 'profit_total_abs': '19.82', 'profit_total_pct': '1.23',
                  'native_profit_fields': {'profit_total_abs': '19.82', 'profit_total': '0.0123', 'profit_total_pct': '1.23'},
                  'total_trades': 1, 'profit_factor': 2, 'max_drawdown': .01, 'unknown_ratio': 0,
                  'fee_estimate': .1, 'fee_ratio': .005, 'fee_to_profit_ratio': .005, 'trade_cashflow_evidence': cash}
    document = {'task_id': 'synthetic-task', 'node_id': 'local-01', 'evidence_id': 'native-worker-id',
                'created_at': '2026-09-09T08:20:00+00:00', 'pair': params['pair'], 'timeframe': '1h',
                'status_ok': True, 'result_status': 'success', 'structured_backtest_result': structured,
                'backtest_command': {'returncode': 0, 'stderr': '', 'stdout': ''}}
    raw = json_bytes(document)
    index = {'task_id': document['task_id'], 'node_id': 'local-01', 'evidence_id': 'indexed-ed1-id',
             'evidence_type': 'freqtrade_min_backtest', 'stored_as': 'sample.json',
             'content_sha256': sha(raw), 'timestamp': document['created_at'], 'kernel_commit_seq': 11,
             'producer_attestation': {'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
                 'authenticated_scope': 'node_bound', 'conflicts': [],
                 'lineage': {'task_id': document['task_id'], 'claim_id': 'claim-one', 'evidence_id': 'indexed-ed1-id'}}}
    claim = {'task_id': document['task_id'], 'target_node': 'local-01', 'task_type': 'freqtrade_min_backtest',
             'params': params, 'claim_id': 'claim-one', '_v8_commit_seq': 10, 'status': 'claimed'}
    return params, structured, document, raw, index, claim


def fixture_write_guard(root):
    """Defense in depth: even an accidental native path binding cannot write out."""
    def check_path(path):
        if isinstance(path, int) or path is None:
            return
        resolved = Path(os.fsdecode(path)).resolve()
        require(resolved == root or root in resolved.parents, 'probe write outside isolated fixture: ' + str(resolved))

    def audit(event, args):
        if event == 'open':
            path, mode, flags = args
            if (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
                check_path(path)
        elif event in {'os.remove', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.chown', 'os.utime', 'os.truncate', 'os.setxattr', 'os.removexattr'}:
            check_path(args[0])
        elif event in {'os.rename', 'os.link', 'os.symlink'}:
            check_path(args[0]); check_path(args[1])
        elif event in {'subprocess.Popen', 'os.system', 'socket.connect'}:
            raise RuntimeError('probe external execution/network forbidden')
    sys.addaudithook(audit)


def load_native(directory, hashes):
    modules = []
    for name in (HELPER, ABSORBER):
        raw = plain_path(directory / name).read_bytes()
        require(sha(raw) == hashes[name], 'probe source identity mismatch: ' + name)
        module = types.ModuleType(name[:-3])
        module.__file__ = str(directory / name)
        sys.modules[name[:-3]] = module
        exec(compile(raw, module.__file__, 'exec', dont_inherit=True), module.__dict__)
        modules.append(module)
    return modules


def isolated_probe(target, old_source, phase, root):
    require(phase in ('old', 'new'), 'unknown probe phase')
    require(root.is_dir() and not any(root.iterdir()), 'probe root must be a fresh empty directory')
    require(root != Path('/opt/quant-fabric') and
            not {'03_evidence', '14_ledgers'}.intersection(root.parts), 'probe cannot use production data root')
    # Only identity lookup is synthetic; loader, verifier, evaluator and native
    # append/replay code are the exact hash-pinned installed sources.
    os.environ['QF_ROOT'] = str(root)
    sys.dont_write_bytecode = True
    identity = types.ModuleType('research_identity_v7')
    identity.research_identity = lambda *args, **kwargs: {}
    sys.modules['research_identity_v7'] = identity
    fixture_write_guard(root)
    old_dev, old_hub = load_native(old_source, BASE)
    dev, hub = load_native(target, NEW if phase == 'new' else BASE)
    params, structured, document, raw, index, claim = fixture()
    dev.validated_cashflow(structured, params)
    for module in (old_hub, hub):
        require(module.ROOT == root and root in module.INBOX.parents, 'unisolated native root')
    for path in (hub.LEDGERS, hub.REPORTS, hub.INBOX):
        path.mkdir(parents=True, exist_ok=True)
    body = hub.INBOX / index['stored_as']
    body.write_bytes(raw)
    hub.EVIDENCE_INDEX.write_bytes(json.dumps(index).encode() + b'\n')
    terminal = {'task_id': claim['task_id'], 'status': 'completed', 'claim_id': None, '_v8_commit_seq': 12}
    hub.TASKS.write_bytes((json.dumps(claim) + '\n' + json.dumps(terminal) + '\n').encode())
    immutable = {p: p.read_bytes() for p in (body, hub.EVIDENCE_INDEX, hub.TASKS)}
    loaded = hub.load_evidence(index, claim)
    require(loaded[1]['evidence_id'] == 'native-worker-id', 'native evidence ID lost')
    bad = dict(index, content_sha256='0' * 64)
    if phase == 'new':
        for challenge in (bad, dict(index, producer_attestation={})):
            try:
                hub.load_evidence(challenge, claim)
            except ValueError:
                pass
            else:
                raise RuntimeError('F2 custody challenge unexpectedly accepted')
    else:
        require(hub.load_evidence(bad, claim)[2] == structured, 'restored old loader behavior mismatch')
    record, _ = hub.build_records(index, loaded[1], structured, 'synthetic-key', claim)
    expected = '19.44' if phase == 'new' else 19.72
    require(record['slippage_stress_net'] == expected, 'F3 baseline gate operand mismatch')
    require(record['candidate_gate']['checks']['slippage_stress_net'] is (phase == 'old'), 'F3 gate verdict mismatch')
    if phase == 'new':
        require(record['preregistered_stress_net'] == '18.85' and record['actual_fee_total'] == '0.38', 'actual costs mismatch')
        other = deepcopy(claim)
        other['params']['success_gates']['minimum_slippage_stress_net'] = '19.0'
        require(hub.build_records(index, loaded[1], structured, 'k', other)[0]['candidate_gate']['checks']['slippage_stress_net'], 'alternate scenario substituted for original gate')
    with redirect_stdout(io.StringIO()):
        require(old_hub.main() == 0, 'old replay seed failed')
        original = hub.STRUCTURED.read_bytes()
        require(hub.main() == 0, 'native first replay failed')
        first = json.loads(hub.REPORT.read_bytes())
        require(hub.main() == 0, 'native repeated replay failed')
        repeat = json.loads(hub.REPORT.read_bytes())
    require(first['absorbed_count'] == (1 if phase == 'new' else 0), 'wrong successor count')
    require(repeat['absorbed_count'] == 0 and repeat['duplicate_skips'] == 1, 'replay not idempotent')
    require(not first['errors'] and not repeat['errors'], 'native replay errors')
    require(hub.STRUCTURED.read_bytes().startswith(original), 'raw interpretation history rewritten')
    rows = [json.loads(line) for line in hub.STRUCTURED.read_bytes().splitlines()]
    require(len(rows) == (2 if phase == 'new' else 1), 'lifecycle inflated')
    require(rows[-1]['evidence_id'] == 'indexed-ed1-id', 'indexed identity lost')
    require(rows[-1]['structured_backtest_result'] == structured, 'native profit/report changed')
    require(rows[-1]['development_economic_interpretation']['formal_acceptance'] is False, 'acceptance scope changed')
    require(rows[-1]['development_economic_interpretation']['independent_economic_evidence'] is False, 'development promoted to independent')
    if phase == 'new':
        require(rows[-1]['supersedes_bnb_min_backtest_absorption_key'] == rows[0]['bnb_min_backtest_absorption_key'], 'successor link lost')
        require(rows[-1]['content_sha256'] == rows[0]['content_sha256'] and rows[-1]['timestamp'] == rows[0]['timestamp'], 'execution identity changed')
    for path, original_bytes in immutable.items():
        require(path.read_bytes() == original_bytes, 'input/raw history mutated')
    print(json.dumps({'status': 'PASS', 'phase': phase, 'baseline_gate_net': expected,
                      'new_successors': first['absorbed_count'], 'repeat_new': repeat['absorbed_count'],
                      'duplicate_skips': repeat['duplicate_skips'], 'synthetic_only': True,
                      'formal_acceptance': False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--apply', action='store_true', help='Main only: switch the exact pinned two-file pair')
    modes.add_argument('--check', action='store_true', help='read-only CAS/topology/capacity check (default)')
    parser.add_argument('--source', type=Path, default=HERE / 'frozen')
    parser.add_argument('--archive-parent', type=Path, default=HERE, help='existing Main stage directory on target filesystem')
    parser.add_argument('--main-excludes-ad-hoc-launches', action='store_true',
                        help='Main confirms no uncoordinated direct launches during the locked switch')
    parser.add_argument('--isolated-probe', nargs=4, metavar=('TARGET', 'OLD', 'PHASE', 'EMPTY_FIXTURE'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.isolated_probe:
            target, old, phase, root = args.isolated_probe
            isolated_probe(Path(target).resolve(), Path(old).resolve(), phase, Path(root).resolve())
            return 0
        require(sys.version_info >= (3, 10), 'use existing Hub API venv Python >= 3.10')
        require(not args.apply or (os.geteuid() == 0 and args.main_excludes_ad_hoc_launches),
                'apply requires root and Main exclusion of ad-hoc consumer launches')
        locks = discover_locks()
        def recheck():
            require(discover_locks() == locks, 'lock topology changed')
            no_active_unlocked_consumers()
        def interrupted(signum, frame):
            raise RuntimeError('interrupted by signal %d' % signum)
        signal.signal(signal.SIGTERM, interrupted)
        report = deploy_pair(LIVE, args.source, args.archive_parent, locks, apply=args.apply, quiescence=recheck)
        print(json.dumps(report, sort_keys=True, indent=2))
        return 0
    except DeploymentFailure as exc:
        print(json.dumps(exc.report, sort_keys=True, indent=2), file=sys.stderr)
        return 2 if exc.report['status'] == 'ROLLED_BACK' else 3
    except Exception as exc:
        print(json.dumps({'status': 'ABORTED', 'error': type(exc).__name__ + ': ' + str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
