"""Finite Host quote bridge checks, no Docker or production state."""
import base64,json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from producer import macos_resident_host as host
from tests.test_research_fee_snapshot import raw_quote


class ResearchFeeHostBridge(unittest.TestCase):
    def test_only_pinned_unique_writer_is_queried_and_failure_is_unknown(self):
        request = {'at': '2026-12-06T01:00:00+00:00','pairs':['ETH/USDT:USDT'],
                   'authorized_pairs':['ETH/USDT:USDT'],'module_sha256':'a'*64,
                   'producer':'synthetic','scope':{'account_scope':['LIVE','binance','fixture'],
                                                   'reader_source_commit':'a'*40}}
        writer, config = 'a'*64, b'original config'
        raw=raw_quote()
        response={'state':'QUOTE_BRIDGE','source_base64':base64.b64encode(raw).decode(),
                  'source_bytes':len(raw),'source_sha256':host.sha(raw),'pairs':request['pairs'],
                  'authorized_pairs':request['authorized_pairs'],'candidate_fee_stage':True,
                  'as_of':request['at'],'actual_costs':'UNKNOWN','base_fee_bps':'5.0000'}
        calls=[]
        def call(args, **kwargs):
            calls.append((args,kwargs))
            return SimpleNamespace(returncode=0,stdout=json.dumps(response).encode())
        with patch.object(host,'active_research_config',return_value=(writer,config)):
            result=host.read_research_fee_quote(call,'qf-test',host.sha(config),request)
            self.assertEqual(result['state'],'QUOTE_BRIDGE')
            self.assertEqual(calls[0][0][:4],['exec','-i',writer,'python'])
            self.assertEqual(json.loads(calls[0][1]['input']),request)
            calls.clear()
            self.assertEqual(host.read_research_fee_quote(call,'qf-test','0'*64,request),{'state':'UNKNOWN'})
            self.assertEqual(calls,[])
            response['base_fee_bps']='0.01'
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
            response['base_fee_bps']='5.0000'
            fake=b'synthetic raw not a quote'
            response.update(source_base64=base64.b64encode(fake).decode(),source_bytes=len(fake),source_sha256=host.sha(fake))
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
            response['source_sha256']='0'*64
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
        with patch.object(host,'active_research_config',return_value=None):
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
        with patch.object(host,'active_research_config',return_value=(writer,config)):
            def bad(*args,**kwargs): return SimpleNamespace(returncode=1,stdout=b'')
            self.assertEqual(host.read_research_fee_quote(bad,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
