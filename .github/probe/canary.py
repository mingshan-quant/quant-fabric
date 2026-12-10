"""Temporary probe plugin: after every test, check that a fresh signed retirement is still read.
The first test after which it is not names the test that leaked state into the process."""
import sys, tempfile, traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest

def _check():
    from executor import freqtrade_bootstrap as B
    from executor.account_native_client import atomic, read_fixed, check_entry_control
    root = Path(tempfile.mkdtemp())
    binding = {'mode': 'LIVE', 'run_id': 'live-' + 'a' * 32, 'package_sha256': 'd' * 64,
               'account_gate_scope': {'environment': 'LIVE', 'live_enabled': True}}
    guard = B.EntryGuard(binding, root / 'entry_gate.json', root)
    guard.control_owner = root.stat().st_uid
    now = datetime.now(timezone.utc)
    then, later = (now - timedelta(seconds=2)).isoformat(), (now + timedelta(seconds=12)).isoformat()
    plan = dict(writer_run_id=binding['run_id'], writer_package_sha256=binding['package_sha256'],
                execute_at=then, expires_at=later, order_type='market')
    atomic(root / 'entry_gate.json', dict(run_id=binding['run_id'], package_sha256=binding['package_sha256'],
           observed_at=then, valid_until=later, reconciliation='PASS', new_entries_allowed=False,
           live_retirement=plan, account_gate={'live_enabled': True}))
    if guard.active_retirement() == plan:
        return None
    detail = {'B.datetime': repr(getattr(B, 'datetime', None)), 'B.datetime.now': None}
    try: detail['B.datetime.now'] = repr(B.datetime.now(timezone.utc))
    except Exception as e: detail['B.datetime.now'] = repr(e)
    for name, step in (('read_fixed', lambda: read_fixed(guard.control, guard.control_owner, 50_000)),
                       ('check_entry_control', lambda: check_entry_control(binding, read_fixed(guard.control, guard.control_owner, 50_000), now=datetime.now(timezone.utc))),
                       ('parsed', lambda: B.parsed(then))):
        try: step(); detail[name] = 'ok'
        except Exception: detail[name] = traceback.format_exc(limit=4)
    import executor.account_native_client as C, executor.daily_probe_ctl as D
    detail['C.read_fixed'] = repr(C.read_fixed); detail['D.utc'] = repr(D.utc); detail['C.check_entry_control'] = repr(C.check_entry_control)
    return detail

_ok_once = False

@pytest.hookimpl(trylast=True)
def pytest_runtest_logfinish(nodeid, location):
    global _ok_once
    try:
        detail = _check()
    except Exception:
        detail = {'canary_raised': traceback.format_exc(limit=6)}
    if detail is None:
        _ok_once = True
        return
    print(f"\n::error::CANARY first broken after {nodeid} (ok before: {_ok_once})", flush=True)
    for k, v in detail.items():
        print(f"CANARY {k}: {v}", flush=True)
    pytest.exit('canary broken', returncode=3)
