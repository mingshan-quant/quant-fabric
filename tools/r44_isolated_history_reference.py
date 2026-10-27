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
    zero={'trades','orders','pairlocks','trade_custom_data','wallet_history'}
    p.need(set(trades['tables'])==zero|{'KeyValueStore'} and all(trades['tables'][n]==[] for n in zero)
           and len(trades['tables']['KeyValueStore'])==4,'isolated_builder_7ef_complete_empty_SDK')
    p.need(_logical_pin(p,trades)['sha256']==p.WARM_TARGET_LOGICAL_SHA['trades.dryrun.sqlite']
           and _logical_pin(p,journal)['sha256']==p.WARM_TARGET_LOGICAL_SHA['entry_attempts.sqlite3'],
           'isolated_builder_7ef_original_full_target_DB')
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


def _closure7ef(p,record,root573_pin,baseline,ref098):
    _directory(p,WORK7EF)
    p.need(not os.path.lexists(WORK7EF/'FAILURE.json'),'isolated_builder_7ef_failure_present')
    docs={};pins={}
    for name in CERT_NAMES:docs[name],pins[name]=_document(p,WORK7EF/name,32000000)
    pre,post,result,intent,submitted=(docs[n] for n in CERT_NAMES)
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


def build(consumer,record):
    """Read fixed originals and fresh quiet state; return facts without saving."""
    a,p,c=_components();record=_verified_target(a,p,c,consumer,record)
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
    summary=a._isolated_logical_summary(root573)
    del root573,without
    closure,certificate,members=_closure7ef(p,record,ROOT573_PIN,baseline,ref098)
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
        if rid==p.INACTIVE_RUN:continue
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
            p.need(all(lp[k]==v for k,v in want.items()) and before==_physical_files(p,path,65532),
                   'isolated_builder_stopped_DB_changed')
            expected[str(path)]=lp;databases[rid+'/'+name]={'logical':lp,'files':before}
    _backups7ef(p,expected)
    ref={'schema_version':1,'kind':a._ISOLATED_KIND,'baseline':{'bytes':214559,'sha256':p.BASELINE_SHA},
        'reference386':p.REFERENCE_PIN,'root573':ROOT573_PIN,'ownership_profile':_pin(p,profile),
        'rows':rows,'ownership':ownership,'scope':p.SCOPE,'root_summary':summary,
        'target_record':record,'target_prepared_at':None,'databases':databases,
        'certificate':{'old380':{'reference':p.REFERENCE_PIN,'result_sha256':p.RESULT_SHA},
                       'stopped098':p.STOPPED098_CERTIFICATE,'stopped7ef':certificate},
        'pid_births':births,'financial_reconciliation':'UNVERIFIED','admission_authorized':False,
        'restore_authorized':False,'LIVE':False}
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
            if row['run_id']==p.INACTIVE_RUN:continue
            for name in p.STATE_NAMES:
                key=row['run_id']+'/'+name
                p.need(_physical_files(p,BASE/row['digest']/'state'/name,65532)==databases[key]['files'],
                       'isolated_builder_stopped_files_tail_changed')
        for name,pin in certificate.items():p.protected(WORK7EF/name,32000000,pin=pin,private=True)
        p.protected(p.CONTROL/a._ISOLATED_ROOT_NAME,16000000,pin=ROOT573_PIN,private=True)
        p.protected(p.CONTROL/a._ISOLATED_PROFILE_NAME,16384,pin=ref['ownership_profile'],private=True)
        p.inactive_fresh_guard(inactive,db)
        _fresh_quiet(a,p,ref,record)
    p.need(len(p.post_bytes(ref))<=200000,'isolated_builder_reference_bound')
    return ref
