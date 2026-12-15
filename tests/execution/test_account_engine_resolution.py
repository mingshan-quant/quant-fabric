"""The account client resolves the pinned engine from the immutable run.

A Hub run names an official engine version and carries that engine's
exact profile, sealed by its hash; only the 2026.10 engine may run the
terminal model delete. A Mini paper run names a Mini engine, the paper
profile, a dry-run original strategy, a paper run id and package, and a
TEST strategy scope of the same run, package and profile; later engines
also need the derived run id, no legacy run ids and no model delete. The
model SDK pins follow the run's engine, never the proof that is checked.
Synthetic values only; no exchange, key or order.
"""
from pathlib import Path
import copy
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.daily_probe_ctl import Blocked

PROFILE = 'account_fixed_engine_profile_required'
PACKAGE = '0123456789abcdef' * 4


class Hub(unittest.TestCase):
    def binding(self, version='2026.10', **change):
        profile = dict(engine=copy.deepcopy(client.HUB_OFFICIAL_ENGINES[version]), scope='HUB_PROFILE')
        value = dict(freqtrade_version_required=version, execution_profile=profile,
                     execution_profile_sha256=client.h(profile), mode='DRYRUN',
                     account_gate_scope=dict())
        value.update(change)
        return value

    def refused(self, why, binding):
        with self.assertRaises(Blocked) as caught:
            client.native_hub_engine(binding)
        self.assertEqual(str(caught.exception), why)

    def test_each_official_version_resolves_its_own_engine(self):
        for version, engine in (('2026.10', client.OFFICIAL_FT10_ENGINE), ('2026.11', client.OFFICIAL_FT11_ENGINE)):
            for mode in ('DRYRUN', 'LIVE'):
                with self.subTest(version=version, mode=mode):
                    self.assertIs(client.native_hub_engine(self.binding(version, mode=mode)), engine)

    def test_hub_engine_for_takes_only_a_known_version_string(self):
        self.assertIs(client.hub_engine_for('2026.11'), client.OFFICIAL_FT11_ENGINE)
        for version in ('2026.9', '2026.12', None, 2026.10, ['2026.10'], type('Version', (str,), {})('2026.10')):
            with self.subTest(version=version):
                self.assertIsNone(client.hub_engine_for(version))

    def test_an_unknown_version_or_other_engine_is_refused(self):
        self.refused(PROFILE, self.binding(freqtrade_version_required='2026.9'))
        other = self.binding('2026.10')
        other['execution_profile']['engine'] = copy.deepcopy(client.OFFICIAL_FT11_ENGINE)
        other['execution_profile_sha256'] = client.h(other['execution_profile'])
        self.refused(PROFILE, other)
        changed = self.binding('2026.11')
        changed['execution_profile']['engine']['image'] = 'freqtradeorg/freqtrade@sha256:' + '0' * 64
        changed['execution_profile_sha256'] = client.h(changed['execution_profile'])
        self.refused(PROFILE, changed)

    def test_the_profile_must_be_a_sealed_dict(self):
        self.refused(PROFILE, self.binding(execution_profile_sha256='0' * 64))
        self.refused(PROFILE, self.binding(execution_profile=None, execution_profile_sha256=client.h(None)))
        binding = self.binding()
        del binding['execution_profile_sha256']
        self.refused(PROFILE, binding)

    def test_only_the_2026_10_engine_runs_the_terminal_model_delete(self):
        scope = dict(terminal_model_delete_v2=True)
        self.assertIs(client.native_hub_engine(self.binding('2026.10', account_gate_scope=scope)),
                      client.OFFICIAL_FT10_ENGINE)
        self.refused('account_hub_engine_delete_unverified', self.binding('2026.11', account_gate_scope=scope))
        self.assertIs(client.native_hub_engine(self.binding('2026.11', account_gate_scope=None)),
                      client.OFFICIAL_FT11_ENGINE)


