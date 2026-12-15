"""Feedback reads and ACKs stay inside their policy, cursor and size bounds.

Feedback refuses an owner policy that is not a small map of named actors who
each read at most four distinct sources including their own, and an
activation cursor that is not a 63-bit count.  A page needs a 63-bit cursor
and a limit from 1 to 128, stops before 40000 canonical bytes and refuses a
first event that alone is larger.  Only the ACK actor may ACK; a nonce is
used once, and an ACK may not start past the stored cursor nor move it back.
An ACK is the exact canonical signed envelope with a lower-case nonce and
disposition, a rising cursor pair, 1 to 128 events, a send time from now to
five minutes back, and events that are the exact next page; at most 8192 ACKs
are kept.  A result receipt is read only for an owner in the reader's scope
and a lower-case SHA-256.  Synthetic signed fixtures only; no key, network or order.
"""
from datetime import timedelta
import json
from pathlib import Path
import sys

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r55_feedback_delivery as base  # noqa: E402
from executor.feedback_v1 import ACK_ACTOR, MAX_PAGE, Feedback  # noqa: E402
from producer.contract_v1 import ContractError, canonical, sha256, sign  # noqa: E402

NEW, OLD, OTHER = base.NEW, base.OLD, base.OTHER


class FeedbackBounds(base.Delivery):
    locals().update({n: None for n in dir(base.Delivery) if n.startswith('test')})

    def refused(self, reason, call, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), reason)

    def open(self, policy, **kwargs):
        return Feedback(self.store, policy, clock=lambda: self.now, **kwargs)

    def test_ack_actor_is_the_reader_this_fixture_uses(self):
        self.assertEqual(ACK_ACTOR, NEW)
        self.assertEqual(MAX_PAGE, 128)

    def test_owner_policy_is_a_small_map_of_named_actors(self):
        name = 'a' * 128
        accepted = {
            'sixteen actors': {f'x{n}': [f'x{n}'] for n in range(16)},
            'four sources': {NEW: [NEW, OLD, 'b', 'c'], OTHER: [OTHER]},
            '128 character names': {NEW: [NEW], name: [name, 'a' * 127 + '.']},
        }
        for case, policy in accepted.items():
            with self.subTest(case):
                self.assertIs(type(self.open(policy)), Feedback)
        refused = {
            'empty': {},
            'list not map': [[NEW, [NEW]]],
            'seventeen actors': {f'x{n}': [f'x{n}'] for n in range(17)},
            'actor not text': {1: [1]},
            'actor with a slash': {'a/b': ['a/b']},
            'actor of 129 characters': {'a' * 129: ['a' * 129]},
            'empty actor': {'': ['']},
            'own source missing': {NEW: [OLD]},
            'no sources': {NEW: []},
            'five sources': {NEW: [NEW, OLD, 'b', 'c', 'd']},
            'repeated source': {NEW: [NEW, OLD, OLD]},
            'source not text': {NEW: [NEW, 7]},
            'source with a space': {NEW: [NEW, 'a b']},
            'source of 129 characters': {NEW: [NEW, 'a' * 129]},
            'sources as tuple': {NEW: (NEW,)},
        }
        for case, policy in refused.items():
            with self.subTest(case):
                self.refused('feedback_root_policy', self.open, policy)

    def test_activation_cursor_is_none_or_a_63_bit_count(self):
        for value in (None, 0, 2 ** 63 - 1):
            with self.subTest(value=value):
                self.assertEqual(self.open(self.policy, execution_after_cursor=value).execution_after_cursor, value)
        for value in (-1, 2 ** 63, True, '1', 1.0):
            with self.subTest(value=value):
                self.refused('feedback_execution_activation_cursor', self.open, self.policy,
                             execution_after_cursor=value)

    def test_page_cursor_and_limit_bounds(self):
        self.service.publish(*base.native_execution())
        self.assertEqual(len(self.service.page(NEW, 0, 1)['events']), 1)
        self.assertEqual(self.service.page(NEW, 0, 128)['next_cursor'], 1)
        self.assertEqual(self.service.page(NEW, 2 ** 63 - 1, 1)['events'], [])
        for after, limit in ((-1, 1), (2 ** 63, 1), (True, 1), ('0', 1), (0, 0), (0, 129), (0, True), (0, 1.0)):
            with self.subTest(after=after, limit=limit):
                self.refused('feedback_cursor', self.service.page, NEW, after, limit)
        for actor in ('nobody', OLD, None):
            with self.subTest(actor=actor):
                self.refused('feedback_actor_not_authorized', self.service.page, actor, 0, 1)

    def put_event(self, owner, pad):
        # Rows written straight to the ledger: only their size matters here.
        payload = canonical({'event': {'event_id': 'e'}, 'pad': 'x' * pad})
        with self.store.connect() as c:
            count = c.execute('SELECT count(*) FROM research_feedback_events_v1').fetchone()[0]
            c.execute('INSERT INTO research_feedback_events_v1(owner,source,run_id,event_id,payload,first_seen_at) '
                      'VALUES(?,?,?,?,?,?)', (owner, 'native_round_v1', 'r', f'e{count}', payload,
                                              self.now.isoformat().replace('+00:00', 'Z')))
            return c.execute('SELECT max(seq) FROM research_feedback_events_v1').fetchone()[0]

    def page_bytes(self, seq, pad):
        item = {'sequence': seq, 'payload': {'event': {'event_id': 'e'}, 'pad': 'x' * pad}}
        return len(canonical([item]))

    def test_one_event_of_40000_bytes_is_a_page_and_one_byte_more_is_refused(self):
        seq = self.put_event(NEW, 0)
        pad = 40000 - self.page_bytes(seq, 0)
        with self.store.connect() as c:
            c.execute('UPDATE research_feedback_events_v1 SET payload=? WHERE seq=?',
                      (canonical({'event': {'event_id': 'e'}, 'pad': 'x' * pad}), seq))
        self.assertEqual(self.page_bytes(seq, pad), 40000)
        page = self.service.page(NEW, 0, 64)
        self.assertEqual([e['sequence'] for e in page['events']], [seq])
        self.assertEqual(len(canonical(page['events'])), 40000)
        with self.store.connect() as c:
            c.execute('UPDATE research_feedback_events_v1 SET payload=? WHERE seq=?',
                      (canonical({'event': {'event_id': 'e'}, 'pad': 'x' * (pad + 1)}), seq))
        self.refused('feedback_page_byte_limit', self.service.page, NEW, 0, 64)

    def test_page_stops_before_the_event_that_passes_40000_bytes(self):
        first = self.put_event(NEW, 25000)
        second = self.put_event(NEW, 25000)
        page = self.service.page(NEW, 0, 64)
        self.assertEqual([e['sequence'] for e in page['events']], [first])
        self.assertEqual((page['next_cursor'], page['has_more']), (first, True))
        rest = self.service.page(NEW, first, 64)
        self.assertEqual([e['sequence'] for e in rest['events']], [second])
        self.assertIs(rest['has_more'], False)
        other = self.put_event(OTHER, 0)
        self.assertEqual(self.service.page(NEW, second, 64)['events'], [])
        self.assertEqual([e['sequence'] for e in self.service.page(OTHER, 0, 64)['events']], [other])

    def test_only_the_ack_actor_may_ack(self):
        self.service.publish(*base.native_execution(owner=OTHER))
        page = self.service.page(OTHER, 0, 64)
        self.assertEqual(len(page['events']), 1)
        self.assertIs(page['ack_allowed'], False)
        self.refused('feedback_ack_legacy_actor_readonly', self.service.ack, self.ack(page, actor=OTHER))
        self.refused('feedback_actor_not_authorized', self.service.ack, self.ack(page, actor=OLD))
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM research_feedback_ack_transports_v1').fetchone()[0], 0)

    def test_a_nonce_is_used_once(self):
        self.service.publish(*base.native_execution())
        page = self.service.page(NEW, 0, 64)
        wire = self.ack(page)
        receipt = self.service.ack(wire)
        self.assertEqual(self.service.ack(wire), receipt)
        self.refused('feedback_ack_nonce_replay', self.service.ack, self.ack(page, disposition_sha256='e' * 64))
        other = self.service.ack(self.ack(page, nonce='b' * 32, disposition_sha256='e' * 64))
        self.assertNotEqual(other['receipt_id'], receipt['receipt_id'])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM research_feedback_ack_transports_v1').fetchone()[0], 2)

    def test_ack_may_not_start_past_the_stored_cursor_nor_move_it_back(self):
        for n in '12':
            self.service.publish(*base.native_execution(owner=NEW, rid='dry-' + n * 32))
        first, second = self.service.page(NEW, 0, 1), self.service.page(NEW, 1, 1)
        self.assertEqual((first['next_cursor'], second['next_cursor']), (1, 2))
        self.refused('feedback_ack_out_of_order', self.service.ack, self.ack(second, nonce='b' * 32))
        self.assertEqual(self.service.ack(self.ack(first))['ack_cursor'], 1)
        self.assertEqual(self.service.ack(self.ack(second, nonce='b' * 32))['ack_cursor'], 2)
        again = self.service.ack(self.ack(first, nonce='c' * 32))
        self.assertEqual((again['ack_cursor'], again['through_cursor']), (2, 1))
        self.assertEqual(self.service.page(NEW, 0, 64)['ack_cursor'], 2)

    def test_result_receipt_needs_an_owner_in_scope_and_a_lower_case_digest(self):
        digest = 'a' * 64
        self.assertIsNone(self.service.receipt(NEW, NEW, digest))
        self.assertIsNone(self.service.receipt(NEW, OLD, digest))
        for actor, owner, value in ((NEW, OTHER, digest), (OTHER, NEW, digest), (NEW, NEW, 'A' * 64),
                                    (NEW, NEW, 'a' * 63), (NEW, NEW, 'a' * 65), (NEW, NEW, None)):
            with self.subTest(actor=actor, owner=owner, value=value):
                self.refused('feedback_receipt_scope', self.service.receipt, actor, owner, value)
        self.refused('feedback_actor_not_authorized', self.service.receipt, 'nobody', NEW, digest)

    def published(self, count=1):
        for n in range(1, count + 1):
            self.service.publish(*base.native_execution(owner=NEW, rid='dry-' + str(n) * 32))
        return self.service.page(NEW, 0, 64)

    def test_ack_envelope_is_the_exact_canonical_schema(self):
        page = self.published()
        value = json.loads(self.ack(page))
        unsigned = {k: v for k, v in value.items() if k != 'signature'}
        cases = {
            'extra field': dict(unsigned, extra=1),
            'schema as text': dict(unsigned, schema_version='1'),
            'schema as true': dict(unsigned, schema_version=True),
            'schema two': dict(unsigned, schema_version=2),
            'other domain': dict(unsigned, domain='qf.research.read.v1'),
        }
        missing = dict(unsigned)
        del missing['disposition_sha256']
        cases['missing field'] = missing
        for case, body in cases.items():
            with self.subTest(case):
                self.refused('feedback_ack_schema', self.service.ack, canonical(sign(body, self.keys[NEW])))
        wire = self.ack(page)
        with self.subTest('spaced bytes'):
            self.refused('feedback_ack_schema', self.service.ack, wire.replace(b',', b', ', 1))
        with self.subTest('list'):
            self.refused('feedback_ack_schema', self.service.ack, b'[]')
        receipt = self.service.ack(wire)
        self.assertEqual(receipt['receipt_id'], 'feedback-ack-' + sha256(canonical(unsigned)))

    def test_ack_nonce_and_disposition_are_lower_case_hex(self):
        page = self.published()
        cases = {'upper nonce': dict(nonce='A' * 32), 'short nonce': dict(nonce='a' * 31),
                 'long nonce': dict(nonce='a' * 33), 'number nonce': dict(nonce=7),
                 'upper disposition': dict(disposition_sha256='D' * 64),
                 'short disposition': dict(disposition_sha256='d' * 63),
                 'number disposition': dict(disposition_sha256=7)}
        for case, change in cases.items():
            with self.subTest(case):
                self.refused('feedback_ack_identity', self.service.ack, self.ack(page, **change))

    def test_ack_cursor_pair_and_event_count(self):
        page = self.published()
        event = page['events'][0]
        item = {'sequence': event['sequence'], 'event_id': event['payload']['event']['event_id']}
        cases = {'negative start': dict(before_cursor=-1), 'empty range': dict(through_cursor=0),
                 'start as true': dict(before_cursor=False, through_cursor=True),
                 'end as text': dict(through_cursor='1'),
                 'no events': dict(events=[]), '129 events': dict(events=[item] * 129),
                 'events as map': dict(events={'0': item})}
        for case, change in cases.items():
            with self.subTest(case):
                self.refused('feedback_ack_cursor', self.service.ack, self.ack(page, **change))
        with self.subTest('128 events pass the count'):
            self.refused('feedback_ack_not_exact_prefix', self.service.ack, self.ack(page, events=[item] * 128))
        self.assertEqual(self.service.ack(self.ack(page))['ack_cursor'], 1)

    def test_ack_events_must_be_the_exact_next_page(self):
        page = self.published(2)
        first, second = page['events']
        ids = [{'sequence': e['sequence'], 'event_id': e['payload']['event']['event_id']} for e in page['events']]
        cases = {'second only': dict(events=ids[1:], through_cursor=2),
                 'right events, short end': dict(through_cursor=1),
                 'first only, long end': dict(events=ids[:1]),
                 'other id': dict(events=[dict(ids[0], event_id='x'), ids[1]])}
        for case, change in cases.items():
            with self.subTest(case):
                self.refused('feedback_ack_not_exact_prefix', self.service.ack, self.ack(page, **change))
        self.assertEqual(self.service.ack(self.ack(page))['ack_cursor'], second['sequence'])
        self.assertEqual(first['sequence'], 1)

    def test_ack_send_time_is_from_now_to_five_minutes_back(self):
        page = self.published()
        sent = self.now.isoformat().replace('+00:00', 'Z')
        start = self.now
        for nonce, seconds in (('a', 301), ('b', -1)):
            with self.subTest(seconds=seconds):
                self.now = start + timedelta(seconds=seconds)
                self.refused('feedback_ack_time_window', self.service.ack,
                             self.ack(page, nonce=nonce * 32, sent_at=sent))
        self.now = start + timedelta(seconds=300)
        self.assertEqual(self.service.ack(self.ack(page, nonce='c' * 32, sent_at=sent))['ack_cursor'], 1)

    def test_at_most_8192_acks_are_kept(self):
        page = self.published()
        at = self.now.isoformat().replace('+00:00', 'Z')
        with self.store.connect() as c:
            c.executemany('INSERT INTO research_feedback_ack_transports_v1 VALUES(?,?,?,?,?,?)',
                          [('filler', f'{n:032x}', 'f' * 64, b'{}', b'{}', at) for n in range(8191)])
        self.assertEqual(self.service.ack(self.ack(page))['ack_cursor'], 1)
        self.refused('feedback_ack_capacity_reached', self.service.ack, self.ack(page, nonce='b' * 32))
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM research_feedback_ack_transports_v1').fetchone()[0], 8192)

    def test_execution_projection_starts_after_the_activation_cursor(self):
        self.published(2)
        upgraded = self.open(self.policy, execution_after_cursor=1)
        events = upgraded.page(NEW, 0, 64)['events']
        self.assertEqual([('round_execution' in e['payload']) for e in events], [False, True])

    def test_page_warns_once_the_oldest_unacked_event_is_six_days_old(self):
        self.published()
        start = self.now
        self.now = start + timedelta(days=6, seconds=-1)
        with self.assertNoLogs('executor.feedback_v1', level='WARNING'):
            self.service.page(NEW, 0, 64)
        self.now = start + timedelta(days=6)
        with self.assertLogs('executor.feedback_v1', level='WARNING') as logs:
            self.service.page(NEW, 0, 64)
        self.assertEqual(len(logs.output), 1)
        self.assertIn('research_feedback_unacked_retention_warning actor=research-01 age_seconds=518400',
                      logs.output[0])


if __name__ == '__main__':
    import unittest
    unittest.main()
