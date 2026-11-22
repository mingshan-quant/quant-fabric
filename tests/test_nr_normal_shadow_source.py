"""Normal publication and replay versus a controlled prospective oracle. Inert local fixtures only."""
import copy
from contextlib import closing
from pathlib import Path
import sqlite3
import unittest

from tests import test_nr_feedback_replay as nr
from tests import test_nr_joint_feedback_acceptance as joint

F, S = nr.F, nr.S


class NormalShadowSource(unittest.TestCase):
    def test_original_native_qualification_and_registration_are_distinct(self):
        case = nr.NRReplay()
        case.setUp()
        self.addCleanup(case.doCleanups)
        out = case.publish(runtime=True)
        self.assertEqual(out['replay_registration']['status'], 'REGISTERED')
        marker = case.root / case.rule['prepared_ref']['path']
        public = S.load(marker.parent / 'frozen_public.json')
        self.assertEqual(set(public['accounts']), set(nr.P.E.ARMS))
        for arm, account in public['accounts'].items():
            db = Path(account['snapshot_path'])
            self.assertEqual(account['source_kind'], 'FROZEN_NATIVE_SQLITE')
            self.assertTrue(account['public_config']['dry_run'])
            self.assertEqual(S.file_hash(db), account['snapshot_sha256'])
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as reader:
                self.assertGreater(reader.execute('SELECT count(*) FROM trades').fetchone()[0], 0, arm)
        deployment = S.load(marker.parent / 'deployment.json')
        self.assertEqual(set(deployment['model_selection']['models']), set(case.rule['execution_pairs']))
        self.assertEqual(case.rule['comparison_scope'], F.NR_CONDITIONAL)
        self.assertNotIn('shadow_arm', case.rule)
        from executor.freqtrade_consumer import ContractError, _current_commission_policy
        from executor.position_policy import dynamic_policy
        directory = case.root / case.rule['package_directory']
        manifest = S.load(directory / 'manifest.json')
        files = {name:(directory / name).read_bytes() for name in manifest['files']}
        scope = dict(environment='LIVE', exchange='binance', account_id='SYNTHETIC',
                     account_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60))
        receipt = _current_commission_policy(manifest, files, scope)
        self.assertEqual(receipt['account_scope'], ['LIVE','binance','SYNTHETIC'])
        with self.assertRaisesRegex(ContractError, '^native_current_commission_policy_binding$'):
            _current_commission_policy(manifest, files, dict(scope, environment='TEST'))

    def test_actual_keyless_strategy_resolver_before_upload_cannot_stand_in_for_a_shadow_round(self):
        from freqtrade import __version__
        from freqtrade.enums import RunMode, TradingMode
        from freqtrade.resolvers import StrategyResolver
        from tests.test_freqai_frozen_strategy import FrozenStrategy
        import pandas as pd

        case = nr.NRReplay()
        case.setUp()
        self.addCleanup(case.doCleanups)
        spec = S.load(case.root / 'config/forward_prepare.json')
        prepared = nr.P.prepare(case.root, **spec)
        self.assertEqual(prepared['state'], 'PREPARED_UNSIGNED', prepared)
        kw = prepared['publish_kwargs']
        self.assertFalse((case.root / 'outbox' / (kw['package_id'] + '.queued')).exists())
        deployment = case.root / kw['outbox_metadata']['deployment_ref']['path']
        config = dict(strategy=kw['strategy_class'], strategy_path=deployment.parent,
                      user_data_dir=case.root, runmode=RunMode.DRY_RUN, trading_mode=TradingMode.FUTURES,
                      dry_run=True, timeframe='1m', stake_currency='USDT', exchange={'name':'binance'})
        strategy = StrategyResolver.load_strategy(config)
        self.assertTrue(strategy.config['dry_run'])
        self.assertEqual(Path(type(strategy).__file__).read_bytes(), kw['files']['strategy.py'])
        data = FrozenStrategy()
        data.setUp()
        bars = data.bars.copy()
        bars['date'] = pd.date_range(end=nr.stamp(11), periods=len(bars), freq='min')
        pairs = S.load(deployment.parent / 'config_fragment.json')['pairs']
        predictions = {}
        for pair in pairs:
            row = strategy.populate_indicators(bars.copy(), {'pair':pair}).iloc[-1]
            self.assertEqual(row['do_predict'], 1)
            predictions[pair] = dict(model=row['qf_frozen_model_version'],prediction=float(row['&-return_60m']))
        original = dict(scope='ISOLATED_RESOLVER_PREDICTIONS_ONLY', engine=__version__, dry_run=True,
                        strategy_sha256=S.digest(kw['files']['strategy.py']), predictions=predictions,
                        model_sha256={p:S.digest(m) for p,m in strategy.model_exports.items()},
                        cost_inputs_sha256=S.digest(strategy.commission_observations), observed_bar_close=nr.stamp(12))
        path = case.root / 'records' / 'probe-shadow-resolver.json'
        S.exclusive(path,S.canonical(original))
        pin = S.file_hash(path)
        case.publish()
        _, symbols = F._nr_replay_source(case.root,case.rule)
        self.assertEqual(original['engine'], case.rule['engine'])
        self.assertEqual(original['strategy_sha256'], case.rule['strategy_sha256'])
        self.assertEqual(original['model_sha256'],{p:S.digest(m) for p,m in symbols['FROZEN_EXPORTS'].items()})
        self.assertEqual(original['cost_inputs_sha256'],S.digest(symbols['COMMISSION_OBSERVATIONS']))
        self.assertEqual(S.file_hash(path),pin)
        self.assertNotIn('shadow_arm',case.rule)  # A cold, exact model has no running native order ledger.
        self.assertEqual(case.rule['comparison_scope'],F.NR_CONDITIONAL)

    def test_stored_feedback_and_exact_inputs_still_need_a_prospective_trusted_reader(self):
        case = joint.JointRound()
        self.addCleanup(case.doCleanups)
        case.build_scenario(register_test_arm=False)
        self.assertEqual(case.rule['comparison_scope'], F.NR_CONDITIONAL)
        self.assertNotIn('shadow_arm', case.rule)
        sources = case.shadow_originals()  # Separate simulated planner invocation and fill costs.
        # Algebraic controls only: never publish this counterfactual registration or feed it to ACK.
        control = copy.deepcopy(case.rule)
        control.update(comparison_scope=F.NR_TWO_PAIR, shadow_arm=dict(
            run_id='isolated-shadow-run', public_config_sha256=S.digest(sources['shadow_config'])))
        def evaluate(raw):
            return F._perform_nr_signal_replay(case.root, case.payload, control, joint_reader=lambda *_: raw)
        self.assertEqual(evaluate(sources)['status'], 'MATCH')
        self.assertEqual(evaluate(case.shadow_originals(exit_quote='99'))['status'], 'MISMATCH')
        partial = dict(sources)
        del partial['shadow_round']
        self.assertEqual(evaluate(partial)['status'], 'INCOMPLETE')
        self.assertEqual(F._perform_nr_signal_replay(case.root, case.payload, control)['status'], 'INCOMPLETE')
        case.close_and_receive()
        # Use the actual default call from SideWork. A raw arm exists in this fixture,
        # but neither a trusted preregistered source nor its default reader is installed.
        self.assertEqual(F.advance_bar_replay(case.root, python='unused', clock=case.after), 'PROGRESS')
        outcome = S.load(case.work / 'decision.json')
        self.assertEqual((outcome['status'], outcome['signal_comparison']), ('INCOMPLETE','CONSISTENT'), outcome)
        self.assertEqual(F.replay_sample_counts(case.root, case.f.package),
                         {'completed':0, 'matched':0, 'paused':False})
        self.assertIsNone(F.advance_bar_replay(case.root, python='unused', clock=case.after))
        self.assertEqual(case.frozen_bytes,(case.rule_path.read_bytes(),case.consumed.read_bytes()))

    def test_a_contended_original_can_be_read_once_after_its_writer_releases_it(self):
        case = joint.JointRound()
        self.addCleanup(case.doCleanups)
        case.setUp()  # Declared provider in this isolated fixture only.
        sources = case.shadow_originals()
        case.close_and_receive()
        archive = case.root / 'records' / 'fixture-shadow-originals'
        for name,raw in sources.items():
            S.exclusive(archive / name,raw)
        lock = case.root / 'state' / '.core-pack.lock'
        def read_originals(*_):
            with S.lock(lock, wait=False):
                return {name:(archive / name).read_bytes() for name in sources}

        # Exercise actual nonblocking flock contention, including the negative result
        # through SideWork's real decision persistence, not a mocked assessment.
        with S.lock(lock):
            F.advance_bar_replay(case.root,python='unused',clock=case.after,nr_joint_reader=read_originals)
            self.assertFalse((case.work / 'decision.json').exists(),
                             'a busy original was consumed as a terminal incomplete comparison')
        self.assertEqual(F.advance_bar_replay(case.root,python='unused',clock=case.after+120,
                                             nr_joint_reader=read_originals),'PROGRESS')
        self.assertEqual(S.load(case.work / 'decision.json')['status'],'MATCH')
        self.assertEqual(F.replay_sample_counts(case.root,case.f.package),
                         dict(completed=1, matched=1, paused=False))
        self.assertIsNone(F.advance_bar_replay(case.root,python='unused',clock=case.after+180,
                                              nr_joint_reader=read_originals))
        self.assertEqual(case.frozen_bytes,(case.rule_path.read_bytes(),case.consumed.read_bytes()))
