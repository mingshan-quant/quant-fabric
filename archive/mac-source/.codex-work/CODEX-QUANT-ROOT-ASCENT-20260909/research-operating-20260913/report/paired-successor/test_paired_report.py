"""Synthetic roots and real Hub consumer/core, no dispatch or economic attempt."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

B = Path(__file__).resolve().parent
N = B.parents[1]
sys.path.insert(0, str(B))
import reporting_snapshot as source
import operating_report as report
import reporting_dimensions as dims

sys.path[:0] = [str(N/'hub-paired'), str(N/'report')]
import test_hub_paired as hub
import test_dimensions as previous
sys.path.insert(0, str(B))


class PairedReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='report-synthetic-only-')
        self.f = hub.Fixture(Path(self.tmp.name))
        self.f.program['parent_mission'] = source.MISSION
        self.f.refresh_program()
        self.f.db.execute('CREATE TABLE IF NOT EXISTS commits (commit_seq INTEGER, created_at TEXT)')
        self.append_original = self.f.append
        def append(ledger, payload):
            payload = dict(payload)
            payload.setdefault('timestamp', self.f.now.isoformat())
            seq = self.append_original(ledger, payload)
            if not self.f.db.execute('SELECT 1 FROM commits WHERE commit_seq=?',(seq,)).fetchone():
                self.f.db.execute('INSERT INTO commits VALUES (?,?)', (seq, self.f.now.isoformat()))
            self.f.db.commit()
            return seq
        self.f.append = append
        self.task, self.claim = self.f.history()

    def tearDown(self):
        self.f.db.close()
        self.tmp.cleanup()

    def evidence(self, success=True):
        return self.f.evidence(self.task,self.claim,status='COMPLETED' if success else 'FAILED')

    def receive(self, ev=None):
        return self.f.receive(ev or self.evidence(), self.task, self.claim)

    def selected(self):
        return source.read_paired_receipts(self.f.root, self.f.now+timedelta(seconds=5))

    def project(self, events, meta, cutoff=None):
        end = source.stamp(source.window_for(self.f.now)['end'])+timedelta(days=1)
        snapshot = previous.fixture(events)
        snapshot.update(window=source.window_for(end), report_id=source.report_id(end), source_observed_at=source.iso(end+timedelta(hours=1)))
        snapshot['operating_input']['paired_receipts'] = {'schema':'paired_report_receipts_v1','source':meta}
        value = report.project_report(snapshot, as_of=cutoff or end, generated_at=end+timedelta(hours=1))
        return snapshot, value, value['seven_dimensions']['retrospective']['1d']['metrics']

    def mutate_index(self, mutate):
        ledger = str(self.f.root/'14_ledgers/evidence_index.jsonl')
        seq, raw = self.f.db.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq LIMIT 1',(ledger,)).fetchone()
        row = json.loads(raw); mutate(row)
        self.f.db.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=?',(json.dumps(row),seq)); self.f.db.commit()

    def test_authenticated_receipt_recomputed_exactly_one_comparison(self):
        ev = self.evidence(); self.receive(ev)
        events, meta = self.selected()
        self.assertEqual(meta['status'],'READ', meta)
        self.assertEqual(len(events),1)
        cash = events[0]['paired_cashflow']
        self.assertEqual(cash['cases']['base']['arm_totals'], ev['paired_result']['result']['cases']['base']['arm_totals'])
        _, value, m = self.project(events, meta)
        self.assertEqual(m['paired_development_receipts']['value'],1)
        self.assertEqual(m['development_evaluable']['value'],0)
        self.assertIsNone(m['independent_oos_results']['value'])
        self.assertEqual(m['paired_recomputed_receipt_ratio']['denominator'],1)
        self.assertEqual(len(value['seven_dimensions']['dimensions']),7)
        rendered = report.render_markdown(value)
        self.assertEqual(rendered,report.render_markdown(json.loads(json.dumps(value,sort_keys=True))))
        self.assertIn('不拆为多条独立产证', rendered)

    def test_producer_verified_claim_without_hub_auth_is_unknown(self):
        ev = self.evidence(); ev['producer_attestation'] = {'attestation_status':'VERIFIED'}
        self.receive(ev); self.mutate_index(lambda r:r.pop('producer_attestation'))
        events, meta = self.selected()
        self.assertEqual(events,[]); self.assertEqual(meta['status'],'UNKNOWN')
        self.assertIsNone(self.project(events,meta)[2]['paired_development_receipts']['value'])

    def test_wrong_claim_generation_fails(self):
        ev = self.evidence(); ev['execution_binding']['claim']['worker_generation']='FORGED'
        self.receive(ev)
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_mutated_cashflow_with_producer_rehashed_envelope_fails(self):
        ev = self.evidence(); output = ev['paired_result']
        arm = output['result']['quality']['arms'][0]
        output['result']['cases']['base']['arm_totals'][arm]['net']['numerator']='99999'
        raw = hub.core.canonical_bytes(output['result'])
        output['result_sha256']=hub.gate.sha(raw); output['result_bytes']=len(raw)
        ev['result_sha256']=hub.gate.sha(hub.core.canonical_bytes(output))
        self.receive(ev)
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_mutated_file_hash_fails(self):
        self.receive(); (self.f.root/'03_evidence/inbox/synthetic-result.json').write_text('{}')
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_unknown_timestamp_not_synthesized_from_execution_or_mtime(self):
        self.receive(); self.mutate_index(lambda r:r.pop('timestamp',None))
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_future_received_timestamp_fails(self):
        self.receive(); self.mutate_index(lambda r:r.update(timestamp=(self.f.now+timedelta(days=1)).isoformat()))
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_duplicate_receipts_and_restart_count_once(self):
        ev = self.evidence(); self.receive(ev); self.receive(ev)
        a, ma = self.selected(); b, mb = self.selected()
        self.assertEqual(a,b); self.assertEqual(len(a),1)
        self.assertEqual(self.project(a,ma)[2]['paired_development_receipts']['value'],1)

    def test_maintenance_recovery_keeps_original_execution_identity(self):
        import paired_program_runtime as runtime
        self.f.write('11_packages/local-worker-client_windows_v1_manifest.json',
            {'worker_version':'V'+self.f.identity['version'],'source_hash':self.f.identity['source_hash'],
             'package_hash':self.f.identity['package_hash']})
        maintenance=runtime.build_recovery(self.f.program,self.task,self.claim,self.f.root)
        maintenance.update(status='pending',timestamp=self.f.now.isoformat())
        self.f.append('tasks.jsonl',maintenance)
        mc=copy.deepcopy(maintenance);mc.update(status='claimed',claim_id='MAINT-CLAIM',worker_generation='MAINT-GEN')
        self.f.append('tasks.jsonl',mc)
        done=copy.deepcopy(mc);done['status']='completed';self.f.append('tasks.jsonl',done)
        ev=self.evidence()
        ev.update(schema='qf_paired_result_recovery_evidence_v1',task_id=maintenance['task_id'],
            task_type=hub.gate.RECOVERY_TYPE,original_task_id=self.task['task_id'],
            original_execution_binding=hub.gate.execution_binding(self.task,self.claim),
            recovery_claim={k:mc[k] for k in ('task_id','claim_id','worker_generation')},economic_execution_performed=False)
        self.f.receive(ev,done,mc)
        def fix_index(row):
            row['evidence_type']=hub.gate.RECOVERY_TYPE
            ident=maintenance['params']['require_cashflow_worker_identity']
            row['producer_attestation']['runtime_identity']=dict(ident,worker_version=ident['version'])
        self.mutate_index(fix_index)
        events,meta=self.selected()
        self.assertEqual(meta['status'],'READ',meta);self.assertEqual(len(events),1)
        self.assertEqual(events[0]['identity']['task_id'],self.task['task_id'])
        self.assertEqual(events[0]['receipt_identity']['receipt_task_id'],maintenance['task_id'])
        self.assertEqual(self.project(events,meta)[2]['paired_development_receipts']['value'],1)

    def test_failure_is_not_zero_trade_economic_reject(self):
        self.receive(self.evidence(False)); events, meta = self.selected()
        self.assertEqual(meta['status'],'READ',meta)
        m = self.project(events,meta)[2]
        self.assertEqual(m['paired_failed_receipts']['value'],1)
        self.assertEqual(m['paired_development_receipts']['value'],0)
        self.assertEqual(m['development_zero_trade']['value'],0)

    def test_disabled_program_still_reports_consumed_history(self):
        self.f.refresh_program(enabled=False); self.receive()
        self.assertEqual(len(self.selected()[0]),1)

    def test_registry_mutation_and_missing_consumer_fail_unknown(self):
        self.receive(); p=self.f.root/'11_packages/research_programs/synthetic/program.json'; p.write_text('{}')
        self.assertEqual(self.selected()[1]['status'],'UNKNOWN')

    def test_scope_not_read_or_recomputed_for_other_mission(self):
        self.f.program['parent_mission']='OTHER'; self.f.refresh_program()
        with patch.object(hub.controller,'program_runtime',side_effect=AssertionError('MUST_NOT_READ')):
            events, meta = self.selected()
        self.assertEqual(meta['status'],'READ');self.assertEqual(events,[])

    def test_missing_source_is_unknown_not_zero(self):
        (self.f.root/'09_configs/research_programs_v1.json').unlink()
        events,meta=self.selected()
        self.assertIsNone(self.project(events,meta)[2]['paired_development_receipts']['value'])

    def test_missing_or_old_consumer_is_unknown(self):
        self.receive()
        with patch.object(hub.controller,'program_runtime',side_effect=AttributeError('OLD_CONSUMER')):
            events,meta=self.selected()
        self.assertEqual(events,[])
        self.assertIsNone(self.project(events,meta)[2]['paired_development_receipts']['value'])

    def test_unknown_not_recomputed_self_summary_rejected(self):
        self.receive()
        _,receipts=hub.controller.program_runtime(self.f.program,self.f.root)
        receipts['paired']['development_interpretation']['recomputed']=False
        with patch.object(hub.controller,'program_runtime',return_value=({'status':'SYNTHETIC'},receipts)):
            events,meta=self.selected()
        self.assertEqual(events,[]);self.assertEqual(meta['status'],'UNKNOWN')

    def test_deadline_failure_is_unknown_and_reader_budget_is_passed(self):
        self.receive()
        before=time.monotonic()
        with patch.object(hub.controller,'program_runtime',side_effect=TimeoutError('SYNTHETIC_BUDGET')) as consumer:
            events,meta=self.selected()
        self.assertEqual(events,[]);self.assertEqual(meta['status'],'UNKNOWN')
        self.assertGreater(consumer.call_args.kwargs['deadline_monotonic'],before)
        self.assertLessEqual(consumer.call_args.kwargs['deadline_monotonic'],before+41)

    def test_repeating_rational_is_rendered_exactly_not_zero_or_float(self):
        self.receive();events,meta=self.selected()
        cash=events[0]['paired_cashflow'];arm=cash['arms'][0]
        cash['cases']['base']['arm_totals'][arm]['net']={'numerator':'1','denominator':'3','exact_decimal':None}
        rendered=report.render_markdown(self.project(events,meta)[1])
        self.assertIn(arm+'=1/3',rendered)
        self.assertNotIn(arm+'=0.333',rendered)

    def test_rollback_to_previous_collector_preserves_new_sealed_reader(self):
        self.receive();events,meta=self.selected();snapshot,_,_=self.project(events,meta)
        end=source.stamp(snapshot['window']['end'])
        report.generate(self.f.root,end=end,now=end,collector=lambda *a,**kw:snapshot,publish_compat=False)
        folder=report.directory(self.f.root,end)
        ready=report.read_ready(folder,end)
        self.assertIsNotNone(ready)
        old_bytes=ready[1]
        restored=copy.deepcopy(snapshot)
        restored['operating_input'].pop('paired_receipts');restored['events']=[]
        next_end=end+timedelta(days=1)
        restored.update(window=source.window_for(next_end),report_id=source.report_id(next_end),source_observed_at=source.iso(next_end))
        report.generate(self.f.root,end=next_end,now=next_end,collector=lambda *a,**kw:restored,publish_compat=False)
        self.assertEqual(report.read_ready(folder,end)[1],old_bytes)
        self.assertIsNotNone(report.read_ready(report.directory(self.f.root,next_end),next_end))

    def test_same_seal_boundary_and_late_commit_not_backdated(self):
        self.receive(); events,meta=self.selected()
        self.assertEqual(len(events),1,meta)
        end=source.stamp(source.window_for(self.f.now)['end'])+timedelta(days=1)
        events[0].update(event_time=source.iso(end-timedelta(seconds=1)),received_at=source.iso(end-timedelta(seconds=1)),committed_at=source.iso(end+timedelta(seconds=1)))
        self.assertEqual(self.project(events,meta)[2]['paired_development_receipts']['value'],0)
        self.assertEqual(self.project(events,meta,end+timedelta(seconds=2))[2]['paired_development_receipts']['value'],1)

    def test_old_frozen_render_and_manifest_unchanged(self):
        previous_manifest = json.loads((B.parent/'manifest.json').read_bytes())
        for f in previous_manifest['files']:
            self.assertEqual(hashlib.sha256((B.parent/f['path']).read_bytes()).hexdigest(),f['sha256'],f['path'])
        for jp,mp in [(B.parent/'fresh-local-report.json',B.parent/'fresh-local-report.md'),
            (B.parent/'preimage/04_reports/operating_daily/qf-daily-20260913-bj0600/revisions/0001.json',B.parent/'preimage/04_reports/operating_daily/qf-daily-20260913-bj0600/revisions/0001.md')]:
            self.assertEqual(report.render_markdown(json.loads(jp.read_bytes())),mp.read_text())


if __name__ == '__main__':
    unittest.main()
