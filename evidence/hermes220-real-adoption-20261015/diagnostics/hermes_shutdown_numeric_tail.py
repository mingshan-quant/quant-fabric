"""Project only this stop's numeric phases from the original bounded log tail."""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timedelta, timezone

path = '/opt/quant-fabric/09_configs/hermes/logs/gateway.log'
fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
try:
    before = os.fstat(fd)
    assert stat.S_ISREG(before.st_mode)
    offset = max(0, before.st_size - 524288)
    os.lseek(fd, offset, os.SEEK_SET)
    raw = os.read(fd, 524288)
    after = os.fstat(fd)
    assert (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
finally:
    os.close(fd)
if offset:
    raw = raw.partition(b'\n')[2]
phases = {'Shutdown phase: drain done': 'drain', 'executor quiesced': 'executor',
          'SessionDB close done': 'DBclose', 'Gateway stopped (total teardown': 'finished'}
warnings = ('still running', 'skipping SessionDB', 'SessionDB close error',
            'SessionDB handle sweep error', 'Runner SessionDB handle sweep error',
            'Shared SessionDB close error', 'drain timed out')
evidence = []
warning_count = 0
matched = 0
for line in raw.decode('utf8', errors='replace').splitlines():
    stamp = re.match(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', line)
    if not stamp:
        continue
    local = datetime.strptime(stamp[1], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone(timedelta(hours=8)))
    utc = local.astimezone(timezone.utc)
    if not datetime(2026, 10, 14, 19, 10, 0, tzinfo=timezone.utc) <= utc <= datetime(2026, 10, 14, 19, 10, 50, tzinfo=timezone.utc):
        continue
    matched += 1
    warning_count += int(any(term in line for term in warnings))
    for term, kind in phases.items():
        if term in line:
            suffix = line.partition(term)[2]
            nums = re.findall(r'True|False|[-+]?\d+(?:\.\d+)?', suffix)
            evidence.append({'kind': kind, 'original_BJT': stamp[1], 'utc': utc.isoformat(), 'numeric_fields': nums[:11]})
print(json.dumps({'utc': datetime.now(timezone.utc).isoformat(), 'path': path,
                  'writer_old_pid': 1089714, 'writer_old_start': 60758099,
                  'inode': before.st_ino, 'offset': offset, 'tail_bytes': len(raw),
                  'tail_sha256': hashlib.sha256(raw).hexdigest(),
                  'matched_window_lines': matched, 'phases': evidence,
                  'warning_count_in_window': warning_count,
                  'debug_close_or_unsaved_events': 'UNKNOWN',
                  'private_messages_exported': False}))
