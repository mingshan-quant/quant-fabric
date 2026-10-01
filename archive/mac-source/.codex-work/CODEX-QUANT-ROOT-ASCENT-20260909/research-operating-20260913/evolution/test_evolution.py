"""Isolated dates, state and native receipts. No external sends, economic/model calls."""
import copy
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B/'preimage/10_scripts'))
import operating_report as reports
sys.path.insert(0, str(B.parent/'report'))
from reporting_dimensions import GROUPS
sys.path.insert(0, str(B/'stage/10_scripts'))
import evolution_sentinel as evo


def load_gate(root, version='stage'):
    name = 'gate_' + version
    spec = importlib.util.spec_from_file_location(name, B/version/'10_scripts/owner_attention_gate.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    with patch.dict(os.environ, {'QF_ROOT': str(root)}):
        spec.loader.exec_module(module)
    return module


class Fixtures(unittest.TestCase):
    error=evo.issue('SOURCE_MISSING','operating_daily')
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = evo.stamp('2026-09-13T01:00:00Z')
        activation=patch.object(evo,'MIGRATION_EFFECTIVE_AT','2026-09-13T06:00:00+08:00')
        activation.start();self.addCleanup(activation.stop)
        self.gate = load_gate(self.root)
        self.gate.now_iso = lambda: evo.iso(self.now)
        self.create_sources()

    def write_json(self, path, value):
        p = self.root/path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, ensure_ascii=False))
        return p

    def create_sources(self):
        for name in evo.LEDGERS:
            self.write_json('14_ledgers/'+name, {'event':name.removesuffix('.jsonl'), 'date':'2026-09-10',
                                               'generated_at':'2026-09-09T22:01:00Z', 'business_timezone':'Asia/Shanghai'})
        for name in ('daily_report.sh', 'daily_report_v6.py', 'daily_evolution_organ.py'):
            dest = self.root/'10_scripts'/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(B/'preimage/10_scripts'/name, dest)
        self.write_json('09_configs/hermes/cron/jobs.json', {'jobs':[{
            'id':evo.JOB_ID, 'name':evo.JOB_NAME, 'enabled':True, 'no_agent':True,
            'script':'evolution_sentinel.sh', 'workdir':str(self.root),
            'schedule':{'kind':'cron','expr':'0 9,21 * * *'}, 'next_run_at':'2026-09-13T21:00:00+08:00'}]})

    def publish(self, *, dimensions=True, complete=True):
        # Real installed report renderer/read_ready, not a fake hash-only substitute.
        p0 = B.parent/'report/preimage/04_reports/operating_daily/qf-daily-20260913-bj0600/revisions/0001.json'
        report = json.loads(p0.read_bytes())
        end = evo.window_end(self.now)
        folder = reports.directory(self.root, end)
        report.update(report_id=reports.report_id(end), window=reports.window_for(end),
                      as_of=reports.iso(end), generated_at=reports.iso(end+timedelta(minutes=1)),
                      source_observed_at=reports.iso(end+timedelta(minutes=1)), coverage_complete=complete)
        report['source_watermarks']['canonical']['status']='READ'  # Explicit isolated source fixture.
        report['source_watermarks']['canonical']['source_observed_at']=report['generated_at']
        report['seal'] = {'report_id':report['report_id'], 'window':report['window'], 'sealed_at':report['generated_at']}
        if dimensions:
            report['seven_dimensions'] = {'schema':evo.DIMENSION_SCHEMA,
                'dimensions':[{'name':d,'metrics':{k:{'value':None,'reason':'SYNTHETIC_EMPTY_WINDOW'} for k in group},
                    'window':report['window'],'as_of':report['as_of'],'source_identity':report['source_identity']}
                    for d,group in zip(evo.DIMENSIONS,GROUPS)], 'retrospective':{'1d':{'coverage_complete':complete,'economic_coverage_complete':complete}}}
        else:
            report.pop('seven_dimensions', None)
        self.write_json(str(folder.relative_to(self.root)/'seal.json'), report['seal'])
        self.folder, self.report = folder, report
        return self.publish_body()

    def publish_body(self):
        folder, report = self.folder, self.report
        pointer = {'report_id':report['report_id'], 'source_identity':report['source_identity']}
        for kind, raw in [('json', reports.json_bytes(report)), ('md',reports.render_markdown(report).encode())]:
            p=folder/'revisions'/('0001.'+kind);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
            pointer[kind]={'path':'revisions/0001.'+kind,'sha256':hashlib.sha256(raw).hexdigest()}
        self.write_json(str(folder.relative_to(self.root)/'current.json'),pointer)
        return pointer

    def observation(self, *issues):
        return {'schema_version':evo.SCHEMA,'observed_at':evo.iso(self.now),
                'issues':list(issues),'report_id':'qf-daily-test','automatic_action':'NEXT_EXISTING_DAILY_SEAL_AND_EVOLUTION_RECHECK',
                'consumer':{'id':evo.JOB_ID,'next_run_at':'test-only'}}

    def decide(self, payload, *, status='DELIVERED', execution='test-native-execution'):
        d={}
        with patch.object(evo,'delivery_status',return_value=status), patch.object(evo,'current_execution',return_value=execution):
            emitted=self.gate.should_deliver(evo.JOB_NAME,evo.PREFIX+json.dumps(payload),'evolution',decision=d)
        return emitted,d

    def ledger_hashes(self):
        return {n:hashlib.sha256((self.root/'14_ledgers'/n).read_bytes()).hexdigest() for n in evo.LEDGERS}


