"""Finite Host quote bridge checks, no Docker or production state."""
import base64,hashlib,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from producer import macos_resident_host as host
try:
    from tests.test_research_fee_snapshot import raw_quote,core
except ModuleNotFoundError:
    from test_research_fee_snapshot import raw_quote,core
from qf.runtime.mini import node_runtime_v1 as node


class ResearchFeeHostBridge(unittest.TestCase):
    def test_real_isolated_guest_script_reads_original_transport_and_source_manifest(self):
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); target=root/'producer'
            shutil.copytree(source/'producer',target,ignore=shutil.ignore_patterns('__pycache__'))
            for name in node.SOURCE_FILES:
                if name.startswith('core/producer/'):
                    dst=root/node.installed_source_name(name);dst.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source/name,dst)
            shutil.copyfile(source/'producer/contract_v1.py',target/'signed_wire_contract_v1.py')
            for name in ('handoff','state/candidate_execution_commission','inbox/execution_commission'):
                (root/name).mkdir(parents=True,exist_ok=True)
            (root/'state/.core-pack.lock').write_bytes(b'')
            raw=raw_quote();digest=host.sha(raw);(root/'state/candidate_execution_commission/CURRENT.json').write_bytes(raw)
            (root/'handoff/HANDOFF.json').write_text(json.dumps({'producer_id':'synthetic'}))
            (root/'inbox/execution_commission'/f'{digest}.json').write_bytes(raw)
            offer={'state':'AVAILABLE','bytes':len(raw),'sha256':digest,'body_base64':base64.b64encode(raw).decode()}
            wire=host.wire({'producer_id':'synthetic','execution_commission_candidate':offer});wh=host.sha(wire)
            wirepath=f'inbox/execution_commission/{wh}.http.json';(root/wirepath).write_bytes(wire)
            scope={'account_scope':['LIVE','binance','fixture'],'reader_source_commit':'a'*40}
            pairs=['ETH/USDT:USDT','BNB/USDT:USDT']
            receipt={'scope_sha256':core.digest({'scope':scope,'producer_id':'synthetic','template':{'registered_rule_pairs':pairs}}),
                     'original_ref':{'bytes':len(raw),'sha256':digest},
                     'transport_ref':{'path':wirepath,'bytes':len(wire),'sha256':wh,
                       'proof':{'http_content_encoding':'identity','http_wire_sha256':wh,'http_wire_bytes':len(wire),
                                'path':'/api/research/status','request_sha256':'a'*64}}}
            (root/'state/native_execution_commission_candidate.json').write_bytes(host.wire(receipt))
            module=target/'research_fee_snapshot.py';mh=host.sha(module.read_bytes())
            manifest=host.wire({'files':{'producer/research_fee_snapshot.py':{'sha256':mh}}})
            (root/'NODE_SOURCE_MANIFEST.json').write_bytes(manifest)
            config=b'config';writer='a'*64
            request={'at':'2026-12-06T01:00:00+00:00','pairs':pairs,'authorized_pairs':pairs,
                     'producer':'synthetic','scope':scope}
            observed=[]
            def call(args,**kwargs):
                script=args[-1].replace('/qf/runtime',str(root))
                result=subprocess.run([sys.executable,'-I','-B','-c',script],input=kwargs['input'],capture_output=True)
                observed.append(result);return result
            with patch.object(host,'active_research_config',return_value=(writer,config)),patch.object(host,'MANIFEST',host.sha(manifest)):
                result=host.read_research_fee_quote(call,'qf-test',host.sha(config),request)
                self.assertEqual(result.get('state'),'QUOTE_BRIDGE',observed[-1].stderr.decode())
                self.assertEqual(result['base_fee_bps'],'5.0000')
                with patch.object(host,'MANIFEST','0'*64):
                    self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
                # Exercise the actual Host binding and original attempt/receipt
                # in the engine image; the call transport remains an isolated subprocess.
                sys.path.insert(0,str(source/'tools'))
                import run_research_block as runner
                from datetime import datetime,timezone
                class FixedDatetime(datetime):
                    @classmethod
                    def now(cls,tz=None): return cls(2026,12,6,1,tzinfo=timezone.utc)
                bundle=root/'coarse';bundle.mkdir();(bundle/'COARSE.json').write_text(json.dumps({'pools':[['ETHUSDT','BNBUSDT']]}))
                coarse=object.__new__(host.CoarseBlocks);coarse.bundle=bundle;coarse.volume='qf-test';coarse.call=call
                coarse.pins={'config/node_research.json':host.sha(config)};coarse.state_root=root/'coarse-state'
                coarse.fee_quote={'scope':scope,'producer':'synthetic','authorized_pairs':pairs,'candidate_fee_stage':True}
                state={};args=['runner','--fee-bps','35']
                with patch.object(host,'datetime',FixedDatetime):
                    bound=coarse.maybe_bind_fee(args,state)
                    with patch.object(host,'read_research_fee_quote',return_value={'state':'UNKNOWN'}):
                        unknown={};self.assertEqual(coarse.maybe_bind_fee(args,unknown),args)
                        self.assertEqual(unknown['research_fee_quote_state'],'UNKNOWN')
                self.assertEqual(bound[bound.index('--fee-bps')+1],'5.0000')
                pin=bound[bound.index('--fee-binding-sha256')+1]
                self.assertEqual(state['research_fee_binding_sha256'],pin)
                spec={'generator':'xs_grid','window':['2026-01-01','2026-02-01'],
                      'pool':['ETHUSDT','BNBUSDT'],'fee_bps':5.0}
                block={'spec':spec,'block_id':runner._sha(spec)}
                (coarse.state_root/'receipts').mkdir()
                child='qf-coarse-'+'1'*32;host_path=root/'HOST_STATE.json'
                host_path.write_bytes(host.wire({'pit_archive':{'coarse_blocks':{'status':'RUNNING','pid':os.getpid(),
                    'child_identity':child,'research_fee_binding_sha256':pin}}}))
                proof=runner.fee_host_state(coarse.state_root,host_path,'coarse_blocks',child,pin,os.getpid())
                with self.assertRaisesRegex(ValueError,'block_fee_host_state_invalid'):
                    runner.fee_host_state(coarse.state_root,host_path,'coarse_blocks',child,'0'*64,os.getpid())
                with patch.object(runner,'inputs_of',return_value=('f'*64,None)),patch.object(runner,'_utc',return_value='2026-12-06T01:00:00Z'),patch.object(runner,'datetime',FixedDatetime):
                    pending=runner.start_attempt(coarse.state_root,block,{}, {},pin,proof)
                self.assertEqual(pending['fee_binding_sha256'],pin)
                with patch.object(runner,'list_survivors',return_value=[]),patch.object(runner,'credited_ids',return_value={}):
                    completed=runner.recover_attempt(coarse.state_root,[])
                self.assertEqual(completed[0]['attempt_start']['fee_binding_sha256'],pin)

    def test_only_pinned_unique_writer_is_queried_and_failure_is_unknown(self):
        request = {'at': '2026-12-06T01:00:00+00:00','pairs':['ETH/USDT:USDT'],
                   'authorized_pairs':['ETH/USDT:USDT'],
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
            self.assertEqual(json.loads(calls[0][1]['input']),dict(request,manifest_sha256=host.MANIFEST))
            calls.clear()
            self.assertEqual(host.read_research_fee_quote(call,'qf-test','0'*64,request),{'state':'UNKNOWN'})
            self.assertEqual(calls,[])
            document=json.loads(raw)
            for row in document['original_sources']:row.pop('http_status')
            omitted=json.dumps(document,sort_keys=True).encode()
            response.update(source_base64=base64.b64encode(omitted).decode(),source_bytes=len(omitted),source_sha256=host.sha(omitted))
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request)['state'],'QUOTE_BRIDGE')
            document['original_sources'][0]['http_status']=503
            rejected=json.dumps(document,sort_keys=True).encode()
            response.update(source_base64=base64.b64encode(rejected).decode(),source_bytes=len(rejected),source_sha256=host.sha(rejected))
            self.assertEqual(host.read_research_fee_quote(call,'qf-test',host.sha(config),request),{'state':'UNKNOWN'})
            response.update(source_base64=base64.b64encode(raw).decode(),source_bytes=len(raw),source_sha256=host.sha(raw))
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
