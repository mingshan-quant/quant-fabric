import copy
import json
import random
import sqlite3
import tempfile
import unittest
import types
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import operating_report as report
import reporting_snapshot as source
import reporting_dimensions as dims

END = source.stamp('2026-09-12T22:00:00Z')


def event(key='a', offset=-3600, net='1.00', trades=1, receipt=None, **kw):
    at = END+timedelta(seconds=offset)
    row = {'event_id': key, 'identity': {'task_id': key, 'claim_id': 'c'+key, 'run_id': key},
        'kind': 'research_run', 'event_time': source.iso(at), 'received_at': source.iso(receipt or at),
        'committed_at': source.iso(receipt or at), 'commit_seq': 1, 'payload_sha256': 'a'*64,
        'scope': {'research_program': 'synthetic', 'worker': '113', 'engine': 'fixture'},
        'sample_period': 'synthetic-not-economic', 'economic_level': 'DEVELOPMENT_ONLY',
        'economic': {'status': 'VALID', 'net_usdt': net, 'stress_net_usdt': net,
                     'cashflow_sha256': 'b'*64, 'trades': trades}}
    row.update(kw)
    return row


def fixture(events=None, lifecycle=None):
    return {'report_id': source.report_id(END), 'window': source.window_for(END),
        'source_observed_at': source.iso(END+timedelta(hours=5)), 'source_identity': 'f'*64,
        'source_watermarks': {'canonical': {'status': 'READ', 'first_commit_at': source.iso(END-timedelta(days=90)),
            'authorized_task_ids': ['a']}}, 'events': events or [], 'gaps': [], 'coverage_complete': True,
        'coverage_scope': 'SYNTHETIC_EXPOSED_DEVELOPMENT',
        'identities': {'root': {'version': 'fixture'}},
        'current_state': {'observed_at': source.iso(END), 'active_tasks': [], 'programs': [], 'programs_source_at': 'UNKNOWN'},
        'operating_input': {'schema': 'operating_dimensions_input_v1', 'lifecycle': lifecycle or [],
                            'all_event_gaps': [], 'sources': {}, 'auxiliary': {}}}


def row(tid, status, at, commit, **kw):
    r = {'task_id': tid, 'task_type': 'freqtrade_min_backtest', 'status': status,
         'timestamp': source.iso(at), 'committed_at': source.iso(at), 'commit_seq': commit,
         'claim_id': None, 'claimed_at': None, 'payload_sha256': 'c'*64}
    r.update(kw)
    return r


