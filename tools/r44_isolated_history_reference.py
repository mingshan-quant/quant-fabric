"""Main-only read-only stopped-history reference builder; no CLI or writer.

build(consumer, record) returns candidate facts, never an activation/proof/intent.
The fixed future 7ef closure must include 17 before/after SQLite backups. Missing
originals fail closed. No Gate/NativeAccountRoot constructor is invoked.
"""
from datetime import datetime, timezone
from pathlib import Path
import os
import re
import shlex
import stat
import time

BASE = Path('/opt/quant-fabric/14_ledgers/research_consumer_v1')
EVENT = Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
WORK380 = EVENT/'R41_FAILED_TEST_11DEF_QUIESCE_R3'
WORK7EF = EVENT/'R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE'
STATUS380 = EVENT/'R41_FAILEDTEST_R3_STATUS380_FULL.json'
POST380_PIN = {'bytes':9003446,'sha256':'18e6460708fcc664657bcbc43ab466ce47c65a596ca4e0352df873b7001cd2e2'}
STATUS380_PIN = {'bytes':49452,'sha256':'0f5bf15e67b3d837526fd6588204b5810d0fd6442c1d847064b2ab8f508840d3'}
ROOT573_PIN = {'bytes':8714890,'sha256':'49ab751900f4deb9e3b03b04b864c650708be94a6f0b2fb65154082eaafcea7a'}
PARENT = 'qf-native-supervisor.service'
PARENT_BIRTH = (3091492,169006111)
CHILD_BIRTH = (3090099,168926207)
SDK_BIRTH = 168926237
CERT_NAMES = ('PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json')
EMPTY = ('PartOf','BindsTo','BoundBy','ConsistsOf','Triggers','TriggeredBy','OnFailure',
         'RequiredBy','WantedBy','Wants','DropInPaths')
EXEC_PROPS = ('ExecCondition','ExecStartPre','ExecStartPost','ExecStop','ExecStopPost')
UNSUPPORTED = ('FinalKillSignal','OnSuccess','PropagatesStopTo','StopPropagatedFrom')


def _components():
    from executor import account_native_root as a
    from executor import freqtrade_consumer as c
    return a,a._isolated_source(),c


def _pin(p,raw):
    return {'bytes':len(raw),'sha256':p.sha(raw)}


def _logical_pin(p,value):
    return _pin(p,p.post_bytes(value))


def _directory(p,path):
    path=Path(path)
    p.need(path.is_absolute() and path.resolve(strict=True)==path,'isolated_builder_physical_directory')
    for item in (path,*path.parents):
        s=item.lstat()
        p.need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,
               'isolated_builder_protected_directory')


def _document(p,path,cap=16000000,pin=None):
    raw=p.protected(path,cap,pin=pin,private=True)
    value=p.parse(raw)
    # STATUS380 is an immutable, already pinned legacy JSON original with
    # whitespace. Preserve its bytes; every other document remains canonical.
    original_status=(Path(path)==STATUS380 and pin==STATUS380_PIN)
    p.need(type(value)is dict and (p.post_bytes(value)==raw or original_status),
           'isolated_builder_canonical_document')
    return value,_pin(p,raw)


def _no_events(p,logical,rid,pkg):
    for name in ('order_events','account_gate_intents'):
        p.need(name in logical['tables'],'isolated_builder_complete_root_tables')
        for row in logical['tables'][name]:
            body=p._json_sql(row['body'])
            p.need(type(body)is dict and row.get('run_id')!=rid and body.get('run_id')!=rid
                   and body.get('package_sha256')!=pkg,'isolated_builder_old_target_execution')


def _strip_target(p,logical,record,*,required):
    """Only the exact fresh PREPARED row may extend a closure/573 snapshot."""
    out={'schema':logical['schema'],'tables':{k:list(v) for k,v in logical['tables'].items()}}
    hits=[r for r in out['tables']['runs'] if r.get('run_id')==record['run_id']
          or r.get('digest')==record['package_sha256']]
    p.need(len(hits)==1 if required else len(hits)<=1,'isolated_builder_exact_new_row')
    prepared=None
    if hits:
        row=hits[0]
        p.need(set(row)=={'digest','run_id','status','prepared_at','record'}
               and row['digest']==record['package_sha256'] and row['run_id']==record['run_id']
               and row['status']=='PREPARED' and type(row['record'])is dict
               and set(row['record'])=={'sqlite_blob_hex'}
               and bytes.fromhex(row['record']['sqlite_blob_hex'])==p.canonical(record),
               'isolated_builder_new_PREPARED_original_BLOB')
        p.utc(row['prepared_at']);prepared=row['prepared_at'];out['tables']['runs'].remove(row)
    _no_events(p,out,record['run_id'],record['package_sha256'])
    cfg=record['account_gate_scope'];scope=p.canonical([cfg[k] for k in ('environment','exchange','account_id')]).decode()
    p.need(all(r['scope']!=scope for r in out['tables']['account_gate_scope'])
           and all(r['scope']!=scope for r in out['tables']['account_gate_intents']),
           'isolated_builder_new_scope_already_initialized')
    return out,prepared


def _business380(p,snapshot,baseline):
    root=snapshot['root']['logical'];history=baseline['runs']
    p.need(set(snapshot['runs'])==set(history) and len(history)==6,'isolated_builder_380_six_history')
    rows={r['run_id']:r for r in root['tables']['runs']}
    p.need(set(rows)==set(history),'isolated_builder_380_exact_runs')
    for rid,item in history.items():
        row=rows[rid];old=item['run']
        p.need(row['status']==old['status'] and row['prepared_at']==old['prepared_at']
               and p._json_sql(row['record'])==old['record'],'isolated_builder_380_original_records')
        db=snapshot['runs'][rid]['trade']['logical']['tables']
        p.need(all(db[k]==sorted([{n:p.typed(v) for n,v in row.items()} for row in item['tables'][k]],key=p.post_bytes)
                   for k in ('trades','orders')),'isolated_builder_380_original_trades_orders')
    p.need(sorted(root['tables']['account_gate_scope'],key=p.post_bytes)==sorted(baseline['account_scope_rows'],key=p.post_bytes)
           and sorted(root['tables']['account_gate_intents'],key=p.post_bytes)==sorted(baseline['account_intent_rows'],key=p.post_bytes)
           and len(baseline['account_intent_rows'])==54,'isolated_builder_380_original_financial_rows')
    semantic={'root':root,'runs':{rid:{'trade':v['trade']['logical'],'entry':v['entry']['logical']}
                                  for rid,v in snapshot['runs'].items()}}
    p.need(snapshot['semantic_sha256']==p.sha(p.post_bytes(semantic))
           and snapshot['recovery_evidence_complete']is True
           and snapshot['restore_authorized']is False,'isolated_builder_380_semantic_snapshot')
    return semantic


def _backup380(p,snapshot,phase):
    expected=[('root-consumer',BASE/'consumer.sqlite3',snapshot['root'])]
    for rid,value in snapshot['runs'].items():
        for kind,name in (('trade','trades.dryrun.sqlite'),('entry','entry_attempts.sqlite3')):
            db=value[kind]
            p.need(db is not None,'isolated_builder_380_all12_databases')
            expected.append((rid+'-'+kind,Path(db['source']),db))
    p.need(len(expected)==13,'isolated_builder_380_all13_backups')
    for folder,source,db in expected:
        p.need(db['source']==str(source) and db['logical_sha256']==p.sha(p.post_bytes(db['logical']))
               and db['consistent_backup_quickcheck_and_full_logical_verified']is True
               and db['recovery_evidence_complete']is True and db['restore_authorized']is False,
               'isolated_builder_380_backup_metadata')
        desc=db['consistent_backup'];relative=phase+'/'+folder+'/consistent.sqlite3'
        p.need(desc['path']==relative,'isolated_builder_380_backup_fixed_path')
        path=WORK380/relative;p.protected(path,p.MAX_DB,pin={k:desc[k] for k in ('bytes','sha256')},private=True)
        with p.readonly_db(path,0,historical_quiet=True) as c:
            p.need(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
                   and p.dump_connection(c)==db['logical'],'isolated_builder_380_backup_integrity')


def _old380(p,baseline):
    _directory(p,WORK380)
    p.need(not os.path.lexists(WORK380/'FAILURE.json'),'isolated_builder_380_failure_present')
    ref=p.parse(p.fixed_copy(p.REFERENCE_NAME,p.REFERENCE_PIN))
    p.need(ref['kind']=='ROOT_POSTSTOP_HISTORICAL_REFERENCE_ONLY_NOT_ADMISSION_OR_FRESH_SAMPLE'
           and ref['financial_admission']is False and ref['restore_authorized']is False
           and ref['baseline351']=={'bytes':214559,'sha256':p.BASELINE_SHA}
           and ref['source_POST']==dict(POST380_PIN,path=str(WORK380/'POST/SNAPSHOT.json'))
           and ref['source_status380']==dict(STATUS380_PIN,path=str(STATUS380)),
           'isolated_builder_fixed386_provenance')
    status,_=_document(p,STATUS380,100000,STATUS380_PIN)
    pre,_=_document(p,WORK380/'PRE/SNAPSHOT.json')
    _business380(p,pre,baseline);pre_semantic=pre['semantic_sha256']
    _backup380(p,pre,'PRE');del pre
    post,_=_document(p,WORK380/'POST/SNAPSHOT.json',pin=POST380_PIN)
    _business380(p,post,baseline)
    p.need(pre_semantic==post['semantic_sha256'],'isolated_builder_380_pre_post_changed')
    _backup380(p,post,'POST')
    p.need(ref['root_consumer_database']['source']==str(BASE/'consumer.sqlite3')
           and ref['root_consumer_database']['schema']==post['root']['logical']['schema']
           and ref['root_consumer_database']['POST_logical_sha256']==p.sha(p.post_bytes(post['root']['logical'])),
           'isolated_builder_386_root_binding')
    events=status['events'];child='qf-native-'+p.OLD_RUN+'.service'
    names={'PREFLIGHT.json','INTENT.json','CLOSED_ACK.json','RESULT.json'}|{
        prefix+unit+'.json' for unit in (child,PARENT) for prefix in ('QUIET.','STOP_INTENT.','STOP_SUBMITTED.')}
    p.need(set(events)==names,'isolated_builder_380_complete_events')
    for name,desc in events.items():
        value,_=_document(p,WORK380/name,100000,{k:desc[k] for k in ('bytes','sha256')})
        p.need(value==desc['body'],'isolated_builder_380_event_original')
    result=events['RESULT.json']['body']
    p.need(p.sha(p.post_bytes(result))==p.RESULT_SHA and result==ref['stop_result']['body']
           and result['disposition']=='STOP_UNRECONCILED' and result['restore_authorized']is False
           and events['PREFLIGHT.json']['body']['semantic_sha256']==pre_semantic
           and events['INTENT.json']['body']['semantic_sha256']==pre_semantic,
           'isolated_builder_380_result_binding')
    p.need(p.fixed_copy(p.RESULT_NAME,{'bytes':421,'sha256':p.RESULT_SHA})==p.post_bytes(result),
           'isolated_builder_380_control_result_copy')
    births={}
    for unit in (child,PARENT):
        declared=status['units'][unit]['known_pid_births'];births.update(declared)
        intent=events['STOP_INTENT.'+unit+'.json']['body'];submitted=events['STOP_SUBMITTED.'+unit+'.json']['body']
        quiet=events['QUIET.'+unit+'.json']['body']
        p.need(intent['unit']==unit and intent['argv']==['/usr/bin/systemctl','stop','--no-block',unit]
               and intent['known_pid_births']==declared and submitted['rc']==0
               and quiet['original_processes_gone']is True and quiet['cgroups']=={}
               and quiet['unit']['MainPID']==quiet['unit']['ControlPID']=='0'
               and quiet['unit']['ActiveState'] in ('inactive','failed'),
               'isolated_builder_380_complete_stop_semantics')
    p.need({(int(k),v) for k,v in births.items()}==p.OLD_KERNEL,'isolated_builder_380_exact_births')
    history={item['source']:item for item in ref['history_databases']}
    expected={str(BASE/item['run']['record']['package_sha256']/'state'/name)
              for item in baseline['runs'].values() for name in p.STATE_NAMES}
    p.need(len(history)==len(ref['history_databases'])==12 and set(history)==expected,
           'isolated_builder_386_all12_history')
    for rid,item in baseline['runs'].items():
        for kind,name in (('trade','trades.dryrun.sqlite'),('entry','entry_attempts.sqlite3')):
            db=post['runs'][rid][kind];row=history[str(BASE/item['run']['record']['package_sha256']/'state'/name)]
            p.need(db['source']==row['source'] and row['owner']==65532 and db['logical']['schema']==row['schema']
                   and db['logical_sha256']==row['logical_sha256']
                   and {k:len(v) for k,v in db['logical']['tables'].items()}==row['table_row_counts'],
                   'isolated_builder_386_history_binding')
    return ref,history,births


