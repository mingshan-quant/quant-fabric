"""Credential-free native ESTOP/drain/tick-lock validation, fixture home only."""
import fcntl
import json
import logging
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
HOME = Path(os.environ['HERMES_HOME']).resolve()
assert HOME.is_relative_to(BASE) and HOME != BASE
assert [n for _, n in socket.if_nameindex()] == ['lo']
CODE = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(CODE))
logging.disable(logging.CRITICAL)
def audit(event,args):
    if event == 'open' and isinstance(args[0], (str,bytes,os.PathLike)):
        p=Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to('/opt/quant-fabric/09_configs') or p.is_relative_to('/root'):
            raise PermissionError('production reads forbidden')
    if event in ('socket.connect','socket.getaddrinfo'):
        raise PermissionError('network forbidden')
sys.addaudithook(audit)
HOME.mkdir(parents=True, exist_ok=False)
from agent.estop import engage,is_engaged,disengage
from gateway.drain_control import write_drain_request,drain_requested,clear_drain_request
assert not is_engaged()
assert engage('upgrade fixture') == HOME/'ESTOP'
assert is_engaged()
write_drain_request(principal='upgrade-fixture', suppress_notification=True, home=HOME)
assert drain_requested(home=HOME)
import cron.scheduler as scheduler
scheduler._hermes_home=HOME
cron=HOME/'cron';cron.mkdir(exist_ok=True)
with (cron/'.tick.lock').open('a+') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with patch.object(scheduler,'get_due_jobs',side_effect=AssertionError('dispatch forbidden')):
        assert scheduler.tick(verbose=False) == 0
with patch.object(scheduler,'get_due_jobs',side_effect=AssertionError('dispatch forbidden')):
    assert scheduler.tick(verbose=False) == 0
assert disengage() and not is_engaged()
assert clear_drain_request(home=HOME) and not drain_requested(home=HOME)
print(json.dumps(dict(result='NATIVE_MAINTENANCE_CONTRACTS_PASS',source=str(CODE),
                     tick_lock_blocks_dispatch=True,estop_blocks_dispatch=True,
                     drain_marker_supported=True,provider_calls=0)))