class DimensionTests(unittest.TestCase):
    def project(self, data, cutoff=END):
        return report.project_report(data, as_of=cutoff, generated_at=source.stamp(data['source_observed_at']))

    def current(self, data, cutoff=END):
        return self.project(data, cutoff)['seven_dimensions']['retrospective']['1d']['metrics']

    def test_exactly_seven_not_seven_physical_ledgers(self):
        value = self.project(fixture())['seven_dimensions']
        self.assertEqual([d['name'] for d in value['dimensions']], list(dims.NAMES))
        self.assertIsNone(value['score'])

    def test_positive_negative_zero_indeterminate_separate(self):
        bad = event('bad', net='NaN')
        data = fixture([event('pos'), event('neg', net='-1'), event('zero', trades=0, net='0'), bad,
                        event('eng', kind='engineering_failure', economic_level='UNKNOWN')])
        m = self.current(data)
        self.assertEqual([m[n]['value'] for n in ('development_positive','development_negative','development_zero_trade','development_indeterminate','engineering_failures')], [1,1,1,1,1])

    def test_does_not_aggregate_independent_trials_into_portfolio_profit(self):
        p = self.project(fixture([event('a',net='10'),event('b',net='-5')]))
        self.assertEqual(len(p['seven_dimensions']['development_results']),2)
        self.assertNotIn('development_net_sum', p['seven_dimensions'])
        self.assertIsNone(self.current(fixture())['live_profit_usdt']['value'])

    def test_no_denominator_not_100_percent(self):
        m = self.current(fixture())
        self.assertIsNone(m['admission_to_evaluable']['value'])
        self.assertEqual(m['admission_to_evaluable']['denominator'],0)
        self.assertIsNone(m['autonomous_continuation_rate']['denominator'])

    def test_cohort_ratio_does_not_mix_old_admissions_new_results(self):
        old = row('a','pending',END-timedelta(days=2),1)
        new = row('b','pending',END-timedelta(hours=3),2)
        m = self.current(fixture([event('a')], [old,new]))
        self.assertEqual(m['development_evaluable']['value'],1)
        self.assertEqual(m['admission_to_evaluable']['numerator'],0)
        self.assertEqual(m['admission_to_evaluable']['denominator'],1)

    def test_claim_is_not_actual_execution(self):
        at = END-timedelta(hours=2)
        rows = [row('a','pending',at-timedelta(seconds=30),1),
                row('a','claimed',at,2,claim_id='c',claimed_at=source.iso(at))]
        m = self.current(fixture([],rows))
        self.assertEqual(m['claimed_attempts']['value'],1)
        self.assertEqual(m['actual_economic_terminations']['value'],0)
        self.assertEqual(m['admission_to_claim_mean_seconds']['value'],30)

    def test_exact_six_boundary_and_timezone(self):
        values = [event('before', offset=-86401),event('start',offset=-86400),event('inside',offset=-1),event('end',offset=0)]
        values[1]['event_time'] = '2026-09-12T06:00:00+08:00'
        self.assertEqual(self.current(fixture(values))['development_evaluable']['value'],2)

    def test_late_arrival_and_late_commit_not_known_at_seal(self):
        a=event(receipt=END+timedelta(seconds=1))
        b=event('b');b['committed_at']=source.iso(END+timedelta(seconds=2))
        d=fixture([a,b])
        self.assertEqual(self.current(d)['development_evaluable']['value'],0)
        self.assertEqual(self.current(d, END+timedelta(seconds=3))['development_evaluable']['value'],2)

    def test_duplicate_and_corrected_run_one_identity(self):
        a=event(net='1');b=copy.deepcopy(a);b.update(commit_seq=2,payload_sha256='d'*64)
        b['economic']['net_usdt']='-1';b['received_at']=source.iso(END-timedelta(seconds=2))
        d=fixture([a,a,b])
        self.assertEqual(self.current(d)['development_negative']['value'],1)
        self.assertEqual(self.current(d)['development_evaluable']['value'],1)

    def test_failed_canonical_cannot_leave_success_status_or_fake_zero(self):
        d=fixture([event()]);d['source_watermarks']['canonical']['status']='UNKNOWN'
        self.assertIsNone(self.current(d)['development_evaluable']['value'])
        self.assertEqual(self.current(d)['development_evaluable']['observed'],1)

    def test_old_plan_or_missing_aux_does_not_poison_economic_totals(self):
        d=fixture([event()]);d['current_state']['programs_source_at']='2020-01-01T00:00:00Z'
        d['gaps']=[{'source':'programs','reason':'stale'}]
        self.assertEqual(self.current(d)['development_evaluable']['value'],1)

    def test_historical_gaps_not_today_but_in_seven_day_retrospect(self):
        d=fixture([event()]);d['operating_input']['all_event_gaps']=[{'received_at':source.iso(END-timedelta(days=3))}]
        seven=self.project(d)['seven_dimensions']['retrospective']
        self.assertEqual(seven['1d']['metrics']['development_evaluable']['value'],1)
        self.assertIsNone(seven['7d']['metrics']['development_evaluable']['value'])

    def test_recent_canonical_does_not_invent_thirty_day_coverage(self):
        d=fixture([event()]);d['source_watermarks']['canonical']['first_commit_at']=source.iso(END-timedelta(days=15))
        x=self.project(d)['seven_dimensions']['retrospective']
        self.assertTrue(x['7d']['coverage_complete'])
        self.assertFalse(x['30d']['coverage_complete'])
        self.assertIsNone(x['30d']['metrics']['development_evaluable']['value'])

    def test_earliest_is_not_project_inception(self):
        d=self.project(fixture([event()]))['seven_dimensions']['retrospective']['earliest_proven']
        self.assertFalse(d['coverage_complete'])
        self.assertIn('NOT_PROJECT_INCEPTION',d['coverage_note'])

    def test_earliest_includes_earlier_unresolved_identity_gaps(self):
        d=fixture([event()]);d['operating_input']['all_event_gaps']=[{'received_at':source.iso(END-timedelta(days=3))}]
        first=self.project(d)['seven_dimensions']['retrospective']['earliest_proven']
        self.assertEqual(first['event_gap_count'],1)
        self.assertFalse(first['economic_coverage_complete'])

    def test_baseline_absolute_changes_and_not_positive_only_value(self):
        p=self.project(fixture([event('current',net='-2'),event('prior',offset=-90000,net='2')]))
        metrics=p['seven_dimensions']['dimensions'][0]['metrics']
        self.assertEqual(metrics['development_evaluable']['direction'],'无可测变化')
        self.assertEqual(metrics['development_negative']['absolute_change'],'1')
        self.assertEqual(metrics['development_negative']['direction'],'不可比')

    def test_future_current_state_churn_does_not_revise_closed_facts(self):
        d=fixture([event()]);a=self.project(d)
        d['source_identity']='d'*64;d['current_state']['active_tasks']=[{'task_id':'after-seal'}]
        d['source_observed_at']=source.iso(END+timedelta(hours=6));b=self.project(d)
        self.assertEqual(report.closed_fact_identity(a),report.closed_fact_identity(b))

    def test_registry_notify_and_hash_check_not_acceptance(self):
        d=fixture();r={'event_id':'r','event_type':'DELIVERY_NOTIFICATION_ACK','recorded_at':source.iso(END-timedelta(hours=1)),
                      'canonical_accepted':False,'status':'NOTIFIED'}
        d['operating_input']['auxiliary']['acceptance_registry']=[r]
        d['operating_input']['sources']['acceptance_registry']={'status':'READ','first_recorded_at':source.iso(END-timedelta(days=90))}
        m=self.current(d)
        self.assertEqual(m['registry_recorded_acceptance']['value'],0)
        self.assertIsNone(m['acceptor_execution_count']['value'])

    def test_recorded_acceptance_clock_not_raw_acceptance_time(self):
        d=fixture();r={'event_id':'r','event_type':'CANONICAL_ACCEPTED','recorded_at':source.iso(END-timedelta(hours=1)),
          'canonical_accepted':True,'source':'signed_hub_acceptance_v3','acceptance_evidence_sha256':'f'*64,'delivery_identity':'x'}
        d['operating_input']['auxiliary']['acceptance_registry']=[r,r]
        d['operating_input']['sources']['acceptance_registry']={'status':'READ','first_recorded_at':source.iso(END-timedelta(days=90))}
        m=self.current(d)
        self.assertEqual(m['registry_recorded_acceptance']['value'],1)
        self.assertIn('NOT_ACCEPTOR_EXECUTION_TIME',m['registry_recorded_acceptance']['scope'])

    def test_capacity_outside_seal_and_no_branch_reclaim_claim(self):
        d=fixture();d['operating_input']['auxiliary']['capacity']=[{'at':(END+timedelta(hours=1)).timestamp(),'used_bytes':100,'available_bytes':200,'device':'fixture'}]
        p=self.project(d)['seven_dimensions']
        self.assertFalse(p['capacity_observation']['is_closed_window_total'])
        self.assertEqual(p['capacity_observation']['historical_ingestion_clock'],'UNKNOWN')
        self.assertIsNone(self.current(d)['branch_reclaimed_bytes']['value'])

    def test_deterministic_permutation_replay(self):
        values=[event(str(i),offset=-1000-i,net=str(i-3)) for i in range(9)]
        expected=self.current(fixture(values))
        rng=random.Random(93)
        for _ in range(50):
            rng.shuffle(values)
            self.assertEqual(self.current(fixture(values)),expected)

    def test_no_mutation(self):
        d=fixture([event()]);before=copy.deepcopy(d);self.project(d);self.assertEqual(d,before)


