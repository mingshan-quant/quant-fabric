import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'executor'/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
E=module('execution_environment');K=module('live_credentials_v1')


class ExecutionNamespace(unittest.TestCase):
    def test_environment_and_database_are_explicit(self):
        live={'mode':'LIVE','account_gate_scope':{'environment':'LIVE','live_enabled':True}}
        self.assertEqual(E.environment(live),'LIVE');self.assertFalse(E.dry_run(live))
        self.assertEqual(E.database_name(live),'trades.live.sqlite')
        self.assertEqual(E.database_name({'mode':'DRYRUN'}),'trades.dryrun.sqlite')
        for value in ({},{'mode':'TEST'},{'mode':'LIVE'},{'mode':'LIVE','account_gate_scope':{'environment':'TEST','live_enabled':True}}):
            with self.subTest(value=value),self.assertRaises(ValueError):E.environment(value)

    def test_order_ids_do_not_infer_or_cross_environments(self):
        self.assertTrue(E.order_id_valid('dry_run_ETH/USDT:USDT_1'))
        self.assertFalse(E.order_id_valid('123456'))
        self.assertTrue(E.order_id_valid('123456','LIVE'))
        for v in ('dry_run_1','0','-1','1/2','1.0',123,'１２３'):
            self.assertFalse(E.order_id_valid(v,'LIVE'))

    def test_boolean_exchange_mode_is_bound(self):
        live={'mode':'LIVE','account_gate_scope':{'environment':'LIVE','live_enabled':True}}
        self.assertTrue(E.exchange_mode_matches(live,{'dry_run':False}))
        for v in (True,0,None,'false'):
            self.assertFalse(E.exchange_mode_matches(live,{'dry_run':v}))


class CredentialParsing(unittest.TestCase):
    def test_existing_env_or_key_only_json_without_interpolation(self):
        self.assertEqual(K.parse(b'export FREQTRADE__EXCHANGE__KEY="fixture-key"\nFREQTRADE__EXCHANGE__SECRET=fixture-secret\nOTHER=never-forwarded\n'),{'key':'fixture-key','secret':'fixture-secret'})
        self.assertEqual(K.parse(b'{"exchange":{"key":"fixture-key","secret":"fixture-secret"}}'),{'key':'fixture-key','secret':'fixture-secret'})

    def test_secret_overlay_cannot_change_execution_configuration(self):
        for raw in (b'{"exchange":{"key":"fixture","secret":"fixture"},"dry_run":false}',b'{"key":"a","key":"b","secret":"c"}',b'BINANCE_KEY=$OTHER\nBINANCE_SECRET=x\n',b'BINANCE_KEY=x\nBINANCE_KEY=y\nBINANCE_SECRET=z\n'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):K.parse(raw)


if __name__=='__main__':unittest.main()