class SourceTests(Fixtures):
    def test_old_legal_seal_pending_not_migration_failure_and_no_rewrite(self):
        self.publish(dimensions=False);old=self.ledger_hashes()
        raw=(self.folder/'revisions/0001.json').read_bytes()
        o=evo.evaluate(self.root,self.now,migration_effective_at='2026-09-14T06:00:00+08:00')
        self.assertEqual(o['migration_status'],'PENDING_NEXT_NATURAL_SEAL')
        self.assertEqual(o['issues'],[])
        self.assertEqual(old,self.ledger_hashes());self.assertEqual(raw,(self.folder/'revisions/0001.json').read_bytes())

    def test_pending_does_not_suppress_real_source_failure(self):
        self.publish(dimensions=False);self.report['source_watermarks']['canonical']['status']='UNKNOWN';self.publish_body()
        o=evo.evaluate(self.root,self.now,migration_effective_at='2026-09-14T06:00:00+08:00')
        self.assertIn('REPORT_CANONICAL_SOURCE_UNAVAILABLE',[i['code'] for i in o['issues']])
        self.assertNotIn('OPERATING_DUTY_MIGRATION_INCOMPLETE',[i['code'] for i in o['issues']])

    def test_labels_alone_do_not_prove_duty_migration(self):
        self.publish();self.report['seven_dimensions']['dimensions'][0]['metrics']={'name_only':{'value':1}};self.publish_body()
        self.assertIn('OPERATING_DUTY_INVALID',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_missing_source_age_and_missing_coverage_remain_visible(self):
        self.publish();self.report['source_watermarks']['canonical'].pop('source_observed_at')
        self.report['seven_dimensions']['retrospective']['1d'].pop('coverage_complete');self.publish_body()
        codes=[i['code'] for i in evo.evaluate(self.root,self.now)['issues']]
        self.assertIn('REPORT_SOURCE_OBSERVATION_STALE_OR_UNKNOWN',codes)
        self.assertIn('REPORT_SOURCE_COVERAGE_INCOMPLETE',codes)

    def test_ledger_coverage_is_not_economic_coverage(self):
        self.publish();self.report['seven_dimensions']['retrospective']['1d']['economic_coverage_complete']=False;self.publish_body()
        self.assertIn('REPORT_ECONOMIC_SOURCE_COVERAGE_INCOMPLETE',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_existing_consumer_schedule_drift_visible_without_creating_scheduler(self):
        self.publish();p=self.root/'09_configs/hermes/cron/jobs.json';data=json.loads(p.read_bytes())
        data['jobs'][0]['schedule']['expr']='0 9 * * *';self.write_json(str(p.relative_to(self.root)),data)
        self.assertIn('EXISTING_RECHECK_CONSUMER_UNAVAILABLE',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_old_event_watermark_on_zero_event_day_is_not_source_read_failure(self):
        self.publish();self.report['source_watermarks']['canonical']['watermark']={'created_at':'2026-09-01T00:00:00Z'};self.publish_body()
        self.assertEqual(evo.evaluate(self.root,self.now)['issues'],[])

    def test_new_seal_contract_applies_without_rewriting_yesterday(self):
        self.now=evo.stamp('2026-09-13T22:01:30Z');self.publish(dimensions=False)
        o=evo.evaluate(self.root,self.now,migration_effective_at='2026-09-14T06:00:00+08:00')
        self.assertFalse(o['migration_pending'])
        self.assertIn('OPERATING_DUTY_MIGRATION_INCOMPLETE',[i['code'] for i in o['issues']])

    def test_fresh_actual_report_migrates_duties_without_touching_old_rows(self):
        self.publish();old=self.ledger_hashes()
        o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['status'],'NORMAL_INTERNAL')
        self.assertEqual(o['migration_status'],'DUTIES_REPRESENTED_BY_CURRENT_REPORT')
        self.assertEqual(old,self.ledger_hashes())
        self.assertTrue(all(x['date']=='2026-09-10' for x in o['legacy_ledgers']))

    def test_existing_report_without_seven_duties_is_not_fake_recovery(self):
        self.publish(dimensions=False)
        o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['migration_status'],'NOT_PROVEN')
        self.assertIn('OPERATING_DUTY_MIGRATION_INCOMPLETE',[i['code'] for i in o['issues']])

    def test_zero_event_day_does_not_require_fabricated_legacy_row(self):
        self.publish(); self.report['changes']=[];self.report['corrections']=[];self.publish_body()
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'NORMAL_INTERNAL')

    def test_missing_ledger_is_not_retirement_or_healthy_migration(self):
        self.publish(); (self.root/'14_ledgers'/evo.LEDGERS[0]).unlink()
        o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['legacy_ledgers'][0]['status'],'MISSING_NOT_RETIREMENT_PROOF')
        self.assertEqual(o['status'],'ERROR')

    def test_future_legacy_row_is_not_fresh(self):
        self.publish();self.write_json('14_ledgers/'+evo.LEDGERS[0],{'date':'2026-09-14'})
        self.assertEqual(evo.evaluate(self.root,self.now)['legacy_ledgers'][0]['status'],'FUTURE_DATED_ROW')

    def test_malformed_or_partial_last_row(self):
        self.publish();(self.root/'14_ledgers'/evo.LEDGERS[1]).write_text('{')
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'ERROR')

    def test_other_event_schema_is_not_falsely_dated_or_missing(self):
        self.publish();self.write_json('14_ledgers/'+evo.LEDGERS[0],{'event':'correction','timestamp':evo.iso(self.now)})
        o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['legacy_ledgers'][0]['status'],'NON_DAILY_EVENT_LAST_ROW')
        self.assertEqual(o['status'],'NORMAL_INTERNAL')

    def test_source_permission_error_separate(self):
        with patch.object(Path,'open',side_effect=PermissionError):
            self.assertEqual(evo.legacy_observation(self.root,evo.LEDGERS[0],self.now)['status'],'ACCESS_DENIED')

    def test_legacy_producer_exists_but_not_called(self):
        self.assertEqual(evo.producer_path(self.root)['status'],'PRESENT_NOT_IN_CURRENT_DAILY_PATH')

    def test_producer_missing_is_unknown_not_retired(self):
        (self.root/'10_scripts/daily_evolution_organ.py').unlink()
        self.assertEqual(evo.producer_path(self.root)['status'],'MIGRATION_PATH_UNKNOWN')

    def test_legacy_path_reactivation_invalidates_migration(self):
        p=self.root/'10_scripts/daily_report.sh';p.write_text(p.read_text()+'\npython3 "$ROOT/10_scripts/daily_evolution_organ.py"\n')
        self.assertEqual(evo.producer_path(self.root)['status'],'MIGRATION_PATH_NOT_PROVEN')

    def test_report_hash_mutation_rejected(self):
        self.publish();p=self.folder/'revisions/0001.json';p.write_bytes(p.read_bytes()+b' ')
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'ERROR')

    def test_report_path_traversal_rejected_by_current_consumer(self):
        pointer=self.publish();pointer['json']['path']='../../other.json';self.write_json(str(self.folder.relative_to(self.root)/'current.json'),pointer)
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'ERROR')

    def test_report_symlink_rejected_before_following(self):
        self.publish();p=self.folder/'revisions/0001.json';target=self.root/'outside.json';p.rename(target);p.symlink_to(target)
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'ERROR')

    def test_dimension_wrong_scope_is_not_success(self):
        self.publish();self.report['seven_dimensions']['dimensions'][0]['source_identity']='wrong';self.publish_body()
        self.assertIn('OPERATING_DUTY_INVALID',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_stale_optional_program_is_not_global_source_failure(self):
        self.publish();self.report['coverage_complete']=False;self.report['gaps']=['old optional plan'];self.publish_body()
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'NORMAL_INTERNAL')

    def test_canonical_read_failure_is_not_all_healthy(self):
        self.publish();self.report['source_watermarks']['canonical']['status']='UNKNOWN';self.publish_body()
        self.assertIn('REPORT_CANONICAL_SOURCE_UNAVAILABLE',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_future_report_timestamp_rejected(self):
        self.publish();self.report['generated_at']=evo.iso(self.now+timedelta(hours=1));self.publish_body()
        self.assertEqual(evo.evaluate(self.root,self.now)['status'],'ERROR')

    def test_coverage_unknown_is_explicit_not_all_ok(self):
        self.publish(complete=False);o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['status'],'ATTENTION')
        self.assertIn('REPORT_SOURCE_COVERAGE_INCOMPLETE',[i['code'] for i in o['issues']])

    def test_job_missing_and_disabled_remain_visible(self):
        self.publish();self.write_json('09_configs/hermes/cron/jobs.json',{'jobs':[]})
        self.assertIn('EXISTING_RECHECK_CONSUMER_UNAVAILABLE',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])

    def test_cross_0600_respects_bjt_not_os_timezone(self):
        self.now=evo.stamp('2026-09-12T21:59:59Z');self.publish()
        self.assertEqual(evo.evaluate(self.root,self.now)['report_id'],'qf-daily-20260912-bj0600')
        self.now+=timedelta(seconds=1)
        o=evo.evaluate(self.root,self.now)
        self.assertEqual(o['report_id'],'qf-daily-20260913-bj0600')
        self.assertIn('REPORT_PUBLICATION_PENDING',[i['code'] for i in o['issues']])
        self.now+=timedelta(minutes=11)
        self.assertIn('REPORT_PUBLICATION_MISSING_OR_INVALID',[i['code'] for i in evo.evaluate(self.root,self.now)['issues']])


