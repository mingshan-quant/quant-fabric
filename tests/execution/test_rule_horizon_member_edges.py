"""Edges of the signed-rule horizon arithmetic and its watchdog wording.

The published-file tests drive read_horizon end to end; these pin the member
window boundaries, the min/max choices and the watchdog's reason filter
directly, with no files, databases or network.
"""
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from io import StringIO
import unittest

from executor.account_gate_v1 import stamp, utc
from runtime.hub import live_rule_horizon as H

T0 = '2026-12-01T00:00:00Z'


def at(text):
    return utc(text)


def later(text, **delta):
    return stamp(utc(text) + timedelta(**delta))


def rule(package, start, end, **extra):
    return dict(package_sha256=package, source_at=start, expires_at=end, **extra)


def horizon(rules, now):
    return H._horizon({'rules': rules}, at(now))


A, B, C, D = ('a' * 64, 'b' * 64, 'c' * 64, 'd' * 64)


class MemberBindingTest(unittest.TestCase):
    def refused(self, rules, now=T0):
        with self.assertRaises(ValueError) as caught:
            horizon(rules, now)
        self.assertEqual(str(caught.exception), 'RULE_MEMBER_BINDING')

    def test_a_member_needs_a_sha256_package(self):
        for package in ('A' * 64, 'a' * 63, 'a' * 65, 'g' * 64, None, 7):
            with self.subTest(package=package):
                self.refused([rule(package, T0, later(T0, hours=3))])

    def test_a_package_may_appear_once(self):
        self.refused([rule(A, T0, later(T0, hours=3)), rule(A, T0, later(T0, hours=4))])
        self.refused([rule(A, T0, later(T0, hours=3)),
                      rule(A, T0, later(T0, hours=3), exit_only_carry=True)])

    def test_a_member_window_must_have_positive_length(self):
        self.refused([rule(A, T0, T0)])
        self.refused([rule(A, T0, later(T0, seconds=-1))])
        self.refused([rule(B, T0, later(T0, hours=3)), rule(A, T0, T0)])
        result = horizon([rule(A, T0, later(T0, microseconds=1))], T0)
        self.assertEqual(result['active_rule_count'], 1)

    def test_member_times_must_be_utc_z(self):
        with self.assertRaises(Exception):
            horizon([rule(A, '2026-12-01T00:00:00+00:00', later(T0, hours=3))], T0)


class ActiveWindowTest(unittest.TestCase):
    def test_a_member_is_active_from_its_first_instant(self):
        self.assertEqual(horizon([rule(A, T0, later(T0, hours=3))], T0)['active_rule_count'], 1)
        before = horizon([rule(A, T0, later(T0, hours=3))], later(T0, microseconds=-1))
        self.assertEqual((before['status'], before['active_rule_count'], before['future_rule_count']),
                         ('NO_ACTIVE_RULES', 0, 1))

    def test_a_member_stops_at_its_expiry_instant(self):
        end = later(T0, hours=3)
        last = horizon([rule(A, T0, end)], later(end, microseconds=-1))
        self.assertEqual((last['active_rule_count'], last['first_entry_expiry_at']), (1, end))
        gone = horizon([rule(A, T0, end)], end)
        self.assertEqual(gone, dict(status='NO_ACTIVE_RULES', active_rule_count=0, future_rule_count=0,
                                    first_entry_expiry_at=None, all_active_rules_expire_by=None,
                                    next_renewal_due_at=None))

    def test_future_count_excludes_started_and_exit_only_members(self):
        now = later(T0, hours=1)
        rules = [rule(A, T0, later(T0, hours=9)),
                 rule(B, now, later(T0, hours=9)),
                 rule(C, later(now, microseconds=1), later(T0, hours=9)),
                 rule(D, later(now, hours=1), later(T0, hours=9), exit_only_carry=True)]
        result = horizon(rules, now)
        self.assertEqual((result['active_rule_count'], result['future_rule_count']), (2, 1))

    def test_only_a_literal_true_makes_a_member_exit_only(self):
        for flag in (True,):
            with self.subTest(flag=flag):
                result = horizon([rule(A, T0, later(T0, hours=3), exit_only_carry=flag)], T0)
                self.assertEqual(result['status'], 'NO_ACTIVE_RULES')
        for flag in (False, 1, 'true', 'True', None):
            with self.subTest(flag=flag):
                result = horizon([rule(A, T0, later(T0, hours=3), exit_only_carry=flag)], T0)
                self.assertEqual(result['active_rule_count'], 1)

    def test_exit_only_members_never_set_the_deadlines(self):
        now = later(T0, hours=1)
        rules = [rule(A, T0, later(T0, hours=3), exit_only_carry=True),
                 rule(B, T0, later(T0, hours=30))]
        result = horizon(rules, now)
        self.assertEqual((result['active_rule_count'], result['first_entry_expiry_at'],
                          result['all_active_rules_expire_by'], result['next_renewal_due_at']),
                         (1, later(T0, hours=30), later(T0, hours=30), later(T0, hours=20)))

    def test_future_members_never_set_the_deadlines(self):
        now = later(T0, hours=1)
        rules = [rule(A, T0, later(T0, hours=30)),
                 rule(B, later(now, hours=1), later(now, hours=2))]
        result = horizon(rules, now)
        self.assertEqual((result['first_entry_expiry_at'], result['next_renewal_due_at'],
                          result['future_rule_count']), (later(T0, hours=30), later(T0, hours=20), 1))


