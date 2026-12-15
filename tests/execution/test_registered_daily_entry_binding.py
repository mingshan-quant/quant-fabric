"""A registered daily entry binds only the owner's current LIVE slot.

registered_daily_entry accepts an entry only for a LIVE binding in the
owner daily diagnostic role, with the config's run and account, the
registered rule-probe policy shared by config and scope, a pair of the
binding that the config names or leaves AUTO, an enabled command of this
config hash, the slot that is current now, the cycle's client id, a slot
inside the window not before the command's next slot, and only within the
shorter of the entry window and the signal lifetime. Each case changes
one input of an otherwise accepted entry. Pure function; no file, key,
network or order.
"""
from datetime import timedelta
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor import position_policy as P  # noqa: E402
from executor.daily_native_bridge import registered_daily_entry  # noqa: E402
from executor.daily_native_ctl import command  # noqa: E402
from executor.daily_probe_ctl import Blocked, WINDOW, encoded, stamp, utc  # noqa: E402

PAIR = 'ETH/USDT:USDT'
SLOT = utc('2026-12-01T01:00:00Z')  # 10:00 JST
CYCLE = 'LIVE:isolated:2026-12-01:1'
CLIENT = 'qf-dp-' + hashlib.sha256(CYCLE.encode()).hexdigest()[:24]


def policy(algorithm=P.RULE_PROBE, plan='3' * 64):
    if algorithm == P.RULE_PROBE:
        return P.dynamic_policy(algorithm=algorithm, rule_probe=dict(strategy_sha256='1' * 64, plan_sha256=plan))
    return P.dynamic_policy()


