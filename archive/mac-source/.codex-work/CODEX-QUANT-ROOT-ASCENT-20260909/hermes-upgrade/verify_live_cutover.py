"""Independent read-only runtime/custody check after the guarded transaction exits."""
from collections import Counter
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from urllib.parse import urlparse, unquote
from packaging.utils import canonicalize_name

import live_cutover as tx
import cutover_store as store
from hermes_interlock import Interlock, DROPIN, WATCHDOG_LOCK


def main():
    os.umask(0o077)
    identity=tx.identity();tx.guard()
    assert Path(sys.prefix)==tx.NEW/'venv'
    receipt=json.loads((tx.RUN/'receipt.json').read_text())
    assert receipt['result']=='complete' and receipt['exit_code']==0
    launch=json.loads((tx.S/'live-cutover-attempt4.launch.json').read_text())
    assert not Path('/proc') .joinpath(str(launch['pid'])).exists()
    facts={r['event']:r for r in receipt['facts']}
    assert facts['OLD_UNIT_STOPPED']['start_interlock_proof']['actual_production_unit_start_skipped']
    assert 'NATIVE_MIGRATION_PASS' in facts and 'REAL_HELD_GATEWAY_PLATFORM_CRON_STATE_SMOKE_PASS' in facts
    assert tx.LINK.resolve()==tx.NEW
    assert tx.command('git','-C',str(tx.NEW),'rev-parse','HEAD')==tx.COMMIT
    assert not tx.command('git','-C',str(tx.NEW),'status','--porcelain=v1')
    assert tx.command('git','-C',str(tx.OLD),'rev-parse','HEAD')=='29112bef099274229cadff79cdff7bf7b99c4b77'
    assert not tx.command('git','-C',str(tx.OLD),'status','--porcelain=v1')
    expected=json.loads((tx.S/'expected-packages.json').read_text())
    actual={canonicalize_name(d.metadata['Name']):d.version for d in importlib.metadata.distributions()}
    assert actual==expected and len(actual)==108
    direct=json.loads(importlib.metadata.distribution('hermes-agent').read_text('direct_url.json'))
    assert Path(unquote(urlparse(direct['url']).path))==tx.NEW and direct['dir_info']['editable']
    shebang=(tx.NEW/'venv/bin/hermes').open().readline().strip()
    assert shebang=='#!'+str(tx.NEW/'venv/bin/python')
    service=tx.service();pid=int(service['MainPID']);runtime=tx.runtime()
    assert service['ActiveState']=='active' and service['NRestarts']=='0'
    assert tx.process(pid)['cwd']==str(tx.NEW)
    assert runtime['pid']==pid and runtime['code_sha']==tx.COMMIT and runtime['code_version']=='0.21.1'
    assert runtime['gateway_state']=='running' and runtime['session_store']['status']=='ok'
    assert runtime['platforms']['qqbot']['state']=='connected' and runtime['platforms']['qqbot']['writer_pid']==pid
    protected=facts['PREFLIGHT_PASS']['protected_processes']
    assert all(tx.process(int(p))==before for p,before in protected.items())
    assert not DROPIN.exists() and not DROPIN.is_symlink()
    before_gate=json.loads((tx.RUN/'interlock-preimage.json').read_text())
    assert Interlock(tx.RUN,tx.command).metadata()==before_gate['metadata']
    if not before_gate['runtime_directory_preexisted']:assert not DROPIN.parent.exists()
    assert not (tx.H/'ESTOP').exists() and not (tx.H/'.drain_request.json').exists()
    assert not (tx.RUN/'start.blocked').exists()
    if WATCHDOG_LOCK.exists():
        assert WATCHDOG_LOCK.read_text().strip()!=str(launch['pid'])
    unit_hashes=json.loads((tx.RUN/'unit-hashes.json').read_text())
    assert all(store.digest(Path(p),tx.guard)==h for p,h in unit_hashes.items())
    conn=sqlite3.connect((tx.H/'state.db').as_uri()+'?mode=ro',uri=True,timeout=2)
    try:
        conn.execute('PRAGMA query_only=ON')
        schema=conn.execute('SELECT version FROM schema_version').fetchone()[0]
        assert schema==30
    finally:conn.close()
    manifest_path=tx.PRE/'manifest.private.json'
    manifest_sha=store.digest(manifest_path,tx.guard)
    assert manifest_sha==facts['FRESH_PRIVATE_MULTISTORE_PREIMAGE_PASS']['manifest_sha256']
    manifest=json.loads(manifest_path.read_text())
    allowed=(tx.PRE,tx.S/'realstate',tx.S/'live-cutover-attempt3-20260909/preimage')
    archives={};roots=Counter();roles=Counter();configuration={}
    for row in manifest['rows']:
        source=Path(row['archive_reference']) if 'archive_reference' in row else tx.PRE/row['stored_path']
        source=source.resolve()
        assert any(source.is_relative_to(r) for r in allowed)
        assert source.is_file() and source.stat().st_mode & 0o222 == 0
        if source not in archives:
            assert store.digest(source,tx.guard)==row['archive_sha256']
            archives[source]=row['archive_sha256']
            roots[next(str(r) for r in allowed if source.is_relative_to(r))]+=1
        roles[store.role(row['path'])]+=1
        if row['path'] in ('.env','auth.json','config.yaml'):
            configuration[row['path']]=store.digest(tx.H/row['path'],tx.guard)==row['sha256']
    assert all(configuration.values()) and len(configuration)==3
    assert int(tx.service()['MainPID'])==pid
    assert all(tx.process(int(p))==before for p,before in protected.items())
    heartbeat=tx.H/'cron/ticker_heartbeat'
    assert heartbeat.exists() and time.time()-heartbeat.stat().st_mtime<90
    result=dict(result='VERIFIED_LIVE_0_21_1_READY_FOR_GOVERNED_CLI_NOT_FINAL_ACCEPTANCE',
                utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),identity=identity,
                live_link=str(tx.LINK.resolve()),version='0.21.1',commit=tx.COMMIT,
                service=tx.service(),runtime=tx.runtime(),gateway_process=tx.process(pid),
                exact_package_count=108,editable_path_and_shebang_exact=True,state_schema=schema,
                protected_processes_unchanged=protected,configuration_bytes_unchanged=configuration,
                original_unit_wrapper_dropin_hashes=unit_hashes,
                temporary_runtime_gate_exact_preimage_restored=True,owned_maintenance_released=True,
                cron_heartbeat_age_seconds=round(time.time()-heartbeat.stat().st_mtime,3),
                fresh_private_preimage=dict(path=str(tx.PRE),manifest_sha256=manifest_sha,
                    rows=len(manifest['rows']),archive_files_verified=len(archives),roles=dict(roles),
                    required_retention_roots=dict(roots),all_archives_readonly=True,
                    references_fresh_byte_bound=True),
                old_install_preserved=str(tx.OLD),transaction_receipt_sha256=store.digest(tx.RUN/'receipt.json'),
                no_manual_cron_tick=True,no_provider_or_platform_test_messages=True,
                no_consumer_implemented=True,no_post_release_state_rewind=True,
                safe_for_main_governed_native_cli=True,hermes_exclusive_transition_hold_released=True,
                pending_gaps=['Independent economic/semantic consumer acceptance',
                    'Historical attempt2 missing filename remains UNKNOWN',
                    'No synthetic model invocation or user-facing platform message test'],
                verification_resources=tx.metrics)
    path=tx.S/'live-cutover-verification.json'
    assert not path.exists()
    path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
