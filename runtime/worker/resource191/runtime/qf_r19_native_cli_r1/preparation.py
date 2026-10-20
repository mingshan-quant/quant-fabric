"""Finite parent input preparation. Finite original-format artifact initialization or existing cache.

No CLI/config override or arbitrary task URL is used. Original artifact identity/continuity
validation is reused after bounded original-Hub initialization or existing-cache read. The explicit offline
metadata bundle is fetched from the actual pinned Hub transport, bounded in RAM,
then two fresh claim-owned leaves are exclusive native written under the already
charged finite window. Original public native writer and FT8 branches stay intact.
"""
from copy import deepcopy
import ctypes
import hashlib
import importlib
import json
from pathlib import Path
import re
from urllib.request import Request
from qf_ft9_kernel_parent_r7 import model
from qf_ft9_kernel_parent_r7 import qf_ft9_exact_r4_adapter_r2 as exact_r4

WRITER_SHA='9c4fc453493cba21b3f91b6950a9e2c617ee21cb5eb79e21fcdb9a07fe1aa4e9'
MAX_BUNDLE=1048576
MAX_NATIVE_PAYLOAD=6*1024*1024
ENV_KEYS=frozenset(('QF_FREQTRADE_OFFLINE_METADATA_BUNDLE','QF_FREQTRADE_OFFLINE_METADATA_BUNDLE_SHA256',
 'QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_SHA256','QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_HASH_ALGORITHM',
 'QF_FREQTRADE_OFFLINE_METADATA_REQUIRED_SYMBOLS'))

def config(params,layout):
    # Explicit source defaults are the original public constructor's research
    # values; no manual extras, API/internals blocks or credentials are copied.
    model.need(params.get('exchange','binanceusdm')=='binanceusdm' and params.get('market_type')=='futures' and
      params.get('margin_mode')=='isolated','CONFIG_MARKET')
    return dict(max_open_trades=params.get('max_open_trades',1),stake_currency='USDT',
      stake_amount=params.get('stake_amount',100),dry_run_wallet=params.get('dry_run_wallet',10000),
      tradable_balance_ratio=.99,fiat_display_currency='USD',dry_run=True,dataformat_ohlcv='json',
      dataformat_trades='json',trading_mode='futures',margin_mode='isolated',
      exchange=dict(name='binanceusdm',key='',secret='',ccxt_config={},ccxt_async_config={},
       pair_whitelist=deepcopy(params['pairs']),pair_blacklist=[]),pairlists=[dict(method='StaticPairList')],
      strategy=params['strategy_class'],timeframe=params['timeframe'],timerange=params['timerange'],
      fee=params['fee'],runmode='backtest',export='none',backtest_cache='none',
      user_data_dir=str(layout['user_data_path']),datadir=str(layout['data_path']),strategy_path=str(layout['strategies_path']))

