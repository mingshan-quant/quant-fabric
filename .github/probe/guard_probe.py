"""Temporary probe: why EntryGuard.active_retirement returns None on this interpreter/engine."""
import sys, tempfile, traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path[:0] = ['.', 'tests']
import freqtrade
print('python', sys.version.split()[0], 'freqtrade', freqtrade.__version__)
from executor.freqtrade_bootstrap import EntryGuard, parsed
from executor.account_native_client import atomic, read_fixed, check_entry_control
BIND = {'mode':'LIVE','run_id':'live-'+'a'*32,'account_gate_scope':{'environment':'LIVE','live_enabled':True}}
root = Path(tempfile.mkdtemp())
path = root/'entry_gate.json'
binding = dict(BIND, package_sha256='d'*64)
guard = EntryGuard(binding, path, root); guard.control_owner = root.stat().st_uid
now = datetime.now(timezone.utc); then=(now-timedelta(seconds=2)).isoformat(); later=(now+timedelta(seconds=12)).isoformat()
plan = dict(writer_run_id=binding['run_id'], writer_package_sha256=binding['package_sha256'], execute_at=then, expires_at=later, order_type='market')
control = dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'], observed_at=then, valid_until=later,
               reconciliation='PASS', new_entries_allowed=False, live_retirement=plan, account_gate={'live_enabled': True})
atomic(path, control)
st = path.stat(); print('mode', oct(st.st_mode), 'uid', st.st_uid, 'owner', guard.control_owner, 'root', root, root.resolve())
for name, step in [('read_fixed', lambda: read_fixed(guard.control, guard.control_owner, 50_000)),
                   ('check_entry_control', lambda: check_entry_control(binding, read_fixed(guard.control, guard.control_owner, 50_000), now=datetime.now(timezone.utc))),
                   ('parsed', lambda: (parsed(plan['execute_at']), parsed(plan['expires_at'])))]:
    try: print(name, 'OK', step())
    except Exception: print(name, 'RAISED'); traceback.print_exc(file=sys.stdout)
print('active_retirement', guard.active_retirement())