def _empty7ef(p,business):
    p.need(set(business)=={'root','trades','journal','history'},'isolated_builder_7ef_business_schema')
    journal=business['journal'];trades=business['trades']
    p.need(set(journal['tables'])==p.STOPPED098_JOURNAL and all(v==[] for v in journal['tables'].values()),
           'isolated_builder_7ef_complete_empty_journal')
    a,_,_=_components()
    try:
        a._isolated_7ef_ledger_pin('trades.dryrun.sqlite',trades)
        a._isolated_7ef_ledger_pin('entry_attempts.sqlite3',journal)
    except a.ContractError as exc:
        raise p.SourceError('isolated_builder_7ef_original_full_target_DB') from exc
    _no_events(p,business['root'],p.WARM_RUN,p.WARM_PACKAGE)


def _stop_semantics7ef(p,semantics):
    p.need(set(semantics)=={'unit','fragment','dbus'},'isolated_builder_7ef_stop_semantics_schema')
    unit='qf-native-'+p.WARM_RUN+'.service';u=semantics['unit']
    exact={'LoadState':'loaded','ActiveState':'active','SubState':'running','MainPID':str(CHILD_BIRTH[0]),
        'ControlPID':'0','NRestarts':'0','Transient':'yes','FragmentPath':'/run/systemd/transient/'+unit,
        'SourcePath':'','Restart':'no','RefuseManualStop':'no','KillMode':'control-group','KillSignal':'15',
        'SendSIGHUP':'no','SendSIGKILL':'yes','TimeoutStopUSec':'1min 30s','SuccessAction':'none',
        'FailureAction':'none','JobTimeoutAction':'none','StopWhenUnneeded':'no','ProtectHome':'yes',
        'NoNewPrivileges':'yes','ControlGroup':'/system.slice/'+unit}
    p.need(all(u.get(k)==v for k,v in exact.items()) and all(u.get(k)=='' for k in EMPTY)
           and all(k not in u or u[k]=='' for k in EXEC_PROPS) and all(k not in u for k in UNSUPPORTED)
           and set(u.get('Requires','').split())=={'system.slice','sysinit.target'},
           'isolated_builder_7ef_original_stop_policy')
    p._pin_row(semantics['fragment']);d=semantics['dbus']
    p.need(set(d)=={'get_unit','object_path','properties'} and d['get_unit']['returncode']==0
           and d['get_unit']['stderr']=='' and re.fullmatch(r'/org/freedesktop/systemd1/unit/[A-Za-z0-9_]+',d['object_path'])
           and shlex.split(d['get_unit']['stdout'])==['o',d['object_path']]
           and set(d['properties'])==set(EXEC_PROPS+UNSUPPORTED), 'isolated_builder_7ef_typed_stop_properties')
    for name in EXEC_PROPS:
        p.need(d['properties'][name]=={'returncode':0,'stdout':'a(sasbttttuii) 0\n','stderr':''},
               'isolated_builder_7ef_stop_hook_present')
    for name in UNSUPPORTED:
        p.need(d['properties'][name]=={'returncode':1,'stdout':'','stderr':'Unknown property or interface.\n'},
               'isolated_builder_7ef_stop_property_changed')


