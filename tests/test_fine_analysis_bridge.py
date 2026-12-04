import copy
import unittest
from unittest.mock import patch
from producer import fine_analysis_bridge as bridge

class FineBridgeTest(unittest.TestCase):
    def setUp(self):
        self.row = {'origin': {'record_id':'origin'}, 'result': {'record_id':'result', 'result': {'output': {
            'scope':'NATIVE_RULE_COST_SCENARIO', 'economic_qualification':'NOT_GRANTED',
            'coarse_replay': {'fee_multiplier':2, 'packet_sha256':'packet'},
            'metrics': {'trades':51, 'Absolute profit':13.6, 'Absolute drawdown':64.4},
            'evidence': {'artifact': {'path':'/original', 'bytes':1, 'sha256':'archive'}}}}},
            'latest': {'record_id':'terminal', 'result': {'state':'DECIDED', 'recipe_key':'recipe',
                'decision': {'action':'CONTINUE_NEXT_READY', 'economic_qualification':'NOT_GRANTED'}}}}
        self.read = patch.object(bridge.F, '_offline_records', side_effect=lambda *a,**kw: ({'trial':copy.deepcopy(self.row)}, {'count':0,'examples':[]}))
        self.pin = patch.object(bridge.H, 'pinned', return_value='/original')
        self.read.start(); self.pin.start(); self.addCleanup(self.read.stop); self.addCleanup(self.pin.stop)
    def request(self): return bridge.request_for_terminal('/root','trial',minimum_trades=30)
    def test_stable_and_never_qualified(self):
        a=self.request(); self.assertEqual(a,self.request()); self.assertEqual(a['lookahead'],'NOT_EXECUTED');self.assertEqual(a['economic_qualification'],'NOT_GRANTED')
    def test_gate_fee_trades_profit_and_decision(self):
        out=self.row['result']['result']['output']
        for parent,key,value in ((out['coarse_replay'],'fee_multiplier',1),(out['metrics'],'trades',29),
                                  (out['metrics'],'Absolute profit',0),(self.row['latest']['result'],'state','RUNNING')):
            old=parent[key];parent[key]=value
            with self.assertRaises(ValueError):self.request()
            parent[key]=old
    def test_missing_or_changed_report_rejected(self):
        with patch.object(bridge.H,'pinned',side_effect=ValueError('historical_input_changed')):
            with self.assertRaisesRegex(ValueError,'historical_input_changed'):self.request()
    def test_original_chain_failure_propagates(self):
        with patch.object(bridge.F,'_offline_records',side_effect=ValueError('offline_recipe_already_registered')):
            with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):self.request()