class RegisteredEntry(unittest.TestCase):
    def setUp(self):
        self.policy = policy()
        self.window = dict(WINDOW, first_date_jst='2026-12-01', last_date_jst='2026-12-02', slot_jst='10:00',
                           slot_utc='01:00', valid_from=stamp(SLOT), valid_until='2026-12-03T01:00:00Z')
        self.args = dict(client_id=CLIENT, pair=PAIR, slot=SLOT, now=SLOT + timedelta(seconds=4))

    def config(self, **fields):
        value = dict(schema_version=1, mode='LIVE', pair=PAIR, direction='long', slot_jst='10:00',
                     capital_usdt='ACCOUNT', leverage='DYNAMIC', account_policy=self.policy,
                     entry_window_s=120, max_hold_s=120, account_id='isolated', writer_id='writer',
                     native_run_id='live-daily-fixture', window=self.window, default_enabled=False)
        value.update(fields)
        return value

    def binding(self, config, **fields):
        scope = dict(account_policy=self.policy, environment='LIVE', exchange='binance', account_id='isolated',
                     signal_ttl_seconds=60)
        scope.update(fields.pop('scope', {}))
        value = dict(mode='LIVE', daily_execution_role='OWNER_DAILY_DIAGNOSTIC', run_id=config['native_run_id'],
                     account_gate_scope=scope, pairs=[PAIR, 'BTC/USDT:USDT'],
                     daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        value.update(fields)
        return value

    def case(self, config=None, binding=None, control=None, **args):
        config = config or self.config()
        binding = binding or self.binding(config)
        control = control or command(config, True, SLOT - timedelta(minutes=3))
        return lambda: registered_daily_entry(binding, config, control, **dict(self.args, **args))

    def refused(self, call):
        with self.assertRaisesRegex(Blocked, '^unbound_registered_daily_entry$'):
            call()

    def test_current_slot_entry_is_bound_to_its_command(self):
        config = self.config()
        control = command(config, True, SLOT - timedelta(minutes=3))
        self.assertEqual(self.case(config, control=control)(),
                         dict(command_id=control['command_id'], config_sha256=control['config_sha256'],
                              slot='2026-12-01T01:00:00Z'))
        self.case(config, control=control, now=SLOT)()

    def test_binding_must_be_the_live_owner_diagnostic_of_this_run_and_account(self):
        config = self.config()
        for name, fields in {
            'dry-run binding': dict(mode='DRYRUN'),
            'other role': dict(daily_execution_role='ORIGINAL_STRATEGY'),
            'other run': dict(run_id='other-run'),
            'other account in the scope': dict(scope=dict(account_id='other')),
        }.items():
            with self.subTest(name):
                self.refused(self.case(config, self.binding(config, **fields)))

    def test_policy_is_the_registered_rule_probe_in_config_and_scope(self):
        plain = policy(algorithm=None)
        self.assertNotEqual(plain['algorithm'], P.RULE_PROBE)
        self.policy = plain
        config = self.config()
        with self.subTest('both on another algorithm'):
            self.refused(self.case(config, self.binding(config)))
        self.policy = policy()
        config = self.config()
        with self.subTest('scope with another plan'):
            self.refused(self.case(config, self.binding(config, scope=dict(account_policy=policy(plan='9' * 64)))))

    def test_pair_is_one_of_the_binding_that_the_config_names_or_leaves_open(self):
        config = self.config()
        with self.subTest('pair outside the binding'):
            self.refused(self.case(config, self.binding(config, pairs=['BTC/USDT:USDT'])))
        with self.subTest('config names another pair'):
            self.refused(self.case(config, pair='BTC/USDT:USDT'))
        auto = self.config(pair='AUTO')
        self.case(auto, pair='BTC/USDT:USDT')()

    def test_command_is_enabled_for_this_config_hash(self):
        config = self.config()
        with self.subTest('binding of another config hash'):
            self.refused(self.case(config, self.binding(config, daily_config_sha256='0' * 64)))
        with self.subTest('disabled command'):
            self.refused(self.case(config, control=command(config, False, SLOT - timedelta(minutes=3))))

    def test_slot_and_client_are_the_current_cycle_s(self):
        with self.subTest('earlier slot'):
            self.refused(self.case(slot=SLOT - timedelta(days=1)))
        with self.subTest('other client'):
            self.refused(self.case(client_id='qf-dp-' + '0' * 24))
        with self.subTest('same day, not the configured time'):
            # Same business day, so the client still matches; only the slot time differs.
            self.refused(self.case(slot=SLOT + timedelta(seconds=1)))
        with self.subTest('before the slot'):
            self.refused(self.case(now=SLOT - timedelta(seconds=1)))
        with self.subTest('command for the next slot'):
            self.refused(self.case(control=command(self.config(), True, SLOT + timedelta(seconds=1))))

    def test_slot_lies_in_the_window(self):
        # The window closes at the third day's slot: the second day's entry
        # is bound, the third day's is not.
        def day(n):
            slot = SLOT + timedelta(days=n)
            cycle = 'LIVE:isolated:' + slot.date().isoformat() + ':1'
            return dict(slot=slot, now=slot + timedelta(seconds=4),
                        client_id='qf-dp-' + hashlib.sha256(cycle.encode()).hexdigest()[:24])
        self.assertEqual(self.window['valid_until'], stamp(SLOT + timedelta(days=2)))
        self.case(**day(1))()
        self.case(**dict(day(1), now=SLOT + timedelta(days=1)))()
        self.refused(self.case(**day(2)))
        self.refused(self.case(**dict(day(2), now=SLOT + timedelta(days=2))))

    def test_entry_lasts_the_shorter_of_window_and_signal_lifetime(self):
        config = self.config()
        self.case(config, now=SLOT + timedelta(seconds=59))()
        self.refused(self.case(config, now=SLOT + timedelta(seconds=60)))
        longer = self.binding(config, scope=dict(signal_ttl_seconds=200))
        self.case(config, longer, now=SLOT + timedelta(seconds=119))()
        self.refused(self.case(config, longer, now=SLOT + timedelta(seconds=120)))


if __name__ == '__main__':
    unittest.main()
