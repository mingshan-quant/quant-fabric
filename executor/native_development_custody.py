"""Prepare rule data with the same protected release that issued its receipt."""
import json
import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import monotonic


RETRY_AFTER_SECONDS = 120
PREPARE_TIMEOUT_SECONDS = 15


def defer_retry(supervisor, package, now):
    retries = getattr(supervisor, '_development_prepare_retry_after', {})
    retries[package] = now + RETRY_AFTER_SECONDS
    supervisor._development_prepare_retry_after = retries


def poll_development(supervisor):
    """Keep the custody process out of the account observation loop."""
    now = monotonic()
    retry_after = getattr(supervisor, '_development_prepare_retry_after', {})
    supervisor._development_prepare_retry_after = {package: at for package, at in retry_after.items() if at > now}
    pending = getattr(supervisor, '_development_prepare', None)
    if pending is None:
        return
    process, package = pending
    status = process.poll()
    if status is None:
        return
    supervisor._development_prepare = None
    if status:
        defer_retry(supervisor, package, now)
        logging.getLogger(__name__).warning('native development preparation package=%s status=%s', package, status)


def schedule_development(supervisor, controller, writer, package, profile):
    """Start at most one job, then let normal rotation reread durable PREPARED."""
    from executor.live_first_entry_v1 import DEVELOPMENT
    from executor.native_prepare_profile import protected
    from producer.contract_v1 import sha256, strict_json

    consumer = supervisor.consumer
    if (getattr(supervisor, '_development_prepare', None) is not None
            or package in getattr(supervisor, '_development_prepare_retry_after', {})
            or os.path.lexists(consumer.directory / package)):
        return False
    deployment = controller.deployment()
    release = Path(deployment['release_root'])
    if profile != release / 'live-profile.json':
        return False
    owner = consumer.db.stat().st_uid
    try:
        consumer._receipt_directory(owner)
        raw = protected(consumer.live_entry_receipt_path(package), owner=owner, maximum=8192)
        receipt = strict_json(raw)
    except (OSError, ValueError):
        return False
    if type(receipt) is not dict or receipt.get('kind') != DEVELOPMENT:
        return False
    manifest = strict_json(protected(release / 'SOURCE_MANIFEST.json', owner=owner, maximum=50000))
    source = manifest.get('component_sources', {}).get('executor/live_ctl.py', deployment['source_commit'])
    command = [sys.executable, '-IB', str(Path(__file__).resolve()), str(release), source,
               writer['package_sha256'], writer['run_id'], package, sha256(raw)]
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    supervisor._development_prepare = (process, package)
    return True


def prepare_from_publisher(release, source, writer, run_id, package, receipt_pin):
    # The separate process imports only the configured publisher's release.
    sys.path.insert(0, str(release))
    from executor.account_native_client import read_fixed
    from executor.freqtrade_consumer import Consumer
    from executor.live_ctl import Controller
    from executor.live_first_entry_v1 import DEVELOPMENT
    from executor.native_prepare_profile import protected
    from producer.contract_v1 import ContractError, sha256, strict_json

    controller = Controller()
    with controller._admission_publisher(source, 'holdout', set()) as (original, profile):
        controller.holdout_custody_ready(original.directory / 'live_entry_receipts')
        selected = controller.state()
        gate = read_fixed(original.directory / writer / 'control/entry_gate.json', 0, 50000)
        if (selected['phase'] != 'ON' or not selected['enabled'] or not selected['manage_existing']
                or (selected['package_sha256'], selected['run_id']) != (writer, run_id)
                or gate['run_id'] != run_id or gate['reconciliation'] != 'PASS'
                or not gate['new_entries_allowed'] or gate['live_rule_execution'] != 'SIGNED_NET_TARGET_V1'
                or any(gate.get(key) for key in ('capacity_blocker', 'live_retirement',
                                                 'live_retirement_hold', 'live_retirement_error'))):
            raise ContractError('native_development_original_writer_changed')
        with original.connect() as db:
            running = db.execute("SELECT digest,run_id FROM runs WHERE status IN ('STARTING','RUNNING')").fetchall()
            row = db.execute('SELECT status FROM runs WHERE digest=?', (package,)).fetchone()
        if running != [(writer, run_id)]:
            raise ContractError('native_development_original_writer_changed')
        if row is not None or os.path.lexists(original.directory / package):
            raise ContractError('native_development_existing_result_inspect')
        raw = protected(original.live_entry_receipt_path(package), owner=0, maximum=8192)
        if sha256(raw) != receipt_pin or strict_json(raw).get('kind') != DEVELOPMENT:
            raise ContractError('native_development_original_receipt_changed')
        consumer = Consumer.__new__(Consumer)
        consumer.directory = original.directory
        consumer.db = original.db
        consumer.intake = original.intake
        # Apply the deadline to prechecks. Let the transaction finish without
        # injecting an asynchronous timeout between its file and SQL writes.
        signal.alarm(0)
        record = consumer.prepare(package, now=controller.clock(), native_profile=profile, execution_mode='LIVE')
        if record['live_entry_admission']['receipt_sha256'] != receipt_pin:
            raise ContractError('native_development_prepare_unknown_inspect')
        return {'prepared': package}


def main(args):
    release, source, writer, run_id, package, receipt_pin = args
    release = Path(release)
    if (os.geteuid() != 0 or release.parent != Path('/opt/quant-fabric/06_services/research-executor-v1/releases')
            or release.resolve(strict=True) != release or not re.fullmatch('[a-f0-9]{40}', source)
            or not re.fullmatch('live-[a-f0-9]{32}', run_id)
            or any(not re.fullmatch('[a-f0-9]{64}', pin) for pin in (writer, package, receipt_pin))
            or writer == package):
        raise ValueError('native_development_prepare_identity')
    return prepare_from_publisher(release, source, writer, run_id, package, receipt_pin)


if __name__ == '__main__':
    signal.alarm(PREPARE_TIMEOUT_SECONDS)
    try:
        print(json.dumps(main(sys.argv[1:])))
    except (ValueError, OSError, TypeError, KeyError) as error:
        reason = str(error)
        print(json.dumps({'error': reason if re.fullmatch('[a-zA-Z0-9_]{1,100}', reason)
                          else 'native_development_prepare_unknown_inspect'}))
        raise SystemExit(1) from None
