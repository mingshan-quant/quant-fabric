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


if __name__=='__main__':unittest.main()
