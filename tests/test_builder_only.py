"""Synthetic local SQLite/files only; no Root, network, stop or real package.

Whole-builder tests mock the already reviewed 380/098 readers, current signature
intake and kernel sampler. The new 7ef certificate/17-backup/Root projection code
runs against real temporary files and SQLite. Component tests cover refusals.
"""
import contextlib
import copy
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'tests'))
import test_isolated_history as F
A,P=F.A,F.P
BUILDER_PATH=(HERE/'tools' if (HERE/'executor').is_dir() else HERE/'source/tools')/'r44_isolated_history_reference.py'
spec=importlib.util.spec_from_file_location('isolated_builder_under_test',BUILDER_PATH)
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
REAL_OLD380=B._old380
REAL_FRESH_QUIET=B._fresh_quiet


def document(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(P.post_bytes(value));path.chmod(0o600)
    return F.pin(path.read_bytes())


class BuilderFixture(F.Fixture):
    def setUp(self):
        super().setUp();self.extra=contextlib.ExitStack();self.addCleanup(self.extra.close)
        # The borrowed runtime fixture is source data only; replace its raw fake
        # DB bytes with real synthetic SQLite and restore the actual kernel seam.
        self.extra.enter_context(patch.object(A,'_isolated_kernel',return_value=set()))
        self.event=self.root/'event';self.event.mkdir();self.work=self.event/'R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE'
        self.work.mkdir();self.control=self.root/'synthetic-control';self.control.mkdir()
        self.oldrec=json.loads(self.old[5]['record'])
        self.oldrec['account_gate_scope']['legacy_run_ids']=[r['run_id'] for r in self.old[:5]]
        self.oldrec['account_gate_config_sha256']=F.digest(self.oldrec['account_gate_scope'])
        support={'synthetic-fixed-support':'a'*64}
        self.oldrec['daily_support_sha256']=support
        profile={k:self.oldrec['account_gate_scope'][k] for k in
            ('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids')}
        profile.update(daily_diagnostic=False,support_sha256=support)
        self.profile=P.post_bytes(profile);self.oldrec['native_profile_sha256']=P.sha(self.profile)
        self.old[5]['record']=P.canonical(self.oldrec)
        with self.c.connect() as db:
            db.execute('UPDATE runs SET record=? WHERE run_id=?',(self.old[5]['record'],self.old[5]['run_id']))
            for i in range(53):
                value={'run_id':self.old[5]['run_id'],'package_sha256':self.old[5]['digest'],'scope':P.SCOPE}
                db.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (P.SCOPE,'old-'+str(i),F.encoded(value),'UNKNOWN','PRESERVE',None,None,'client-'+str(i),'Old','signal-'+str(i)))
            self.root573=P.dump_connection(db)
        self.root573['tables']['runs']=[r for r in self.root573['tables']['runs'] if r['run_id']!=self.record['run_id']]
        self.rootpin=F.pin(P.post_bytes(self.root573))
        self.baseline={'runs':{},'account_scope_rows':self.root573['tables']['account_gate_scope'],
                       'account_intent_rows':self.root573['tables']['account_gate_intents']}
        self.logical={}
        for item in self.old:
            if item['status']=='PREPARED':continue
            for name in P.STATE_NAMES:
                path=self.root/item['digest']/'state'/name;path.unlink()
                with sqlite3.connect(path) as db:
                    if name==P.STATE_NAMES[0]:
                        for table in ('trades','orders','pairlocks','trade_custom_data','wallet_history'):
                            db.execute('CREATE TABLE '+table+'(id INTEGER PRIMARY KEY)')
                        db.execute('CREATE TABLE KeyValueStore(key TEXT PRIMARY KEY,value TEXT)')
                        db.executemany('INSERT INTO KeyValueStore VALUES(?,?)',[(str(i),'preserved') for i in range(4)])
                    else:
                        for table in sorted(P.STOPPED098_JOURNAL):db.execute('CREATE TABLE '+table+'(id TEXT PRIMARY KEY)')
                    self.logical[str(path)]=P.dump_connection(db)
                path.chmod(0o600)
        for item in self.old[:6]:
            rec=json.loads(item['record']);tables={'trades':[],'orders':[]}
            self.baseline['runs'][item['run_id']]={'run':{k:(rec if k=='record' else item[k])
                 for k in ('run_id','record','status','prepared_at')},'tables':tables,'tables_sha256':P.sha(P.post_bytes(tables))}
        for name in ('trades.dryrun.sqlite','entry_attempts.sqlite3'):
            path=self.root/self.record['package_sha256']/'state'/name
            if path.exists():path.unlink()
        self.warm=self.old[8];self.stopped=self.old[7];warmrow=next(r for r in self.root573['tables']['runs'] if r['run_id']==self.warm['run_id'])
        rootwithout=copy.deepcopy(self.root573);rootwithout['tables']['runs'].remove(warmrow)
        self.ref098={'root_after':F.pin(P.post_bytes(rootwithout)),
            'databases':{n:F.pin(P.post_bytes(self.logical[str(self.root/self.stopped['digest']/'state'/n)])) for n in P.STATE_NAMES},
            'pid_births':{'3062013':167102000,'3062014':167102025}}
        replacements={'OLD_RUN':self.old[5]['run_id'],'OLD_PACKAGE':self.old[5]['digest'],
            'INACTIVE_RUN':self.old[6]['run_id'],'STOPPED098_RUN':self.stopped['run_id'],
            'STOPPED098_PACKAGE':self.stopped['digest'],'WARM_RUN':self.warm['run_id'],'WARM_PACKAGE':self.warm['digest'],
            'CONTROL':self.control,'WARM_ROOT_LOGICAL_SHA':self.rootpin['sha256'],
            'WARM_TYPED_ROW_SHA':P.sha(P.canonical(warmrow)),
            'WARM_TARGET_LOGICAL_SHA':{n:F.pin(P.post_bytes(self.logical[str(self.root/self.warm['digest']/'state'/n)]))['sha256'] for n in P.STATE_NAMES},
            'STOPPED098_REFERENCE_PIN':F.pin(P.post_bytes(self.ref098)),
            'NATIVE_CONFIG':self.root/'native_runtime.json'}
        for key,value in replacements.items():self.extra.enter_context(patch.object(P,key,value))
        for key,value in {'BASE':self.root,'EVENT':self.event,'WORK7EF':self.work,'ROOT573_PIN':self.rootpin}.items():
            self.extra.enter_context(patch.object(B,key,value))
        real_protected=P.protected
        self.extra.enter_context(patch.object(P,'protected',side_effect=lambda path,*args,owner=0,**kw:
            real_protected(path,*args,owner=os.getuid(),**kw)))
        real_ro=P.readonly_db
        self.extra.enter_context(patch.object(P,'readonly_db',side_effect=lambda path,owner,**kw:real_ro(path,os.getuid(),**kw)))
        self.extra.enter_context(patch.object(B,'_directory',side_effect=lambda p,path:None))
        self.extra.enter_context(patch.object(B,'_verified_target',side_effect=lambda a,p,c,consumer,record:record))
        self.extra.enter_context(patch.object(P,'now',return_value=F.NOW))
        self.extra.enter_context(patch.object(P,'read_original_baseline',return_value=P.post_bytes(self.baseline)))
        self.extra.enter_context(patch.object(P,'stopped098_build_reference',return_value=self.ref098))
        self.extra.enter_context(patch.object(P,'stopped098_reference',return_value=self.ref098))
        self.inactive={'row':next(r for r in self.root573['tables']['runs'] if r['run_id']==P.INACTIVE_RUN)}
        self.extra.enter_context(patch.object(P,'inactive_reference',return_value=self.inactive))
        self.inactive_guard=self.extra.enter_context(patch.object(P,'inactive_fresh_guard',return_value=self.inactive))
        history={str(self.root/r['digest']/'state'/n):{'logical_sha256':P.sha(P.post_bytes(self.logical[str(self.root/r['digest']/'state'/n)]))}
                 for r in self.old[:6] for n in P.STATE_NAMES}
        self.extra.enter_context(patch.object(B,'_old380',return_value=({},history,{str(k):v for k,v in P.OLD_KERNEL})))
        self.quiet=self.extra.enter_context(patch.object(B,'_fresh_quiet'))
        document(self.control/A._ISOLATED_ROOT_NAME,self.root573)
        (self.control/A._ISOLATED_PROFILE_NAME).write_bytes(self.profile)
        (self.control/A._ISOLATED_PROFILE_NAME).chmod(0o600)
        self.loaded=P.post_bytes({'synthetic':'loaded89'});self.extra.enter_context(patch.object(P,'WARM_LOADED',P.sha(self.loaded)))
        base=self.root/P.WARM_PACKAGE;(base/'input').mkdir()
        (base/'input/binding.json').write_bytes(P.canonical(P._json_sql(warmrow['record'])))
        (base/'state/loaded_runtime.json').write_bytes(self.loaded)
        self.gate=dict(run_id=P.WARM_RUN,package_sha256=P.WARM_PACKAGE,new_entries_allowed=False,
                       observed_at='2026-10-27T22:00:00Z',valid_until='2026-10-27T22:00:15Z')
        document(base/'control/entry_gate.json',self.gate)
        fixed=[P.NATIVE_CONFIG]+[self.control/n for n in ('keyless_test_incident_r3.json','keyless_test_incident_r3.sha256',
            'keyless_test_incident_provider_descriptor_v1.json','keyless_test_incident_provider_descriptor_v1.sha256',
            'keyless_test_incident_target_profile.json')]
        for path in fixed:document(path,{'synthetic':'preserved'})
        protected={str(path):F.pin(path.read_bytes()) for path in fixed+[base/'control/entry_gate.json']}
        with self.c.connect() as db:self.current=P.dump_connection(db)
        business={'root':self.current,'trades':self.logical[str(base/'state/trades.dryrun.sqlite')],
            'journal':self.logical[str(base/'state/entry_attempts.sqlite3')],
            'history':{**{rid:v['tables_sha256'] for rid,v in self.baseline['runs'].items()},P.STOPPED098_RUN:self.ref098['databases']}}
        members={str(B.CHILD_BIRTH[0]):B.CHILD_BIRTH[1],'3090100':B.SDK_BIRTH}
        runtime=dict(pid=B.CHILD_BIRTH[0],birth=B.CHILD_BIRTH[1],members=members,bootstrap=3090100,
            bootstrap_inner_pid=2,loaded_pin=F.pin(self.loaded),uid_processes=members,gate=self.gate,
            heartbeat=dict(run_id=P.WARM_RUN,pid=2,process_start_ticks=B.SDK_BIRTH,new_entries_allowed=False,
                           reason='entry_control_closed',at='2026-10-27T22:00:16Z'),parent_quiet=True,account_request_exists=False)
        unit='qf-native-'+P.WARM_RUN+'.service'
        u=dict(LoadState='loaded',ActiveState='active',SubState='running',MainPID=str(B.CHILD_BIRTH[0]),ControlPID='0',NRestarts='0',
            Transient='yes',FragmentPath='/run/systemd/transient/'+unit,SourcePath='',Restart='no',RefuseManualStop='no',
            KillMode='control-group',KillSignal='15',SendSIGHUP='no',SendSIGKILL='yes',TimeoutStopUSec='1min 30s',SuccessAction='none',
            FailureAction='none',JobTimeoutAction='none',StopWhenUnneeded='no',ProtectHome='yes',NoNewPrivileges='yes',
            ControlGroup='/system.slice/'+unit,Requires='system.slice sysinit.target')
        u.update({k:'' for k in B.EMPTY+B.EXEC_PROPS})
        props={k:dict(returncode=0,stdout='a(sasbttttuii) 0\n',stderr='') for k in B.EXEC_PROPS}
        props.update({k:dict(returncode=1,stdout='',stderr='Unknown property or interface.\n') for k in B.UNSUPPORTED})
        semantics=dict(unit=u,fragment=F.pin(b'synthetic-fragment'),dbus=dict(
            get_unit=dict(returncode=0,stdout='o "/org/freedesktop/systemd1/unit/test"\n',stderr=''),
            object_path='/org/freedesktop/systemd1/unit/test',properties=props))
        pre=dict(runtime=runtime,business=business,protected=protected,healthy={'synthetic-service':'same'},
            stop_semantics=semantics,provider_source=F.pin(Path(P.__file__).read_bytes()),
            r5_source=F.pin(Path(P.__file__).with_name('keyless_test_incident_v1.py').read_bytes()))
        post={k:copy.deepcopy(pre[k]) for k in ('business','protected','healthy')}
        result=dict(disposition='STOP_UNRECONCILED',target_status='UNVERIFIED',entire_original_child_quiet=True,
            old_history_and_financial_ledger_unchanged=True,restore_authorized=False,admission_authorized=False,LIVE=False)
        intent=dict(unit=unit,argv=['/usr/bin/systemctl','stop','--no-block',unit],members=members,
            pre_sha256=P.sha(P.canonical(pre)),disposition='ONE_EXACT_CHILD_STOP_UNRECONCILED',restore_authorized=False)
        self.docs=dict(zip(B.CERT_NAMES,(pre,post,result,intent,dict(returncode=0,stdout=F.pin(b''),stderr=F.pin(b'')))))
        self.save()
        self.expected={str(self.c.db):F.pin(P.post_bytes(self.current))}
        self.expected.update({k:F.pin(P.post_bytes(v)) for k,v in self.logical.items()})
        self.assertEqual(len(self.expected),17)
        for phase in ('sqlite','sqlite_post'):
            folder=self.work/phase;folder.mkdir()
            for i,(path,pin) in enumerate(self.expected.items()):
                target=folder/(str(i)+'.sqlite3')
                with sqlite3.connect(path) as src,sqlite3.connect(target) as dst:src.backup(dst)
                target.chmod(0o600)
                logical=self.current if path==str(self.c.db) else self.logical[path]
                document(folder/(str(i)+'.json'),dict(source=path,backup=target.name,pin=F.pin(target.read_bytes()),
                    logical_sha256=P.sha(P.canonical(logical)),restore_authorized=False))

    def save(self):
        self.docs['STOP_INTENT.json']['pre_sha256']=P.sha(P.canonical(self.docs['PRE.json']))
        for name,value in self.docs.items():document(self.work/name,value)

    def tearDown(self):
        # Unwind nested patches before the borrowed fixture restores its own
        # originals; reverse ordering would leak mocked kernel code to peers.
        self.extra.close()
        super().tearDown()

    def build(self):return B.build(self.c,self.record)

    def closure(self):return B._closure7ef(P,self.record,self.rootpin,self.baseline,self.ref098)

    def make380(self):
        work=self.event/'R41_FAILED_TEST_11DEF_QUIESCE_R3';work.mkdir()
        statuspath=self.event/'R41_FAILEDTEST_R3_STATUS380_FULL.json'
        self.extra.enter_context(patch.object(B,'WORK380',work));self.extra.enter_context(patch.object(B,'STATUS380',statuspath))
        original=copy.deepcopy(self.root573)
        original['tables']['runs']=[r for r in original['tables']['runs'] if r['run_id'] in self.baseline['runs']]
        snapshots={}
        for phase in ('PRE','POST'):
            snap={'root':None,'runs':{},'restore_authorized':False,'recovery_evidence_complete':True}
            descriptors=[('root-consumer',self.c.db,original)]
            for rid in self.baseline['runs']:
                row=next(r for r in self.old if r['run_id']==rid);snap['runs'][rid]={}
                for kind,name in (('trade','trades.dryrun.sqlite'),('entry','entry_attempts.sqlite3')):
                    source=self.root/row['digest']/'state'/name
                    descriptors.append((rid+'-'+kind,source,self.logical[str(source)]))
            for folder,source,logical in descriptors:
                dest=work/phase/folder;dest.mkdir(parents=True);target=dest/'consistent.sqlite3'
                with sqlite3.connect(source) as src,sqlite3.connect(target) as db:
                    src.backup(db)
                    if folder=='root-consumer':
                        ids=set(self.baseline['runs'])
                        for rid, in db.execute('SELECT run_id FROM runs').fetchall():
                            if rid not in ids:db.execute('DELETE FROM runs WHERE run_id=?',(rid,))
                target.chmod(0o600)
                desc=dict(source=str(source),logical=logical,logical_sha256=P.sha(P.post_bytes(logical)),
                    consistent_backup=dict(path=phase+'/'+folder+'/consistent.sqlite3',**F.pin(target.read_bytes())),
                    consistent_backup_quickcheck_and_full_logical_verified=True,recovery_evidence_complete=True,
                    restore_authorized=False)
                if folder=='root-consumer':snap['root']=desc
                else:
                    rid,kind=folder.rsplit('-',1);snap['runs'][rid][kind]=desc
            semantic={'root':original,'runs':{rid:{k:v[k]['logical'] for k in ('trade','entry')} for rid,v in snap['runs'].items()}}
            snap['semantic_sha256']=P.sha(P.post_bytes(semantic));snapshots[phase]=snap
            document(work/phase/'SNAPSHOT.json',snap)
        child='qf-native-'+P.OLD_RUN+'.service';births={str(k):v for k,v in P.OLD_KERNEL}
        parentbirth={'2977837':births.pop('2977837')};units={child:{'known_pid_births':births},B.PARENT:{'known_pid_births':parentbirth}}
        events={}
        bodies={'PREFLIGHT.json':{'semantic_sha256':snapshots['PRE']['semantic_sha256']},
                'INTENT.json':{'semantic_sha256':snapshots['PRE']['semantic_sha256']},'CLOSED_ACK.json':{},
                'RESULT.json':{'at':'2026-10-26T02:58:53.981313Z','disposition':'STOP_UNRECONCILED',
                    'business_semantic_unchanged':True,'no_gate_or_database_write':True,
                    'parent_and_entire_child_cgroup_quiet':True,'post_snapshot':'POST/SNAPSHOT.json',
                    'pre_snapshot':'PRE/SNAPSHOT.json','restore_authorized':False,
                    'runs_status_intents_costs_timers_unchanged':True,
                    'next':'STATUS_ONLY; independent reconciliation required; never restart from this event'}}
        for unit,info in units.items():
            bodies['STOP_INTENT.'+unit+'.json']=dict(unit=unit,argv=['/usr/bin/systemctl','stop','--no-block',unit],known_pid_births=info['known_pid_births'])
            bodies['STOP_SUBMITTED.'+unit+'.json']={'rc':0}
            bodies['QUIET.'+unit+'.json']=dict(original_processes_gone=True,cgroups={},unit=dict(MainPID='0',ControlPID='0',ActiveState='inactive'))
        for name,body in bodies.items():events[name]=dict(body=body,**document(work/name,body))
        status={'events':events,'units':units};statuspin=document(statuspath,status)
        resultpin=events['RESULT.json']['sha256'];self.extra.enter_context(patch.object(P,'RESULT_SHA',resultpin))
        document(self.control/P.RESULT_NAME,bodies['RESULT.json'])
        postpin=F.pin((work/'POST/SNAPSHOT.json').read_bytes())
        self.extra.enter_context(patch.object(B,'POST380_PIN',postpin));self.extra.enter_context(patch.object(B,'STATUS380_PIN',statuspin))
        history=[]
        for rid,value in snapshots['POST']['runs'].items():
            for db in value.values():history.append(dict(source=db['source'],owner=65532,schema=db['logical']['schema'],
                logical_sha256=db['logical_sha256'],table_row_counts={n:len(rows) for n,rows in db['logical']['tables'].items()}))
        ref=dict(kind='ROOT_POSTSTOP_HISTORICAL_REFERENCE_ONLY_NOT_ADMISSION_OR_FRESH_SAMPLE',financial_admission=False,
            restore_authorized=False,baseline351={'bytes':214559,'sha256':P.BASELINE_SHA},
            source_POST=dict(postpin,path=str(work/'POST/SNAPSHOT.json')),source_status380=dict(statuspin,path=str(statuspath)),
            root_consumer_database=dict(source=str(self.c.db),schema=original['schema'],POST_logical_sha256=P.sha(P.post_bytes(original))),
            stop_result={'body':bodies['RESULT.json']},history_databases=history)
        refpin=document(self.control/P.REFERENCE_NAME,ref)
        self.extra.enter_context(patch.object(P,'REFERENCE_PIN',refpin))
        self.extra.enter_context(patch.object(P,'fixed_copy',side_effect=lambda name,pin:P.protected(self.control/name,16000000,pin=pin,private=True)))
        return work,ref


