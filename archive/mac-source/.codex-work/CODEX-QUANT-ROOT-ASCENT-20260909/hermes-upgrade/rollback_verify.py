"""Read-only production rollback verification; only private staging receipts are written."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

import live_cutover as tx
import cutover_store as store


def main():
    os.umask(0o077)
    identity = tx.identity()
    tx.guard()
    output = tx.S/'rollback-verification-20260909'
    assert not output.exists()
    output.mkdir(mode=0o700)
    assert tx.LINK.resolve() == tx.OLD
    pid = int(tx.service()['MainPID'])
    assert pid == 364146 and tx.process(pid)['cwd'] == str(tx.OLD)
    assert tx.service()['ActiveState'] == 'active' and tx.service()['NRestarts'] == '0'
    protected = {p: tx.process(p) for p in tx.PROTECTED}
    expected_ticks = {3628251: 893808278, 3840730: 912365905,
                      3840731: 912365905, 2959653: 838178301}
    assert all(protected[p]['start_ticks'] == t for p,t in expected_ticks.items())
    r = tx.wait_runtime('running', '29112bef099274229cadff79cdff7bf7b99c4b77', 10)
    assert not (tx.H/'ESTOP').exists() and not (tx.H/'.drain_request.json').exists()
    assert not Path('/root/.hermes/ESTOP').exists()
    # Nonblocking ownership tests only. Never execute a production cron tick.
    for p in (tx.H/'cron/.tick.lock', tx.S/'live-cutover.exclusive.lock'):
        with p.open('r') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
    original = json.loads((tx.S/'hub-before.json').read_text())
    path_hashes = {}
    for raw,row in original['paths'].items():
        path = Path(raw)
        actual = store.digest(path, tx.guard)
        assert actual == row['sha256']
        path_hashes[raw] = actual
    db_results = []
    for rel in ('state.db', 'kanban.db', 'cron/executions.db'):
        deadline = time.monotonic()+120
        conn = sqlite3.connect((tx.H/rel).as_uri()+'?mode=ro', uri=True, timeout=2)
        try:
            conn.execute('PRAGMA query_only=ON')
            def progress():
                tx.guard()
                return int(time.monotonic()>deadline)
            conn.set_progress_handler(progress, 10000)
            assert conn.execute('PRAGMA quick_check').fetchone() == ('ok',)
            row = dict(path=rel, quick_check_ok=True)
            if rel == 'state.db':
                row['schema_version'] = conn.execute('SELECT version FROM schema_version').fetchone()[0]
                assert row['schema_version'] == 26
            db_results.append(row)
        finally:
            conn.close()
    # Store opaque persistent-file hashes privately, never file contents or credentials.
    selected = {'.env', 'auth.json', 'config.yaml', 'memories', 'sessions', 'pairing'}
    def inventory():
        return {str(p.relative_to(tx.H)): store.digest(p, tx.guard)
                for p in store.managed(tx.H) if p.relative_to(tx.H).parts[0] in selected}
    custody = None
    for attempt in range(2):
        before = inventory(); time.sleep(2); after = inventory()
        if before == after:
            custody = after
            break
    assert custody is not None, 'PERSISTENT_CUSTODY_NOT_STABLE'
    private = output/'persistent-hashes.private.json'
    private.write_text(json.dumps(custody, indent=2)+'\n'); private.chmod(0o400)
    archives = []
    for p in sorted(tx.S.glob('realstate/*.db.gz')) + sorted(tx.S.glob('live-cutover*/preimage/files/**/*.gz')):
        archives.append(dict(path=str(p), bytes=p.stat().st_size, mode=oct(p.stat().st_mode & 0o777),
                             sha256=store.digest(p, tx.guard)))
    assert tx.LINK.resolve() == tx.OLD
    assert int(tx.service()['MainPID']) == pid
    assert all(tx.process(p) == before for p,before in protected.items())
    r = tx.wait_runtime('running', '29112bef099274229cadff79cdff7bf7b99c4b77', 10)
    hb = tx.H/'cron/ticker_heartbeat'
    assert hb.exists() and time.time()-hb.stat().st_mtime < 90
    report = dict(result='VERIFIED_OLD_RUNTIME_RESTORED_UPGRADE_NOT_ACTIVATED',
                  utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), identity=identity,
                  live_link=str(tx.LINK.resolve()), service=tx.service(), runtime=r,
                  protected_processes=protected, databases=db_results,
                  original_entrypoint_unit_wrapper_source_hashes_unchanged=path_hashes,
                  maintenance_absent=True, native_cron_lock_available=True, upgrade_lock_available=True,
                  cron_heartbeat_age_seconds=round(time.time()-hb.stat().st_mtime, 3),
                  persistent_file_custody=dict(count=len(custody), stable=True,
                      private_inventory_path=str(private), private_inventory_sha256=store.digest(private),
                      not_a_quiesced_restore_preimage=True),
                  preserved_archives=archives, resources=tx.metrics,
                  safe_for_governed_cli_on_current_old_version=True,
                  no_live_schema_migration=True, no_symlink_switch=True, no_database_restore=True,
                  no_provider_calls=True, no_consumer_implemented=True,
                  historical_missing_path_role='UNKNOWN_FILENAME_NOT_CAPTURED',
                  future_cutover_requires_fresh_complete_quiesced_preimage=True)
    (output/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report),flush=True)


if __name__ == '__main__':
    main()