_RESUME662_STAGE = EVENT/'R44_7EF_ONCE_STOP_RESUME662_R1'
_RESUME662_PRIOR = {'/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/FAILURE.json': {'bytes': 112, 'sha256': 'c58c9b187280c235275ead720737fde6ef928c7185d1ae69e53d6461ec726cb1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/INPUTS.json': {'bytes': 3723, 'sha256': '343df4d986d749d75a1633bd0e99c14c0f963739c590ecf4c642c47d2518de33'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/PARENT_PRE.json': {'bytes': 8739329, 'sha256': 'd4e92cf181c82f6de6c63bec9b4f898481a08b994909696f04b6f06a3fe097a5'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/PARENT_STOP_INTENT.json': {'bytes': 2633, 'sha256': '9c794d1fd5538999a0a00452b7b2e2697a3874d3c1fb1fbd1c9d8d9ddd234c1a'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/MAIN_SEALED_INPUTS.json': {'bytes': 904, 'sha256': 'e81c0fbe9ed0b156d219de7c2a2a036f9e26c14d2d2c72317f5c47b50ee5ab3d'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/closure7ef.py': {'bytes': 12552, 'sha256': '686f622700be631698bf11c0617c3c42f9da58084d52bf9b6bf5299acd3ad0cd'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/driver.py': {'bytes': 3196, 'sha256': 'eab0aa479d4d15dc82e56c152448d98a3f892ea017c80003d578bb9854a1cf1f'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/root_backend7ef.py': {'bytes': 29431, 'sha256': '908f9138a82b5a21b723efac09e07ddae199514fd5f14c94fb2b4525cb307f91'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/root_primitives.py': {'bytes': 13964, 'sha256': '31e8977b8cf8e5804e45fb10f628f86a76d90361d6d06cff0fee7983a8d311d1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/SEAL_AND_EXECUTE.py': {'bytes': 3133, 'sha256': 'e2d5db3e7a4929ea2ca712e27ec17b06fe72993bdad9cb6a4aed0e0edd15b8a1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/stderr.private': {'bytes': 1768, 'sha256': 'ab40563a1cf2e5a5f9c76f97840ce53e758f8f1c4e3d242f2a8d6e485d5a4751'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/stdout.json': {'bytes': 0, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}
_RESUME662_BACKUPS = [{'backup': '0.sqlite3', 'logical_sha256': '0a8f0424cd72259f8fa3043aef47a818f607df139c988f992e73162ca33aacd3', 'pin': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/entry_attempts.sqlite3'}, {'backup': '1.sqlite3', 'logical_sha256': '3da216d722c1d94c093a80e45c762a85909e4800fe9b0cdd279bf8d213c98807', 'pin': {'bytes': 94208, 'sha256': 'f0866d12f6dc02c17a305af61f8ae790f763702374bdd1b79183eb17b689f9d6'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/trades.dryrun.sqlite'}, {'backup': '2.sqlite3', 'logical_sha256': '23cc5896df1ab5c4c6a32f47534a095e2fce6c08325577f8ae8356b4a1080291', 'pin': {'bytes': 53248, 'sha256': '6b89d6d91799371f2cc758806717374596b6c5e117e299e4175e69e9f1a9841c'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/entry_attempts.sqlite3'}, {'backup': '3.sqlite3', 'logical_sha256': 'b330ed9ecc00306c823226260e2c009e217cfdafbe36958dbfc5e749225b0a01', 'pin': {'bytes': 102400, 'sha256': '1c4edcfffb256c37ce8fe69c342a777d905078d1737d0e665e4bd403746f5ee0'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/trades.dryrun.sqlite'}, {'backup': '4.sqlite3', 'logical_sha256': 'dc859ec1458973eed1bdcb73a78de90acb7ad2818e1a7d2227ac0f083355bf0c', 'pin': {'bytes': 20480, 'sha256': 'f2362e3737f1173717e04547c0396b863ab0139549883be1de4f758bad9529bd'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/entry_attempts.sqlite3'}, {'backup': '5.sqlite3', 'logical_sha256': '52290be109aede246c70a9ae7ea03567e87e45725d54ad2f84bc0ec14109bc5c', 'pin': {'bytes': 94208, 'sha256': 'a738e2b40578b6967c583006e456bc71e3320e168fbb3697aac9369d2f70b897'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/trades.dryrun.sqlite'}, {'backup': '6.sqlite3', 'logical_sha256': '886cd764cff9cb6296abc665675e5c2c41f5209a924abc91bd4d7e357e8dbc4a', 'pin': {'bytes': 81920, 'sha256': '0b65bb18deb96a072756900f6f6069d5206b95beb578d7169e58c7a743fd5ab2'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/entry_attempts.sqlite3'}, {'backup': '7.sqlite3', 'logical_sha256': '95fae7f3f7574dfd22336f97b7e218bfd0c65e05a3344921f4cb2006d884f8ff', 'pin': {'bytes': 114688, 'sha256': '7f744a3e9b94713758f5654ec98e8e1c9908597f0b9c1ec1ea9f6ed1e6f76959'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/trades.dryrun.sqlite'}, {'backup': '8.sqlite3', 'logical_sha256': '0a8f0424cd72259f8fa3043aef47a818f607df139c988f992e73162ca33aacd3', 'pin': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/entry_attempts.sqlite3'}, {'backup': '9.sqlite3', 'logical_sha256': '74383ccdbca2651c171b1fa455a6706294a9f56ed85b902d1515fdc5793e51d6', 'pin': {'bytes': 94208, 'sha256': 'b7d8a2c81698220f31be0070c1ffdd963d7f938195fe36433e3cbd3d97dcb46d'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/trades.dryrun.sqlite'}, {'backup': '10.sqlite3', 'logical_sha256': '277c39baf5982eed6c079537fddaa2b23211f6976e7da4ac1e41dd80ea7444ed', 'pin': {'bytes': 61440, 'sha256': 'd193e3467b4fdb0dbbf9a87f0c735073082ed1324e8bcbdf5bff54173b3b7c44'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/entry_attempts.sqlite3'}, {'backup': '11.sqlite3', 'logical_sha256': 'd2844962590f25e24a14b20678e37a5ca76f6fcbe80f9d45effeef7470f9cd27', 'pin': {'bytes': 94208, 'sha256': 'cec3f84e0c49b457a2063b32beb8b76690249e61d334dae440f56bacfc15db08'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/trades.dryrun.sqlite'}, {'backup': '12.sqlite3', 'logical_sha256': '8c13d1901245f647d7539095ff7666d95bd220927f37407c06272427963f2e71', 'pin': {'bytes': 45056, 'sha256': '80041ab0d7c71907bba7e814e7ab2cc27ef0ffeff0f1eb18b300fc43e29f616c'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/entry_attempts.sqlite3'}, {'backup': '13.sqlite3', 'logical_sha256': '6f578e9662bf737cfe8433f231270e61dc5ec910e953655c70554e2497500247', 'pin': {'bytes': 94208, 'sha256': '37d7e07b8dfe7de60d07a533bb6ae1685df7c8868343aa8464df0f20286f9423'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/trades.dryrun.sqlite'}, {'backup': '14.sqlite3', 'logical_sha256': '987b9427f3516647a6ad5894fe5a2e5e86aff868150750183a04ec4b74d678a8', 'pin': {'bytes': 6148096, 'sha256': '0d59b17ecd97e065fa7011808a5044be6cb559358c67f17984cb0b8fcea8a16e'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3'}, {'backup': '15.sqlite3', 'logical_sha256': '0a17b95566869d3e1853dde9c392e0c484d5a2a2094cca1748f3aa66e6ccde94', 'pin': {'bytes': 20480, 'sha256': '690d91d6e22aef05c7af0e4f345d2a7944226554029bc2ae62a06c4f34b921cc'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/entry_attempts.sqlite3'}, {'backup': '16.sqlite3', 'logical_sha256': 'aa5acaa34822a591e006701ad32e5fc173785a68b85426e40581b61210a16fc5', 'pin': {'bytes': 94208, 'sha256': '01515d1cc5f94ae6d18024b2abe42443aced7e8c159286fb1f7acbb60162ab64'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/trades.dryrun.sqlite'}]
_RESUME662_SOURCES = {'closure7ef.py': {'bytes': 12552, 'sha256': '686f622700be631698bf11c0617c3c42f9da58084d52bf9b6bf5299acd3ad0cd'}, 'root_primitives.py': {'bytes': 13968, 'sha256': 'f9c2f9543ca5f6ab6731f682558a3fa4ce2c46ea5a61c403fb4e32e3e3192f53'}, 'root_backend7ef.py': {'bytes': 30101, 'sha256': '4c4dc016e1ea961c1e8538e380e7ee2ed2e27054e62ca77c66e14f552953d48d'}, 'resume662.py': {'bytes': 18087, 'sha256': 'a5b6e6e9710a8cc44d311904a01ace8f33c8e3a8603448c62316a86523d97338'}}

_POSTSTOP675_FACTS = {'prior': {'/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/FAILURE.json': {'bytes': 112, 'sha256': 'c58c9b187280c235275ead720737fde6ef928c7185d1ae69e53d6461ec726cb1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/INPUTS.json': {'bytes': 3723, 'sha256': '343df4d986d749d75a1633bd0e99c14c0f963739c590ecf4c642c47d2518de33'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/PARENT_PRE.json': {'bytes': 8739329, 'sha256': 'd4e92cf181c82f6de6c63bec9b4f898481a08b994909696f04b6f06a3fe097a5'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE/PARENT_STOP_INTENT.json': {'bytes': 2633, 'sha256': '9c794d1fd5538999a0a00452b7b2e2697a3874d3c1fb1fbd1c9d8d9ddd234c1a'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/MAIN_SEALED_INPUTS.json': {'bytes': 904, 'sha256': 'e81c0fbe9ed0b156d219de7c2a2a036f9e26c14d2d2c72317f5c47b50ee5ab3d'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/closure7ef.py': {'bytes': 12552, 'sha256': '686f622700be631698bf11c0617c3c42f9da58084d52bf9b6bf5299acd3ad0cd'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/driver.py': {'bytes': 3196, 'sha256': 'eab0aa479d4d15dc82e56c152448d98a3f892ea017c80003d578bb9854a1cf1f'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/root_backend7ef.py': {'bytes': 29431, 'sha256': '908f9138a82b5a21b723efac09e07ddae199514fd5f14c94fb2b4525cb307f91'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_ONCE_STOP_FIXED_R4/root_primitives.py': {'bytes': 13964, 'sha256': '31e8977b8cf8e5804e45fb10f628f86a76d90361d6d06cff0fee7983a8d311d1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/SEAL_AND_EXECUTE.py': {'bytes': 3133, 'sha256': 'e2d5db3e7a4929ea2ca712e27ec17b06fe72993bdad9cb6a4aed0e0edd15b8a1'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/stderr.private': {'bytes': 1768, 'sha256': 'ab40563a1cf2e5a5f9c76f97840ce53e758f8f1c4e3d242f2a8d6e485d5a4751'}, '/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_STOP662_MAIN_ONCE/stdout.json': {'bytes': 0, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}, 'backups': [{'backup': '0.sqlite3', 'logical_sha256': '0a8f0424cd72259f8fa3043aef47a818f607df139c988f992e73162ca33aacd3', 'pin': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/entry_attempts.sqlite3'}, {'backup': '1.sqlite3', 'logical_sha256': '3da216d722c1d94c093a80e45c762a85909e4800fe9b0cdd279bf8d213c98807', 'pin': {'bytes': 94208, 'sha256': 'f0866d12f6dc02c17a305af61f8ae790f763702374bdd1b79183eb17b689f9d6'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/trades.dryrun.sqlite'}, {'backup': '2.sqlite3', 'logical_sha256': '23cc5896df1ab5c4c6a32f47534a095e2fce6c08325577f8ae8356b4a1080291', 'pin': {'bytes': 53248, 'sha256': '6b89d6d91799371f2cc758806717374596b6c5e117e299e4175e69e9f1a9841c'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/entry_attempts.sqlite3'}, {'backup': '3.sqlite3', 'logical_sha256': 'b330ed9ecc00306c823226260e2c009e217cfdafbe36958dbfc5e749225b0a01', 'pin': {'bytes': 102400, 'sha256': '1c4edcfffb256c37ce8fe69c342a777d905078d1737d0e665e4bd403746f5ee0'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/trades.dryrun.sqlite'}, {'backup': '4.sqlite3', 'logical_sha256': 'dc859ec1458973eed1bdcb73a78de90acb7ad2818e1a7d2227ac0f083355bf0c', 'pin': {'bytes': 20480, 'sha256': 'f2362e3737f1173717e04547c0396b863ab0139549883be1de4f758bad9529bd'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/entry_attempts.sqlite3'}, {'backup': '5.sqlite3', 'logical_sha256': '52290be109aede246c70a9ae7ea03567e87e45725d54ad2f84bc0ec14109bc5c', 'pin': {'bytes': 94208, 'sha256': 'a738e2b40578b6967c583006e456bc71e3320e168fbb3697aac9369d2f70b897'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/trades.dryrun.sqlite'}, {'backup': '6.sqlite3', 'logical_sha256': '886cd764cff9cb6296abc665675e5c2c41f5209a924abc91bd4d7e357e8dbc4a', 'pin': {'bytes': 81920, 'sha256': '0b65bb18deb96a072756900f6f6069d5206b95beb578d7169e58c7a743fd5ab2'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/entry_attempts.sqlite3'}, {'backup': '7.sqlite3', 'logical_sha256': '95fae7f3f7574dfd22336f97b7e218bfd0c65e05a3344921f4cb2006d884f8ff', 'pin': {'bytes': 114688, 'sha256': '7f744a3e9b94713758f5654ec98e8e1c9908597f0b9c1ec1ea9f6ed1e6f76959'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/trades.dryrun.sqlite'}, {'backup': '8.sqlite3', 'logical_sha256': '0a8f0424cd72259f8fa3043aef47a818f607df139c988f992e73162ca33aacd3', 'pin': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/entry_attempts.sqlite3'}, {'backup': '9.sqlite3', 'logical_sha256': '74383ccdbca2651c171b1fa455a6706294a9f56ed85b902d1515fdc5793e51d6', 'pin': {'bytes': 94208, 'sha256': 'b7d8a2c81698220f31be0070c1ffdd963d7f938195fe36433e3cbd3d97dcb46d'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/trades.dryrun.sqlite'}, {'backup': '10.sqlite3', 'logical_sha256': '277c39baf5982eed6c079537fddaa2b23211f6976e7da4ac1e41dd80ea7444ed', 'pin': {'bytes': 61440, 'sha256': 'd193e3467b4fdb0dbbf9a87f0c735073082ed1324e8bcbdf5bff54173b3b7c44'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/entry_attempts.sqlite3'}, {'backup': '11.sqlite3', 'logical_sha256': 'd2844962590f25e24a14b20678e37a5ca76f6fcbe80f9d45effeef7470f9cd27', 'pin': {'bytes': 94208, 'sha256': 'cec3f84e0c49b457a2063b32beb8b76690249e61d334dae440f56bacfc15db08'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/trades.dryrun.sqlite'}, {'backup': '12.sqlite3', 'logical_sha256': '8c13d1901245f647d7539095ff7666d95bd220927f37407c06272427963f2e71', 'pin': {'bytes': 45056, 'sha256': '80041ab0d7c71907bba7e814e7ab2cc27ef0ffeff0f1eb18b300fc43e29f616c'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/entry_attempts.sqlite3'}, {'backup': '13.sqlite3', 'logical_sha256': '6f578e9662bf737cfe8433f231270e61dc5ec910e953655c70554e2497500247', 'pin': {'bytes': 94208, 'sha256': '37d7e07b8dfe7de60d07a533bb6ae1685df7c8868343aa8464df0f20286f9423'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/trades.dryrun.sqlite'}, {'backup': '14.sqlite3', 'logical_sha256': '987b9427f3516647a6ad5894fe5a2e5e86aff868150750183a04ec4b74d678a8', 'pin': {'bytes': 6148096, 'sha256': '0d59b17ecd97e065fa7011808a5044be6cb559358c67f17984cb0b8fcea8a16e'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3'}, {'backup': '15.sqlite3', 'logical_sha256': '0a17b95566869d3e1853dde9c392e0c484d5a2a2094cca1748f3aa66e6ccde94', 'pin': {'bytes': 20480, 'sha256': '690d91d6e22aef05c7af0e4f345d2a7944226554029bc2ae62a06c4f34b921cc'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/entry_attempts.sqlite3'}, {'backup': '16.sqlite3', 'logical_sha256': 'aa5acaa34822a591e006701ad32e5fc173785a68b85426e40581b61210a16fc5', 'pin': {'bytes': 94208, 'sha256': '01515d1cc5f94ae6d18024b2abe42443aced7e8c159286fb1f7acbb60162ab64'}, 'source': '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/trades.dryrun.sqlite'}], 'sources': {'closure7ef.py': {'bytes': 12552, 'sha256': '686f622700be631698bf11c0617c3c42f9da58084d52bf9b6bf5299acd3ad0cd'}, 'root_primitives.py': {'bytes': 13968, 'sha256': 'f9c2f9543ca5f6ab6731f682558a3fa4ce2c46ea5a61c403fb4e32e3e3192f53'}, 'root_backend7ef.py': {'bytes': 30101, 'sha256': '4c4dc016e1ea961c1e8538e380e7ee2ed2e27054e62ca77c66e14f552953d48d'}, 'resume662.py': {'bytes': 18087, 'sha256': 'a5b6e6e9710a8cc44d311904a01ace8f33c8e3a8603448c62316a86523d97338'}}, 'event': {'FAILURE.json': {'bytes': 112, 'sha256': 'c58c9b187280c235275ead720737fde6ef928c7185d1ae69e53d6461ec726cb1'}, 'INPUTS.json': {'bytes': 3723, 'sha256': '343df4d986d749d75a1633bd0e99c14c0f963739c590ecf4c642c47d2518de33'}, 'ONE_RESUME.json': {'bytes': 19424, 'sha256': 'c3ae9190d230235fef7cf5cc2398b26693403a2d4b91647bbe719173d4b53063'}, 'PARENT_POST.json': {'bytes': 6212, 'sha256': '7a014745fd954e9fff0b5d2e549a7433d7d33d2f7cb698d465968ca86f3822ed'}, 'PARENT_PRE.json': {'bytes': 8739329, 'sha256': 'd4e92cf181c82f6de6c63bec9b4f898481a08b994909696f04b6f06a3fe097a5'}, 'PARENT_STOP_INTENT.json': {'bytes': 2633, 'sha256': '9c794d1fd5538999a0a00452b7b2e2697a3874d3c1fb1fbd1c9d8d9ddd234c1a'}, 'PARENT_SUBMITTED.json': {'bytes': 211, 'sha256': '459615197fb5740bd065b0ad2a82e7b2e06d547e877788c8dc3df7f7d344d9ba'}, 'POST.json': {'bytes': 8734297, 'sha256': '31e0c21c492451c058224b827e83ade486196c533ebe9aaedbec0feb20d833a1'}, 'PRE.json': {'bytes': 8739328, 'sha256': '098d1771f293d302541d8c92a24236df82219144be5293571d09185d4a82f757'}, 'RESUME_FAILURE.json': {'bytes': 228, 'sha256': 'b2a56521df705bb4fca8ba4cfcddfd5d29c0f1615323dc2ac8dc6ea629005c96'}, 'STOP_INTENT.json': {'bytes': 402, 'sha256': '5b017a553e20c8a8250ab2fcaafb5ba4b3385b70dc5477e91111b92c72a3fa8b'}, 'SUBMITTED.json': {'bytes': 211, 'sha256': '459615197fb5740bd065b0ad2a82e7b2e06d547e877788c8dc3df7f7d344d9ba'}}, 'partial': {'0.json': {'bytes': 387, 'sha256': '54dd331bdd68928cf7a1890a30eb2cce4a655a3119712047548ba51efdb2b226'}, '0.sqlite3': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, '1.json': {'bytes': 385, 'sha256': '87f35c8b30c1bb3ef1c93eaed78b327c1715de43122bb927a38df89a2c34e5da'}, '1.sqlite3': {'bytes': 94208, 'sha256': 'f0866d12f6dc02c17a305af61f8ae790f763702374bdd1b79183eb17b689f9d6'}, '10.json': {'bytes': 388, 'sha256': '4083dda1711449aa985b3b46c3a72f8c7a910ef75e5221bfa8c62c4eaee785e4'}, '10.sqlite3': {'bytes': 61440, 'sha256': 'd193e3467b4fdb0dbbf9a87f0c735073082ed1324e8bcbdf5bff54173b3b7c44'}, '11.json': {'bytes': 386, 'sha256': '1c7b64e0db88272811ff959e17bb5b2f577cfc996a2bb529c3f3cb098106d940'}, '11.sqlite3': {'bytes': 94208, 'sha256': 'cec3f84e0c49b457a2063b32beb8b76690249e61d334dae440f56bacfc15db08'}, '12.json': {'bytes': 388, 'sha256': '97e07ec55a022e150d17cedf52534474cbfa368e82a5a77e814ecdb9f04d2d79'}, '12.sqlite3': {'bytes': 45056, 'sha256': '80041ab0d7c71907bba7e814e7ab2cc27ef0ffeff0f1eb18b300fc43e29f616c'}, '13.json': {'bytes': 386, 'sha256': '985438aad995971ca8a5e86ec30bafae58f8e6761d5861466f4d54957ff9c48c'}, '13.sqlite3': {'bytes': 94208, 'sha256': '37d7e07b8dfe7de60d07a533bb6ae1685df7c8868343aa8464df0f20286f9423'}, '14.sqlite3': {'bytes': 6148096, 'sha256': '0d59b17ecd97e065fa7011808a5044be6cb559358c67f17984cb0b8fcea8a16e'}, '2.json': {'bytes': 387, 'sha256': 'f53f8e90f7f70a934901d6c666e4c07aba2ef1cbe3f46b687253babe5d78ae87'}, '2.sqlite3': {'bytes': 53248, 'sha256': '6b89d6d91799371f2cc758806717374596b6c5e117e299e4175e69e9f1a9841c'}, '3.json': {'bytes': 386, 'sha256': '95bfac1d560d07af06b7c21e632c4830143d2193c0353175a474582553579ff5'}, '3.sqlite3': {'bytes': 102400, 'sha256': '1c4edcfffb256c37ce8fe69c342a777d905078d1737d0e665e4bd403746f5ee0'}, '4.json': {'bytes': 387, 'sha256': '2c5fdc1f11cdeedc869684327a0d0e6c1a8346391aa154a1dd05e281eb8e237d'}, '4.sqlite3': {'bytes': 20480, 'sha256': 'f2362e3737f1173717e04547c0396b863ab0139549883be1de4f758bad9529bd'}, '5.json': {'bytes': 385, 'sha256': '662a08ac0cec4b4db64bc116973d84de998db741e6a0c2698077d9e2fe06683e'}, '5.sqlite3': {'bytes': 94208, 'sha256': 'a738e2b40578b6967c583006e456bc71e3320e168fbb3697aac9369d2f70b897'}, '6.json': {'bytes': 387, 'sha256': 'f1f3843cfde3e0a865fdf734afdbd306277da3bafa8118c939310aa8e718ab9f'}, '6.sqlite3': {'bytes': 81920, 'sha256': '0b65bb18deb96a072756900f6f6069d5206b95beb578d7169e58c7a743fd5ab2'}, '7.json': {'bytes': 386, 'sha256': 'e39682a66169d77a33450e93e6a346bb529dc798e40ea2eb4336476c68892de6'}, '7.sqlite3': {'bytes': 114688, 'sha256': '7f744a3e9b94713758f5654ec98e8e1c9908597f0b9c1ec1ea9f6ed1e6f76959'}, '8.json': {'bytes': 387, 'sha256': 'da75e7ae9291fdaa8cc80e6fb7fd66f53d0aacbf45d227070bd3d4f14c33993c'}, '8.sqlite3': {'bytes': 45056, 'sha256': '0b80225eb8c8238f29b6c9f9973c8df26971575a92e745e93cdb3b80459111cb'}, '9.json': {'bytes': 385, 'sha256': '10e85b0858f5aeec0d3a3db62e0847e0fff32cfbf34b0745f806ebb261790676'}, '9.sqlite3': {'bytes': 94208, 'sha256': 'b7d8a2c81698220f31be0070c1ffdd963d7f938195fe36433e3cbd3d97dcb46d'}}, 'physical': {'/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/entry_attempts.sqlite3': {'': {'bytes': 45056, 'ctime_ns': 1793025735000000000, 'dev': 1799, 'exists': True, 'inode': 17, 'mtime_ns': 1793025735000000000, 'sha256': '4de6bb2e7167e60dc4c29b586c9b0034f4030cd6cba3eee2e3c21f225b4aea34'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1793068815000000000, 'dev': 1799, 'exists': True, 'inode': 29, 'mtime_ns': 1793068815000000000, 'sha256': 'ed7cb0df1ef8796f8857d54d54c2a237604b48cd7410f34a851c3580f86ab797'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/entry_attempts.sqlite3': {'': {'bytes': 53248, 'ctime_ns': 1792975743000000000, 'dev': 1797, 'exists': True, 'inode': 16, 'mtime_ns': 1792975743000000000, 'sha256': 'f93b230e3a6b797b1087c8a26c7f09b474f87f6f051ed6c522a71624f065b953'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1792971577000000000, 'dev': 1797, 'exists': True, 'inode': 28, 'mtime_ns': 1792971577000000000, 'sha256': '055c81180d6a7a934490d8e083bab53d5728cd55ca5648d02a8d530df2868d54'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073354000000000, 'dev': 1797, 'exists': True, 'inode': 30, 'mtime_ns': 1793073354000000000, 'sha256': '3c4e8c8b6225267e04d982120439c3babde2b118ef2fbae68cf01ba46e78211d'}, '-wal': {'bytes': 2294872, 'ctime_ns': 1793073354000000000, 'dev': 1797, 'exists': True, 'inode': 29, 'mtime_ns': 1792975743000000000, 'sha256': 'ea919e2150f7240fffc5cab4acb0e5b7fc48fee134a153f65905d145c03b51ba'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/entry_attempts.sqlite3': {'': {'bytes': 20480, 'ctime_ns': 1792734059000000000, 'dev': 1792, 'exists': True, 'inode': 17, 'mtime_ns': 1792734059000000000, 'sha256': '0f06a552ba00ec705c4c5c6cccf90b6812a3e9d0354562d2be477f79091b1579'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1792888515000000000, 'dev': 1792, 'exists': True, 'inode': 31, 'mtime_ns': 1792888515000000000, 'sha256': '73ba6efaa2cb8c1fc4d306402c7c9c80bef90580fd43768c16ec13406314c598'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073401000000000, 'dev': 1792, 'exists': True, 'inode': 33, 'mtime_ns': 1793073401000000000, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '-wal': {'bytes': 0, 'ctime_ns': 1793073401000000000, 'dev': 1792, 'exists': True, 'inode': 32, 'mtime_ns': 1792890107000000000, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/entry_attempts.sqlite3': {'': {'bytes': 81920, 'ctime_ns': 1792968842000000000, 'dev': 1796, 'exists': True, 'inode': 16, 'mtime_ns': 1792968842000000000, 'sha256': '4707454473c128c7ba899873fcb638863f3a6c35ad488482e0d8d0e9971be87d'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/trades.dryrun.sqlite': {'': {'bytes': 114688, 'ctime_ns': 1792973782000000000, 'dev': 1796, 'exists': True, 'inode': 28, 'mtime_ns': 1792973782000000000, 'sha256': 'ffed788f62fb8b82e53e344310a987c98b40299147b7100f87de5b1fffa7355f'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073401000000000, 'dev': 1796, 'exists': True, 'inode': 30, 'mtime_ns': 1793073401000000000, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '-wal': {'bytes': 0, 'ctime_ns': 1793073401000000000, 'dev': 1796, 'exists': True, 'inode': 29, 'mtime_ns': 1792973787000000000, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/entry_attempts.sqlite3': {'': {'bytes': 45056, 'ctime_ns': 1793043977000000000, 'dev': 1800, 'exists': True, 'inode': 16, 'mtime_ns': 1793043977000000000, 'sha256': '4de6bb2e7167e60dc4c29b586c9b0034f4030cd6cba3eee2e3c21f225b4aea34'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1793043980000000000, 'dev': 1800, 'exists': True, 'inode': 28, 'mtime_ns': 1793043980000000000, 'sha256': '6d2abcdf9875ae090e6715cd1b6ab3af32fce254ce0488d1ae66db5fa4b7f7a4'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073354000000000, 'dev': 1800, 'exists': True, 'inode': 30, 'mtime_ns': 1793073354000000000, 'sha256': 'bac62219db2ed301d723d8d1d05d55fa9a6b3610e39c2010ffe6b1f341e33f1f'}, '-wal': {'bytes': 45352, 'ctime_ns': 1793073354000000000, 'dev': 1800, 'exists': True, 'inode': 29, 'mtime_ns': 1793059621000000000, 'sha256': '8f19516d210e157a159d49d6ca5069fbabf1c6b7cd8a3a9fa47b32301e81e5a5'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/entry_attempts.sqlite3': {'': {'bytes': 61440, 'ctime_ns': 1792823296000000000, 'dev': 1795, 'exists': True, 'inode': 16, 'mtime_ns': 1792823296000000000, 'sha256': '023ae140f323f7b8146805493f9d2954388152a88b0a190c31cd8bfc2ed1cee6'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1792819547000000000, 'dev': 1795, 'exists': True, 'inode': 28, 'mtime_ns': 1792819547000000000, 'sha256': '30cfc1a44a9248c9ffe3da9ea3d53ebd6f1d9ffdae7e6f5d0c11005cc21b5390'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073401000000000, 'dev': 1795, 'exists': True, 'inode': 30, 'mtime_ns': 1793073401000000000, 'sha256': '3a6554c59ffbb7211f901738466d448a7a4fa7fee831da314d643447d9001e04'}, '-wal': {'bytes': 1718072, 'ctime_ns': 1793073401000000000, 'dev': 1795, 'exists': True, 'inode': 29, 'mtime_ns': 1792886821000000000, 'sha256': '2a31615fba46c6246f06a9d19bbe93ec3dc9ae2202e0c0c7150798548b9b0b5a'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/entry_attempts.sqlite3': {'': {'bytes': 45056, 'ctime_ns': 1792796471000000000, 'dev': 1794, 'exists': True, 'inode': 18, 'mtime_ns': 1792796471000000000, 'sha256': '5e90caff43ffdcad844fa36965e10c4a99faaf71eb63af9af6b4283931542ce6'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1792824599000000000, 'dev': 1794, 'exists': True, 'inode': 30, 'mtime_ns': 1792824599000000000, 'sha256': '192572d311c42deb02c5ac73cc349219c8ca453ac7286bd375be1137990cf5dc'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073401000000000, 'dev': 1794, 'exists': True, 'inode': 32, 'mtime_ns': 1793073401000000000, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '-wal': {'bytes': 0, 'ctime_ns': 1793073401000000000, 'dev': 1794, 'exists': True, 'inode': 31, 'mtime_ns': 1792898661000000000, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3': {'': {'bytes': 6148096, 'ctime_ns': 1793065253948053063, 'dev': 64771, 'exists': True, 'inode': 932939, 'mtime_ns': 1793065253948053063, 'sha256': 'd3b7d5d1d307c13338b51ac4414b8b4b998fdc84b764164309d9d5310ff67855'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/entry_attempts.sqlite3': {'': {'bytes': 20480, 'ctime_ns': 1792782171000000000, 'dev': 1793, 'exists': True, 'inode': 16, 'mtime_ns': 1792782171000000000, 'sha256': 'bc3aa699ec5cbc222da1cf654f14de07ad84317cb4ecce1381c8364a82735078'}, '-journal': {'exists': False}, '-shm': {'exists': False}, '-wal': {'exists': False}}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/trades.dryrun.sqlite': {'': {'bytes': 94208, 'ctime_ns': 1792834321000000000, 'dev': 1793, 'exists': True, 'inode': 28, 'mtime_ns': 1792834321000000000, 'sha256': '4a56d72c62948e9ff751315c5a109d1e8260e65e477abb7397cdd6a67d6c5ba4'}, '-journal': {'exists': False}, '-shm': {'bytes': 32768, 'ctime_ns': 1793073401000000000, 'dev': 1793, 'exists': True, 'inode': 30, 'mtime_ns': 1793073401000000000, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '-wal': {'bytes': 0, 'ctime_ns': 1793073401000000000, 'dev': 1793, 'exists': True, 'inode': 29, 'mtime_ns': 1792942633000000000, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}}, 'trace': {'bytes': 2717, 'sha256': '7c36b94d86339d0cb7abdcaffa68d5c4f326d26256a3d594d413aa0baff68303'}, 'controller_manifest': {'bytes': 25286, 'sha256': '102956154d82ba18501354f8e94e883517e1636c72765430021e639c0cec5a50'}, 'controller_custody': {'bytes': 1015, 'sha256': '9545fa682e22f1082dc4f29bad6d2d077f2e8e3786944e593b2975bb73ba4912'}}
_POSTSTOP675_SOURCE = {'bytes': 27875, 'sha256': 'cfdf0c509fa8a311588c1b6b27c674c026c7aa6aa19a30a93870df1511c3d409'}
_POSTSTOP675_FACTS_PIN = {'bytes': 24063, 'sha256': '0504ab3dd0c71a25b6bfeb17c57c678b9651ea6c532a8e4df8008401e63353a3'}
_POSTSTOP675_STAGE = EVENT/'R44_7EF_POSTSTOP675_FINALIZER_R2'

METADATA693 = {'/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/trades.dryrun.sqlite-shm': {'bytes': 32768, 'dev': 1792, 'inode': 33, 'mtime_ns': 1793075679000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/293bc2ac226f632d1848b12a508a780d56cf00d3622caa61a11b1b7559e8c379/state/trades.dryrun.sqlite-wal': {'bytes': 0, 'dev': 1792, 'inode': 32, 'mtime_ns': 1792890107000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/trades.dryrun.sqlite-shm': {'bytes': 32768, 'dev': 1796, 'inode': 30, 'mtime_ns': 1793075679000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e/state/trades.dryrun.sqlite-wal': {'bytes': 0, 'dev': 1796, 'inode': 29, 'mtime_ns': 1792973787000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/trades.dryrun.sqlite-shm': {'bytes': 32768, 'dev': 1795, 'inode': 30, 'mtime_ns': 1793075679000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': '3a6554c59ffbb7211f901738466d448a7a4fa7fee831da314d643447d9001e04'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/c52157ffaba11dab6330f5734334e55675d805a8b7b922c423784cb24bc84eb5/state/trades.dryrun.sqlite-wal': {'bytes': 1718072, 'dev': 1795, 'inode': 29, 'mtime_ns': 1792886821000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': '2a31615fba46c6246f06a9d19bbe93ec3dc9ae2202e0c0c7150798548b9b0b5a'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/trades.dryrun.sqlite-shm': {'bytes': 32768, 'dev': 1794, 'inode': 32, 'mtime_ns': 1793075679000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/cd9b98566d46b166f0020fc32e539c34a87d8b584b03362a162a2bf749af0651/state/trades.dryrun.sqlite-wal': {'bytes': 0, 'dev': 1794, 'inode': 31, 'mtime_ns': 1792898661000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/trades.dryrun.sqlite-shm': {'bytes': 32768, 'dev': 1793, 'inode': 30, 'mtime_ns': 1793075679000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'}, '/opt/quant-fabric/14_ledgers/research_consumer_v1/dc0ed4df126c096113bf49d2af3a2edfd1812196d635d14931bd963c5b436eab/state/trades.dryrun.sqlite-wal': {'bytes': 0, 'dev': 1793, 'inode': 29, 'mtime_ns': 1792942633000000000, 'ctime_ns': 1793075679000000000, 'uid': 65532, 'gid': 65532, 'mode': 33152, 'nlink': 1, 'exists': True, 'sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}}
METADATA693_PIN = {'bytes': 4400, 'sha256': '0a68d29faf5391584aa2d00846d934c5f93fcf444294c4df9229f62ebb889a54'}
SOURCES690 = {'finalize675.py': {'bytes': 19928, 'sha256': '79e5b8dc1da186160c4072fe8c83110bcc1c272aa9b7ebbdc2f5ca6c75c54f4f'}, 'facts675.py': {'bytes': 24063, 'sha256': '0504ab3dd0c71a25b6bfeb17c57c678b9651ea6c532a8e4df8008401e63353a3'}, 'MAIN_INVOKE.py': {'bytes': 1677, 'sha256': '92944b2fad3a030e37ba46f8777a77cd8de338b774d540614806d05214397be4'}, 'MAIN_SOURCE_REVIEW.json': {'bytes': 338, 'sha256': '4064e54b204b7c91b9341f0490e8831022e5bc0eaad09531607d57d8f5c7c4fa'}}
TRACE690 = {'bytes': 1053, 'sha256': 'c443114203716da5861571b5f7ee3c0ffc6b107abee5a8c338d316c268ae4187'}

# Only the literal ten paths in METADATA693 have a temporal exception.
def metadata_match(check,path,baseline,current,observed_ns,previous=None):
    path=str(path)
    if path not in METADATA693:
        check(current==baseline,'POST678_PHYSICAL_CHANGED');return
    fixed=METADATA693[path];extra={'uid','gid','mode','nlink'}
    allowed={'ctime_ns','mtime_ns'}if path.endswith('-shm')else{'ctime_ns'}
    check(set(current)==set(baseline)|extra,'SIDECAR_EXACT_FIELDS')
    check(current['exists']is True and all(type(current[k])is int and current[k]>=0 for k in
      ('bytes','dev','inode','mtime_ns','ctime_ns','uid','gid','mode','nlink')),'SIDECAR_TYPED_STAT')
    check({k:v for k,v in current.items()if k not in extra|allowed}==
          {k:v for k,v in baseline.items()if k not in allowed},'SIDECAR_CONTENT_OR_IDENTITY_CHANGED')
    check(all(current[k]==fixed[k]for k in extra),'SIDECAR_PROTECTION_CHANGED')
    check(type(observed_ns)is int and observed_ns>0,'SIDECAR_REAL_OBSERVATION_CLOCK')
    for key in allowed:
        floor=max(baseline[key],fixed[key],previous[key]if previous else fixed[key])
        check(type(current[key])is int and floor<=current[key]<=observed_ns,'SIDECAR_TIME_BACKWARD_OR_FUTURE')

# Current read-only evidence for four literal sidecars, not a historical rewrite.
READER730_PATH = EVENT/'R44_EXACT_FOUR_READER_METADATA730.json'
READER730_PIN = {'bytes':2276,'sha256':'00db5edbb6e14043845d677de39c7dbd8c93d23f94b2354bccb1f86c858a4298'}
READER730_PATHS = frozenset(str(BASE/pkg/'state'/('trades.dryrun.sqlite'+suffix))
    for pkg in ('11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7',
                '7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe')
    for suffix in ('-wal','-shm'))


def reader_metadata_match(check,path,baseline,current,observed_ns,basis=None,previous=None):
    """Keep original ten unchanged; only four explicit730 rows have this branch."""
    path=str(path)
    if path not in READER730_PATHS:
        return metadata_match(check,path,baseline,current,observed_ns,previous)
    check(type(basis)is dict and set(basis)==READER730_PATHS,'READER730_FIXED_BASIS_REQUIRED')
    fixed=basis[path];extra={'uid','gid','mode','nlink'}
    allowed={'ctime_ns','mtime_ns'}if path.endswith('-shm')else{'ctime_ns'}
    fields={'exists','bytes','sha256','dev','inode','mtime_ns','ctime_ns'}
    check(set(baseline)==fields and set(fixed)==set(current)==fields|extra,'READER730_EXACT_FIELDS')
    check(baseline['exists']is fixed['exists']is current['exists']is True,'READER730_MISSING_FILE')
    check(all(type(row[k])is int and row[k]>=0 for row in (fixed,current)
      for k in ('bytes','dev','inode','mtime_ns','ctime_ns','uid','gid','mode','nlink')),'READER730_TYPED_STAT')
    immutable=lambda row:{k:v for k,v in row.items()if k not in extra|allowed}
    check(immutable(fixed)==immutable(baseline)==immutable(current),'READER730_CONTENT_OR_IDENTITY_CHANGED')
    check({k:fixed[k]for k in extra}=={'uid':65532,'gid':65532,'mode':33152,'nlink':1}
      and all(current[k]==fixed[k]for k in extra),'READER730_PROTECTION_CHANGED')
    check(type(observed_ns)is int and observed_ns>0,'READER730_REAL_OBSERVATION_CLOCK')
    for key in allowed:
        floor=max(baseline[key],fixed[key],previous[key]if previous else fixed[key])
        check(baseline[key]<=fixed[key]<=observed_ns and floor<=current[key]<=observed_ns,
          'READER730_TIME_BACKWARD_OR_FUTURE')


def _reader_metadata_basis(p,f):
    want=READER730_PIN
    p.need(type(want)is dict and set(want)=={'bytes','sha256'}and type(want['bytes'])is int
      and 0<want['bytes']<=20000 and type(want['sha256'])is str and re.fullmatch('[0-9a-f]{64}',want['sha256']),
      'READER730_PROTECTED_BASIS_REQUIRED_DEFAULT_OFF')
    raw=p.protected(READER730_PATH,20000,pin=want,private=True);doc=p.parse(raw)
    p.need(p.post_bytes(doc)==raw and set(doc)=={'kind','observed_at','observed_ns','rows','old_units','uid65532_empty',
      'origin','source_sqlite_opens','financial_reconciliation','admission_authorized','restore_authorized','LIVE'}
      and doc['kind']=='R44_EXACT_FOUR_READER_METADATA730_ONLY_NOT_AUTHORITY'
      and doc['origin']=='UNKNOWN'and doc['financial_reconciliation']=='UNVERIFIED'
      and doc['uid65532_empty']is True and all(doc[k]is False for k in
      ('source_sqlite_opens','admission_authorized','restore_authorized','LIVE')),'READER730_EXACT_FACT_CONTRACT')
    at=p.utc(doc['observed_at']);at_ns=int(at.timestamp())*1000000000+at.microsecond*1000
    p.need(type(doc['observed_ns'])is int and 0<at_ns<=doc['observed_ns']<=time.time_ns(),
      'READER730_ACTUAL_OBSERVATION_CLOCK')
    units=doc['old_units'];names={'qf-native-supervisor.service',
      'qf-native-dry-d1e7d07a8095bf19bd6b7429699bae85.service',
      'qf-native-dry-2fb8de446a2c0d00ea8ef5245642c9cf.service'}
    p.need(type(units)is dict and set(units)==names and all(type(u)is dict and
      set(u)=={'LoadState','ActiveState','MainPID','ControlPID'}and u['ActiveState']in('inactive','failed')
      and u['MainPID']==u['ControlPID']=='0'for u in units.values()),'READER730_ORIGINAL_QUIET_FACT')
    basis=doc['rows'];p.need(type(basis)is dict and set(basis)==READER730_PATHS,'READER730_EXACT_FOUR_PATHS')
    for name,current in basis.items():
        baseline=f['physical'][name[:-4]][name[-4:]]
        reader_metadata_match(p.need,name,baseline,current,doc['observed_ns'],basis)
    return basis


def _af5_originals(a,p,record):
    """Root builder checks the source originals before accepting namespace copies."""
    ref=a._isolated_af5_reference()
    for name,want in zip(a._ISOLATED_AF5_NAMES[:2],(a._ISOLATED_AF5_700,a._ISOLATED_AF5_702)):
        p.need(p.protected(EVENT/name,20000,pin=want,private=True)
          ==p.protected(p.CONTROL/name,20000,pin=want,private=True),'isolated_builder_af5_original_copy')
    p.need(p.protected(Path(ref['profile']['path']),2000,pin=a._ISOLATED_AF5_PROFILE,private=True)
      ==p.protected(p.CONTROL/a._ISOLATED_AF5_NAMES[2],2000,pin=a._ISOLATED_AF5_PROFILE,private=True),
      'isolated_builder_af5_original_profile')
    p.need(record['run_id']!=a._ISOLATED_AF5_RUN and record['package_sha256']!=a._ISOLATED_AF5_PACKAGE
      and a._isolated_scope(record) not in(None,ref['scope'],p.SCOPE),'isolated_builder_af5_new_scope')
    paths=[EVENT/('R44_CLOSED_PROBE_ONCE_'+a._ISOLATED_AF5_RUN[4:]),
      EVENT/('R44_NATIVE_ADOPTION_ONCE_'+a._ISOLATED_AF5_RUN[4:]),
      EVENT/('R44_ORDINARY_AF5_ADOPTION_ONCE_'+a._ISOLATED_AF5_RUN[4:])]
    p.need(ref['absent_work']==list(map(str,paths))and not any(os.path.lexists(x)for x in paths),
      'isolated_builder_af5_actuator_work_exists')
    return ref


def _af5_root10_bridge(a,p,logical,ref):
    """Only exact unused AF5 can project the original Root10 back to Root573."""
    p.need(_logical_pin(p,logical)==a._ISOLATED_AF5_ROOT10,'isolated_builder_af5_original_Root10')
    out={'schema':logical['schema'],'tables':{k:list(v)for k,v in logical['tables'].items()}}
    hits=[r for r in out['tables']['runs']if r.get('run_id')==a._ISOLATED_AF5_RUN or r.get('digest')==a._ISOLATED_AF5_PACKAGE]
    p.need(len(hits)==1 and hits[0]==ref['row'],'isolated_builder_af5_exact_old_row')
    out['tables']['runs'].remove(hits[0]);_no_events(p,logical,a._ISOLATED_AF5_RUN,a._ISOLATED_AF5_PACKAGE)
    p.need(all(row['scope']!=ref['scope']for name in('account_gate_scope','account_gate_intents')for row in logical['tables'][name]),
      'isolated_builder_af5_unused_scope')
    p.need(_logical_pin(p,out)==ROOT573_PIN,'isolated_builder_af5_to573_lossless_bridge')
    return out


def _af5_current_root_bridge(p,record):
    """Full typed current Root minus only exact new PREPARED equals original Root10."""
    a,actual,_=_components();p.need(actual is p,'isolated_builder_af5_provider_identity')
    ref=_af5_originals(a,p,record);root=BASE/'consumer.sqlite3'
    original=_POSTSTOP675_FACTS['physical'][str(root)]
    for suffix in('-wal','-shm','-journal'):
        p.need(original[suffix]=={'exists':False}and not os.path.lexists(Path(str(root)+suffix)),
          'isolated_builder_af5_current_Root_sidecar')
    st=root.lstat();p.need((st.st_dev,st.st_ino)==(original['']['dev'],original['']['inode']),
      'isolated_builder_af5_current_Root_identity')
    # Whole bytes may legally change for one Consumer.prepare INSERT. Current
    # file protection/stability stays mandatory; no old physical hash is faked.
    physical=_physical_files(p,root,0);identity=p._stat(st)
    with p.readonly_db(root,0,historical_quiet=True)as db:
        p.need(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'isolated_builder_af5_current_Root_integrity')
        logical=p.dump_connection(db);without,prepared=_strip_target(p,logical,record,required=True)
        p.need(prepared is not None and _logical_pin(p,without)==a._ISOLATED_AF5_ROOT10,
          'isolated_builder_af5_only_new_PREPARED_delta')
        _af5_root10_bridge(a,p,without,ref);a._isolated_af5_fresh_guard(record,db)
    p.need(_physical_files(p,root,0)==physical and p._stat(root.lstat())==identity,
      'isolated_builder_af5_current_Root_race')
    return {'current_physical':physical,'retained_root':a._ISOLATED_AF5_ROOT10}


def _poststop675_metadata(p,d,f,prepared_record=None):
    value=d['metadata_compatibility']
    p.need(set(value)=={'kind','basis693','origin','trajectory','prior690'}
      and value['kind']=='EXACT_TEN_FORWARD_METADATA_NOT_RETROACTIVE_PROTECTION'
      and value['basis693']==METADATA693_PIN and value['origin']=='UNKNOWN','isolated675_metadata_contract')
    old=EVENT/'R44_7EF_POSTSTOP675_FINALIZER_R1'
    expected={str(old/name):want for name,want in SOURCES690.items()}
    expected[str(old/'MAIN690.stderr.private')]=TRACE690
    prior=value['prior690'];marker=EVENT/'R44_FINALIZER690_CALL_ONCE.json'
    p.need(set(prior)==set(expected)|{str(marker),str(old/'MAIN690.stdout.json')}
      and all(prior[k]==v for k,v in expected.items()),'isolated675_preserved690_set')
    for name,want in prior.items():
        p.need(set(want)=={'bytes','sha256'}and type(want['bytes'])is int and 0<=want['bytes']<=100000
          and type(want['sha256'])is str and re.fullmatch(r'[0-9a-f]{64}',want['sha256']),'isolated675_prior690_pin')
        p.protected(Path(name),100000,pin=want,empty=want['bytes']==0)
    marker_value=p.parse(p.protected(marker,10000))
    p.need(set(marker_value)=={'at','sources','kind'}and marker_value['sources']==SOURCES690
      and marker_value['kind']=='NO_ACTUATOR_EVIDENCE_ONLY','isolated675_preserved690_call')
    rows=value['trajectory'];phases=('initial','clone','post_backup','commit')
    p.need(type(rows)is list and len(rows)==40,'isolated675_complete_metadata_trajectory')
    ended=p.utc(d['observed_at']);ended_ns=int(ended.timestamp())*1000000000+ended.microsecond*1000
    latest={};seen=set();previous_observed=0
    for i,item in enumerate(rows):
        p.need(set(item)=={'path','phase','observed_ns','value'}and item['path']in METADATA693
          and item['phase']==phases[i//10]and(item['phase'],item['path'])not in seen
          and type(item['observed_ns'])is int and previous_observed<=item['observed_ns']<=ended_ns,
          'isolated675_ordered_metadata_trajectory')
        name=item['path'];baseline=f['physical'][name[:-4]][name[-4:]]
        metadata_match(p.need,name,baseline,item['value'],item['observed_ns'],latest.get(name))
        latest[name]=item['value'];previous_observed=item['observed_ns'];seen.add((item['phase'],name))
    p.need(len(seen)==40,'isolated675_exact_ten_each_phase')
    basis730=_reader_metadata_basis(p,f);reader_samples=[]
    def key(s):return(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_uid,s.st_gid,s.st_nlink)
    for name,row in f['physical'].items():
        if name==str(BASE/'consumer.sqlite3')and prepared_record is not None:
            _af5_current_root_bridge(p,prepared_record);continue
        for suffix,want in row.items():
            path=Path(name+suffix)
            if not want['exists']:p.need(not os.path.lexists(path),'isolated_poststop675_new_sidecar');continue
            initial=path.lstat()
            p.protected(path,160000000,owner=0 if name==str(BASE/'consumer.sqlite3')else 65532,empty=bool(suffix),
              pin={k:want[k]for k in('bytes','sha256')})
            s=path.lstat();p.need(key(initial)==key(s),'isolated675_stream_stat_changed')
            current={'exists':True,'bytes':s.st_size,'sha256':want['sha256'],'dev':s.st_dev,'inode':s.st_ino,
              'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns}
            if str(path)in METADATA693 or str(path)in READER730_PATHS:current.update(uid=s.st_uid,gid=s.st_gid,mode=s.st_mode,nlink=s.st_nlink)
            observed_ns=time.time_ns()
            reader_metadata_match(p.need,path,want,current,observed_ns,basis730,latest.get(str(path)))
            if str(path)in READER730_PATHS:reader_samples.append({'path':str(path),'observed_ns':observed_ns,'value':current})
    return {'kind':'FOUR_CURRENT_READER_OBSERVATIONS_NOT_AUTHORITY','basis730':READER730_PIN,
      'origin':'UNKNOWN','samples':reader_samples}


def _poststop675_certificate(p,prepared_record=None):
    """Independent present-state closure; original675 close remains UNKNOWN."""
    f=_POSTSTOP675_FACTS
    names=set(f['event'])|{'sqlite','sqlite_post','POSTSTOP675','POSTSTOP_COMPLETION.json'}
    p.need({x.name for x in WORK7EF.iterdir()}==names,'isolated_poststop675_exact_event')
    p.need({x.name for x in (WORK7EF/'POSTSTOP675').iterdir()}=={'ATTEMPT.json','replicas'},'isolated_poststop675_partial_or_failure')
    for name,want in f['event'].items():p.protected(WORK7EF/name,32000000,pin=want)
    for path,want in f['prior'].items():p.protected(Path(path),max(1,want['bytes']),pin=want,empty=want['bytes']==0)
    for name,want in f['sources'].items():p.protected(_RESUME662_STAGE/name,100000,pin=want)
    p.protected(EVENT/'R44_RESUME675_MAIN_ONCE/stderr.private',10000,pin=f['trace'])
    p.protected(_POSTSTOP675_STAGE/'finalize675.py',100000,pin=_POSTSTOP675_SOURCE)
    p.protected(_POSTSTOP675_STAGE/'facts675.py',100000,pin=_POSTSTOP675_FACTS_PIN)
    d,_=_document(p,WORK7EF/'POSTSTOP_COMPLETION.json',100000)
    required={'kind','conclusion','original_close_check','original_result_absent','resume_success_absent','original_event',
      'original_sources','trace','source_pin','facts_pin','attempt','current17','post_backups','physical678','sections','quiet',
      'observed_at','actuators','additional_retry_authorized','metadata_compatibility'}
    p.need(set(d)==required and d['kind']=='R44_675_INDEPENDENT_POSTCLOSE_COMPLETION'
      and d['original_close_check']=='UNKNOWN'and d['original_result_absent']is d['resume_success_absent']is True
      and d['actuators']is d['additional_retry_authorized']is False
      and d['source_pin']==_POSTSTOP675_SOURCE and d['facts_pin']==_POSTSTOP675_FACTS_PIN
      and d['original_event']==f['event']and d['original_sources']==f['sources']and d['trace']==f['trace']
      and d['physical678']==f['physical'],'isolated_poststop675_exact_independent_completion')
    p.need(d['conclusion']=={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
      'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False},'isolated_poststop675_conclusion')
    a,_=_document(p,WORK7EF/'POSTSTOP675/ATTEMPT.json',100000,pin=d['attempt'])
    p.need(set(a)=={'kind','seal','original_event','original_close_check','actuators'}
      and a['kind']=='R44_675_POSTSTOP_EVIDENCE_ONCE'and a['original_event']==f['event']and a['original_close_check']=='UNKNOWN'
      and a['actuators']is False and set(a['seal'])=={'source_pin','facts_pin','observed_at'}
      and a['seal']['source_pin']==_POSTSTOP675_SOURCE and a['seal']['facts_pin']==_POSTSTOP675_FACTS_PIN,
      'isolated_poststop675_once_attempt')
    p.need(p.utc(a['seal']['observed_at'])<=p.utc(d['observed_at'])<=p.now(),'isolated_poststop675_times')
    resume,_=_document(p,WORK7EF/'ONE_RESUME.json',100000,pin=f['event']['ONE_RESUME.json'])
    p.need(d['current17']==resume['current_backup_logical']and len(d['current17'])==17,'isolated_poststop675_original17')
    for value in d['current17'].values():p._pin_row(value)
    transitions=[];gate=str(BASE/p.WARM_PACKAGE/'control/entry_gate.json')
    p.need(set(d['sections'])=={'parent_pre','pre_post','parent_transition'},'isolated_poststop675_sections_schema')
    for name in('PARENT_PRE.json','PRE.json','POST.json'):
        value,_=_document(p,WORK7EF/name,32000000,pin=f['event'][name])
        sections={k:_pin(p,p.canonical(value[k]))for k in('business','protected','healthy')}
        p.need(sections==d['sections']['parent_pre'if name=='PARENT_PRE.json'else'pre_post'],'isolated_poststop675_full_preservation')
        if name!='POST.json':
            p.need(gate in value['protected'],'isolated_poststop675_exact_dynamic_gate')
            transitions.append({'business':sections['business'],'healthy':value['healthy'],
              'static_protected':{k:v for k,v in value['protected'].items()if k!=gate},
              'runtime':{k:v for k,v in value['runtime'].items()if k not in('gate','heartbeat','parent_quiet')}})
        if name=='POST.json':
            p.need(d['quiet']=={'parent_quiet':True,'child_quiet':True,'uid_empty':True,'healthy':value['healthy'],'protected':value['protected']},'isolated_poststop675_quiet_witness')
        del value
    p.need(transitions[0]==transitions[1]==d['sections']['parent_transition'],'isolated_poststop675_original_parent_transition')
    names={str(i)+suffix for i in range(17)for suffix in('.json','.sqlite3')}
    p.need(set(d['post_backups'])==names,'isolated_poststop675_complete_post17')
    for name,want in d['post_backups'].items():p.protected(WORK7EF/'sqlite_post'/name,160000000,pin=want)
    p.need(all(d['post_backups'][n]==v for n,v in f['partial'].items()),'isolated_poststop675_prior_backups_unchanged')
    _poststop675_metadata(p,d,f,prepared_record)
    return resume


def _resume662_certificate(p,prepared_record=None):
    """Only the exact preserved662 pre-submit failure may use this fixed bridge."""
    if os.path.lexists(WORK7EF/'RESUME_FAILURE.json') and os.path.lexists(WORK7EF/'POSTSTOP_COMPLETION.json'):
        return _poststop675_certificate(p,prepared_record)
    failure=WORK7EF/'FAILURE.json'
    if not os.path.lexists(failure):
        p.need(not any(os.path.lexists(WORK7EF/n)for n in ('ONE_RESUME.json','RESUME_SUCCESS.json','RESUME_FAILURE.json')),
          'isolated_builder_resume_without_original_failure')
        return None
    p.need(all(os.path.lexists(WORK7EF/n)for n in ('ONE_RESUME.json','RESUME_SUCCESS.json')),
      'isolated_builder_7ef_failure_present')
    names={'FAILURE.json','INPUTS.json','PARENT_PRE.json','PARENT_STOP_INTENT.json','sqlite','ONE_RESUME.json',
      'RESUME_SUCCESS.json','sqlite_post','PARENT_SUBMITTED.json','PARENT_POST.json',*CERT_NAMES}
    p.need({x.name for x in WORK7EF.iterdir()}==names,'isolated_builder_exact662_completed_event')
    original={}
    for name,want in _RESUME662_PRIOR.items():
        raw=p.protected(Path(name),max(1,want['bytes']),pin=want,empty=want['bytes']==0)
        if Path(name).parent==WORK7EF:original[Path(name).name]=p.parse(raw)
    p.need(original['FAILURE.json']=={'phase':'PARENT_SUBMIT','reason':'Refused','disposition':'STATUS_ONLY_NO_RESUBMIT','restore_authorized':False},
      'isolated_builder_exact662_failure')
    for name,want in _RESUME662_SOURCES.items():p.protected(_RESUME662_STAGE/name,100000,pin=want)
    attempt,ap=_document(p,WORK7EF/'ONE_RESUME.json',100000)
    success,_=_document(p,WORK7EF/'RESUME_SUCCESS.json',100000)
    p.need(set(attempt)=={'kind','original_files','original_backups','current_backup_logical','source_pins','backend_inputs','parent',
      'cause','parent_observations','parent_stop_intent','restore_authorized','additional_retry_authorized'}
      and attempt['kind']=='R44_662_EXACT_PARENT_PRESUBMIT_RESUME_ONCE'
      and attempt['original_files']==_RESUME662_PRIOR and attempt['original_backups']==_RESUME662_BACKUPS
      and attempt['source_pins']==_RESUME662_SOURCES and attempt['cause']=='UNKNOWN'
      and attempt['restore_authorized']is attempt['additional_retry_authorized']is False
      and attempt['parent_stop_intent']==_RESUME662_PRIOR[str(WORK7EF/'PARENT_STOP_INTENT.json')],
      'isolated_builder_exact_one662_resume')
    parent=original['PARENT_STOP_INTENT.json']
    p.need(attempt['parent']=={'members':parent['members'],'semantics':parent['semantics']},'isolated_builder_resume_original_parent_intent')
    current=attempt['current_backup_logical']
    p.need(type(current)is dict and set(current)=={b['source']for b in _RESUME662_BACKUPS},'isolated_builder_resume_complete17')
    for value in current.values():p._pin_row(value)
    old_inputs=original['INPUTS.json'];new=attempt['backend_inputs']
    p.need(set(new)==set(old_inputs)and all(new[k]==old_inputs[k]for k in new if k not in ('seal','fresh')),
      'isolated_builder_resume_same_source_and_target')
    a,b=new['seal'],old_inputs['seal']
    p.need(set(a)==set(b)and a['new_package_sha256']==b['new_package_sha256']and a['new_record_pin']==b['new_record_pin']
      and a['driver_pins']=={k:v for k,v in _RESUME662_SOURCES.items()if k!='resume662.py'},'isolated_builder_resume_fixed_seal')
    _document(p,_RESUME662_STAGE/'MAIN_NON_B_READINESS.json',pin=a['readiness_pin'])
    fresh,_=_document(p,_RESUME662_STAGE/'MAIN_FRESH_STOP_INPUTS.json',pin=a['fresh_pin'])
    p.need(fresh==new['fresh'],'isolated_builder_resume_actual_fresh_source')
    p.need(set(success)=={'kind','one_resume','original_files','original_backups','source_pins','evidence','post_backups',
      'parent_observations','cause','restore_authorized','additional_retry_authorized'}
      and success['kind']=='R44_662_EXISTING_PARENT_INTENT_FULFILLED'and success['one_resume']==ap
      and success['original_files']==_RESUME662_PRIOR and success['original_backups']==_RESUME662_BACKUPS
      and success['source_pins']==_RESUME662_SOURCES and success['cause']=='UNKNOWN'
      and success['restore_authorized']is success['additional_retry_authorized']is False,
      'isolated_builder_resume_complete_success')
    expected={'PARENT_SUBMITTED.json','PARENT_POST.json',*CERT_NAMES}
    p.need(set(success['evidence'])==expected,'isolated_builder_resume_original_outputs')
    docs={}
    for name,want in success['evidence'].items():docs[name],_=_document(p,WORK7EF/name,32000000,pin=want)
    sub=docs['PARENT_SUBMITTED.json']
    p.need(type(sub.get('returncode'))is int and sub=={'returncode':0,'stdout':{'bytes':0,'sha256':p.sha(b'')},'stderr':{'bytes':0,'sha256':p.sha(b'')}},
      'isolated_builder_resume_parent_submission_unknown')
    pre=docs['PRE.json'];post=docs['PARENT_POST.json']
    p.need(set(post)=={'parent','child_runtime','business_sha256','protected','healthy'}
      and post['child_runtime']==pre['runtime']and post['business_sha256']==p.sha(p.canonical(pre['business']))
      and post['protected']==pre['protected']and post['healthy']==pre['healthy'],
      'isolated_builder_resume_parent_post_binding')
    backups={str(i)+suffix for i in range(17)for suffix in('.json','.sqlite3')}
    p.need(set(success['post_backups'])==backups,'isolated_builder_resume_post17')
    for name,want in success['post_backups'].items():p.protected(WORK7EF/'sqlite_post'/name,160000000,pin=want)
    for series in (attempt['parent_observations'],success['parent_observations']):
        p.need(type(series)is list and 0<len(series)<=128,'isolated_builder_resume_parent_acquisitions')
        for observations in series:
            p.need(type(observations)is list and 0<len(observations)<=9,'isolated_builder_resume_parent_observations')
            for item in observations:
                p.need(set(item)=={'elapsed_seconds','members'}and type(item['elapsed_seconds'])in(int,float)
                  and 0<=item['elapsed_seconds']<=2 and type(item['members'])is dict,
                  'isolated_builder_resume_parent_acquisition_bound')
            p.need(observations[-1]['members']=={str(PARENT_BIRTH[0]):PARENT_BIRTH[1]},'isolated_builder_resume_exact_parent_return')
    return attempt


def _closure7ef(p,record,root573_pin,baseline,ref098,retained_af5=None):
    _directory(p,WORK7EF)
    _resume662_certificate(p,record if retained_af5 is not None else None)
    docs={};pins={}
    names=tuple('POSTSTOP_COMPLETION.json'if n=='RESULT.json'and os.path.lexists(WORK7EF/'RESUME_FAILURE.json')else n for n in CERT_NAMES)
    for name in names:docs[name],pins[name]=_document(p,WORK7EF/name,32000000)
    pre,post,result,intent,submitted=(docs[n] for n in names)
    if names[2]=='POSTSTOP_COMPLETION.json':result=result['conclusion']
    p.need(set(pre)=={'runtime','business','protected','healthy','stop_semantics','provider_source','r5_source'}
           and set(post)=={'business','protected','healthy'},'isolated_builder_7ef_certificate_schema')
    p.need(pre['business']==post['business'] and pre['protected']==post['protected'] and pre['healthy']==post['healthy'],
           'isolated_builder_7ef_pre_post_preservation')
    # Equal original objects may share their in-memory value after comparison;
    # original file bytes/pins are retained and re-read at the final boundary.
    post['business']=pre['business']
    p.protected(Path(p.__file__),100000,pin=pre['provider_source'])
    p.protected(Path(p.__file__).with_name('keyless_test_incident_v1.py'),100000,pin=pre['r5_source'])
    p.need(result=={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
        'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False},
        'isolated_builder_7ef_complete_result')
    r=pre['runtime'];members=r['members'];unit='qf-native-'+p.WARM_RUN+'.service'
    p.need(set(r)=={'pid','birth','members','bootstrap','bootstrap_inner_pid','loaded_pin','uid_processes','gate','heartbeat',
                   'parent_quiet','account_request_exists'}
           and (r['pid'],r['birth'])==CHILD_BIRTH and type(members)is dict and 0<len(members)<=16
           and members.get(str(CHILD_BIRTH[0]))==CHILD_BIRTH[1]
           and all(type(k)is str and k.isdigit() and type(v)is int and v>0 for k,v in members.items())
           and members.get(str(r['bootstrap']))==SDK_BIRTH and r['bootstrap_inner_pid']==2
           and r['uid_processes']==members and r['parent_quiet']is True and r['account_request_exists']is False,
           'isolated_builder_7ef_exact_child_and_SDK')
    p._pin_row(r['loaded_pin']);p.need(r['loaded_pin']['sha256']==p.WARM_LOADED,'isolated_builder_7ef_loaded_pin')
    g,h=r['gate'],r['heartbeat']
    p.need(g['run_id']==h['run_id']==p.WARM_RUN and g['package_sha256']==p.WARM_PACKAGE
           and g['new_entries_allowed']is False and h['new_entries_allowed']is False
           and h['pid']==2 and h['process_start_ticks']==SDK_BIRTH and h['reason']=='entry_control_closed'
           and p.utc(g['observed_at'])<=p.utc(g['valid_until'])<=p.now()
           and p.utc(g['observed_at'])<=p.utc(h['at'])<=p.now(),
           'isolated_builder_7ef_closed_identity')
    p.need(intent=={'unit':unit,'argv':['/usr/bin/systemctl','stop','--no-block',unit],
        'members':members,'pre_sha256':p.sha(p.canonical(pre)),
        'disposition':'ONE_EXACT_CHILD_STOP_UNRECONCILED','restore_authorized':False},
        'isolated_builder_7ef_exact_one_stop_intent')
    p.need(set(submitted)=={'returncode','stdout','stderr'} and type(submitted['returncode'])is int
           and submitted['returncode']==0,'isolated_builder_7ef_submission_unknown')
    for n in ('stdout','stderr'):
        d=submitted[n];p.need(d=={'bytes':0,'sha256':p.sha(b'')},'isolated_builder_7ef_stop_output_changed')
    _stop_semantics7ef(p,pre['stop_semantics']);_empty7ef(p,post['business'])
    stripped,_=_strip_target(p,post['business']['root'],record,required=False)
    if retained_af5 is not None:
        a,_,_=_components();stripped=_af5_root10_bridge(a,p,stripped,retained_af5)
    p.need(_logical_pin(p,stripped)==root573_pin,'isolated_builder_7ef_Root573_bridge')
    history={rid:v['tables_sha256'] for rid,v in baseline['runs'].items()}
    history[p.STOPPED098_RUN]=ref098['databases']
    p.need(post['business']['history']==history,'isolated_builder_7ef_all_H6_plus098_history')
    row=[r for r in stripped['tables']['runs'] if r['run_id']==p.WARM_RUN]
    p.need(len(row)==1 and row[0]['status']=='UNVERIFIED'
           and p.sha(p.canonical(row[0]))==p.WARM_TYPED_ROW_SHA,'isolated_builder_7ef_original_typed_row')
    oldrecord=p._json_sql(row[0]['record']);base=BASE/p.WARM_PACKAGE
    p.need(p.protected(base/'input/binding.json',100000)==p.canonical(oldrecord),
           'isolated_builder_7ef_original_binding_bytes')
    p.need(p.protected(base/'state/loaded_runtime.json',100000,owner=65532,pin=r['loaded_pin'])
           and p.parse(p.protected(base/'control/entry_gate.json',100000,
                     pin=post['protected'][str(base/'control/entry_gate.json')]))==g,
           'isolated_builder_7ef_current_closed_bytes')
    fixed=[p.NATIVE_CONFIG]+[p.CONTROL/name for name in
        ('keyless_test_incident_r3.json','keyless_test_incident_r3.sha256',
         'keyless_test_incident_provider_descriptor_v1.json','keyless_test_incident_provider_descriptor_v1.sha256',
         'keyless_test_incident_target_profile.json')]
    for path in fixed:p.protected(path,100000,pin=post['protected'][str(path)],private=True)
    # Do not retain either 8.7MB logical document across the 17-backup scan.
    return {'root_logical':_logical_pin(p,post['business']['root'])},pins,members


def _backups7ef(p,expected):
    """Exactly Root + H6 twelve + stopped098 two + 7ef two, never 15."""
    p.need(len(expected)==17,'isolated_builder_exact17_backup_sources');before={}
    for phase in ('sqlite','sqlite_post'):
        folder=WORK7EF/phase;_directory(p,folder)
        p.need({x.name for x in folder.iterdir()}=={str(i)+suffix for i in range(17) for suffix in ('.json','.sqlite3')},
               'isolated_builder_complete17_backup_files')
        seen={}
        for i in range(17):
            meta,_=_document(p,folder/(str(i)+'.json'),5000)
            p.need(set(meta)=={'source','backup','pin','logical_sha256','restore_authorized'}
                   and meta['source'] in expected and meta['source'] not in seen
                   and meta['backup']==str(i)+'.sqlite3' and meta['restore_authorized']is False,
                   'isolated_builder_17_backup_manifest')
            path=folder/meta['backup'];p.protected(path,p.MAX_DB,pin=meta['pin'],private=True)
            with p.readonly_db(path,0,historical_quiet=True) as c:
                p.need(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'isolated_builder_17_backup_integrity')
                logical=p.dump_connection(c)
            p.need(p.sha(p.canonical(logical))==meta['logical_sha256']
                   and _logical_pin(p,logical)==expected[meta['source']], 'isolated_builder_17_full_logical_binding')
            seen[meta['source']]=_logical_pin(p,logical)
        p.need(set(seen)==set(expected),'isolated_builder_17_source_set')
        if phase=='sqlite':before=seen
        else:p.need(before==seen,'isolated_builder_17_before_after_changed')


def _physical_files(p,path,owner):
    values={}
    for suffix in ('','-wal','-shm','-journal'):
        source=Path(str(path)+suffix)
        if not os.path.lexists(source):continue
        values[source.name]=_pin(p,p.protected(source,p.MAX_DB,owner=owner,empty=bool(suffix)))
    p.need(path.name in values and values[path.name]['bytes']>0,'isolated_builder_physical_main_required')
    return values


def _fresh_quiet(a,p,ref,record):
    p.need(not a._isolated_kernel(ref,record,'native_slot',65532),'isolated_builder_new_target_already_active')
    for unit in (PARENT,'qf-native-'+record['run_id']+'.service'):
        u=p._unit(unit)
        p.need(u.get('LoadState')in ('not-found','loaded') and u.get('ActiveState')in ('inactive','failed')
               and u.get('MainPID')==u.get('ControlPID')=='0' and not p._cgroup_members(unit),
               'isolated_builder_parent_or_new_target_not_quiet')
        if u['LoadState']=='loaded':
            p.need(u.get('Restart')=='no' and u.get('Transient')=='yes'
                   and all(u.get(k)=='' for k in ('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure',
                         'PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),'isolated_builder_restart_source')


def _verified_target(a,p,c,consumer,record):
    p.need(os.geteuid()==0 and type(consumer)is c.Consumer and Path(consumer.directory)==BASE
           and Path(consumer.db)==BASE/'consumer.sqlite3' and p.BASE==BASE
           and p.CONTROL==BASE/p.OLD_PACKAGE/'control'
           and not {'connect','_authoritative','_check_prepared'}&set(vars(consumer)),
           'isolated_builder_fixed_original_consumer')
    p.root_tree(p.CONTROL);p.protected(consumer.db,p.MAX_DB)
    original=c.Consumer._authoritative(consumer,record)
    a._isolated_target(original,p.SCOPE)
    p.need(original==record,'isolated_builder_exact_record_no_projection')
    # Original methods above only read; do not instantiate Consumer or Gate.
    from executor import intake_v1 as intake
    from producer import contract_v1 as k
    with p.readonly_db(p.ROOT/'14_ledgers/research_intake_v1/intake.sqlite3',0) as ic:
        rows=p._rows(ic,'SELECT status,manifest,archive FROM packages WHERE digest=?',(record['package_sha256'],))
        keys=ic.execute('SELECT pubkey FROM producers WHERE producer=?',(record['producer_id'],)).fetchall()
    p.need(len(rows)==len(keys)==1 and rows[0]['status'] in ('VERIFIED','DRYRUN'),
           'isolated_builder_verified_target_intake')
    manifest,files=intake.unpack(rows[0]['archive']);k.validate_manifest(manifest,now=p.now())
    p.need(k.canonical(manifest)==rows[0]['manifest'] and k.identity_hash(manifest)==record['package_sha256']
           and manifest.get('test')is True and manifest['expires_at']==record['expires_at'],
           'isolated_builder_target_signature_binding')
    k.verify(manifest,keys[0][0]);intake.validate_contents(manifest,files)
    p.need(p.sha(files['strategy.py'])==record['strategy_sha256'] and p.sha(files['params.json'])==record['params_sha256']
           and p.protected(BASE/record['package_sha256']/'input/manifest.json',16384)==k.canonical(manifest),
           'isolated_builder_target_original_inputs')
    for name in ('trades.dryrun.sqlite','entry_attempts.sqlite3','loaded_runtime.json','account_request.json'):
        p.need(not os.path.lexists(BASE/record['package_sha256']/'state'/name),
               'isolated_builder_target_never_started_required')
    return original


def build(consumer,record,*,retain_expired_af5=False):
    """Read fixed originals and fresh quiet state; return facts without saving."""
    a,p,c=_components();record=_verified_target(a,p,c,consumer,record)
    p.need(type(retain_expired_af5)is bool,'isolated_builder_af5_explicit_mode')
    af5=_af5_originals(a,p,record)if retain_expired_af5 else None
    inactive=p.inactive_reference()
    p.need(inactive is not None,'isolated_builder_inactive_reference_required')
    baseline=p.parse(p.read_original_baseline(p.BASELINE_SHA))
    # Complete one heavy original-proof phase before opening the next one.
    original386,history,births=_old380(p,baseline)
    ref098=p.stopped098_build_reference()
    p.need(_logical_pin(p,ref098)==p.STOPPED098_REFERENCE_PIN and ref098==p.stopped098_reference(),
           'isolated_builder_original098_reference')
    root573,_=_document(p,p.CONTROL/a._ISOLATED_ROOT_NAME,pin=ROOT573_PIN)
    rows=sorted(root573['tables']['runs'],key=lambda r:r['digest'])
    profile=p.protected(p.CONTROL/a._ISOLATED_PROFILE_NAME,16384,private=True)
    ownership=a._isolated_old_ownership(baseline,profile,rows)
    ids=set(baseline['runs'])|{p.INACTIVE_RUN,p.STOPPED098_RUN,p.WARM_RUN}
    p.need(len(rows)==9 and {r['run_id'] for r in rows}==ids and record['run_id'] not in ids,
           'isolated_builder_all9_old_rows')
    # 573 contains only the exact warm row beyond the previously sealed 098 chain.
    warm=[r for r in rows if r['run_id']==p.WARM_RUN][0]
    without={'schema':root573['schema'],'tables':{k:list(v) for k,v in root573['tables'].items()}}
    without['tables']['runs'].remove(warm);_no_events(p,root573,p.WARM_RUN,p.WARM_PACKAGE)
    p.need(_logical_pin(p,without)==ref098['root_after'],'isolated_builder_573_to098_complete_bridge')
    if af5 is not None:
        root573['tables']['runs'].append(af5['row']);root573['tables']['runs'].sort(key=p.post_bytes)
        _af5_root10_bridge(a,p,root573,af5)
        rows=sorted(root573['tables']['runs'],key=lambda r:r['digest'])
    summary=a._isolated_logical_summary(root573)
    del root573,without
    closure,certificate,members=_closure7ef(p,record,ROOT573_PIN,baseline,ref098,af5)
    births.update({str(k):v for k,v in ref098['pid_births'].items()})
    births['3063039']=167162753
    for key,value in dict(members,**{str(PARENT_BIRTH[0]):PARENT_BIRTH[1]}).items():
        p.need(key not in births or births[key]==value,'isolated_builder_birth_collision');births[key]=value
    # Prove quiet before any current DB is opened with historical_quiet=True;
    # repeat after all reads. The historical certificate is not a live sampler.
    _fresh_quiet(a,p,{'rows':rows,'pid_births':births},record)
    p.inactive_fresh_guard(inactive)
    expected={str(BASE/'consumer.sqlite3'):closure['root_logical']}
    databases={}
    for row in rows:
        rid,pkg=row['run_id'],row['digest']
        if rid==p.INACTIVE_RUN or(af5 is not None and rid==a._ISOLATED_AF5_RUN):continue
        for name in p.STATE_NAMES:
            path=BASE/pkg/'state'/name
            if rid in baseline['runs']:
                item=history[str(path)];want={'sha256':item['logical_sha256']}
            elif rid==p.STOPPED098_RUN:want=ref098['databases'][name]
            else:want={'sha256':p.WARM_TARGET_LOGICAL_SHA[name]}
            before=_physical_files(p,path,65532)
            with p.readonly_db(path,65532,historical_quiet=True) as db:
                p.need(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'isolated_builder_stopped_database_integrity')
                logical=p.dump_connection(db)
            lp=_logical_pin(p,logical)
            if rid==p.WARM_RUN:want=a._isolated_7ef_ledger_pin(name,logical)
            p.need(all(lp[k]==v for k,v in want.items()) and before==_physical_files(p,path,65532),
                   'isolated_builder_stopped_DB_changed')
            expected[str(path)]=lp;databases[rid+'/'+name]={'logical':lp,'files':before}
    resume=_resume662_certificate(p,record if af5 is not None else None)
    if resume is not None:p.need(resume['current_backup_logical']==expected,'isolated_builder_resume17_current_bridge')
    _backups7ef(p,expected)
    ref={'schema_version':1,'kind':a._ISOLATED_KIND,'baseline':{'bytes':214559,'sha256':p.BASELINE_SHA},
        'reference386':p.REFERENCE_PIN,'root573':ROOT573_PIN,'ownership_profile':_pin(p,profile),
        'rows':rows,'ownership':ownership,'scope':p.SCOPE,'root_summary':summary,
        'target_record':record,'target_prepared_at':None,'databases':databases,
        'certificate':{'old380':{'reference':p.REFERENCE_PIN,'result_sha256':p.RESULT_SHA},
                       'stopped098':p.STOPPED098_CERTIFICATE,'stopped7ef':certificate},
        'pid_births':births,'financial_reconciliation':'UNVERIFIED','admission_authorized':False,
        'restore_authorized':False,'LIVE':False}
    if af5 is not None:ref.update(schema_version=2,retained_prepared=a._isolated_af5_retention(af5))
    # Same read transaction for complete current projection and final immutable bytes.
    with p.readonly_db(BASE/'consumer.sqlite3',0,historical_quiet=True) as db:
        target=p._rows(db,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE run_id=? OR digest=?',
                       (record['run_id'],record['package_sha256']))
        small={'schema':[], 'tables':{'runs':[{k:p.typed(v) for k,v in r.items()} for r in target],
            'account_gate_scope':p._rows(db,'SELECT * FROM account_gate_scope WHERE scope=?',(a._isolated_scope(record),)),
            'account_gate_intents':p._rows(db,'SELECT * FROM account_gate_intents WHERE scope=?',(a._isolated_scope(record),)),
            'order_events':p._rows(db,'SELECT * FROM order_events WHERE run_id=?',(record['run_id'],))}}
        _,prepared=_strip_target(p,small,record,required=True);ref['target_prepared_at']=prepared
        a._isolated_stream_root(db,record,ref)
        for row in rows:
            if row['run_id']==p.INACTIVE_RUN or(af5 is not None and row['run_id']==a._ISOLATED_AF5_RUN):continue
            for name in p.STATE_NAMES:
                key=row['run_id']+'/'+name
                p.need(_physical_files(p,BASE/row['digest']/'state'/name,65532)==databases[key]['files'],
                       'isolated_builder_stopped_files_tail_changed')
        for name,pin in certificate.items():p.protected(WORK7EF/name,32000000,pin=pin,private=True)
        p.protected(p.CONTROL/a._ISOLATED_ROOT_NAME,16000000,pin=ROOT573_PIN,private=True)
        p.protected(p.CONTROL/a._ISOLATED_PROFILE_NAME,16384,pin=ref['ownership_profile'],private=True)
        p.inactive_fresh_guard(inactive,db)
        if af5 is not None:
            a._isolated_af5_fresh_guard(record,db)
            p.need(_af5_originals(a,p,record)==af5,'isolated_builder_af5_reference_tail')
        _fresh_quiet(a,p,ref,record)
    p.need(len(p.post_bytes(ref))<=200000,'isolated_builder_reference_bound')
    return ref