class AuxiliaryTests(unittest.TestCase):
    def test_bounded_invalid_source_preserves_other_source(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);p=root/'14_ledgers';p.mkdir()
            (p/'capacity_history_v1.json').write_text('{bad')
            (p/'canonical_delivery_registry.jsonl').write_text(json.dumps({'event_id':'a','recorded_at':source.iso(END)})+'\n')
            vals,refs=dims.collect_auxiliary(root,END)
            self.assertEqual(refs['capacity']['status'],'UNKNOWN')
            self.assertEqual(refs['acceptance_registry']['status'],'READ')

    def test_allowlist_no_payload_or_secret_and_no_writes(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);p=root/'14_ledgers';p.mkdir()
            (p/'capacity_history_v1.json').write_text(json.dumps({'samples':[{'at':END.timestamp(),'secret':'SYNTHETIC_ONLY'}]}))
            before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
            vals,refs=dims.collect_auxiliary(root,END)
            self.assertNotIn('SYNTHETIC_ONLY',json.dumps(vals))
            self.assertEqual(before,{str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()})

    def test_oversize_not_partial_fake_complete(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);p=root/'14_ledgers';p.mkdir()
            (p/'canonical_delivery_registry.jsonl').write_text(' '*100)
            vals,refs=dims.collect_auxiliary(root,END,max_bytes=20)
            self.assertEqual(refs['acceptance_registry']['status'],'UNKNOWN')
            self.assertEqual(vals['acceptance_registry'],[])


