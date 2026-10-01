"""Source-extracted fixtures only: no Worker startup, engine, Windows or outcomes."""
from __future__ import annotations

import argparse
import ast
import copy
import functools
import hashlib
import io
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from stage_candidate import BASE, BASE_SHA, HERE, candidate_source, patch_text

OFFICIAL = HERE / 'official-2026.8'
SOURCE104 = HERE.parent.parent / 'worker-transport/local_worker_client.py'
RUN = '_run_structured_backtest'
WORKER_METHODS = (RUN, '_deep_merge_preserve', '_write_json_config_preserve',
                  '_write_public_freqtrade_config', '_normalize_market_type',
                  '_normalize_exchange_name', '_normalize_pairs_for_market',
                  '_freqtrade_api_server_block', '_freqtrade_2026_required_config_defaults',
                  '_apply_freqtrade_2026_required_config_defaults', '_read_json_config_safe',
                  '_freqtrade_command', '_freqtrade_execution_command')


def function(source, name):
    found = [n for n in ast.walk(ast.parse(source))
             if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name]
    assert len(found) == 1, name
    return copy.deepcopy(found[0])


def execute_nodes(nodes, namespace):
    module = ast.Module(body=[ast.ImportFrom(module='__future__',
                        names=[ast.alias(name='annotations')], level=0), *nodes], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), '<source-extracted-fixture>', 'exec'), namespace)
    return namespace


@functools.lru_cache(maxsize=4)
def worker_class(source):
    namespace = dict(json=json, Path=Path, re=re, os=os, math=math, time=time)
    execute_nodes([function(source, name) for name in WORKER_METHODS], namespace)
    return type('SourceExtractedWorker', (), {name: namespace[name] for name in WORKER_METHODS})


class CapturedLaunch(Exception):
    pass


def make_worker(source, root, stored_wallet=None, freqai=False, offline=False):
    worker = worker_class(source)()
    config = root / 'public.json'
    if stored_wallet is not None:
        config.write_text(json.dumps({'dry_run_wallet': stored_wallet}))
    layout = {name: root / name for name in (
        'repo_dir', 'user_data_path', 'data_path', 'strategies_path', 'backtest_results_path')}
    layout.update(config_path=config, python_exe=root / 'python-fixture')
    worker._prepare_research_input_artifact = lambda *a: {'requested': False}
    worker._freqtrade_layout = lambda *a: layout
    worker._ensure_freqtrade_dirs = lambda *a: None
    worker._resolve_backtest_strategy = lambda *a, **k: ('FixtureStrategy', '', {})
    worker._freqai_backtest_profile = lambda *a: {
        'enabled': freqai, 'config_path': config, 'freqai_model': 'FixtureModel'}
    worker._prepare_backtest_data = lambda *a: {'all_ready': True}
    worker._prepare_feature_sidecars = lambda *a: {'all_ready': True, 'environment': {}}
    launcher = root / 'fixture-launcher.py'
    if offline:
        launcher.write_text('# Fixture only. Never executed.\n')
    worker._prepare_deterministic_validator_metadata = lambda *a, **k: {
        'all_ready': True, 'required': offline, 'launcher_path': str(launcher),
        'environment': {'QF_FIXTURE_OFFLINE': '1'} if offline else {}}
    worker._backtest_input_dataset_manifest = lambda *a: {}
    worker.captured = None

    def capture(command, **kwargs):
        worker.captured = {'command': command, 'env': kwargs.get('env'),
                           'public_wallet': worker._read_json_config_safe(config).get('dry_run_wallet')}
        raise CapturedLaunch

    worker._run_process = capture
    return worker


def run_to_launch(worker, params):
    with unittest.TestCase().assertRaises(CapturedLaunch):
        worker._run_structured_backtest('fixture-only', params)
    return worker.captured


def params(balance=1000):
    return {'initial_balance': balance, 'pairs': ['BNB/USDT:USDT'], 'market_type': 'futures',
            'timeframe': '1h', 'timerange': '20260401-20260701', 'stake_amount': 100,
            'max_open_trades': 1, 'fee': 0.0004, 'backtest_cache_policy': 'none'}