class DeadlineTest(unittest.TestCase):
    def test_first_expiry_is_the_earliest_and_last_is_the_latest(self):
        now = later(T0, hours=1)
        rules = [rule(A, T0, later(T0, hours=12)),
                 rule(B, T0, later(T0, hours=6)),
                 rule(C, T0, later(T0, hours=9))]
        for order in (rules, rules[::-1], [rules[2], rules[0], rules[1]]):
            with self.subTest(order=[r['package_sha256'][0] for r in order]):
                result = horizon(order, now)
                self.assertEqual((result['first_entry_expiry_at'], result['all_active_rules_expire_by']),
                                 (later(T0, hours=6), later(T0, hours=12)))

    def test_renewal_is_due_at_the_earliest_two_thirds_point(self):
        now = later(T0, hours=1)
        # A ends first but B, a long member that started earlier, reaches two thirds first.
        rules = [rule(A, T0, later(T0, hours=9)),
                 rule(B, later(T0, hours=-18), later(T0, hours=12)),
                 rule(C, T0, later(T0, hours=30))]
        for order in (rules, rules[::-1]):
            with self.subTest(order=[r['package_sha256'][0] for r in order]):
                result = horizon(order, now)
                self.assertEqual((result['next_renewal_due_at'], result['first_entry_expiry_at'],
                                  result['all_active_rules_expire_by']),
                                 (later(T0, hours=2), later(T0, hours=9), later(T0, hours=30)))

    def test_renewal_becomes_due_at_the_exact_two_thirds_instant(self):
        rules = [rule(A, T0, later(T0, hours=3))]
        due = later(T0, hours=2)
        self.assertEqual(horizon(rules, later(due, microseconds=-1))['status'], 'BEFORE_RENEWAL')
        self.assertEqual(horizon(rules, due)['status'], 'RENEWAL_DUE')
        self.assertEqual(horizon(rules, later(due, hours=0.5))['status'], 'RENEWAL_DUE')

    def test_the_full_result_on_one_active_member(self):
        rules = [rule(A, T0, later(T0, hours=3)), rule(B, later(T0, hours=5), later(T0, hours=8))]
        self.assertEqual(horizon(rules, later(T0, hours=1)),
                         dict(status='BEFORE_RENEWAL', active_rule_count=1, future_rule_count=1,
                              first_entry_expiry_at=later(T0, hours=3),
                              all_active_rules_expire_by=later(T0, hours=3),
                              next_renewal_due_at=later(T0, hours=2)))

    def test_no_rules_at_all_is_no_active_rules(self):
        self.assertEqual(horizon([], T0)['status'], 'NO_ACTIVE_RULES')


class WatchdogTest(unittest.TestCase):
    def watch(self, result):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = H._watchdog(result)
        return code, out.getvalue(), err.getvalue()

    def test_before_renewal_is_silent(self):
        self.assertEqual(self.watch(dict(status='BEFORE_RENEWAL', first_entry_expiry_at=T0)), (0, '', ''))

    def test_renewal_due_names_the_first_expiry_in_tokyo_time(self):
        for expiry, shown in (('2026-12-12T00:00:00Z', '2026-12-12 09:00:00'),
                              ('2026-12-31T15:30:05Z', '2027-01-01 00:30:05'),
                              ('2026-12-12T14:59:59Z', '2026-12-12 23:59:59')):
            with self.subTest(expiry=expiry):
                code, out, err = self.watch(dict(status='RENEWAL_DUE', first_entry_expiry_at=expiry))
                self.assertEqual((code, out), (1, ''))
                self.assertEqual(err, f'签名规则需要续期，首份授权到期 {shown} JST\n')

    def test_no_active_rules_has_its_own_message(self):
        self.assertEqual(self.watch(dict(status='NO_ACTIVE_RULES')),
                         (1, '', '当前发布已无允许新开的签名规则\n'))

    def test_unknown_and_unlisted_statuses_exit_two(self):
        for status in ('UNKNOWN', 'SOMETHING_ELSE', 'before_renewal'):
            with self.subTest(status=status):
                self.assertEqual(self.watch(dict(status=status, reason='SOURCE_UNAVAILABLE')),
                                 (2, '', '无法核对当前签名规则的到期时间 (SOURCE_UNAVAILABLE)\n'))

    def test_only_a_short_identifier_reason_is_repeated(self):
        cases = (('X' * 64, 'X' * 64), ('X' * 65, 'UNKNOWN'), ('_A1', '_A1'),
                 ('a b', 'UNKNOWN'), ('path/x', 'UNKNOWN'), ('', 'UNKNOWN'), ('1ABC', 'UNKNOWN'),
                 ('A' * 70 + ' b', 'UNKNOWN'))
        for reason, shown in cases:
            with self.subTest(reason=reason):
                self.assertEqual(self.watch(dict(status='UNKNOWN', reason=reason)),
                                 (2, '', f'无法核对当前签名规则的到期时间 ({shown})\n'))

    def test_a_missing_reason_reads_unknown(self):
        self.assertEqual(self.watch(dict(status='UNKNOWN')),
                         (2, '', '无法核对当前签名规则的到期时间 (UNKNOWN)\n'))


if __name__ == '__main__':
    unittest.main()