class PublicationTests(unittest.TestCase):
    def test_same_id_same_json_markdown_restart_late_correction_and_rollback(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);data=fixture([event()])
            first=report.generate(root,end=END,now=END,collector=lambda *a,**k:data)
            folder=report.directory(root,END)
            raw=(folder/'revisions/0001.json').read_bytes();md=(folder/'revisions/0001.md').read_bytes()
            self.assertIn('七维经营',md.decode())
            self.assertEqual(report.read_ready(folder,END)[0],first)
            restarted=report.generate(root,end=END,now=END+timedelta(minutes=5),collector=lambda *a,**k: self.fail('must not recollect'))
            self.assertEqual(restarted,first)
            data['events'].append(event('late',receipt=END+timedelta(minutes=2)))
            second=report.generate(root,end=END,now=END+timedelta(minutes=3),revise=True,collector=lambda *a,**k:data)
            self.assertEqual(second['revision'],2)
            self.assertEqual((folder/'revisions/0001.json').read_bytes(),raw)
            self.assertEqual((folder/'revisions/0001.md').read_bytes(),md)
            self.assertEqual(second['seven_dimensions']['retrospective']['1d']['metrics']['development_evaluable']['value'],2)

    def test_old_snapshot_render_remains_unchanged(self):
        p=Path(__file__).parent/'preimage/04_reports/operating_daily/qf-daily-20260913-bj0600/revisions/0001.json'
        raw=json.loads(p.read_bytes());expected=p.with_suffix('.md').read_text()
        self.assertEqual(report.render_markdown(raw),expected)

    def test_functional_rollback_legacy_collector_preserves_sealed_new_report(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);data=fixture([event()])
            current=report.generate(root,end=END,now=END,collector=lambda *a,**k:data)
            folder=report.directory(root,END);before=(folder/'current.json').read_bytes()
            legacy=types.ModuleType('preimage_reporting_snapshot')
            path=Path(__file__).parent/'preimage/10_scripts/reporting_snapshot.py'
            exec(compile(path.read_bytes(),str(path),'exec'),legacy.__dict__)
            self.assertEqual(legacy.SCHEMA,source.SCHEMA)
            # Roll back collection, retaining the versioned renderer while issued snapshots remain consumable.
            next_end=END+timedelta(days=1)
            def restored_collector(*args,**kw):
                snap=copy.deepcopy(data);snap.pop('operating_input')
                snap.update(report_id=legacy.report_id(next_end),window=legacy.window_for(next_end),source_observed_at=source.iso(next_end))
                return snap
            after=report.generate(root,end=next_end,now=next_end,collector=restored_collector)
            self.assertNotIn('seven_dimensions',after)
            self.assertEqual(report.read_ready(folder,END)[0],current)
            self.assertEqual((folder/'current.json').read_bytes(),before)
            self.assertIsNotNone(report.read_ready(report.directory(root,next_end),next_end))


