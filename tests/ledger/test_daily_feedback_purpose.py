"""Inert native-source -> signed reception -> replay/economic sample regression."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT), str(ROOT/'core/producer'), str(ROOT/'producer')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import supply_core as S
from executor.feedback_v1 import native_bytes, rounds, round_execution
from test_r55_feedback_delivery import native_execution
from test_r55_feedback_native_mini import Hub
from test_r55_frozen_feedback_decision import events, cycle, comparison
from test_r57_feedback_replay import rule


def projected(tag, daily_bound=True):
    record, snapshot, control = native_execution(owner='research-01')
    if daily_bound: record['daily_config_sha256'] = 'd'*64
    snapshot['trades'][0]['enter_tag'] = tag
    raw_tables = native_bytes({k:snapshot[k] for k in ('trades','orders')})
    snapshot['snapshot_sha256'] = control['snapshot_sha256'] = S.digest(raw_tables)
    _, rows = rounds(record, snapshot, control)
    raw = native_bytes(dict(record=record, snapshot=snapshot, control=control))
    payload = dict(event=rows[0], source_ref=dict(bytes=len(raw),sha256=S.digest(raw)),
                   original_record_sha256=S.digest(record), control_sha256=S.digest(native_bytes(control)))
    return round_execution(payload, raw)


def diagnostic(row):
    # Carry exactly the projection actually produced from the native original.
    actual = projected('qf-dp-'+'1'*24)
    if 'diagnostic_entry_id' in actual:
        row['payload']['round_execution']['diagnostic_entry_id'] = actual['diagnostic_entry_id']
    return row


class DailyCostFeedback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.key = Ed25519PrivateKey.generate()

    def test_only_daily_bound_reserved_native_tag_adds_projection(self):
        self.assertEqual(projected('qf-dp-'+'1'*24).get('diagnostic_entry_id'), 'qf-dp-'+'1'*24)
        for tag, bound in [('ordinary-signal',True), ('qf-dp-'+'1'*24,False), ('qf-dp-invalid',True)]:
            self.assertNotIn('diagnostic_entry_id', projected(tag,bound))

    def test_three_daily_costs_ack_without_replay_then_strategy_round_still_matches(self):
        rule(self.root); rows = [diagnostic(r) for r in events(3)]
        hub = Hub(self.key,rows); cycle(self.root,self.key,hub)
        before = copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        self.assertTrue(all(v['status']=='NO_ACTION_DIAGNOSTIC' for v in before['successor_followups'].values()))
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],hub.events[-1]['sequence'])
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=lambda *a:self.fail('diagnostic replay')))
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),dict(completed=0,matched=0,paused=False))
        self.assertTrue(all(r['payload']['round_execution']['fees'] for r in before['receptions'].values()))
        hub.events.append(events(4)[-1]); cycle(self.root,self.key,hub)
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'}),'PROGRESS')
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),dict(completed=1,matched=1,paused=False))
        self.assertEqual(len(F.native_followup_requests(self.root)),1)
        cycle(self.root,self.key,hub)
        now = S.load(self.root/'state/feedback_consumed.json')
        for key, value in before['successor_followups'].items(): self.assertEqual(now['successor_followups'][key],value)

    def test_diagnostic_cannot_be_the_thirtieth_comparable_economic_round(self):
        comparison(self.root); rows = events(30); diagnostic(rows[-1])
        hub = Hub(self.key,rows); cycle(self.root,self.key,hub)
        self.assertFalse(F.native_followup_requests(self.root))
        hub.events.append(events(31)[-1]); cycle(self.root,self.key,hub)
        self.assertEqual(len(F.native_followup_requests(self.root)),1)


if __name__ == '__main__': unittest.main()
