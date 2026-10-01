"""Decisive FSIZE/WAL-shm successor; no new memory increase or source change.

Local proof: python3 -B report/live_smoke_r4.py --self-test
Main only, if SQLite SHM cache creation/update is authorized:
python3 -B report/live_smoke_r4.py --execute-after-cas --authorize-sqlite-shm-cache

Without the explicit cache authorization this file will NOT run a Hub probe.
SQLite mode=ro and query_only protect logical DB/WAL data, not the WAL -shm
cache. The old FSIZE=0 prevents its initialization even with a read-only DB.
This successor allows a bounded 1 MiB native cache file, retaining every Python
write deny, protected-input restriction, AS/RSS/CPU/time bound and source CAS.
The receipt must not claim zero filesystem writes. Natural-cycle proof is pending.
"""
import ast
import hashlib
from pathlib import Path
import runpy
import sys

B = Path(__file__).resolve().parent
R3_SHA = '7e3b97ec39f5e0ea0c8bb3b04284d270a29c9f1027954cfca1b0a4a29ed06e43'
CACHE_CAP = 1024*1024

CACHE_DIAGNOSTICS = r'''
result['schema'] = 'report_readonly_post_cas_smoke_v4'
result['budget']['file_size_bytes'] = 1024*1024
result['production_writes'] = None
result['logical_database_writes'] = False
result['native_cache_writes_may_occur'] = True
result['sqlite_shm_cache_explicitly_authorized_by_main_flag'] = True
result['authorized_cache_path'] = str(R/'14_ledgers/v8_canonical_core.sqlite3-shm')
result['cache_write_attribution'] = 'STAT_CHANGE_IS_NOT_EXCLUSIVE_WRITER_ATTRIBUTION'
result['natural_cycle_acceptance'] = 'PENDING_NOT_PROVEN_BY_SMOKE'
result['prior_failure_interpretation'] = {
    'exact_live_error': 'SQLITE_IOERR_SHMOPEN', 'phase': 'READ_SNAPSHOT_WATERMARK',
    'local_reproduction': 'SAME_ACTUAL_READER_FSIZE_ZERO_FAILS_BOUNDED_SHM_CAP_READS',
    'prior_hub_native_errno': 'UNKNOWN_NOT_TRACED',
    'memory_limit_change': False, 'deployed_source_or_sql_change': False}
def cache_metadata():
    data = {}
    for suffix in ('','-wal','-shm'):
        path = R/('14_ledgers/v8_canonical_core.sqlite3'+suffix)
        try:
            st = path.lstat()
            data[suffix or 'database'] = {'path':str(path),'exists':True,
                'size':st.st_size,'mtime_ns':st.st_mtime_ns,'inode':st.st_ino,
                'mode':oct(st.st_mode & 0o777),'symlink':path.is_symlink()}
        except FileNotFoundError:
            data[suffix or 'database'] = {'path':str(path),'exists':False}
    return data
result['canonical_file_metadata_before'] = cache_metadata()
if any(row.get('symlink') for row in result['canonical_file_metadata_before'].values()):
    raise RuntimeError('CANONICAL_COMPONENT_SYMLINK')
'''


def successor():
    path=B/'live_smoke_r3.py'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==R3_SHA,'R3_IDENTITY_DRIFT'
    r3=runpy.run_path(str(path),run_name='immutable_r3_definition_only')
    module,_=r3['successor']()
    tree=ast.parse(module['REMOTE_CODE'])
    changed=0
    for node in tree.body:
        if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call):
            call=node.value
            if (isinstance(call.func,ast.Attribute) and call.func.attr=='setrlimit'
                    and isinstance(call.args[0],ast.Attribute) and call.args[0].attr=='RLIMIT_FSIZE'):
                assert ast.literal_eval(call.args[1])==(0,0)
                call.args[1]=ast.parse('(1048576,1048576)',mode='eval').body
                changed+=1
        if isinstance(node,ast.Try):
            for index,item in enumerate(node.body):
                if isinstance(item,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='observed' for t in item.targets):
                    node.body[index:index]=ast.parse(CACHE_DIAGNOSTICS).body
                    break
            node.finalbody.append(ast.parse("if 'cache_metadata' in globals():\n"
                "    result['canonical_file_metadata_after'] = cache_metadata()\n").body[0])
    assert changed==1
    code=ast.unparse(ast.fix_missing_locations(tree))
    compile(code,'guarded_stdin_smoke_r4','exec')
    module['REMOTE_CODE']=code
    module['main'].__globals__.update(REMOTE_CODE=code,__file__=str(Path(__file__).resolve()))
    return module