def native_fixture():
    namespace = dict(logger=logging.getLogger('native-fixture'), deepcopy=copy.deepcopy,
                     Path=Path, NON_UTIL_MODES=set(), Any=object, Config=dict,
                     ConfigurationError=ValueError, MINIMAL_CONFIG={})
    execute_nodes([function((OFFICIAL / 'misc.py').read_text(), 'deep_merge_dicts')], namespace)
    env_source = (OFFICIAL / 'configuration/environment_vars.py').read_text()
    execute_nodes([function(env_source, '_get_var_typed'),
                   function(env_source, '_flat_vars_to_nested_dict')], namespace)
    execute_nodes([function((OFFICIAL / 'configuration/load_config.py').read_text(),
                            'load_from_files')], namespace)
    source = (OFFICIAL / 'configuration/configuration.py').read_text()
    optimize = function(source, '_process_optimize_options')
    for index, statement in enumerate(optimize.body):
        if (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
                and isinstance(statement.value.func, ast.Attribute)
                and statement.value.func.attr == '_args_to_config_loop'):
            optimize.body = optimize.body[:index + 1]
            break
    else:
        raise AssertionError('native_wallet_option_stage_missing')
    names = ('_args_to_config', '_args_to_config_loop')
    execute_nodes([function(source, name) for name in names] + [optimize], namespace)
    cls = type('NativeWalletOptionStage', (),
               {name: namespace[name] for name in (*names, '_process_optimize_options')})
    cli_source = (OFFICIAL / 'commands/cli_options.py').read_text()
    execute_nodes([function(cli_source, 'Arg')], namespace)
    option_dict = next(n.value for n in ast.parse(cli_source).body if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == 'AVAILABLE_CLI_OPTIONS'
                               for t in n.targets))
    wallet_option = next(value for key, value in zip(option_dict.keys, option_dict.values)
                         if isinstance(key, ast.Constant) and key.value == 'dry_run_wallet')
    option = eval(compile(ast.Expression(wallet_option), '<official-wallet-option>', 'eval'), namespace)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(*option.cli, **option.kwargs)
    wallets = function((OFFICIAL / 'wallets.py').read_text(), 'Wallets')
    constructor = next(n for n in wallets.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    starting = next(n for n in wallets.body if isinstance(n, ast.FunctionDef) and n.name == 'get_starting_balance')
    namespace['Trade'] = types.SimpleNamespace(get_total_closed_profit=lambda: 0,
                                               total_open_trades_stakes=lambda: 0)
    execute_nodes([constructor, starting,
                   function((OFFICIAL / 'util/dry_run_wallet.py').read_text(),
                            'get_dry_run_wallet')], namespace)
    wallet_class = type('NativeWalletConstructor', (),
                        {'__init__': namespace['__init__'], 'update': lambda self: None,
                         'get_starting_balance': namespace['get_starting_balance'],
                         'get_free': lambda self, currency: self._start_cap[currency]})
    return namespace, cls, parser, wallet_class


class BalanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.candidate = candidate_source()
        cls.old = SOURCE104.read_text()
        cls.native, cls.config_class, cls.parser, cls.wallet_class = native_fixture()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=HERE)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def resolve_native(self, wallet, command=(), env=None, include_wallet=None):
        documents = {'/fixture/public.json': {'dry_run_wallet': wallet, 'runmode': 'backtest'}}
        if include_wallet is not None:
            documents['/fixture/public.json']['add_config_files'] = ['included.json']
            documents['/fixture/included.json'] = {'dry_run_wallet': include_wallet}
        ns = self.native
        ns['load_config_file'] = lambda name: copy.deepcopy(documents[name])
        config = ns['load_from_files'](['/fixture/public.json'])
        overlay = ns['_flat_vars_to_nested_dict'](env or {}, 'FREQTRADE__')
        config = ns['deep_merge_dicts'](overlay, config)
        config['original_config'] = copy.deepcopy(config)
        native = self.config_class()
        native.args = vars(self.parser.parse_known_args(list(command))[0])
        native._process_optimize_options(config)
        return config

    def test_hash_bound_sources_and_references(self):
        inventory = json.loads((HERE / 'source_inventory.json').read_text())
        for row in inventory['workers'].values():
            for path_key, hash_key in (('source_path', 'source_sha256'),
                                       ('zip_path', 'zip_sha256'), ('manifest_path', 'manifest_sha256')):
                self.assertEqual(hashlib.sha256(Path(row[path_key]).read_bytes()).hexdigest(), row[hash_key])
            self.assertEqual(row['initial_balance_occurrences'], 0)
            self.assertEqual(row['wallet_cli_occurrences'], 0)
        self.assertTrue(all(inventory['methods_equal_104_106'].values()))
        for row in inventory['official']:
            self.assertEqual(hashlib.sha256((HERE / row['path']).read_bytes()).hexdigest(), row['sha256'])

    def test_all_four_hash_verified_frozen_payloads_request_1000(self):
        frozen = json.loads((HERE / 'frozen_v6_params.json').read_text())
        self.assertEqual(len(frozen['trials']), 4)
        for trial in frozen['trials']:
            self.assertEqual(trial['params']['initial_balance'], 1000)
            self.assertFalse(trial['dry_run_wallet_present'])
        self.assertEqual(frozen['historical_actual_balance'], 'UNKNOWN')

    def test_104_and_106_ignore_request_and_preserve_existing_wallet(self):
        for label, source in (('104', self.old), ('106', self.base)):
            for stored in (None, 1000, 7000, {'USDT': 7000}):
                with self.subTest(version=label, stored=stored):
                    root = self.root / (label + '-' + str(len(list(self.root.iterdir()))))
                    root.mkdir()
                    worker = make_worker(source, root, stored_wallet=stored)
                    captured = run_to_launch(worker, params())
                    self.assertNotIn('--dry-run-wallet', captured['command'])
                    self.assertEqual(captured['public_wallet'], 10000 if stored is None else stored)

    def test_native_environment_can_override_without_cli(self):
        config = self.resolve_native(10000, env={'FREQTRADE__DRY_RUN_WALLET': '7000'})
        self.assertEqual(config['dry_run_wallet'], 7000)

    def test_native_public_parent_wallet_beats_included_config(self):
        config = self.resolve_native(10000, include_wallet=1000)
        self.assertEqual(config['dry_run_wallet'], 10000)

    def test_native_report_balance_is_wallet_seed_not_tradable_ratio_or_available_capital(self):
        config = self.resolve_native(10000, ['--dry-run-wallet', '1000'])
        config.update(tradable_balance_ratio=0.99, stake_currency='USDT')
        wallet = self.wallet_class(config, types.SimpleNamespace(get_proxy_coin=lambda: 'USDT'), True)
        self.assertEqual(wallet.get_starting_balance(), 990)
        self.assertEqual(self.native['get_dry_run_wallet'](config), 1000)
        config['available_capital'] = 500
        self.assertEqual(wallet.get_starting_balance(), 500)
        self.assertEqual(self.native['get_dry_run_wallet'](config), 1000)
        stats = function((OFFICIAL / 'optimize/optimize_reports/optimize_reports.py').read_text(),
                         'generate_strategy_stats')
        assignment = next(n for n in stats.body if isinstance(n, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == 'start_balance' for t in n.targets))
        self.assertEqual(ast.unparse(assignment.value), 'get_dry_run_wallet(config)')
        balance_fields = [value for n in ast.walk(stats) if isinstance(n, ast.Dict)
                          for key, value in zip(n.keys, n.values)
                          if isinstance(key, ast.Constant) and key.value in ('starting_balance', 'dry_run_wallet')]
        self.assertEqual(len(balance_fields), 2)
        self.assertTrue(all(isinstance(n, ast.Name) and n.id == 'start_balance' for n in balance_fields))

    def test_candidate_explicit_wallet_beats_file_and_env_without_rewriting_file(self):
        worker = make_worker(self.candidate, self.root, stored_wallet=7000, offline=True)
        request = params()
        before = copy.deepcopy(request)
        with patch.dict(os.environ, {'FREQTRADE__DRY_RUN_WALLET': '8000'}, clear=True):
            captured = run_to_launch(worker, request)
        self.assertEqual(request, before)
        self.assertEqual(captured['public_wallet'], 7000)
        self.assertEqual(captured['env']['FREQTRADE__DRY_RUN_WALLET'], '8000')
        self.assertEqual(captured['command'].count('--dry-run-wallet'), 1)
        config = self.resolve_native(7000, captured['command'], captured['env'])
        self.assertEqual(config['dry_run_wallet'], 1000.0)
        self.assertEqual(config['original_config']['dry_run_wallet'], 8000)
        wallet = self.wallet_class(config, types.SimpleNamespace(get_proxy_coin=lambda: 'USDT'), True)
        self.assertEqual(wallet._start_cap, {'USDT': 1000.0})

    def test_candidate_freqai_path_also_receives_explicit_cli(self):
        worker = make_worker(self.candidate, self.root, stored_wallet=7000, freqai=True)
        captured = run_to_launch(worker, params())
        self.assertIn('--freqaimodel', captured['command'])
        self.assertEqual(self.resolve_native(7000, captured['command'])['dry_run_wallet'], 1000)

    def test_absent_balance_is_exact_legacy_command_and_config(self):
        request = params()
        request.pop('initial_balance')
        old = run_to_launch(make_worker(self.base, self.root, stored_wallet=7000), request)
        new = run_to_launch(make_worker(self.candidate, self.root, stored_wallet=7000), request)
        self.assertEqual(old, new)

    def test_invalid_explicit_balance_fails_before_any_worker_io(self):
        for value in (None, True, False, 0, -1, float('nan'), float('inf'), -float('inf'),
                      '1000', 'nan', [], {}, 10 ** 400):
            with self.subTest(value_type=type(value).__name__):
                worker = worker_class(self.candidate)()
                worker._prepare_research_input_artifact = lambda *a: self.fail('must not prepare inputs')
                with self.assertRaisesRegex(ValueError, 'finite positive number'):
                    worker._run_structured_backtest('invalid-fixture', params(value))

    def test_fractional_balance_and_cli_alias_use_native_float_parser(self):
        worker = make_worker(self.candidate, self.root)
        captured = run_to_launch(worker, params(1000.25))
        self.assertEqual(self.resolve_native(10000, captured['command'])['dry_run_wallet'], 1000.25)
        self.assertEqual(self.resolve_native(10000, ['--starting-balance', '1000'])['dry_run_wallet'], 1000)

    def test_actual_cli_membership_and_configuration_precedence_order(self):
        arguments = ast.parse((OFFICIAL / 'commands/arguments.py').read_text())
        backtest = next(n.value for n in arguments.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == 'ARGS_BACKTEST' for t in n.targets))
        self.assertIn('dry_run_wallet', [node.value for node in backtest.elts
                                        if isinstance(node, ast.Constant)])
        source = (OFFICIAL / 'configuration/configuration.py').read_text()
        node = function(source, 'load_config')
        relevant = ast.get_source_segment(source, node)
        self.assertLess(relevant.index('load_from_files('), relevant.index('environment_vars_to_dict()'))
        self.assertLess(relevant.index('environment_vars_to_dict()'), relevant.index('self._process_optimize_options(config)'))

    def test_patch_changes_only_target_method_and_does_not_touch_economic_tail(self):
        self.assertEqual((HERE / 'future-only-initial-balance.patch').read_text(),
                         patch_text(self.base, self.candidate))
        before = ast.parse(self.base)
        after = ast.parse(self.candidate)
        for tree in (before, after):
            node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == RUN)
            node.body = [ast.Pass()]
        self.assertEqual(ast.dump(before), ast.dump(after))
        old = function(self.base, RUN)
        new = function(self.candidate, RUN)
        # Everything after the actual launch/preflight branch remains byte-equivalent as AST.
        def tail(node):
            index = next(i for i, n in enumerate(node.body) if isinstance(n, ast.If)
                         and isinstance(n.test, ast.Name) and n.test.id == 'input_ready')
            return ast.dump(ast.Module(body=node.body[index:], type_ignores=[]))
        self.assertEqual(tail(old), tail(new))

    def test_patch_applies_and_reverses_only_on_owned_fixture(self):
        target = self.root / 'local_worker_client.py'
        target.write_text(self.base)
        diff = str(HERE / 'future-only-initial-balance.patch')
        for reverse in (False, True):
            command = ['patch', '--batch', '-p1', '-i', diff]
            if reverse:
                command.append('-R')
            completed = subprocess.run(command, cwd=self.root, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertEqual(target.read_text(), self.base if reverse else self.candidate)
        self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest(), BASE_SHA)


if __name__ == '__main__':
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BalanceTests)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    report = {'tests_run': result.testsRun, 'failures': len(result.failures),
              'errors': len(result.errors), 'passed': result.wasSuccessful(),
              'scope': 'Extracted Worker functions and official native option/config/wallet stages; no engine, Windows or outcomes.',
              'output': stream.getvalue()}
    (HERE / 'test_results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(stream.getvalue())
    raise SystemExit(0 if result.wasSuccessful() else 1)