class LifecycleTests(Fixtures):
    error=evo.issue('SOURCE_MISSING','operating_daily')

    def test_pending_seal_cannot_clear_issue_or_claim_recovery(self):
        self.decide(self.observation(self.error))
        pending={**self.observation(),'migration_pending':True}
        yes,d=self.decide(pending)
        self.assertFalse(yes);self.assertEqual(d['reason'],'migration_pending_no_recovery_claim')
        self.assertEqual(d['issues'],[self.error])
        yes,d=self.decide(self.observation())
        self.assertTrue(yes);self.assertEqual(d['reason'],'recovery_to_normal')

    def test_first_two_days_same_then_confirmed_48h_reminder(self):
        yes,d=self.decide(self.observation(self.error));self.assertTrue(yes)
        first=d['notification_id']
        self.now+=timedelta(days=1)
        self.assertFalse(self.decide(self.observation(self.error))[0])
        self.now+=timedelta(days=1)
        yes,d=self.decide(self.observation(self.error));self.assertTrue(yes)
        self.assertEqual(d['reason'],'persistent_issue_reminder');self.assertNotEqual(first,d['notification_id'])

    def test_recovery_and_recurrence(self):
        self.decide(self.observation(self.error))
        yes,d=self.decide(self.observation());self.assertTrue(yes);self.assertEqual(d['reason'],'recovery_to_normal')
        self.assertFalse(self.decide(self.observation())[0])
        yes,d=self.decide(self.observation(self.error));self.assertTrue(yes);self.assertEqual(d['reason'],'recurrence')

    def test_new_failure_and_worsening_immediate(self):
        self.decide(self.observation(evo.issue('SOURCE_WAIT','x','ATTENTION')))
        self.assertTrue(self.decide(self.observation(evo.issue('SOURCE_WAIT','x','ERROR')))[0])
        self.assertTrue(self.decide(self.observation(self.error,evo.issue('SOURCE_WAIT','x','ERROR')))[0])

    def test_unknown_delivery_no_blind_repeat_but_new_failure_visible(self):
        self.decide(self.observation(self.error),status='UNKNOWN')
        self.now+=timedelta(days=3)
        yes,d=self.decide(self.observation(self.error),status='UNKNOWN')
        self.assertFalse(yes);self.assertEqual(d['reason'],'unconfirmed_delivery_no_blind_repeat')
        self.assertTrue(self.decide(self.observation(self.error,evo.issue('NEW','other')),status='UNKNOWN')[0])

    def test_pending_failed_missing_native_records_do_not_forge_ack(self):
        for status in ('PENDING','DELIVERING','FAILED','UNKNOWN_NATIVE_STORE','UNKNOWN_NO_NATIVE_EXECUTION_BINDING'):
            with self.subTest(status=status):
                prev={'issues':[self.error],'fingerprint':evo.digest([self.error]),'last_emitted_at':evo.iso(self.now-timedelta(days=3))}
                self.assertFalse(evo.transition(prev,self.observation(self.error),self.now,status)['emit'])

    def test_date_count_order_and_time_churn_fuzz(self):
        rng=random.Random(421)
        issues=[self.error,evo.issue('MISSING','ledger2')]
        _,first=self.decide(self.observation(*issues))
        for _ in range(100):
            self.now+=timedelta(seconds=rng.randint(0,100))
            rng.shuffle(issues);p=self.observation(*issues);p.update(count=rng.randrange(9999),generated_at=evo.iso(self.now),report_id='mutated-name')
            yes,d=self.decide(p);self.assertFalse(yes);self.assertEqual(first['normalized_fingerprint'],d['normalized_fingerprint'])

    def test_restart_reads_persistent_identity(self):
        self.decide(self.observation(self.error));self.gate=load_gate(self.root);self.gate.now_iso=lambda:evo.iso(self.now)
        self.assertFalse(self.decide(self.observation(self.error))[0])

    def test_duplicate_calls_emit_once(self):
        p=self.observation(self.error)
        self.assertEqual([self.decide(p)[0] for _ in range(4)],[True,False,False,False])

    def test_duplicate_issue_items_do_not_change_fingerprint(self):
        self.decide(self.observation(self.error))
        self.assertFalse(self.decide(self.observation(self.error,self.error))[0])

    def test_old_generic_state_is_preserved_and_not_false_recovery(self):
        self.write_json('14_ledgers/owner_attention_delivery_state.json',{'observations':{evo.KEY:{'severity':'ERROR','fingerprint':'old'},'unrelated':{'value':7}}})
        self.assertFalse(self.decide(self.observation())[0])
        self.assertEqual(json.loads(self.gate.STATE.read_bytes())['observations']['unrelated'],{'value':7})

    def test_state_corruption_is_not_silent_reset(self):
        self.gate.STATE.parent.mkdir(parents=True,exist_ok=True);self.gate.STATE.write_text('{')
        with self.assertRaises(ValueError):self.decide(self.observation(self.error))
        self.assertEqual(self.gate.STATE.read_text(),'{')

    def test_partial_audit_after_intent_is_not_reemitted(self):
        p=self.observation(self.error)
        with patch.object(self.gate,'_append',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):self.decide(p)
        self.assertFalse(self.decide(p,status='UNKNOWN')[0])

    def test_stale_observation_rejected(self):
        p=self.observation(self.error);self.now+=timedelta(hours=1)
        with self.assertRaises(ValueError):self.decide(p)

    def test_issue_schema_rejected(self):
        with self.assertRaises(ValueError):self.decide(self.observation({'severity':'GOOD','subject':'x','code':'x'}))

    def test_highvalue_and_wait_unaffected(self):
        cases=[('ERROR fixture',True),('ERROR fixture',False),('',True),('ERROR fixture',True)]
        for text,want in cases:self.assertEqual(self.gate.should_deliver('unchanged',text),want)
        for text in ('ORTHOGONAL_SAMPLE_WAIT count=24','ORTHOGONAL_SAMPLE_WAIT count=25'):
            self.assertFalse(self.gate.should_deliver('wait',text))
        self.assertTrue(self.gate.should_deliver('action','OWNER_ACTION_REQUIRED fixture'))
        self.assertTrue(self.gate.should_deliver('offline','OFFLINE fixture'))
        self.assertFalse(self.gate.should_deliver('dual','WROTE /tmp/dual_machine_flow.txt lines 44','dual_machine_flow'))

    def test_native_receipt_and_tombstone_exact_binding(self):
        p=self.root/'09_configs/hermes/cron/deliveries.db'
        with closing(sqlite3.connect(p)) as c:
            c.execute('create table deliveries(execution_id text,status text)');c.execute('create table delivery_tombstones(execution_id text,terminal_status text)')
            c.execute("insert into deliveries values('one','unknown')");c.execute("insert into delivery_tombstones values('two','delivered')")
            c.commit()
        self.assertEqual(evo.delivery_status(self.root,{'native_execution_id':'one'}),'UNKNOWN')
        self.assertEqual(evo.delivery_status(self.root,{'native_execution_id':'two'}),'DELIVERED')
        self.assertNotEqual(evo.delivery_status(self.root,{'native_execution_id':'wrong'}),'DELIVERED')

    def test_native_execution_requires_pid_start_and_job_match(self):
        p=self.root/'09_configs/hermes/cron/executions.db'
        rid='a'*32
        with closing(sqlite3.connect(p)) as c:
            c.execute('create table executions(id text,job_id text,pid int,process_started_at int,started_at text,status text)')
            c.execute('insert into executions values(?,?,?,?,?,?)',(rid,evo.JOB_ID,100,999,evo.iso(self.now),'running'));c.commit()
        fields=['S','1']+['0']*17+['999']
        with patch.object(os,'getpid',return_value=100),patch.object(Path,'read_text',return_value='100 (python) '+' '.join(fields)),patch.dict(os.environ,{'_HERMES_CRON_EXTERNAL_WORKER':''}):
            self.assertEqual(evo.current_execution(self.root,self.now),rid)
            with patch.dict(os.environ,{'_HERMES_CRON_EXTERNAL_WORKER':'b'*32}):
                self.assertIsNone(evo.current_execution(self.root,self.now))
            with closing(sqlite3.connect(p)) as c:c.execute('update executions set process_started_at=998');c.commit()
            self.assertIsNone(evo.current_execution(self.root,self.now))