def metadata_contract(params):
    c=params.get('deterministic_validator_metadata')
    model.need(type(c) is dict and c.get('schema_version')=='deterministic_validator_execution_contract_v1' and
      c.get('metadata_bundle_schema_version')=='deterministic_validator_metadata_bundle_v1' and
      c.get('metadata_semantic_class')=='AS_OF_AUTHORITATIVE_SNAPSHOT' and c.get('historical_truth') is False and
      c.get('network_mode')=='offline_replay_fail_closed' and c.get('execution_assumption_semantic_class')=='PRE_REGISTERED_EXECUTION_ASSUMPTION' and
      c.get('fee_source')=='task_explicit_only' and c.get('freqtrade_version_expected')=='2026.9' and
      c.get('contract_hash_algorithm')=='sha256_canonical_json_utf8_sort_keys_compact_v1','METADATA_CONTRACT')
    model.need(c.get('required_symbols')==sorted(set(params['pairs'])) and all(type(c.get(k)) is str and re.fullmatch('[0-9a-f]{64}',c[k]) for k in
      ('bundle_sha256','execution_contract_sha256','raw_exchange_info_sha256')),'METADATA_IDENTITY')
    model.need(model.digest({k:v for k,v in c.items() if k!='execution_contract_sha256'})==c['execution_contract_sha256'],'METADATA_CONTRACT_HASH')
    model.need(type(c.get('bundle_filename')) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{1,120}\\.json',c['bundle_filename']),'METADATA_BASENAME')
    return c

def fetch_bundle(worker,contract,window):
    from qf_typed_resource_heartbeat_r1 import custody
    c=custody();snapshot=c.begin(worker)
    try:
        client=snapshot.client
        model.need(client.base_url.startswith('https://') and client.ssl_context is not None and client.ca_file,'PINNED_METADATA_TLS')
        url=client.base_url+'/api/package/'+contract['bundle_filename']
        request=Request(url,headers={'Authorization':'Bearer '+client.token,'Accept':'application/json'},method='GET')
        window.budget_check()
        with client.open(request,timeout=15) as response:
            model.need(response.status==200 and response.geturl()==url,'METADATA_RESPONSE_OR_REDIRECT')
            raw=response.read(MAX_BUNDLE+1)
        model.need(0<len(raw)<=MAX_BUNDLE and model.sha(raw)==contract['bundle_sha256'],'METADATA_BUNDLE_HASH_OR_BOUND')
        value=model.decode(raw,MAX_BUNDLE)
        model.need(value.get('schema_version')==contract['metadata_bundle_schema_version'] and
          value.get('semantic_class')==contract['metadata_semantic_class'] and value.get('historical_truth') is False and
          value.get('network_mode')==contract['network_mode'],'METADATA_SEMANTICS')
        model.need(c.current(snapshot),'METADATA_TRANSPORT_CHANGED');window.budget_check()
        return raw
    finally:c.close(snapshot)

class WritePhase:
    def __init__(self,prepared):self.prepared=prepared
    def check(self):self.prepared.window.budget_check()

def write_new(prepared,path,raw,*,artifact_payload=False):
    from qf_typed_engine_r1.source import read_source,checked_class,checked_function
    from qf_typed_migration_r2 import finite_execution
    writer=importlib.import_module('qf_d_project_owned_writer')
    read_source(writer.__file__,WRITER_SHA);checked_class(writer,WRITER_SHA,'NativeFile')
    cp=importlib.import_module('qf_d_storage.checkpoint');checked_function(cp,finite_execution.CP_SHA,'plain')
    model.need(type(artifact_payload) is bool,'NATIVE_PAYLOAD_BOUND')
    limit=8*1024*1024 if artifact_payload else MAX_NATIVE_PAYLOAD
    model.need(type(raw) is bytes and 0<len(raw)<=limit,'NATIVE_PAYLOAD_BOUND')
    path=Path(path);cp.plain(path);model.need(path.parent.is_dir() and not path.exists(),'NATIVE_EXCLUSIVE_DESTINATION')
    unit=finite_execution.allocation_unit();bound=((len(raw)+unit-1)//unit)*unit
    prepared.window.occupy('file',path,bound);phase=WritePhase(prepared);phase.check()
    native=writer.NativeFile();amount=ctypes.c_int64(bound);payload=ctypes.create_string_buffer(raw);written=native.w.DWORD()
    handle=native.k.CreateFileW(str(path),0xc0000000,0,None,1,0x80200000,None)
    model.need(handle not in (None,ctypes.c_void_p(-1).value),'NATIVE_CREATE');failure=None;allocated=None
    try:
        phase.check();model.need(native.k.SetFileInformationByHandle(handle,5,ctypes.byref(amount),ctypes.sizeof(amount)),'NATIVE_PREALLOCATE')
        allocated,size=native.info(handle);model.need(0<=allocated<=bound and size==0,'NATIVE_ALLOCATION')
        phase.check();model.need(native.k.WriteFile(handle,payload,len(raw),ctypes.byref(written),None) and written.value==len(raw),'NATIVE_WRITE')
        phase.check();model.need(native.k.FlushFileBuffers(handle),'NATIVE_FLUSH')
        allocated,size=native.info(handle);model.need(0<=allocated<=bound and size==len(raw),'NATIVE_READBACK')
    except BaseException as error:failure=error
    finally:
        try:model.need(native.k.CloseHandle(handle),'NATIVE_CLOSE')
        except BaseException as error:
            if failure is None:failure=error
    if failure is not None:raise failure
    cp.plain(path);phase.check()
    return dict(payload_bytes=len(raw),payload_sha256=model.sha(raw),reserved_data_bytes=bound,actual_file_allocated_bytes=allocated,
      path_sha256=model.sha(str(path).encode()),refund=False,automatic_retry=False)

def prepare_inputs(prepared,expected):
    from qf_typed_migration_r2 import ft8_private,loaded
    # Original authenticated identity, transport hashes and continuity semantics
    # execute in the accepted readonly cache consumer; no new artifact schema.
    loaded.module(ft8_private)
    cache=ft8_private.load('qf_d_ft2026_8_cached_artifact')
    from qf_ft9_kernel_parent_r7 import artifact
    loaded.module(artifact)
    retained=artifact.materialize(prepared,cache)
    layout=prepared.io.layout(prepared.task['params']);layout['data_path']=Path(retained['prepared']['data_root'])
    params=prepared.task['params'];contract=metadata_contract(params)
    cfg=exact_r4.add_public_pricing_defaults(config(params,layout),params)
    # Parent validates the same fixed finite source shape without importing the
    # child flat codec namespace into the parent or changing public modules.
    from qf_ft9_kernel_parent_r7.kernel_r6 import qf_ft9_finite_plan_r5 as finite
    runtime=deepcopy(prepared.route);runtime['layout']={k:str(v) for k,v in layout.items()}
    finite.finite_plan(cfg,params,runtime)
    raw_strategy=finite.strategy_source(params);raw_bundle=fetch_bundle(prepared.worker,contract,prepared.window)
    strategy_path=Path(layout['strategies_path'])/params['strategy_file_name']
    meta_dir=Path(layout['backtest_results_path'])/'.qf_meta'/model.digest(expected)[:24]
    prepared.window.mkdir(meta_dir);bundle=meta_dir/'bundle.json'
    writes=[write_new(prepared,strategy_path,raw_strategy),write_new(prepared,bundle,raw_bundle)]
    env=dict(QF_FREQTRADE_OFFLINE_METADATA_BUNDLE=str(bundle),QF_FREQTRADE_OFFLINE_METADATA_BUNDLE_SHA256=contract['bundle_sha256'],
      QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_SHA256=contract['execution_contract_sha256'],
      QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_HASH_ALGORITHM=contract['contract_hash_algorithm'],
      QF_FREQTRADE_OFFLINE_METADATA_REQUIRED_SYMBOLS=json.dumps(params['pairs'],separators=(',',':')))
    from .contract import cli_config
    cli_path=meta_dir/'native-cli-config.json'
    writes.append(write_new(prepared,cli_path,model.encoded(cli_config(cfg))))
    runtime['r19_cli_config_path']=str(cli_path)
    spec=dict(mode=model.MODE,config=cfg,params=deepcopy(params),runtime_binding=runtime,source_context=deepcopy(expected))
    return spec,env,dict(schema='FT9_finite_parent_inputs_r7',writes=writes,retained_artifact=retained,
      no_new_data_materialization=retained.get('initialization') is None,config_persisted=True,refund=False,automatic_retry=False)

def environment(value,io):
    model.need(type(value) is dict and set(value)==ENV_KEYS and all(type(v) is str and len(v)<=4096 for v in value.values()),'METADATA_ENV')
    path=Path(value['QF_FREQTRADE_OFFLINE_METADATA_BUNDLE'])
    model.need(any(Path(root)==path or Path(root) in path.parents for root in io.scope['persistent_roots']),'METADATA_ENV_D_SCOPE')
    return True


def persist_capture(prepared,capsule,expected):
    # Complete capsule stays in its original D claim, never in a 512KiB CP or
    # unbounded result/ACK envelope. Reference is explicit v2, not old V1 data.
    directory=Path(prepared.io.active['paths']['evidence_outbox'])
    prepared.window.mkdir(directory)
    path=directory/('source-capsule-'+model.digest(expected)[:24]+'.zip')
    receipt=write_new(prepared,path,capsule)
    return dict(schema='typed_FT9_native_source_capsule_reference_v2',path=str(path),
      bytes=len(capsule),sha256=model.sha(capsule),context=expected,write_receipt=receipt,
      old_content_addressed_file_replaced=False,old_charge_released=False)