class CanonicalReaderTests(unittest.TestCase):
    def database(self, root, records):
        p=root/'14_ledgers';p.mkdir()
        db=sqlite3.connect(p/'v8_canonical_core.sqlite3')
        db.executescript('CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY,commit_sha256 TEXT,created_at TEXT);'
            'CREATE TABLE kernel_meta(key TEXT,value TEXT);'
            'CREATE TABLE outbox(commit_seq INT,ordinal INT,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
        for seq,(ledger,payload) in enumerate(records,1):
            db.execute('INSERT INTO commits VALUES(?,?,?)',(seq,'a'*64,source.iso(END-timedelta(hours=1))))
            db.execute('INSERT INTO outbox VALUES(?,?,?,?,?)',(seq,0,str(p/ledger),'b'*64,json.dumps(payload)))
        db.commit();db.close()

    def task(self, status, **fields):
        return {'task_id':'diagnostic','task_type':'deepseek_harness_attestation','status':status,
                'timestamp':source.iso(END-timedelta(hours=1)),
                'params':{'parent_mission':source.MISSION,'authorization_scope':'read_only_diagnostic_no_model_no_trade'},**fields}

    def test_non_economic_history_kept_without_duplicating_latest_terminal(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);self.database(root,[('tasks.jsonl',self.task('pending')),
                ('tasks.jsonl',self.task('claimed',claim_id='c')),
                ('tasks.jsonl',self.task('completed',claim_id='c',result_id='r',completed_at=source.iso(END-timedelta(hours=1))))])
            rows,meta=source.read_canonical(root,END)
            self.assertEqual(meta['status'],'READ')
            self.assertEqual([r['status'] for r in rows],['pending','claimed','completed'])
            events,active,gaps=source.project_events(rows)
            self.assertEqual(len(events),1)

    def test_partial_query_failure_cannot_leave_read_status(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);self.database(root,[('tasks.jsonl',self.task('pending')),
                ('tasks.jsonl',self.task('claimed')),('tasks.jsonl',self.task('completed'))])
            rows,meta=source.read_canonical(root,END,row_limit=2)
            self.assertEqual(rows,[])
            self.assertEqual(meta['status'],'UNKNOWN')
            self.assertEqual(meta['error_class'],'ValueError')

    def test_timeout_explicit_code_not_subject_failure(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);self.database(root,[('tasks.jsonl',self.task('pending'))]*300)
            rows,meta=source.read_canonical(root,END,timeout_seconds=0)
            self.assertEqual(meta['status'],'UNKNOWN')
            self.assertEqual(meta['sqlite_errorname'],'SQLITE_INTERRUPT')
            self.assertNotIn('WORKER_FAILED',json.dumps(meta))


if __name__ == '__main__':
    unittest.main(verbosity=2)