class IntegrationTests(Fixtures):
    def install_fixture(self):
        for p in (B/'stage').rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                target=self.root/p.relative_to(B/'stage');target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for name in ('operating_report.py','reporting_snapshot.py'):
            shutil.copyfile(B/'preimage/10_scripts'/name,self.root/'10_scripts'/name)
        py=self.root/'06_services/hermes/hermes-agent/venv/bin/python';py.parent.mkdir(parents=True,exist_ok=True);py.symlink_to(sys.executable)

    def test_wrapper_core_gate_subprocess_repeat_and_error(self):
        self.install_fixture();old=self.ledger_hashes()
        env=dict(os.environ,QF_ROOT=str(self.root));script=self.root/'09_configs/hermes/scripts/evolution_sentinel.sh'
        first=subprocess.run(['bash',str(script)],env=env,capture_output=True,text=True,timeout=10)
        second=subprocess.run(['bash',str(script)],env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(first.returncode,0,first.stderr);self.assertIn('evolution_notification_id=',first.stdout)
        self.assertEqual(second.returncode,0,second.stderr);self.assertEqual(second.stdout,'')
        self.assertEqual(old,self.ledger_hashes())
        (self.root/'14_ledgers/owner_attention_delivery_state.json').write_text('{')
        failed=subprocess.run(['bash',str(script)],env=env,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(failed.returncode,0);self.assertIn('EVOLUTION_MONITOR_FAILED',failed.stderr)

    def test_inspect_has_no_state_writes(self):
        self.install_fixture()
        p=subprocess.run([sys.executable,str(self.root/'10_scripts/evolution_sentinel.py'),'--root',str(self.root),'--inspect'],capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr);self.assertFalse(self.gate.STATE.exists());self.assertFalse(self.gate.LEDGER.exists())

    def test_concurrent_native_wrapper_deduplicates_under_existing_lock(self):
        self.install_fixture();env=dict(os.environ,QF_ROOT=str(self.root))
        script=self.root/'09_configs/hermes/scripts/evolution_sentinel.sh'
        runs=[subprocess.Popen(['bash',str(script)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(3)]
        out=[p.communicate(timeout=10) for p in runs]
        self.assertTrue(all(p.returncode==0 for p in runs),out)
        self.assertEqual(sum(bool(stdout.strip()) for stdout,_ in out),1)

    def test_rollback_original_gate_behavior_with_new_state(self):
        self.decide(self.observation(self.error))
        old=load_gate(self.root,'preimage');old.now_iso=lambda:evo.iso(self.now)
        self.assertTrue(old.should_deliver('rollback-generic','ERROR rollback'))
        self.assertFalse(old.should_deliver('rollback-generic','ERROR rollback'))
        self.assertTrue(old.should_deliver('rollback-generic',''))
        self.assertEqual(json.loads(old.STATE.read_bytes())['observations'][evo.KEY]['issues'],[self.error])

    def test_restore_original_bytes_and_run_restored_wrapper_behavior(self):
        self.install_fixture();self.decide(self.observation(self.error))
        names=('09_configs/hermes/scripts/evolution_sentinel.sh','10_scripts/owner_attention_gate.py')
        for name in names:
            source=B/'preimage'/name;target=self.root/name
            shutil.copyfile(source,target)
            self.assertEqual(source.read_bytes(),target.read_bytes())
        # The old wrapper pins /opt and a Linux Python path. Only these environment
        # bindings plus GNU date are adapted in a separate Mac isolation launcher.
        raw=(self.root/names[0]).read_text()
        raw=raw.replace('ROOT=/opt/quant-fabric','ROOT='+str(self.root))
        raw=raw.replace('PYTHON=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11','PYTHON='+sys.executable)
        launcher=self.root/'restore-isolation.sh';launcher.write_text(raw)
        binpath=self.root/'test-bin';binpath.mkdir()
        date=binpath/'date';date.write_text('#!/bin/sh\ncase "$1" in\n-d) echo 2026-09-12;;\n-Iseconds) echo 2026-09-13T09:00:00+08:00;;\n*) echo 2026-09-13;;\nesac\n');date.chmod(0o700)
        env=dict(os.environ,QF_ROOT=str(self.root),PYTHONDONTWRITEBYTECODE='1',PATH=str(binpath)+os.pathsep+os.environ['PATH'])
        def call():return subprocess.run(['bash',str(launcher)],env=env,capture_output=True,text=True,timeout=10)
        a,b=call(),call()
        self.assertEqual(a.returncode,0,a.stderr);self.assertIn('daily_evolution_organ.py',a.stdout)
        self.assertEqual(b.returncode,0,b.stderr);self.assertEqual(b.stdout,'')
        for name in evo.LEDGERS:self.write_json('14_ledgers/'+name,{'date':'2026-09-13','scope':'TEST_FIXTURE_ONLY'})
        c=call();self.assertEqual(c.returncode,0,c.stderr);self.assertEqual(c.stdout,'')
        for name in names:self.assertEqual((B/'preimage'/name).read_bytes(),(self.root/name).read_bytes())

    def test_original_date_fingerprint_regression_is_reproduced(self):
        old=load_gate(self.root,'preimage');old.now_iso=lambda:evo.iso(self.now)
        a='断链 根因: daily_evolution_organ.py 未生成 2026-09-12 / 2026-09-11 的新行'
        b='断链 根因: daily_evolution_organ.py 未生成 2026-09-13 / 2026-09-12 的新行'
        self.assertTrue(old.should_deliver(evo.JOB_NAME,a,'evolution'))
        self.assertTrue(old.should_deliver(evo.JOB_NAME,b,'evolution'))


if __name__=='__main__':
    unittest.main(verbosity=2)
