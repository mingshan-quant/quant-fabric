"""F3 only: real local CAS/receipts/locks, explicitly stubbed native proofs."""
from datetime import datetime, timezone, timedelta
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import test_control_delta as base

c = base.c
HERE = Path(__file__).resolve().parent

class F3(base.Tests):
    def setUp(self):
        super().setUp()
        self.patches[0].stop()
        self.retired = patch.object(c, 'retired_generation', return_value='STUBBED_EXACT_OLD_RETIRED')
        self.retired.start()

    def tearDown(self):
        self.retired.stop()
        super().tearDown()

    def interrupt(self):
        real = c.create
        def create(path, *args, **kwargs):
            if Path(path) == self.tx / 'forward.result.json':
                raise OSError('F3_INJECTED_RESULT_WRITE_FAILURE_AFTER_REAL_CAS')
            return real(path, *args, **kwargs)
        with patch.object(c, 'create', side_effect=create):
            with self.assertRaisesRegex(OSError, 'F3_INJECTED') as failure:
                c.phase('forward', self.l, self.tx, main_drained=True)
        self.save('forward.failure.author.json', dict(error=str(failure.exception),
                  origin='AUTHOR_INJECTION_NOT_PRODUCTION'))
        self.assertEqual(c.identity(self.l.pointer, self.l.uid)['target'], str(self.l.new))
        self.assertFalse((self.tx / 'forward.result.json').exists())

    def restore(self):
        return c.phase('forward-restore', self.l, self.tx, main_recovery=True)

    def rewrite_intent(self, mutate):
        path = self.tx / 'forward.intent.json'
        obj = json.loads(path.read_bytes()); mutate(obj)
        path.unlink(); self.save(path.name, obj)

    def test_f3_interrupted_forward_reconciles_without_success_fabrication(self):
        self.interrupt()
        sentinel = self.l.home / 'state.db-wal'
        sentinel.write_bytes(b'NEW_LEDGER_BYTES_MUST_SURVIVE')
        evidence = {p.name: p.read_bytes() for p in self.tx.iterdir()}
        before = self.before()
        r = self.restore()
        self.assertEqual(before, self.before())
        self.assertEqual(sentinel.read_bytes(), b'NEW_LEDGER_BYTES_MUST_SURVIVE')
        self.assertFalse((self.tx / 'forward.result.json').exists())
        for name, raw in evidence.items(): self.assertEqual((self.tx / name).read_bytes(), raw)
        row = r['interrupted_forward_reconciliation']
        self.assertEqual(row['observed_NEW_postimage'], before['pointer'])
        self.assertEqual(row['original_OLD_preimage']['target'], str(self.l.old))
        self.assertFalse(row['forward_success_receipt_reconstructed'])
        self.assertFalse(r['pointer_replaced']); self.assertFalse(r['DB_opened_or_rewound'])
        with patch.object(c, 'unit_command', return_value={'start_job_submitted': True}) as start:
            c.phase('start-new-after-forward-restore', self.l, self.tx)
            self.assertEqual(start.call_args.kwargs['start'], True)
            start.call_args.kwargs['before_effect']()

    def test_f3_recorded_forward_recovery_unchanged(self):
        c.phase('forward', self.l, self.tx, main_drained=True)
        raw = (self.tx / 'forward.result.json').read_bytes()
        before = self.before()
        r = self.restore()
        self.assertIsNone(r['interrupted_forward_reconciliation'])
        self.assertEqual(before, self.before())
        self.assertEqual((self.tx / 'forward.result.json').read_bytes(), raw)

    def test_f3_missing_same_tx_intent_refused(self):
        self.interrupt(); (self.tx / 'forward.intent.json').unlink()
        with self.assertRaises((FileNotFoundError, KeyError)): self.restore()

    def test_f3_wrong_target_refused(self):
        self.interrupt(); self.rewrite_intent(lambda row: row.update(target=str(self.l.old)))
        with self.assertRaisesRegex(ValueError, 'intent_lineage'): self.restore()

    def test_f3_wrong_old_preimage_refused(self):
        self.interrupt(); self.rewrite_intent(lambda row: row['before']['pointer'].update(signature=[]))
        with self.assertRaisesRegex(ValueError, 'intent_lineage'): self.restore()

    def test_f3_foreign_intent_PM_refused(self):
        self.interrupt(); self.rewrite_intent(lambda row: row['before'].update(new_PM_link={}))
        with self.assertRaisesRegex(ValueError, 'PM_lineage'): self.restore()

    def test_f3_old_generation_still_alive_refused(self):
        self.interrupt()
        with patch.object(c, 'retired_generation', side_effect=ValueError('original_PID_generation_still_live')):
            with self.assertRaisesRegex(ValueError, 'still_live'): self.restore()

    def test_f3_observed_NEW_drift_refused(self):
        self.interrupt(); real = c.retired_generation
        def retire(process):
            c.pointer_cas(self.l.pointer, c.identity(self.l.pointer, self.l.uid), self.l.new, 'drift', self.l.uid)
            return real(process)
        with patch.object(c, 'retired_generation', side_effect=retire):
            with self.assertRaisesRegex(ValueError, 'observed_NEW_changed'): self.restore()

    def test_f3_external_recovery_authorization_required(self):
        self.interrupt()
        with self.assertRaisesRegex(ValueError, 'Main_recovery_decision'):
            c.phase('forward-restore', self.l, self.tx, main_native=True)

    def test_f3_original_writer_lock_still_required(self):
        self.interrupt()
        with c.locks(self.l):
            with self.assertRaises(BlockingIOError): self.restore()

    def test_f3_expired_hold_still_refused(self):
        self.interrupt()
        with patch.object(c, 'active_owned_hold', side_effect=ValueError('owned_hold_expired')):
            with self.assertRaisesRegex(ValueError, 'owned_hold_expired'): self.restore()

if __name__ == '__main__':
    suite = unittest.TestSuite(F3(n) for n in unittest.defaultTestLoader.getTestCaseNames(F3) if n.startswith('test_f3_'))
    stream = io.StringIO()
    r = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    out = dict(utc=datetime.now(timezone.utc).isoformat(),
               jst=datetime.now(timezone(timedelta(hours=9))).isoformat(),
               tests=r.testsRun, failures=len(r.failures), errors=len(r.errors), transcript=stream.getvalue(),
               filesystem_CAS_and_writer_PM_flocks='REAL_LOCAL',
               systemd_cgroup_singleton_retirement='EXPLICIT_STUBS_NOT_LINUX_QUALIFICATION',
               production_control_executed=False, network=False, DB_opens=0)
    with (HERE / ('F3_TEST_RESULTS.json' if r.wasSuccessful() else 'F3_TEST_FAILURE.json')).open('x') as f:
        json.dump(out, f, indent=2); f.write('\n')
    print(json.dumps(out)); raise SystemExit(not r.wasSuccessful())
