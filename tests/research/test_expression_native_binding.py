"""Synthetic research-only bindings; never enqueue or claim a formal item."""
import copy, hashlib, json, unittest
from unittest.mock import patch
from qf.research import runtime_context_v1 as R
from producer import expression_reference_runner_v1 as B

def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
def sha(value):return hashlib.sha256(value).hexdigest()

class NativeExpressionBinding(unittest.TestCase):
    def setUp(self):
        self.source=b'class QFExpressionPanel:\n    pass\n';self.pit=b'synthetic pit';self.config=encoded({'dry_run':True,'timeframe':'1h','trading_mode':'futures','fee':0.007})
        self.packet=encoded({'source_fee_per_side':0.0035,'rebalance_points':[{'decision_candle_open_ms':3600000,'executable_open_ms':7200000,'long':['BTCUSDT'],'short':['ETHUSDT']} ]})
        self.body={'schema':'qf.expression-profile-inputs.v1','engine':'2026.11','pins':{'original_source':sha(self.source),'execution_config':sha(self.config),'packet':sha(self.packet),'pit':sha(self.pit)},'state':'PREPARED_UNREGISTERED','economic_qualification':'NOT_GRANTED'}
        self.profile=dict(self.body,profile_id=sha(encoded(self.body)))
        self.source_patch=patch.object(B,'ORIGINAL_B_SHA256',sha(self.source));self.source_patch.start();self.addCleanup(self.source_patch.stop)
        self.config_patch=patch.object(B,'ORIGINAL_CONFIG_SHA256',sha(self.config));self.config_patch.start();self.addCleanup(self.config_patch.stop)
        self.packet_patch=patch.object(R,'_EXPRESSION_B_PACKET_SHA256',sha(self.packet));self.packet_patch.start();self.addCleanup(self.packet_patch.stop)
        self.pit_patch=patch.object(R,'_EXPRESSION_B_PIT_SHA256',sha(self.pit));self.pit_patch.start();self.addCleanup(self.pit_patch.stop)
    def bind(self):return R._expression_isolated_binding(self.profile,self.packet,self.pit,self.source,self.config)
    def test_deterministic_research_only_with_source_fee_and_clock(self):
        binding=self.bind();self.assertEqual(binding,self.bind())
        self.assertEqual(binding['qualification'],'NOT_GRANTED');self.assertEqual(binding['writer'],'NOT_CONNECTED')
        self.assertEqual(binding['points'][0]['executable_open_ms'],7200000)
    def test_tamper_and_repinned_alternate_source_rejected(self):
        self.source+=b' altered';self.profile['pins']['original_source']=sha(self.source)
        body={k:v for k,v in self.profile.items() if k!='profile_id'};self.profile['profile_id']=sha(encoded(body))
        with self.assertRaises(ValueError):self.bind()
    def test_zero_fee_and_unclosed_clock_rejected_even_when_repinned(self):
        for field in ('fee','clock'):
            with self.subTest(field=field):
                config=json.loads(self.config);packet=json.loads(self.packet)
                if field=='fee':config['fee']=0
                else:packet['rebalance_points'][0]['executable_open_ms']=3600000
                cfg=encoded(config);pkt=encoded(packet);profile=copy.deepcopy(self.profile)
                profile['pins']['execution_config']=sha(cfg);profile['pins']['packet']=sha(pkt)
                body={k:v for k,v in profile.items() if k!='profile_id'};profile['profile_id']=sha(encoded(body))
                with patch.object(B,'ORIGINAL_CONFIG_SHA256',sha(cfg)), patch.object(R,'_EXPRESSION_B_PACKET_SHA256',sha(pkt)):
                    with self.assertRaises(ValueError):R._expression_isolated_binding(profile,pkt,self.pit,self.source,cfg)
    def test_mutated_pit_rejected(self):
        self.pit+=b'changed'
        with self.assertRaises(ValueError):self.bind()
    def test_fixed_renderer_preserves_source_and_uses_node_class_name(self):
        result=R._expression_isolated_renderer(self.profile,self.packet,self.pit,self.source,self.config)
        self.assertEqual(result,R._expression_isolated_renderer(self.profile,self.packet,self.pit,self.source,self.config))
        self.assertTrue(result['source'].startswith(self.source.decode()))
        self.assertRegex(result['strategy_class'],r'^QFThinNR[0-9a-f]{16}$')
        self.assertEqual(result['source_sha256'],sha(result['source'].encode()))
        self.assertEqual(result['lookahead'],'UNKNOWN');self.assertEqual(result['recursive'],'UNKNOWN')
        self.assertEqual(result['qualification'],'NOT_GRANTED')
        env={};exec(result['source'],env);self.assertTrue(issubclass(env[result['strategy_class']],env['QFExpressionPanel']))
    def test_renderer_rejects_changed_original(self):
        with self.assertRaises(ValueError):R._expression_isolated_renderer(self.profile,self.packet,self.pit,self.source+b'x',self.config)
    def test_missing_unknown_and_c_not_claimed(self):
        self.profile['economic_qualification']='GRANTED'
        with self.assertRaises(ValueError):self.bind()
        self.profile.pop('profile_id')
        with self.assertRaises(ValueError):self.bind()