class BuilderTests(BuilderFixture):
    def test_original_scale_7720_events_reports_builder_allocation_peak(self):
        import resource,tracemalloc,time
        with self.c.connect() as db:
            for i in range(7720):
                body=P.canonical({'run_id':self.old[0]['run_id'],'package_sha256':self.old[0]['digest'],
                                  'synthetic_padding':'x'*380})
                db.execute('INSERT INTO order_events VALUES(?,?,?)',(format(i,'064x'),self.old[0]['run_id'],body))
            current=P.dump_connection(db)
        old=copy.deepcopy(current);old['tables']['runs']=[r for r in old['tables']['runs'] if r['run_id']!=self.record['run_id']]
        self.root573=old;self.rootpin=document(self.control/A._ISOLATED_ROOT_NAME,old)
        self.extra.enter_context(patch.object(B,'ROOT573_PIN',self.rootpin))
        warm=next(r for r in old['tables']['runs'] if r['run_id']==P.WARM_RUN)
        without=copy.deepcopy(old);without['tables']['runs'].remove(warm)
        self.ref098['root_after']=F.pin(P.post_bytes(without))
        self.extra.enter_context(patch.object(P,'STOPPED098_REFERENCE_PIN',F.pin(P.post_bytes(self.ref098))))
        for phase in ('PRE.json','POST.json'):self.docs[phase]['business']['root']=copy.deepcopy(current)
        self.save()
        for phase in ('sqlite','sqlite_post'):
            target=self.work/phase/'0.sqlite3';target.unlink()
            with self.c.connect() as src,sqlite3.connect(target) as dst:src.backup(dst)
            target.chmod(0o600)
            document(self.work/phase/'0.json',dict(source=str(self.c.db),backup=target.name,pin=F.pin(target.read_bytes()),
                logical_sha256=P.sha(P.canonical(current)),restore_authorized=False))
        del current,old,without
        tracemalloc.start();started=time.monotonic();ref=self.build();elapsed=time.monotonic()-started
        _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        self.assertEqual(ref['root_summary']['tables']['order_events']['rows'],7720)
        print('SYNTHETIC_BUILDER_RESOURCE '+json.dumps(dict(old_events=7720,root_logical_bytes=self.rootpin['bytes'],
            builder_traced_peak_bytes=peak,elapsed_seconds=round(elapsed,3),process_ru_maxrss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            platform=sys.platform,root_verified=False,old380_098_intake_kernel='MOCKED_IN_THIS_TEST'),sort_keys=True))

    def test_380_wrapper_reads_real26_backup_files_and_complete_semantics(self):
        work,ref=self.make380();actual,history,births=REAL_OLD380(P,self.baseline)
        self.assertEqual(actual,ref);self.assertEqual(len(history),12);self.assertEqual(len(births),4)

    def test_380_backup_changed_is_not_replaced_by_status_boolean(self):
        work,ref=self.make380();path=work/'PRE/root-consumer/consistent.sqlite3'
        with path.open('ab') as out:out.write(b'changed')
        with self.assertRaisesRegex(P.SourceError,'source_pin'):REAL_OLD380(P,self.baseline)

    def test_380_original_baseline_intent_change_refuses(self):
        self.make380();baseline=copy.deepcopy(self.baseline);baseline['account_intent_rows'][0]['state']='SETTLED'
        with self.assertRaisesRegex(P.SourceError,'original_financial_rows'):REAL_OLD380(P,baseline)

    def test_fresh_quiet_checks_parent_not_only_child(self):
        props=dict(LoadState='not-found',ActiveState='inactive',MainPID='0',ControlPID='0')
        with patch.object(P,'_unit',side_effect=lambda name:dict(props,MainPID='42') if name==B.PARENT else props),patch.object(P,'_cgroup_members',return_value=set()):
            with self.assertRaisesRegex(P.SourceError,'parent_or_new_target_not_quiet'):
                REAL_FRESH_QUIET(A,P,{},self.record)

    def test_new_target_member_at_builder_tail_refuses(self):
        with patch.object(A,'_isolated_kernel',return_value={99}):
            with self.assertRaisesRegex(P.SourceError,'new_target_already_active'):
                REAL_FRESH_QUIET(A,P,{},self.record)

    def test_dbus_returned_path_must_bind_same_property_object(self):
        self.docs['PRE.json']['stop_semantics']['dbus']['get_unit']['stdout']='o "/org/freedesktop/systemd1/unit/other"\n';self.save()
        with self.assertRaisesRegex(P.SourceError,'typed_stop_properties'):self.closure()

    def test_complete_pipeline_returns_only_reference_and_does_not_change_DB(self):
        before=self.c.db.read_bytes();files=sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*'))
        ref=self.build()
        self.assertEqual(len(ref['databases']),16);self.assertEqual(ref['rows'],sorted(self.root573['tables']['runs'],key=lambda r:r['digest']))
        self.assertFalse(ref['admission_authorized']);self.assertFalse(ref['restore_authorized'])
        self.assertEqual(self.c.db.read_bytes(),before)
        self.assertEqual(sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*')),files)
        self.assertEqual(self.quiet.call_count,2);self.assertEqual(ref['pid_births'][str(B.PARENT_BIRTH[0])],B.PARENT_BIRTH[1])

    def test_repeated_read_does_not_create_nonce_or_change_reference(self):
        self.assertEqual(self.build(),self.build())

    def test_missing_any_certificate_refuses_without_reference(self):
        for name in B.CERT_NAMES:
            path=self.work/name;raw=path.read_bytes();path.unlink()
            with self.assertRaises(FileNotFoundError):self.build()
            path.write_bytes(raw);path.chmod(0o600)

    def test_failure_file_even_with_result_refuses(self):
        document(self.work/'FAILURE.json',{'phase':'UNKNOWN'})
        with self.assertRaisesRegex(P.SourceError,'failure_present'):self.build()

    def test_pre_post_old_account_change_refuses(self):
        self.docs['POST.json']['business']['root']['tables']['account_gate_scope'][0]['body']='{}';self.save()
        with self.assertRaisesRegex(P.SourceError,'pre_post_preservation'):self.build()

    def test_true_result_with_wrong_child_birth_refuses(self):
        self.docs['PRE.json']['runtime']['birth']+=1;self.save()
        with self.assertRaisesRegex(P.SourceError,'exact_child'):self.build()

    def test_child_uid_extra_member_refuses(self):
        self.docs['PRE.json']['runtime']['uid_processes']={'99':1};self.save()
        with self.assertRaisesRegex(P.SourceError,'exact_child'):self.build()

    def test_sdk_birth_and_parent_quiet_are_required(self):
        for key,value in [('parent_quiet',False),('bootstrap_inner_pid',3)]:
            old=self.docs['PRE.json']['runtime'][key];self.docs['PRE.json']['runtime'][key]=value;self.save()
            with self.assertRaisesRegex(P.SourceError,'exact_child'):self.closure()
            self.docs['PRE.json']['runtime'][key]=old

    def test_open_gate_or_wrong_closed_ack_refuses(self):
        self.docs['PRE.json']['runtime']['heartbeat']['new_entries_allowed']=True;self.save()
        with self.assertRaisesRegex(P.SourceError,'closed_identity'):self.closure()

    def test_stop_argv_or_submission_unknown_refuses(self):
        self.docs['STOP_INTENT.json']['argv'][1]='restart';document(self.work/'STOP_INTENT.json',self.docs['STOP_INTENT.json'])
        with self.assertRaisesRegex(P.SourceError,'exact_one_stop'):self.closure()
        self.docs['STOP_INTENT.json']['argv'][1]='stop';self.docs['SUBMITTED.json']['returncode']=1;self.save()
        with self.assertRaisesRegex(P.SourceError,'submission_unknown'):self.closure()

    def test_stop_hook_and_changed_stop_policy_refuse(self):
        self.docs['PRE.json']['stop_semantics']['unit']['KillMode']='process';self.save()
        with self.assertRaisesRegex(P.SourceError,'original_stop_policy'):self.closure()

    def test_missing098_history_is_not_complete_H6_plus098(self):
        for phase in ('PRE.json','POST.json'):self.docs[phase]['business']['history'].pop(P.STOPPED098_RUN)
        self.save()
        with self.assertRaisesRegex(P.SourceError,'all_H6_plus098'):self.closure()

    def test_any_nonempty_journal_or_unknown_SDK_table_refuses(self):
        for phase in ('PRE.json','POST.json'):self.docs[phase]['business']['journal']['tables']['signals']=[{'id':'x'}]
        self.save()
        with self.assertRaisesRegex(P.SourceError,'empty_journal'):self.closure()

    def test_original_KV_byte_change_refuses_even_empty_trades(self):
        for phase in ('PRE.json','POST.json'):self.docs[phase]['business']['trades']['tables']['KeyValueStore'][0]['value']='changed'
        self.save()
        with self.assertRaisesRegex(P.SourceError,'full_target_DB'):self.closure()

    def test_fifteen_backups_are_rejected(self):
        for i in (15,16):
            for suffix in ('.json','.sqlite3'):(self.work/'sqlite'/(str(i)+suffix)).unlink()
        with self.assertRaisesRegex(P.SourceError,'complete17_backup_files'):self.build()

    def test_backup_source_alias_and_changed_logical_refuse(self):
        path=self.work/'sqlite/0.json';v=json.loads(path.read_bytes());v['source']='/tmp/arbitrary.sqlite3';document(path,v)
        with self.assertRaisesRegex(P.SourceError,'17_backup_manifest'):self.build()

    def test_backup_original_pin_changed_refuses(self):
        with (self.work/'sqlite_post/16.sqlite3').open('ab') as f:f.write(b'changed')
        with self.assertRaisesRegex(P.SourceError,'source_pin'):self.build()

    def test_new_target_not_PREPARED_rejects(self):
        with self.c.connect() as db:db.execute('UPDATE runs SET status=? WHERE run_id=?',('RUNNING',self.record['run_id']))
        with self.assertRaisesRegex(P.SourceError,'new_PREPARED'):self.build()

    def test_new_scope_initialized_rejects(self):
        with self.c.connect() as db:db.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',(A._isolated_scope(self.record),'x','{}'))
        with self.assertRaisesRegex(P.SourceError,'already_initialized'):self.build()

    def test_unknown_old_event_cannot_be_filtered(self):
        with self.c.connect() as db:db.execute('INSERT INTO order_events VALUES(?,?,?)',('extra',self.old[0]['run_id'],P.canonical({'run_id':self.old[0]['run_id']})))
        with self.assertRaisesRegex(F.ContractError,'old_root_projection_changed'):self.build()

    def test_SQL_body_cross_run_is_rejected(self):
        with self.c.connect() as db:db.execute('INSERT INTO order_events VALUES(?,?,?)',('extra',self.old[0]['run_id'],P.canonical({'run_id':self.record['run_id'],'package_sha256':self.record['package_sha256']})))
        with self.assertRaisesRegex(F.ContractError,'event_identity|cross_target'):self.build()

    def test_zero_byte_sidecar_preserved_and_not_deleted(self):
        path=self.root/self.old[0]['digest']/'state/trades.dryrun.sqlite-wal';path.write_bytes(b'')
        result=B._physical_files(P,Path(str(path)[:-4]),65532)
        self.assertEqual(result[path.name],F.pin(b''));self.assertTrue(path.exists())

    def test_kernel_tail_failure_returns_no_reference(self):
        self.quiet.side_effect=[None,P.SourceError('SYNTHETIC_OLD_PARENT_REAPPEARED')]
        with self.assertRaisesRegex(P.SourceError,'PARENT_REAPPEARED'):self.build()

    def test_e1_current_files_changed_before_current_DB_scan_refuses(self):
        self.inactive_guard.side_effect=P.SourceError('source_inactive_paths_changed')
        with self.assertRaisesRegex(P.SourceError,'inactive_paths_changed'):self.build()
        self.quiet.assert_called_once()

    def test_e1_current_facts_rechecked_in_final_root_transaction(self):
        seen=[]
        def guard(reference,db=None):
            self.assertEqual(reference,self.inactive)
            seen.append(db is not None)
            if db is not None:
                self.assertTrue(db.in_transaction)
                raise P.SourceError('source_inactive_state_not_empty')
            return reference
        self.inactive_guard.side_effect=guard
        with self.assertRaisesRegex(P.SourceError,'inactive_state_not_empty'):self.build()
        self.assertEqual(seen,[False,True])

    def test_sampler_interruption_propagates(self):
        self.quiet.side_effect=[None,KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):self.build()

    def test_old_DB_change_during_read_refuses(self):
        path=self.root/self.old[0]['digest']/'state/trades.dryrun.sqlite'
        with sqlite3.connect(path) as db:db.execute('UPDATE KeyValueStore SET value=?',('changed',))
        with self.assertRaisesRegex(P.SourceError,'stopped_DB_changed'):self.build()


class LegacyDocumentFormatTests(unittest.TestCase):
    def read_document(self,raw,*,status=True,pinned=True,wrong_pin=False):
        name=Path('/synthetic/STATUS380.json')
        path=name if status else Path('/synthetic/other.json')
        exact=F.pin(raw)
        supplied=({'bytes':len(raw),'sha256':'0'*64}if wrong_pin else exact)if pinned else None
        def protected(actual,cap,pin=None,private=False):
            self.assertEqual(Path(actual),path);self.assertTrue(private)
            P.need(len(raw)<=cap,'synthetic_bound')
            if pin is not None:P.need(F.pin(raw)==pin,'synthetic_pin_changed')
            return raw
        with patch.object(B,'STATUS380',name),patch.object(B,'STATUS380_PIN',exact),patch.object(P,'protected',protected):
            return B._document(P,path,10000,supplied)

    def test_pinned_original_whitespace_preserves_exact_bytes(self):
        raw=b'{\n  "original": true, "value": 7\n}\n'
        value,pin=self.read_document(raw)
        self.assertEqual(value,{'original':True,'value':7});self.assertEqual(pin,F.pin(raw))

    def test_unpinned_status_still_requires_canonical(self):
        with self.assertRaisesRegex(P.SourceError,'canonical_document'):
            self.read_document(b'{ "original": true }\n',pinned=False)

    def test_other_original_does_not_gain_format_exception(self):
        with self.assertRaisesRegex(P.SourceError,'canonical_document'):
            self.read_document(b'{ "original": true }\n',status=False)

    def test_changed_pin_refuses_before_format_or_parse(self):
        with self.assertRaisesRegex(P.SourceError,'pin_changed'):
            self.read_document(b'{ "original": true }\n',wrong_pin=True)

    def test_duplicate_keys_in_exact_status_still_refuse(self):
        with self.assertRaisesRegex(P.SourceError,'duplicate_JSON'):
            self.read_document(b'{ "original": true, "original": false }\n')

    def test_other_canonical_document_unchanged(self):
        raw=P.post_bytes({'original':True})
        self.assertEqual(self.read_document(raw,status=False),({'original':True},F.pin(raw)))


class DefaultAndPureTests(unittest.TestCase):
    def test_wrong_consumer_never_reaches_original_reader(self):
        from executor import freqtrade_consumer as c
        with self.assertRaisesRegex(P.SourceError,'fixed_original_consumer'):
            # Use unpatched real implementation, independent of builder fixture.
            B._verified_target(A,P,c,object(),{})

    def test_actual_original_authoritative_method_rejects_changed_record(self):
        from executor.freqtrade_consumer import Consumer
        import tempfile
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            instance=object.__new__(Consumer);instance.directory=Path(d);instance.db=Path(d)/'consumer.sqlite3'
            with sqlite3.connect(instance.db) as db:
                db.execute('CREATE TABLE runs(digest TEXT,record BLOB)');db.execute('INSERT INTO runs VALUES(?,?)',('a'*64,P.canonical({'package_sha256':'a'*64,'mode':'DRYRUN'})))
            with self.assertRaisesRegex(F.ContractError,'run_binding_changed'):
                Consumer._authoritative(instance,{'package_sha256':'a'*64,'mode':'LIVE'})


class Known662ResumeCertificateTests(unittest.TestCase):
 def setUp(self):
  import tempfile
  from types import SimpleNamespace as NS
  self.tmp=tempfile.TemporaryDirectory(dir=HERE);self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.work=self.root/'work';self.work.mkdir();self.stage=self.root/'stage';self.stage.mkdir()
  (self.work/'sqlite').mkdir();(self.work/'sqlite_post').mkdir()
  self.p=NS(**{n:getattr(P,n)for n in ('need','parse','post_bytes','canonical','sha','_pin_row')})
  self.p.protected=lambda path,*a,**kw:P.protected(path,*a,owner=os.getuid(),**kw)
  def save(path,value):
   raw=P.post_bytes(value);path.write_bytes(raw);path.chmod(0o600);return F.pin(raw)
  self.save=save
  self.sources={}
  for n in ('closure7ef.py','root_primitives.py','root_backend7ef.py','resume662.py'):
   raw=('synthetic-fixed-source:'+n+'\n').encode();(self.stage/n).write_bytes(raw);(self.stage/n).chmod(0o600);self.sources[n]=F.pin(raw)
  ready=self.save(self.stage/'MAIN_NON_B_READINESS.json',{'ready':'synthetic'});fresh=self.save(self.stage/'MAIN_FRESH_STOP_INPUTS.json',{'fresh':'synthetic'})
  seal={'new_package_sha256':'a'*64,'new_record_pin':F.pin(b'record'),'readiness_pin':ready,'fresh_pin':fresh,'driver_pins':{k:v for k,v in self.sources.items()if k!='resume662.py'}}
  oldinputs={'kind':'synthetic','seal':seal,'fresh':{'old':True}};newinputs=dict(oldinputs,fresh={'fresh':'synthetic'})
  self.original={
   'FAILURE.json':{'phase':'PARENT_SUBMIT','reason':'Refused','disposition':'STATUS_ONLY_NO_RESUBMIT','restore_authorized':False},
   'INPUTS.json':oldinputs,'PARENT_PRE.json':{'before':'synthetic'},'PARENT_STOP_INTENT.json':{'members':{str(B.PARENT_BIRTH[0]):B.PARENT_BIRTH[1]},'semantics':{'old':True}}}
  self.prior={str(self.work/n):save(self.work/n,v)for n,v in self.original.items()}
  for i in range(8):
   path=self.root/('original'+str(i));raw=b''if i==0 else str(i).encode();path.write_bytes(raw);path.chmod(0o600);self.prior[str(path)]=F.pin(raw)
  self.backups=[{'source':'/synthetic/'+str(i),'backup':str(i)+'.sqlite3','pin':F.pin(str(i).encode()),'logical_sha256':P.sha(str(i).encode())}for i in range(17)]
  observations=[[{'elapsed_seconds':0,'members':{str(B.PARENT_BIRTH[0]):B.PARENT_BIRTH[1]}}]]
  self.attempt={'kind':'R44_662_EXACT_PARENT_PRESUBMIT_RESUME_ONCE','original_files':self.prior,'original_backups':self.backups,'current_backup_logical':{x['source']:x['pin']for x in self.backups},
   'source_pins':self.sources,'backend_inputs':newinputs,'parent':self.original['PARENT_STOP_INTENT.json'],'cause':'UNKNOWN','parent_observations':observations,
   'parent_stop_intent':self.prior[str(self.work/'PARENT_STOP_INTENT.json')],'restore_authorized':False,'additional_retry_authorized':False}
  ap=save(self.work/'ONE_RESUME.json',self.attempt)
  pre={'runtime':{'quiet':True},'business':{'same':True},'protected':{'same':True},'healthy':{'same':True}}
  docs={'PRE.json':pre,'PARENT_SUBMITTED.json':{'returncode':0,'stdout':F.pin(b''),'stderr':F.pin(b'')},'PARENT_POST.json':{'parent':{'quiet':True},'child_runtime':pre['runtime'],'business_sha256':P.sha(P.canonical(pre['business'])),'protected':pre['protected'],'healthy':pre['healthy']}}
  for n in ('POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json'):docs[n]={'original_format_verified_later':True}
  outputs={n:save(self.work/n,v)for n,v in docs.items()};post={}
  for i in range(17):
   for suffix in ('.json','.sqlite3'):
    name=str(i)+suffix;raw=str(i).encode();p=self.work/'sqlite_post'/name;p.write_bytes(raw);p.chmod(0o600);post[name]=F.pin(raw)
  self.success={'kind':'R44_662_EXISTING_PARENT_INTENT_FULFILLED','one_resume':ap,'original_files':self.prior,'original_backups':self.backups,'source_pins':self.sources,
   'evidence':outputs,'post_backups':post,'parent_observations':observations,'cause':'UNKNOWN','restore_authorized':False,'additional_retry_authorized':False}
  save(self.work/'RESUME_SUCCESS.json',self.success)
  for n,v in [('WORK7EF',self.work),('_RESUME662_STAGE',self.stage),('_RESUME662_PRIOR',self.prior),('_RESUME662_BACKUPS',self.backups),('_RESUME662_SOURCES',self.sources)]:
   q=patch.object(B,n,v);q.start();self.addCleanup(q.stop)
 def call(self):return B._resume662_certificate(self.p)
 def resave(self):
  self.success['one_resume']=self.save(self.work/'ONE_RESUME.json',self.attempt);self.save(self.work/'RESUME_SUCCESS.json',self.success)
 def test_complete_synthetic_chain_accepts_and_preserves_failure(self):
  before=(self.work/'FAILURE.json').read_bytes();self.assertEqual(self.call(),self.attempt);self.assertEqual((self.work/'FAILURE.json').read_bytes(),before)
 def test_real_protected_supports_original_empty_stdout_only_with_empty_true(self):
  p=self.root/'original0';self.assertEqual(self.p.protected(p,1,pin=F.pin(b''),empty=True),b'')
  with self.assertRaises(P.SourceError):self.p.protected(p,1,pin=F.pin(b''))
 def test_original_failure_bytes_changed_reject(self):
  (self.work/'FAILURE.json').write_bytes(b'{}')
  with self.assertRaises(P.SourceError):self.call()
 def test_generic_resume_kind_even_repin_refuses(self):
  self.attempt['kind']='generic';self.resave()
  with self.assertRaisesRegex(P.SourceError,'exact_one662'):self.call()
 def test_resume_failure_even_result_present_refuses(self):
  self.save(self.work/'RESUME_FAILURE.json',{'unknown':True})
  with self.assertRaisesRegex(P.SourceError,'completed_event'):self.call()
 def test_partial_result_missing_refuses(self):
  (self.work/'RESULT.json').unlink()
  with self.assertRaises(P.SourceError):self.call()
 def test_source_changed_refuses(self):
  (self.stage/'resume662.py').write_bytes(b'changed')
  with self.assertRaises(P.SourceError):self.call()
 def test_unknown_parent_submission_even_repin_refuses(self):
  self.success['evidence']['PARENT_SUBMITTED.json']=self.save(self.work/'PARENT_SUBMITTED.json',{'returncode':1,'stdout':F.pin(b''),'stderr':F.pin(b'')});self.save(self.work/'RESUME_SUCCESS.json',self.success)
  with self.assertRaisesRegex(P.SourceError,'submission_unknown'):self.call()
 def test_boolean_parent_returncode_not_integer_refuses(self):
  self.success['evidence']['PARENT_SUBMITTED.json']=self.save(self.work/'PARENT_SUBMITTED.json',{'returncode':False,'stdout':F.pin(b''),'stderr':F.pin(b'')});self.save(self.work/'RESUME_SUCCESS.json',self.success)
  with self.assertRaisesRegex(P.SourceError,'submission_unknown'):self.call()
 def test_post_backup_bytes_changed_refuses(self):
  (self.work/'sqlite_post/16.sqlite3').write_bytes(b'changed')
  with self.assertRaises(P.SourceError):self.call()
 def test_extra_parent_returned_members_refuses(self):
  self.success['parent_observations']=[[{'elapsed_seconds':1,'members':{'unexpected':4}}]];self.save(self.work/'RESUME_SUCCESS.json',self.success)
  with self.assertRaisesRegex(P.SourceError,'exact_parent_return'):self.call()
 def test_slow_parent_acquisition_refuses(self):
  self.success['parent_observations']=[[{'elapsed_seconds':2.1,'members':{str(B.PARENT_BIRTH[0]):B.PARENT_BIRTH[1]}}]];self.save(self.work/'RESUME_SUCCESS.json',self.success)
  with self.assertRaisesRegex(P.SourceError,'acquisition_bound'):self.call()
 def test_original_no_failure_branch_does_not_read_resume_proof(self):
  with patch.object(B.os.path,'lexists',return_value=False),patch.object(self.p,'protected',side_effect=AssertionError('unexpected reader')):
   self.assertIsNone(B._resume662_certificate(self.p))
 def test_orphan_resume_cannot_replace_missing_original_failure(self):
  (self.work/'FAILURE.json').unlink()
  with self.assertRaisesRegex(P.SourceError,'without_original_failure'):self.call()



# Independent675 completion regressions with synthetic metadata evidence.
import ast
import hashlib
import tempfile
import time
from types import SimpleNamespace
Q=SimpleNamespace(canonical=P.canonical,parse=P.parse,pin=lambda raw:{'bytes':len(raw),'sha256':P.sha(raw)},
  PACKAGE=P.WARM_PACKAGE,FACTS=B._POSTSTOP675_FACTS,
  CONCLUSION={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
    'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False})
def need(ok,reason):
 if not ok:raise ValueError(reason)
class Poststop675CertificateTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=HERE);self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name).resolve();self.work=self.base/'work';self.work.mkdir();self.stage=self.base/'stage';self.stage.mkdir();self.event=self.base/'event';self.event.mkdir();self.out=self.work/'POSTSTOP675';self.out.mkdir();(self.out/'replicas').mkdir();(self.work/'sqlite').mkdir();post=self.work/'sqlite_post';post.mkdir();(self.event/'R44_RESUME675_MAIN_ONCE').mkdir()
  self.protected_calls=[]
  def protected(path,cap,pin=None,**kwargs):
   self.protected_calls.append(str(path));raw=Path(path).read_bytes();need(len(raw)<=cap,'cap')
   if pin is not None:need(Q.pin(raw)==pin,'pin')
   return raw
  self.p=SimpleNamespace(WARM_PACKAGE=Q.PACKAGE,protected=protected,need=need,parse=Q.parse,canonical=Q.canonical,post_bytes=lambda v:Q.canonical(v)+b'\n',sha=lambda v:hashlib.sha256(v).hexdigest(),_pin_row=lambda v:need(set(v)=={'bytes','sha256'},'pinrow'),utc=lambda s:datetime.fromisoformat(s),now=lambda:self.observation_time)
  current={};physical={}
  for i in range(17):
   path=self.base/(str(i)+'.db');path.write_bytes(b'data'+str(i).encode());s=path.stat();current[str(path)]=Q.pin(path.read_bytes());physical[str(path)]={'':dict(current[str(path)],exists=True,dev=s.st_dev,inode=s.st_ino,mtime_ns=s.st_mtime_ns,ctime_ns=s.st_ctime_ns),'-wal':{'exists':False},'-shm':{'exists':False},'-journal':{'exists':False}}
  gate=str(B.BASE/Q.PACKAGE/'control/entry_gate.json')
  body={'business':{'root':'unchanged'},'protected':{'control':'same',gate:Q.pin(b'new closed gate')},'healthy':{'service':'same'}}
  pre=dict(body,runtime={'pid':3090099,'birth':168926207,'gate':{'observed_at':'2026-10-27T03:54:00Z'},'heartbeat':{},'parent_quiet':True})
  parent=copy.deepcopy(pre);parent['protected'][gate]=Q.pin(b'old closed gate');parent['runtime']['gate']['observed_at']='2026-10-27T03:16:00Z';parent['runtime']['parent_quiet']=False
  self.eventdocs={'FAILURE.json':{'failed':True},'RESUME_FAILURE.json':{'memory':True},'PARENT_PRE.json':parent,'PRE.json':pre,'POST.json':body,'STOP_INTENT.json':{'one':True},'SUBMITTED.json':{'returncode':0},'ONE_RESUME.json':{'current_backup_logical':current}}
  eventpins={n:self.write(self.work/n,v)for n,v in self.eventdocs.items()}
  postpins={}
  for i in range(17):
   for suffix in('.json','.sqlite3'):
    n=str(i)+suffix;(post/n).write_bytes(b'snapshot');postpins[n]=Q.pin(b'snapshot')
  trace=self.event/'R44_RESUME675_MAIN_ONCE/stderr.private';trace.write_bytes(b'MemoryError')
  (self.stage/'finalize675.py').write_bytes(b'fixed finalizer');(self.stage/'facts675.py').write_bytes(b'fixed facts')
  self.source=Q.pin(b'fixed finalizer');self.factpin=Q.pin(b'fixed facts')
  self.facts={'event':eventpins,'prior':{},'sources':{},'physical':physical,'trace':Q.pin(b'MemoryError'),'partial':{'14.sqlite3':postpins['14.sqlite3']}}
  seal={'source_pin':self.source,'facts_pin':self.factpin,'observed_at':'2026-10-27T04:00:00+00:00'}
  ap=self.write(self.out/'ATTEMPT.json',{'kind':'R44_675_POSTSTOP_EVIDENCE_ONCE','seal':seal,'original_event':eventpins,'original_close_check':'UNKNOWN','actuators':False})
  self.doc={'kind':'R44_675_INDEPENDENT_POSTCLOSE_COMPLETION','conclusion':Q.CONCLUSION,'original_close_check':'UNKNOWN','original_result_absent':True,'resume_success_absent':True,'original_event':eventpins,'original_sources':{},'trace':self.facts['trace'],'source_pin':self.source,'facts_pin':self.factpin,'attempt':ap,'current17':current,'post_backups':postpins,'physical678':physical,'sections':{'parent_pre':{k:Q.pin(Q.canonical(parent[k]))for k in body},'pre_post':{k:Q.pin(Q.canonical(v))for k,v in body.items()},'parent_transition':{'business':Q.pin(Q.canonical(body['business'])),'healthy':body['healthy'],'static_protected':{'control':'same'},'runtime':{'pid':3090099,'birth':168926207}}},'quiet':{'parent_quiet':True,'child_quiet':True,'uid_empty':True,'healthy':body['healthy'],'protected':body['protected']},'observed_at':'2026-10-27T04:01:00+00:00','actuators':False,'additional_retry_authorized':False}
  # Synthetic fixed protection evidence and forty actual-stat observations.
  self.meta={}
  for name in list(physical)[:5]:
   for suffix in('-shm','-wal'):
    path=Path(name+suffix);path.write_bytes(b'sidecar'+suffix.encode());path.chmod(0o600);s=path.stat()
    legacy={'exists':True,'bytes':s.st_size,'sha256':Q.pin(path.read_bytes())['sha256'],'dev':s.st_dev,'inode':s.st_ino,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns}
    physical[name][suffix]=legacy
    self.meta[str(path)]=dict(legacy,uid=s.st_uid,gid=s.st_gid,mode=s.st_mode,nlink=s.st_nlink)
  old=self.event/'R44_7EF_POSTSTOP675_FINALIZER_R1';old.mkdir()
  self.sources690={}
  for name in('finalize675.py','facts675.py','MAIN_INVOKE.py','MAIN_SOURCE_REVIEW.json'):
   raw=('synthetic '+name).encode();(old/name).write_bytes(raw);self.sources690[name]=Q.pin(raw)
  (old/'MAIN690.stderr.private').write_bytes(b'fixed pre-attempt refusal');self.trace690=Q.pin(b'fixed pre-attempt refusal')
  (old/'MAIN690.stdout.json').write_bytes(b'')
  marker=self.event/'R44_FINALIZER690_CALL_ONCE.json';self.write(marker,{'at':'2026-10-27T04:28:50+00:00','sources':self.sources690,'kind':'NO_ACTUATOR_EVIDENCE_ONLY'})
  prior690={str(old/name):value for name,value in self.sources690.items()};prior690[str(old/'MAIN690.stderr.private')]=self.trace690;prior690[str(old/'MAIN690.stdout.json')]=Q.pin(b'');prior690[str(marker)]=Q.pin(marker.read_bytes())
  trajectory=[]
  for phase in('initial','clone','post_backup','commit'):
   for name,value in self.meta.items():trajectory.append({'path':name,'phase':phase,'observed_ns':time.time_ns(),'value':dict(value)})
  self.meta_pin=Q.pin(b'synthetic fixed metadata693')
  self.doc['metadata_compatibility']={'kind':'EXACT_TEN_FORWARD_METADATA_NOT_RETROACTIVE_PROTECTION','basis693':self.meta_pin,'origin':'UNKNOWN','trajectory':trajectory,'prior690':prior690}
  # One fixture clock bounds both current filesystem observations and the certificate.
  self.observation_time=datetime.now(timezone.utc)
  self.doc['observed_at']=self.observation_time.isoformat().replace('+00:00','Z')
  self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  stack=contextlib.ExitStack();self.addCleanup(stack.close)
  # Legacy fixture models only the original ten; new four-reader facts are
  # covered by test_reader_metadata_four's actual loader and current-read loop.
  stack.enter_context(patch.object(B,'_reader_metadata_basis',return_value={}))
  for name,value in {'WORK7EF':self.work,'EVENT':self.event,'_POSTSTOP675_FACTS':self.facts,'_POSTSTOP675_SOURCE':self.source,'_POSTSTOP675_FACTS_PIN':self.factpin,'_POSTSTOP675_STAGE':self.stage,'_RESUME662_STAGE':self.stage,'METADATA693':self.meta,'METADATA693_PIN':self.meta_pin,'SOURCES690':self.sources690,'TRACE690':self.trace690}.items():stack.enter_context(patch.object(B,name,value))
 def write(self,path,value):path.write_bytes(Q.canonical(value)+b'\n');return Q.pin(path.read_bytes())
 def test_complete_current_evidence_accepted(self):self.assertEqual(B._poststop675_certificate(self.p),self.eventdocs['ONE_RESUME.json'])
 def test_entry_dispatch_exact_failure_branch(self):self.assertEqual(B._resume662_certificate(self.p),self.eventdocs['ONE_RESUME.json'])
 def test_unknown_close_cannot_be_promoted(self):
  self.doc['original_close_check']='PASS';self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  with self.assertRaisesRegex(ValueError,'exact_independent'):B._poststop675_certificate(self.p)
 def test_normal_result_must_remain_absent(self):
  self.write(self.work/'RESULT.json',Q.CONCLUSION)
  with self.assertRaisesRegex(ValueError,'exact_event'):B._poststop675_certificate(self.p)
 def test_original_resume_success_must_remain_absent(self):
  self.write(self.work/'RESUME_SUCCESS.json',{})
  with self.assertRaisesRegex(ValueError,'exact_event'):B._poststop675_certificate(self.p)
 def test_partial_finalizer_refused(self):
  self.write(self.out/'FINALIZER_FAILURE.json',{})
  with self.assertRaisesRegex(ValueError,'partial_or_failure'):B._poststop675_certificate(self.p)
 def test_deleted_original_failure_refused(self):
  (self.work/'FAILURE.json').unlink()
  with self.assertRaisesRegex(ValueError,'exact_event'):B._poststop675_certificate(self.p)
 def test_current17_changed_refused(self):
  self.doc['current17']=dict(self.doc['current17']);self.doc['current17'].pop(next(iter(self.doc['current17'])));self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  with self.assertRaisesRegex(ValueError,'original17'):B._poststop675_certificate(self.p)
 def test_original_full_business_mismatch_refused(self):
  self.doc['sections']['pre_post']['business']=Q.pin(b'changed');self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  with self.assertRaisesRegex(ValueError,'full_preservation'):B._poststop675_certificate(self.p)
 def test_source_bytes_changed_refused(self):
  (self.stage/'finalize675.py').write_bytes(b'other')
  with self.assertRaisesRegex(ValueError,'pin'):B._poststop675_certificate(self.p)
 def test_existing_backup_bytes_changed_refused(self):
  (self.work/'sqlite_post/14.sqlite3').write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'pin'):B._poststop675_certificate(self.p)
 def test_new_original_journal_refused(self):
  name=next(iter(self.facts['physical']));Path(name+'-journal').write_bytes(b'new')
  with self.assertRaisesRegex(ValueError,'new_sidecar'):B._poststop675_certificate(self.p)
 def test_physical_replacement_same_bytes_refused(self):
  name=next(iter(self.facts['physical']));path=Path(name);raw=path.read_bytes();path.unlink();path.write_bytes(raw)
  with self.assertRaisesRegex(ValueError,'POST678_PHYSICAL_CHANGED'):B._poststop675_certificate(self.p)

 def test_forward_current_shm_metadata_same_content_accepted(self):
  path=Path(next(n for n in self.meta if n.endswith('-shm')));s=path.stat();os.utime(path,ns=(s.st_atime_ns,s.st_mtime_ns+1))
  self.assertEqual(B._poststop675_certificate(self.p),self.eventdocs['ONE_RESUME.json'])
 def test_forward_current_wal_ctime_same_mtime_accepted(self):
  path=Path(next(n for n in self.meta if n.endswith('-wal')));s=path.stat();os.chmod(path,0o600)
  self.assertEqual(path.stat().st_mtime_ns,s.st_mtime_ns)
  self.assertEqual(B._poststop675_certificate(self.p),self.eventdocs['ONE_RESUME.json'])
 def test_current_sidecar_protection_change_refused(self):
  Path(next(iter(self.meta))).chmod(0o644)
  with self.assertRaisesRegex(ValueError,'PROTECTION_CHANGED'):B._poststop675_certificate(self.p)
 def test_incomplete_trajectory_refused(self):
  self.doc['metadata_compatibility']['trajectory'].pop();self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  with self.assertRaisesRegex(ValueError,'complete_metadata_trajectory'):B._poststop675_certificate(self.p)
 def test_metadata_origin_must_remain_unknown(self):
  self.doc['metadata_compatibility']['origin']='SQLITE_READ_PROVED';self.write(self.work/'POSTSTOP_COMPLETION.json',self.doc)
  with self.assertRaisesRegex(ValueError,'metadata_contract'):B._poststop675_certificate(self.p)
 def test_original690_marker_missing_refused(self):
  (self.event/'R44_FINALIZER690_CALL_ONCE.json').unlink()
  with self.assertRaises(FileNotFoundError):B._poststop675_certificate(self.p)

