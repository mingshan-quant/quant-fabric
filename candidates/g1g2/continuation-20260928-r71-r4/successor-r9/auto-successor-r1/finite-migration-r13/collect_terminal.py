"""Preserve a bounded OS terminal observation without changing native capture."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
STATE = ROOT / '09_configs/research_settlement_receiver_state'
EVENT = STATE / '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=5).stdout


def main():
    intent = EVENT / 'repairs/consumer-migration-r11/native-attempts/acceptor/launch-intent.json'
    value = json.loads(intent.read_bytes())
    unit = value['unit'] + '.service'
    if unit != 'qf-native-consumer-migration-r11-qual.service':
        raise ValueError('exact_subject_required')
    captures = list((BASE / 'independent-consumer-review-r11').glob('capture/*/*/receipt.json'))
    if len(captures) != 1:
        raise ValueError('exact_capture_required')
    receipt = captures[0]
    observed = datetime.now(timezone.utc)
    deadline = datetime.fromisoformat(value['at']) + timedelta(seconds=480)
    keys = ('ActiveState', 'SubState', 'Result', 'ExecMainCode', 'ExecMainStatus',
            'MainPID', 'ExecMainExitTimestamp')
    args = ['systemctl', 'show', unit]
    for key in keys:
        args.extend(('-p', key))
    props = dict(row.split('=', 1) for row in command(*args).splitlines() if '=' in row)
    for key in ('ExecMainCode', 'ExecMainStatus', 'MainPID'):
        props[key] = int(props[key])
    jobs = [row for row in command('systemctl', 'list-jobs', '--no-legend', '--plain', '--no-pager').splitlines()
            if unit in row]
    capture = json.loads(receipt.read_bytes())
    if (props['ActiveState'] != 'failed' or props['ExecMainStatus'] != 124
        or props['ExecMainCode'] != 1 or props['MainPID'] != 0 or jobs
        or capture['execution']['reason'] != 'timeout' or not deadline < observed):
        raise ValueError('terminal_observation_not_satisfied')
    record = dict(schema_version='native_terminal_reconciliation_v1', intent=ref(intent),
        receipt=ref(receipt), native_unit=unit, native_deadline_at=deadline.isoformat(),
        observed_at=observed.isoformat(), systemd=props, active_jobs=jobs,
        terminal_status='TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE', acceptance=False,
        native_retry_allowed=False, observation_command=args, raw_capture_unchanged=True)
    directory = HERE / 'raw'
    directory.mkdir(exist_ok=True)
    path = directory / 'r11-terminal-reconciliation.json'
    with path.open('x') as stream:
        json.dump(record, stream, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps(ref(path)))


if __name__ == '__main__':
    main()