class Paper(unittest.TestCase):
    def binding(self, version='2026.10', **change):
        run_id = client.paper_run_id(PACKAGE, version)
        profile = dict(engine=copy.deepcopy(client.MINI_PAPER_ENGINES[version]), scope=client.MINI_PAPER_PROFILE)
        sealed = client.h(profile)
        scope = dict(environment='TEST', live_enabled=False, entry_mode='STRATEGY', run_id=run_id,
                     package_sha256=PACKAGE, execution_profile_sha256=sealed, legacy_run_ids=[],
                     terminal_model_delete_v2=False)
        value = dict(freqtrade_version_required=version, execution_profile=profile,
                     execution_profile_sha256=sealed, mode='DRYRUN', account_execution_role='ORIGINAL_STRATEGY',
                     run_id=run_id, package_sha256=PACKAGE, account_gate_scope=scope)
        value.update(change)
        return value

    def refused(self, binding):
        with self.assertRaises(Blocked) as caught:
            client.native_paper_engine(binding)
        self.assertEqual(str(caught.exception), PROFILE)

    def test_paper_run_ids(self):
        self.assertEqual(client.paper_run_id(PACKAGE, '2026.10'), 'paper-' + PACKAGE[:32])
        later = client.paper_run_id(PACKAGE, '2026.11')
        self.assertEqual(later, 'paper-' + client.h([client.MINI_PAPER_PROFILE, '2026.11', PACKAGE])[:32])
        self.assertNotEqual(later, 'paper-' + PACKAGE[:32])

    def test_each_mini_version_resolves_its_own_engine(self):
        for version, engine in (('2026.10', client.MINI_TEST_FT10_ENGINE), ('2026.11', client.MINI_TEST_FT11_ENGINE)):
            with self.subTest(version=version):
                self.assertIs(client.native_paper_engine(self.binding(version)), engine)

    def test_an_unknown_version_or_unsealed_profile_is_refused(self):
        for change in (dict(freqtrade_version_required='2026.9'), dict(freqtrade_version_required=None),
                       dict(execution_profile_sha256='0' * 64)):
            with self.subTest(change=change):
                self.refused(self.binding(**change))
        self.refused(self.binding(execution_profile=None, execution_profile_sha256=client.h(None)))

    def test_the_profile_names_this_engine_and_the_paper_scope(self):
        for key, value in (('engine', copy.deepcopy(client.MINI_TEST_FT11_ENGINE)), ('scope', 'HUB_PROFILE')):
            with self.subTest(key=key):
                binding = self.binding('2026.10')
                binding['execution_profile'][key] = value
                binding['execution_profile_sha256'] = client.h(binding['execution_profile'])
                binding['account_gate_scope']['execution_profile_sha256'] = binding['execution_profile_sha256']
                self.refused(binding)

    def test_the_run_is_a_dry_run_original_strategy_with_paper_ids(self):
        for change in (dict(mode='LIVE'), dict(mode='TEST'), dict(account_execution_role='ORDINARY'),
                       dict(run_id='paper-' + 'A' * 32), dict(run_id='paper-' + '0' * 31),
                       dict(run_id='live-' + '0' * 32), dict(run_id=None),
                       dict(package_sha256=PACKAGE[:63]), dict(package_sha256=PACKAGE.upper()),
                       dict(package_sha256=None)):
            with self.subTest(change=change):
                self.refused(self.binding(**change))

    def test_ids_carried_the_same_by_run_and_scope_still_need_the_paper_shape(self):
        for key, value in (('run_id', 'paper-' + PACKAGE[:32].upper().replace('0', 'A')),
                           ('run_id', 'paper-' + 'g' * 32), ('package_sha256', PACKAGE[:63]),
                           ('package_sha256', 'A' * 64)):
            with self.subTest(key=key, value=value):
                binding = self.binding('2026.10', **{key: value})
                binding['account_gate_scope'][key] = value
                self.refused(binding)

    def test_the_scope_is_a_test_strategy_scope_of_the_same_run(self):
        for change in (dict(environment='LIVE'), dict(live_enabled=None), dict(live_enabled=True),
                       dict(entry_mode='DAILY'), dict(run_id='paper-' + 'f' * 32),
                       dict(package_sha256='f' * 64), dict(execution_profile_sha256='0' * 64)):
            with self.subTest(change=change):
                binding = self.binding()
                binding['account_gate_scope'].update(change)
                self.refused(binding)
        self.refused(self.binding(account_gate_scope=None))

    def test_the_2026_10_run_keeps_its_original_id_rules(self):
        binding = self.binding('2026.10')
        binding['account_gate_scope'].update(legacy_run_ids=['paper-' + 'f' * 32], terminal_model_delete_v2=True)
        self.assertIs(client.native_paper_engine(binding), client.MINI_TEST_FT10_ENGINE)
        other = 'paper-' + 'f' * 32
        binding = self.binding('2026.10', run_id=other)
        binding['account_gate_scope']['run_id'] = other
        self.assertIs(client.native_paper_engine(binding), client.MINI_TEST_FT10_ENGINE)

    def test_a_later_run_needs_the_derived_id_no_legacy_ids_and_no_model_delete(self):
        old = 'paper-' + PACKAGE[:32]
        binding = self.binding('2026.11', run_id=old)
        binding['account_gate_scope']['run_id'] = old
        self.refused(binding)
        for change in (dict(legacy_run_ids=['paper-' + 'f' * 32]), dict(legacy_run_ids=None),
                       dict(terminal_model_delete_v2=True)):
            with self.subTest(change=change):
                binding = self.binding('2026.11')
                binding['account_gate_scope'].update(change)
                self.refused(binding)


class SdkPins(unittest.TestCase):
    def test_a_2026_9_run_or_no_run_keeps_the_original_pins(self):
        for binding in (None, dict(), dict(freqtrade_version_required='2026.9')):
            with self.subTest(binding=binding):
                pins = client.model_sdk_files(binding)
                self.assertEqual(pins, client.MODEL_DELETE_SDK_FILES)
                self.assertIsNot(pins, client.MODEL_DELETE_SDK_FILES)

    def test_a_paper_run_takes_its_mini_engine_pins(self):
        binding = Paper.binding(Paper(), '2026.11')
        pins = client.model_sdk_files(binding)
        self.assertEqual(pins, client.MINI_TEST_FT11_ENGINE['sdk_sha256'])
        self.assertIsNot(pins, client.MINI_TEST_FT11_ENGINE['sdk_sha256'])

    def test_a_hub_run_takes_its_official_engine_pins(self):
        binding = Hub.binding(Hub(), '2026.11')
        pins = client.model_sdk_files(binding)
        self.assertEqual(pins, client.OFFICIAL_FT11_ENGINE['sdk_sha256'])
        self.assertIsNot(pins, client.OFFICIAL_FT11_ENGINE['sdk_sha256'])
        self.assertNotEqual(pins, client.MODEL_DELETE_SDK_FILES)

    def test_a_run_with_a_broken_profile_has_no_pins(self):
        binding = Hub.binding(Hub(), '2026.11', execution_profile_sha256='0' * 64)
        with self.assertRaises(Blocked):
            client.model_sdk_files(binding)
        paper = Paper.binding(Paper(), '2026.11', mode='LIVE')
        with self.assertRaises(Blocked):
            client.model_sdk_files(paper)


if __name__ == '__main__':
    unittest.main()
