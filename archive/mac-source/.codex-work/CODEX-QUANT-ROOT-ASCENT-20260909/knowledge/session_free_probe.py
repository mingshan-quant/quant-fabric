"""Hold the existing optional Mac pull lock for one bounded continuity test."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import time

HERE=Path(__file__).resolve().parent
LOCK=HERE/'runtime/pull.lock'
OUT=HERE/'r2-received/session-free-window.json'


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    assert not OUT.exists(), 'one_test_window_only'
    assert LOCK.parent.is_dir() and not LOCK.is_symlink()
    with LOCK.open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        data={'started_at':now(),'seconds':960,'status':'ACTIVE',
              'scope':'optional_mac_mirror_deferred_by_existing_lock_no_launchagent_edit',
              'hub_service_stop':False,'remote_probe_installed':False,
              'release':'automatic_process_exit_or_finally','source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        OUT.write_text(json.dumps(data,indent=2)+'\n')
        print(json.dumps(data),flush=True)
        start=time.monotonic()
        try:
            time.sleep(960)
        finally:
            data.update(finished_at=now(),elapsed_seconds=time.monotonic()-start,status='RELEASED')
            OUT.write_text(json.dumps(data,indent=2)+'\n')
            print(json.dumps(data),flush=True)


if __name__=='__main__':
    main()