def self_test():
    import json
    import resource
    import shutil
    import signal
    import sqlite3
    import tempfile
    resource.setrlimit(resource.RLIMIT_CPU,(15,15))
    resource.setrlimit(resource.RLIMIT_FSIZE,(16*1024*1024,16*1024*1024))
    resource.setrlimit(resource.RLIMIT_NOFILE,(128,128))
    signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
    signal.alarm(20)
    module=successor()
    tests=runpy.run_path(str(B/'tests/test_report_closure.py'),run_name='local_synthetic_fixture_definitions')
    result=[]
    with tempfile.TemporaryDirectory(dir=B) as tmp, tests['bundle']() as bundle:
        home=Path(tmp).resolve(); origin=home/'origin'; origin.mkdir()
        tests['fixture'](origin,bundle.s)
        source=origin/'14_ledgers/v8_canonical_core.sqlite3'
        writer=sqlite3.connect(source)
        try:
            assert writer.execute('PRAGMA journal_mode=WAL').fetchone()[0]=='wal'
            writer.execute("UPDATE kernel_meta SET value='synthetic-wal' WHERE key='writer_epoch'")
            writer.commit()
            root=home/'reader'; (root/'14_ledgers').mkdir(parents=True)
            db=root/'14_ledgers/v8_canonical_core.sqlite3'
            shutil.copyfile(source,db)
            shutil.copyfile(str(source)+'-wal',str(db)+'-wal')
            before={suffix:hashlib.sha256(Path(str(db)+suffix).read_bytes()).hexdigest() for suffix in ('','-wal')}
            original_limit=resource.getrlimit(resource.RLIMIT_FSIZE)
            for cap in (0,CACHE_CAP):
                try:
                    resource.setrlimit(resource.RLIMIT_FSIZE,(cap,original_limit[1]))
                    rows,meta=bundle.s.read_canonical(root,tests['END'])
                finally:
                    resource.setrlimit(resource.RLIMIT_FSIZE,original_limit)
                shm=Path(str(db)+'-shm')
                result.append({'fsize_cap_bytes':cap,'status':meta['status'],
                    'sqlite_errorname':meta.get('sqlite_errorname'),'failure_stage':meta.get('failure_stage'),
                    'shm_size':shm.stat().st_size if shm.exists() else None})
            assert result[0]['sqlite_errorname']=='SQLITE_IOERR_SHMOPEN'
            assert result[0]['failure_stage']=='READ_SNAPSHOT_WATERMARK'
            assert result[1]['status']=='READ'
            assert 0 < result[1]['shm_size'] <= CACHE_CAP
            after={suffix:hashlib.sha256(Path(str(db)+suffix).read_bytes()).hexdigest() for suffix in ('','-wal')}
            assert before==after
            assert len(module['expected_hashes']())==3
        finally:
            writer.close()
    signal.alarm(0)
    print(json.dumps({'pass':True,'actual_deployed_source_fixture':True,'sqlite_version':sqlite3.sqlite_version,
        'same_reader_query_and_inputs':True,'logical_db_and_wal_bytes_unchanged':True,
        'only_native_shm_cache_initialized':True,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'fixture_results':result,'Hub_execution':False,'natural_cycle_acceptance':'PENDING'},indent=2))
    return 0


if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:
        raise SystemExit(self_test())
    if '--authorize-sqlite-shm-cache' not in sys.argv or '--execute-after-cas' not in sys.argv:
        raise SystemExit('NO HUB EXECUTION: Main must explicitly authorize SQLite -shm cache writes; see module docstring.')
    sys.argv.remove('--authorize-sqlite-shm-cache')
    raise SystemExit(successor()['main']())
