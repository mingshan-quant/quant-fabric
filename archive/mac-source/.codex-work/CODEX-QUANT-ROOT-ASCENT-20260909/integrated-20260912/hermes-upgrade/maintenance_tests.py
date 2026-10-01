"""Native maintenance protocol, generated HOME, zero provider/network calls."""
import fcntl
import json
import logging
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch
from paths import BASE as B, FINAL

out = B/sys.argv[1]
assert not out.exists() and out.is_relative_to(B)
out.mkdir(mode=0o700)
home = out/'hermes';home.mkdir()
os.environ.clear()
os.environ.update(HOME=str(out), HERMES_HOME=str(home), PATH='/usr/bin:/bin', PYTHONDONTWRITEBYTECODE='1')
assert [n for _, n in socket.if_nameindex()]==['lo']
sys.path.insert(0, str(FINAL))


def audit(event, args):
    if event=='open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if path.is_relative_to('/root') or path.is_relative_to('/opt/quant-fabric/09_configs'):
            raise PermissionError('No production fixture reads')
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise PermissionError('No provider/network requests')


sys.addaudithook(audit)
logging.disable(logging.CRITICAL)
from agent.estop import engage, is_engaged, disengage
from gateway.drain_control import write_drain_request, drain_requested, clear_drain_request
import cron.scheduler as scheduler

assert not is_engaged()
engage('non-economic isolated maintenance fixture')
assert is_engaged()
write_drain_request(principal='upgrade-fixture', suppress_notification=True, home=home)
assert drain_requested(home=home)
scheduler._hermes_home = home
cron = home/'cron';cron.mkdir(exist_ok=True)
with (cron/'.tick.lock').open('a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    with patch.object(scheduler, 'get_due_jobs', side_effect=AssertionError('dispatch forbidden')):
        assert scheduler.tick(verbose=False)==0
with patch.object(scheduler, 'get_due_jobs', side_effect=AssertionError('dispatch forbidden')):
    assert scheduler.tick(verbose=False)==0
assert disengage() and not is_engaged()
assert clear_drain_request(home=home) and not drain_requested(home=home)
data = dict(status='BUILDER_NATIVE_MAINTENANCE_PASS', tick_lock_blocks_dispatch=True,
            estop_blocks_dispatch=True, drain_marker_supported=True, provider_calls=0, final_release=str(FINAL))
(out/'results.json').write_text(json.dumps(data, indent=2)+'\n')
print(json.dumps(data))
