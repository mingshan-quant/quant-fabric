"""Create one owned drain request for the already accepted current 0.22.0."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import sys

BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep')
SOURCE = BASE / 'repair-r4/control_support.py'
SOURCE_SHA = 'ab4cc81be5d743c223dceb324728d26cb67e975aad4ad8a81042e46c9c31905f'
STAGE = BASE / 'fts-recovery-r2/fingerprint-r2'
TRANSACTION = BASE / 'repair-r4/runs/main-current220-fts-20261015-001'


def main():
    if sys.platform != 'linux' or os.geteuid() != 0 or sys.argv[1:] or Path(__file__).resolve().parent != STAGE:
        raise ValueError('Main_exact_current220_hold_entry_required')
    signal.alarm(20)
    fd = os.open(SOURCE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        item = os.fstat(fd)
        raw = os.read(fd, 65537)
    finally:
        os.close(fd)
    if item.st_uid != 0 or item.st_mode & 0o022 or len(raw) > 65536 or hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('original_reviewed_control_source_required')
    spec = importlib.util.spec_from_file_location('original_220_control', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(raw, str(SOURCE), 'exec'), module.__dict__)
    layout = module.Layout()
    with module.directory(TRANSACTION, layout.uid):
        pass
    with module.locks(layout):
        before = module.observed(layout)
        module.need(before['pointer'].get('target') == str(layout.new), 'current_accepted220_pointer_required')
        module.need(before['unit']['ActiveState'] == 'active' and before['unit']['SubState'] == 'running',
                    'current220_running_required')
        module.need(not before['hold']['exists'], 'preexisting_hold_preserved')
        process = module.process_binding(int(before['unit']['MainPID']), layout.new,
            layout.new.parent / 'synthetic-home/tools/python-3.14.7+20260901-linux-x64/bin/python3.14')
        home = module.home_binding(layout, process)
        body = {'action': 'drain', 'requested_at': module.datetime.now(module.timezone.utc).isoformat(),
                'principal': 'Main-current220-FTS-' + TRANSACTION.name, 'epoch': module.epoch(),
                'suppress_notification': True}
        content = json.dumps(body, sort_keys=True).encode() + b'\n'
        intent = {'action': 'hold', 'before': before, 'process': process, 'home_binding': home,
                  'planned_sha256': module.sha(content), 'pointer_or_DB_change': False}
        module.create(TRANSACTION / 'hold.intent.json', json.dumps(intent).encode(), layout.uid)

        def same_writer():
            module.need(module.system_show() == before['unit'], 'original_running_unit_changed')
            module.need(module.process_binding(process['pid'], layout.new,
                layout.new.parent / 'synthetic-home/tools/python-3.14.7+20260901-linux-x64/bin/python3.14') == process,
                'current220_process_changed')
            module.need(module.identity(layout.pointer, layout.uid) == before['pointer'], 'current220_pointer_changed')
            module.need(not module.identity(layout.hold, layout.uid).get('exists'), 'foreign_hold_appeared')

        result = {'hold': module.create(layout.hold, content, layout.uid, before_effect=same_writer),
                  'drained': False, 'source_pointer_changed': False, 'DB_opened': False}
        module.create(TRANSACTION / 'hold.result.json', json.dumps(result).encode(), layout.uid)
    print(json.dumps(result))
    signal.alarm(0)


if __name__ == '__main__':
    main()