class Poststop675RuntimeTests(unittest.TestCase):
 def setUp(self):
  source=Path(A.__file__).read_text();node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='_isolated_stop_certificate675');self.ns={'Path':Path,'os':os,'need':need};exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_runtime_helper','exec'),self.ns);self.fn=self.ns[node.name]
 def test_original_five_no_new_io(self):
  p=SimpleNamespace(protected=lambda *a,**k:(_ for _ in()).throw(AssertionError('new IO')))
  self.assertTrue(self.fn(p,{n:{}for n in('PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json')}))
 def test_missing_member_refused(self):self.assertFalse(self.fn(None,{'PRE.json':{}}))
 def test_unknown_alias_refused(self):self.assertFalse(self.fn(None,{n:{}for n in('PRE.json','POST.json','FAKE_COMPLETION.json','STOP_INTENT.json','SUBMITTED.json')}))
 def runtime_input(self):
  names={'PRE.json','POST.json','STOP_INTENT.json','SUBMITTED.json'}
  cert={n:Q.FACTS['event'][n]for n in names}
  d={'kind':'R44_675_INDEPENDENT_POSTCLOSE_COMPLETION','original_close_check':'UNKNOWN','original_result_absent':True,
    'resume_success_absent':True,'actuators':False,'additional_retry_authorized':False,'conclusion':Q.CONCLUSION,'original_event':dict(Q.FACTS['event'])}
  return cert,d
 def call_runtime(self,cert,d):
  raw=Q.canonical(d);cert=dict(cert,**{'POSTSTOP_COMPLETION.json':Q.pin(raw)})
  def protected(path,cap,pin=None,**kwargs):
   if path.name=='POSTSTOP_COMPLETION.json':need(pin==Q.pin(raw),'pin');return raw
   need(pin==Q.FACTS['event'][path.name],'failure pin');return b'fixed original'
  with patch('os.path.lexists',return_value=False):return self.fn(SimpleNamespace(protected=protected,parse=Q.parse),cert)
 def test_exact_alternate_member_with_unknown_close(self):
  cert,d=self.runtime_input();self.assertTrue(self.call_runtime(cert,d))
 def test_alternate_cannot_claim_historical_close_pass(self):
  cert,d=self.runtime_input();d['original_close_check']='PASS'
  with self.assertRaisesRegex(ValueError,'independent_completion_only'):self.call_runtime(cert,d)
 def test_alternate_preserves_exact_memory_failure(self):
  cert,d=self.runtime_input();d['original_event']['RESUME_FAILURE.json']=Q.pin(b'other')
  with self.assertRaisesRegex(ValueError,'exact_preserved_failures'):self.call_runtime(cert,d)
 def test_alternate_binds_original_four_pins(self):
  cert,d=self.runtime_input();cert['PRE.json']=Q.pin(b'other')
  with self.assertRaisesRegex(ValueError,'original_four_members'):self.call_runtime(cert,d)


if __name__=='__main__':unittest.main()
