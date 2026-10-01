"""One synthetic test-fixture correction; not a production normalizer or hook."""
import copy


def test_maintenance_recovery_keeps_original_execution_identity(self):
    import paired_program_runtime as runtime
    from test_paired_report import hub

    self.f.write('11_packages/local-worker-client_windows_v1_manifest.json',
        {'worker_version': 'V'+self.f.identity['version'], 'source_hash': self.f.identity['source_hash'],
         'package_hash': self.f.identity['package_hash']})
    maintenance = runtime.build_recovery(self.f.program, self.task, self.claim, self.f.root)
    maintenance.update(status='pending', timestamp=self.f.now.isoformat())
    self.f.append('tasks.jsonl', maintenance)
    mc = copy.deepcopy(maintenance)
    mc.update(status='claimed', claim_id='MAINT-CLAIM', worker_generation='MAINT-GEN')
    self.f.append('tasks.jsonl', mc)
    done = copy.deepcopy(mc)
    done['status'] = 'completed'
    self.f.append('tasks.jsonl', done)

    # Match actual W.recover: the maintenance receipt carries original output,
    # not a new execution. CLI metering remains untouched inside paired_result.
    ev = self.evidence()
    original_output = copy.deepcopy(ev['paired_result'])
    binding = hub.gate.execution_binding(self.task, self.claim)
    ev.update(schema='qf_paired_result_recovery_evidence_v1', task_id=maintenance['task_id'],
        task_type=hub.gate.RECOVERY_TYPE, original_task_id=self.task['task_id'],
        original_execution_binding=binding, execution_binding=binding,
        recovery_claim={k: mc[k] for k in ('task_id', 'claim_id', 'worker_generation')},
        engine_started=False, economic_execution_performed=False,
        metering={'scope': 'original_attempt_metering_in_paired_result', 'wall_seconds': None,
            'execution_attempts': 0, 'cpu_seconds': original_output['metering']['cpu_seconds'],
            'model_calls': 0, 'external_paid_calls': 0, 'market_source_requests': 0})
    self.assertNotIn('input_bytes', ev['metering'])
    self.assertEqual(ev['paired_result'], original_output)
    self.assertEqual(original_output['metering']['input_bytes'], len(self.f.bundle))
    self.assertEqual(ev['execution_binding'], ev['original_execution_binding'])
    self.f.receive(ev, done, mc)

    def fix_index(row):
        row['evidence_type'] = hub.gate.RECOVERY_TYPE
        ident = maintenance['params']['require_cashflow_worker_identity']
        row['producer_attestation']['runtime_identity'] = dict(ident, worker_version=ident['version'])
    self.mutate_index(fix_index)
    events, meta = self.selected()
    self.assertEqual(meta['status'], 'READ', meta)
    self.assertEqual(len(events), 1)
    self.assertEqual(events[0]['identity']['task_id'], self.task['task_id'])
    self.assertEqual(events[0]['identity']['claim_id'], self.claim['claim_id'])
    self.assertEqual(events[0]['receipt_identity']['receipt_task_id'], maintenance['task_id'])
    self.assertEqual(events[0]['receipt_identity']['receipt_claim_id'], mc['claim_id'])
    self.assertEqual(self.project(events, meta)[2]['paired_development_receipts']['value'], 1)
    self.assertFalse(events[0]['formal_acceptance'])

    # Persist changed synthetic inputs with their real hashes: rejection must
    # come from recovery semantics, not accidentally from a stale file digest.
    for family in ('claims_new_execution', 'charges_new_attempt', 'alias_binding_mismatch'):
        with self.subTest(family=family):
            bad = copy.deepcopy(ev)
            if family == 'claims_new_execution':
                bad['engine_started'] = True
            elif family == 'charges_new_attempt':
                bad['metering']['execution_attempts'] = 1
            else:
                bad['execution_binding']['claim']['claim_id'] = 'WRONG-ORIGINAL-CLAIM'
                # Break only the alias, not both shared dictionaries.
                bad['original_execution_binding'] = copy.deepcopy(binding)
            written = self.f.write('03_evidence/inbox/synthetic-result.json', bad)
            self.mutate_index(lambda row: row.update(content_sha256=written['sha256']))
            invalid, failure = self.selected()
            self.assertEqual(invalid, [])
            self.assertEqual(failure['status'], 'UNKNOWN')
            self.assertIsNone(self.project(invalid, failure)[2]['paired_development_receipts']['value'])
