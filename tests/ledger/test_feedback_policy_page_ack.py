"""The research feedback ledger reads and confirms events only by policy.

The root policy names up to 16 actors; each reads up to 4 owners, itself
among them, all with plain names. A page reads one actor's owners after a
cursor, in sequence order, and says whether more remain, where that
actor's acknowledgement stands, and that nothing is ever deleted. Only the
research actor may acknowledge: its signed envelope must be exact, fresh
within five minutes, name the exact next events of its scope after a
cursor it already reached, and keep its scope; a nonce answers once, and
the same envelope again gets the same receipt. Disposable SQLite files
and keys only; no exchange, key of record or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from executor.feedback_v1 import ACK_ACTOR, ACK_DOMAIN, MAX_PAGE, Feedback
from producer.contract_v1 import ContractError, canonical, sha256, sign

NOW = datetime(2026, 12, 1, 0, 0, 30, tzinfo=timezone.utc)
POLICY = 'feedback_root_policy'


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


class Store:
    research_result_capacity = None

    def __init__(self, path):
        self.path = path

    def connect(self, nonblocking=False):
        assert nonblocking is True
        return sqlite3.connect(str(self.path), isolation_level=None)


class Ledger(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / 'intake.sqlite')
        self.key = Ed25519PrivateKey.generate()
        with self.store.connect(True) as c:
            c.execute('CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT NOT NULL)')
            c.execute('INSERT INTO producers VALUES(?,?)', (ACK_ACTOR, self.key.public_key().public_bytes_raw().hex()))
        self.now = NOW

    def clock(self):
        return self.now

    def ledger(self, owners=None, **kwargs):
        owners = {ACK_ACTOR: [ACK_ACTOR, 'mini-01'], 'mini-01': ['mini-01']} if owners is None else owners
        return Feedback(self.store, owners, clock=self.clock, **kwargs)

    def refused(self, why, call):
        with self.assertRaises(ContractError) as caught:
            call()
        self.assertEqual(str(caught.exception), why)


class RootPolicy(Ledger):
    def test_policy_shapes_that_are_accepted(self):
        names = ['a' * 128, 'A-z_0.9', 'x', 'y']
        self.ledger({names[0]: names})
        self.ledger({'actor%d' % n: ['actor%d' % n] for n in range(16)})
        for cursor in (None, 0, 2 ** 63 - 1):
            with self.subTest(cursor=cursor):
                self.assertEqual(self.ledger(execution_after_cursor=cursor).execution_after_cursor, cursor)

    def test_the_activation_cursor_is_a_plain_non_negative_64_bit_integer(self):
        for cursor in (-1, 2 ** 63, True, 1.0, '1'):
            with self.subTest(cursor=cursor):
                self.refused('feedback_execution_activation_cursor',
                             lambda: self.ledger(execution_after_cursor=cursor))

    def test_owners_must_be_one_to_sixteen_named_actors(self):
        for owners in ({}, [(ACK_ACTOR, [ACK_ACTOR])], {'a%d' % n: ['a%d' % n] for n in range(17)}):
            with self.subTest(owners=type(owners).__name__ + str(len(owners))):
                self.refused(POLICY, lambda: self.ledger(owners))

    def test_each_actor_reads_itself_and_at_most_three_others(self):
        bad = {'long_actor': {'a' * 129: ['a' * 129]}, 'space_actor': {'a b': ['a b']},
               'slash_actor': {'a/b': ['a/b']}, 'empty_actor': {'': ['']}, 'number_actor': {1: [1]},
               'tuple_source': {'a': ('a',)}, 'text_source': {'a': 'a'}, 'without_itself': {'a': ['b']},
               'no_source': {'a': []}, 'five_sources': {'a': ['a', 'b', 'c', 'd', 'e']},
               'long_source': {'a': ['a', 'b' * 129]}, 'bad_source': {'a': ['a', 'b c']},
               'number_source': {'a': ['a', 2]}, 'repeated_source': {'a': ['a', 'a']},
               'newline_actor': {'a\n': ['a\n']}}
        for name, owners in bad.items():
            with self.subTest(name):
                self.refused(POLICY, lambda: self.ledger(owners))
        self.ledger({'a': ['b', 'c', 'd', 'a']})

    def test_a_changed_scope_after_an_acknowledgement_needs_a_migration(self):
        self.ledger()
        with self.store.connect(True) as c:
            c.execute('INSERT INTO research_feedback_ack_v1 VALUES(?,?,?,?)', (ACK_ACTOR, 0, stamp(NOW), 'f' * 64))
        self.refused('feedback_scope_change_requires_explicit_migration', self.ledger)
        self.ledger({'mini-01': ['mini-01']})


class Pages(Ledger):
    def setUp(self):
        super().setUp()
        self.feedback = self.ledger({ACK_ACTOR: [ACK_ACTOR, 'mini-01'], 'mini-01': ['mini-01'],
                                     'other': ['other']})
        self.seq = {}
        for n, owner in enumerate(['mini-01', 'other', ACK_ACTOR, 'mini-01', 'other', ACK_ACTOR]):
            self.add(owner, 'e%d' % n)

    def add(self, owner, event_id, first_seen=None, **extra):
        payload = canonical({'owner': owner, 'event': {'event_id': event_id}, 'source_ref': {'sha256': 'a' * 64},
                             **extra})
        with self.store.connect(True) as c:
            c.execute('INSERT INTO research_feedback_events_v1(owner,source,run_id,event_id,payload,first_seen_at) '
                      'VALUES(?,?,?,?,?,?)', (owner, 'native_round_v1', 'R1', event_id, payload,
                                              stamp(first_seen or NOW)))
            self.seq[event_id] = c.execute('SELECT last_insert_rowid()').fetchone()[0]

    def ids(self, page):
        return [item['payload']['event']['event_id'] for item in page['events']]

    def test_a_page_reads_only_the_actor_s_owners_in_order(self):
        page = self.feedback.page(ACK_ACTOR, 0, MAX_PAGE)
        self.assertEqual(self.ids(page), ['e0', 'e2', 'e3', 'e5'])
        self.assertEqual([item['sequence'] for item in page['events']], [1, 3, 4, 6])
        self.assertEqual({k: v for k, v in page.items() if k != 'events'}, {
            'schema_version': 1, 'producer_id': ACK_ACTOR, 'after_cursor': 0, 'next_cursor': 6, 'has_more': False,
            'ack_cursor': 0, 'ack_allowed': True, 'unacknowledged_retention_days_at_least': 7,
            'deletion_enabled': False})
        other = self.feedback.page('other', 0, 1)
        self.assertEqual((self.ids(other), other['next_cursor'], other['has_more'], other['ack_allowed']),
                         (['e1'], 2, True, False))
        self.assertEqual(self.ids(self.feedback.page('mini-01', 1, 5)), ['e3'])

    def test_a_page_starts_after_the_cursor_and_reports_more(self):
        page = self.feedback.page(ACK_ACTOR, 1, 2)
        self.assertEqual((self.ids(page), page['next_cursor'], page['has_more']), (['e2', 'e3'], 4, True))
        page = self.feedback.page(ACK_ACTOR, 4, 2)
        self.assertEqual((self.ids(page), page['next_cursor'], page['has_more']), (['e5'], 6, False))
        page = self.feedback.page(ACK_ACTOR, 6, 2)
        self.assertEqual((page['events'], page['next_cursor'], page['has_more'], page['after_cursor']),
                         ([], 6, False, 6))
        page = self.feedback.page(ACK_ACTOR, 3, 2)
        self.assertEqual((self.ids(page), page['has_more']), (['e3', 'e5'], False))

    def test_the_cursor_and_limit_are_bounded_integers(self):
        for after, limit in ((-1, 1), (2 ** 63, 1), (True, 1), (0.0, 1), (0, 0), (0, MAX_PAGE + 1),
                             (0, True), (0, 1.0), ('0', 1)):
            with self.subTest(after=after, limit=limit):
                self.refused('feedback_cursor', lambda: self.feedback.page(ACK_ACTOR, after, limit))
        self.feedback.page(ACK_ACTOR, 2 ** 63 - 1, MAX_PAGE)
        self.feedback.page(ACK_ACTOR, 0, 1)

    def test_an_unknown_actor_reads_nothing(self):
        for actor in ('nobody', None, 1):
            with self.subTest(actor=actor):
                self.refused('feedback_actor_not_authorized', lambda: self.feedback.page(actor, 0, 1))

    def test_the_page_reports_the_actor_s_own_acknowledgement(self):
        with self.store.connect(True) as c:
            c.execute('INSERT INTO research_feedback_ack_v1 VALUES(?,?,?,?)',
                      ('other', 5, stamp(NOW), self.feedback.scope_hash('other')))
        self.assertEqual(self.feedback.page('other', 0, 1)['ack_cursor'], 5)
        self.assertEqual(self.feedback.page(ACK_ACTOR, 0, 1)['ack_cursor'], 0)

    def test_events_after_the_activation_cursor_need_their_source(self):
        owners = {ACK_ACTOR: [ACK_ACTOR, 'mini-01']}
        active = Feedback(self.store, owners, clock=self.clock, execution_after_cursor=4)
        self.assertEqual(self.ids(active.page(ACK_ACTOR, 0, 3)), ['e0', 'e2', 'e3'])
        self.refused('feedback_execution_source_missing', lambda: active.page(ACK_ACTOR, 0, 4))
        self.assertEqual(self.ids(Feedback(self.store, owners, clock=self.clock).page(ACK_ACTOR, 0, 4)),
                         ['e0', 'e2', 'e3', 'e5'])

    def sized(self, owner, event_id, size):
        pad = 0
        while True:
            payload = {'owner': owner, 'event': {'event_id': event_id}, 'source_ref': {'sha256': 'a' * 64},
                       'pad': 'x' * pad}
            length = len(canonical([{'sequence': 7, 'payload': payload}]))
            if length == size:
                return pad
            pad += size - length

    def test_a_page_holds_at_most_forty_thousand_bytes(self):
        big = Feedback(self.store, {'big': ['big']}, clock=self.clock)
        self.add('big', 'fits', pad='x' * self.sized('big', 'fits', 40000))
        page = big.page('big', 0, MAX_PAGE)
        self.assertEqual((self.ids(page), page['has_more']), (['fits'], False))
        self.add('big', 'next')
        page = big.page('big', 0, MAX_PAGE)
        self.assertEqual((self.ids(page), page['next_cursor'], page['has_more']), (['fits'], 7, True))
        self.assertEqual(self.ids(big.page('big', 7, MAX_PAGE)), ['next'])
        self.add('big', 'over', pad='x' * self.sized('big', 'over', 40001))
        self.refused('feedback_page_byte_limit', lambda: big.page('big', 8, MAX_PAGE))

    def test_an_event_unacknowledged_for_six_days_is_reported(self):
        aged = Feedback(self.store, {'aged': ['aged']}, clock=self.clock)
        self.add('aged', 'old', first_seen=NOW - timedelta(days=6))
        self.add('aged', 'new', first_seen=NOW)
        with self.assertLogs('executor.feedback_v1', 'WARNING') as logs:
            aged.page('aged', 0, 1)
        self.assertEqual(len(logs.records), 1)
        self.assertIn('research_feedback_unacked_retention_warning actor=aged age_seconds=518400',
                      logs.output[0])
        with self.store.connect(True) as c:
            c.execute('UPDATE research_feedback_events_v1 SET first_seen_at=? WHERE event_id=?',
                      (stamp(NOW - timedelta(days=6) + timedelta(seconds=1)), 'old'))
        with self.assertNoLogs('executor.feedback_v1', 'WARNING'):
            aged.page('aged', 0, 1)
        with self.store.connect(True) as c:
            c.execute('UPDATE research_feedback_events_v1 SET first_seen_at=? WHERE event_id=?',
                      (stamp(NOW - timedelta(days=9)), 'old'))
            c.execute('INSERT INTO research_feedback_ack_v1 VALUES(?,?,?,?)',
                      ('aged', self.seq['old'], stamp(NOW), aged.scope_hash('aged')))
        with self.assertNoLogs('executor.feedback_v1', 'WARNING'):
            aged.page('aged', 0, 1)


class Acks(Pages):
    def envelope(self, ids, before=0, through=None, **change):
        through = self.seq[ids[-1]] if through is None else through
        value = dict(schema_version=1, domain=ACK_DOMAIN, producer_id=ACK_ACTOR, before_cursor=before,
                     through_cursor=through,
                     events=[dict(sequence=self.seq[e], event_id=e) for e in ids],
                     disposition_sha256='d' * 64, sent_at=stamp(self.now - timedelta(seconds=10)),
                     nonce='0' * 32)
        value.update(change)
        return canonical(sign(value, self.key))

    def cursor(self):
        with self.store.connect(True) as c:
            row = c.execute('SELECT cursor,scope_sha256 FROM research_feedback_ack_v1 WHERE actor=?',
                            (ACK_ACTOR,)).fetchone()
            count = c.execute('SELECT count(*) FROM research_feedback_ack_transports_v1').fetchone()[0]
        return row, count

    def test_an_exact_prefix_moves_the_cursor_and_returns_a_receipt(self):
        raw = self.envelope(['e0', 'e2'])
        receipt = self.feedback.ack(raw)
        digest = sha256(canonical({k: v for k, v in json.loads(raw).items() if k != 'signature'}))
        scope = self.feedback.scope_hash(ACK_ACTOR)
        self.assertEqual(receipt, {'schema_version': 1, 'domain': ACK_DOMAIN, 'producer_id': ACK_ACTOR,
                                   'receipt_id': 'feedback-ack-' + digest, 'ack_cursor': 3, 'through_cursor': 3,
                                   'received_at': stamp(NOW), 'live': False, 'scope_sha256': scope})
        self.assertEqual(self.cursor(), ((3, scope), 1))
        self.assertEqual(self.feedback.page(ACK_ACTOR, 0, 1)['ack_cursor'], 3)
        receipt = self.feedback.ack(self.envelope(['e3'], before=3, nonce='1' * 32))
        self.assertEqual((receipt['ack_cursor'], receipt['through_cursor']), (4, 4))
        self.assertEqual(self.cursor(), ((4, scope), 2))

    def test_an_older_prefix_never_moves_the_cursor_back(self):
        self.feedback.ack(self.envelope(['e0', 'e2', 'e3']))
        receipt = self.feedback.ack(self.envelope(['e0'], nonce='1' * 32))
        self.assertEqual((receipt['ack_cursor'], receipt['through_cursor']), (4, 1))
        self.assertEqual(self.cursor()[0][0], 4)

    def test_a_cursor_past_the_acknowledgement_is_out_of_order(self):
        self.feedback.ack(self.envelope(['e0']))
        self.refused('feedback_ack_out_of_order',
                     lambda: self.feedback.ack(self.envelope(['e5'], before=4, nonce='1' * 32)))
        self.assertEqual(self.cursor(), ((1, self.feedback.scope_hash(ACK_ACTOR)), 1))

    def test_the_same_nonce_answers_once(self):
        raw = self.envelope(['e0'])
        first = self.feedback.ack(raw)
        self.now = NOW + timedelta(hours=1)
        self.assertEqual(self.feedback.ack(raw), first)
        self.refused('feedback_ack_nonce_replay', lambda: self.feedback.ack(self.envelope(['e0', 'e2'])))
        self.assertEqual(self.cursor()[1], 1)

    def test_the_events_must_be_the_exact_next_ones(self):
        cases = dict(skipped=self.envelope(['e2']), other_owner=self.envelope(['e0'], events=[
                         dict(sequence=1, event_id='e0'), dict(sequence=2, event_id='e1')], through=2),
                     wrong_id=self.envelope(['e0'], events=[dict(sequence=1, event_id='e9')]),
                     wrong_through=self.envelope(['e0', 'e2'], through=4),
                     reordered=self.envelope(['e0', 'e2'], events=[dict(sequence=3, event_id='e2'),
                                                                   dict(sequence=1, event_id='e0')]),
                     beyond=self.envelope(['e5'], before=6, through=7))
        for name, raw in cases.items():
            with self.subTest(name):
                self.refused('feedback_ack_not_exact_prefix', lambda: self.feedback.ack(raw))
        self.assertEqual(self.cursor(), (None, 0))

    def test_the_envelope_is_fresh_within_five_minutes(self):
        for at in (NOW + timedelta(seconds=1), NOW - timedelta(seconds=301)):
            with self.subTest(at=at):
                self.refused('feedback_ack_time_window',
                             lambda: self.feedback.ack(self.envelope(['e0'], sent_at=stamp(at))))
        self.feedback.ack(self.envelope(['e0'], sent_at=stamp(NOW - timedelta(seconds=300))))
        self.feedback.ack(self.envelope(['e0', 'e2'], sent_at=stamp(NOW), nonce='1' * 32))

    def test_the_envelope_shape_is_exact(self):
        good = json.loads(self.envelope(['e0']))
        extra = dict(good, extra=1)
        missing = {k: v for k, v in good.items() if k != 'nonce'}
        spaced = json.dumps(good).encode()
        for name, raw in (('extra', canonical(extra)), ('missing', canonical(missing)), ('spaced', spaced),
                          ('schema', self.envelope(['e0'], schema_version=2)),
                          ('schema_bool', self.envelope(['e0'], schema_version=True)),
                          ('domain', self.envelope(['e0'], domain='qf.other')),
                          ('list', canonical([good]))):
            with self.subTest(name):
                self.refused('feedback_ack_schema', lambda: self.feedback.ack(raw))

    def test_only_the_research_actor_acknowledges(self):
        self.refused('feedback_ack_legacy_actor_readonly',
                     lambda: self.feedback.ack(self.envelope(['e1'], producer_id='other')))
        self.refused('feedback_actor_not_authorized',
                     lambda: self.feedback.ack(self.envelope(['e1'], producer_id='nobody')))

    def test_nonce_and_disposition_are_lowercase_hex(self):
        for change in (dict(nonce='0' * 31), dict(nonce='A' * 32), dict(nonce='0' * 33), dict(nonce=0),
                       dict(disposition_sha256='D' * 64), dict(disposition_sha256='d' * 63),
                       dict(disposition_sha256=5)):
            with self.subTest(change=change):
                self.refused('feedback_ack_identity', lambda: self.feedback.ack(self.envelope(['e0'], **change)))

    def test_cursors_and_event_count_are_bounded(self):
        for change in (dict(before=-1), dict(before=1, through=1), dict(before=2, through=1),
                       dict(through=True), dict(before=False), dict(events=[]),
                       dict(events=[dict(sequence=1, event_id='e0')] * (MAX_PAGE + 1)),
                       dict(events={'sequence': 1})):
            with self.subTest(change=change):
                before = change.pop('before', 0)
                self.refused('feedback_ack_cursor', lambda: self.feedback.ack(self.envelope(['e0'], before=before,
                                                                                              **change)))

    def test_a_full_page_of_events_is_acknowledged_at_once(self):
        ids = ['e0', 'e2', 'e3', 'e5']
        for n in range(MAX_PAGE - 4):
            self.add(ACK_ACTOR, 'f%d' % n)
            ids.append('f%d' % n)
        receipt = self.feedback.ack(self.envelope(ids))
        self.assertEqual(receipt['ack_cursor'], self.seq[ids[-1]])
        self.add(ACK_ACTOR, 'g')
        self.refused('feedback_ack_cursor',
                     lambda: self.feedback.ack(self.envelope(ids + ['g'], nonce='1' * 32)))

    def test_acknowledgement_transports_are_capped(self):
        with self.store.connect(True) as c:
            c.executemany('INSERT INTO research_feedback_ack_transports_v1 VALUES(?,?,?,?,?,?)',
                          [('old', '%032x' % n, 'd', b'e', b'r', stamp(NOW)) for n in range(8191)])
        self.feedback.ack(self.envelope(['e0']))
        self.refused('feedback_ack_capacity_reached',
                     lambda: self.feedback.ack(self.envelope(['e2'], before=1, nonce='1' * 32)))
        self.assertEqual(self.cursor(), ((1, self.feedback.scope_hash(ACK_ACTOR)), 8192))

    def test_a_changed_scope_stops_acknowledgement(self):
        self.feedback.ack(self.envelope(['e0']))
        with self.store.connect(True) as c:
            c.execute('UPDATE research_feedback_ack_v1 SET scope_sha256=?', ('f' * 64,))
        self.refused('feedback_scope_change_requires_explicit_migration',
                     lambda: self.feedback.ack(self.envelope(['e2'], before=1, nonce='1' * 32)))

    def test_a_bad_signature_is_refused_before_anything_is_stored(self):
        good = json.loads(self.envelope(['e0']))
        forged = canonical(dict(good, signature='0' * 128))
        with self.assertRaises(ContractError):
            self.feedback.ack(forged)
        other = Ed25519PrivateKey.generate()
        value = {k: v for k, v in good.items() if k != 'signature'}
        with self.assertRaises(ContractError):
            self.feedback.ack(canonical(sign(value, other)))
        self.assertEqual(self.cursor(), (None, 0))


if __name__ == '__main__':
    unittest.main()
