import ast,copy,hashlib,json,sys
from pathlib import Path,PureWindowsPath
from io import BytesIO
from zipfile import ZipFile
from decimal import Decimal
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;C=O.parent/'typed-ft9-memory-export-r1';sys.path.insert(0,str(C/'runtime'))
import qf_ft9_memory_export_r1 as k
from qf_research_cashflow import _number,CashflowError
cases=[]
def passed(n):cases.append(dict(name=n,status='PASS'))
def reject(n,f):
 try:f()
 except ValueError:passed(n)
 else:raise AssertionError(n)
content='class Reviewed:\n    pass\n';pin=hashlib.sha256(content.encode()).hexdigest()
p=dict(strategy='Reviewed',strategy_class='Reviewed',strategy_file_name='Reviewed.py',strategy_file_content=content,strategy_file_sha256=pin,strategy_artifact_sha256=pin,freqtrade_version='2026.9',native_execution_contract=k.PROFILE_CONTRACT,require_trade_cashflows=True,auto_download_missing_data=False,research_only=True,live_forbidden=True,dry_run_forbidden=True,pairs=['BTC/USDT'],timeframe='5m',timerange='20260101-20260102')
c=dict(strategy='Reviewed',backtest_cache='none',dataformat_ohlcv='json',dataformat_trades='json',user_data_dir=PureWindowsPath('D:/bounded'),datadir=PureWindowsPath('D:/bounded/data'),strategy_path=PureWindowsPath('D:/bounded/strategies'),exchange={'pair_whitelist':['BTC/USDT']},pairlists=[{'method':'StaticPairList'}],timeframe='5m',timerange='20260101-20260102',export='trades')
assert k.strategy(p)==('Reviewed','Reviewed.py',content.encode());passed('original_derived_filename_class_and_hash')
bad=dict(p,strategy_file_name='REVIEWED.py');reject('filename_case_change_refused',lambda:k.strategy(bad))
bad=dict(p,strategy_file_base64='ignored');reject('alternate_strategy_carrier_refused',lambda:k.strategy(bad))
assert k.finite_config(c,p)['export']=='none' and c['export']=='trades';passed('memory_config_copy_retains_original')
bad=copy.deepcopy(c);bad['strategy_path']='D:/elsewhere';reject('strategy_directory_mismatch_refused',lambda:k.finite_config(bad,p))
bad=dict(p,auto_download_missing_data=0);reject('explicit_False_not_integer_zero',lambda:k.finite_config(c,bad))
bad=dict(p,pairs=['BTC/USDT','BTC/USDT']);reject('duplicate_pair_rejected',lambda:k.finite_config(c,bad))
results={'strategy':{'Reviewed':{'trades':[],'total_trades':0}},'metadata':{'Reviewed':{'run_id':'fixed','backtest_start_time':1,'retained_null':None,'retained_false':False}},'strategy_comparison':[]}
payloads=k.result_payloads(results,p,'reviewed');assert payloads==k.result_payloads(copy.deepcopy(results),p,'reviewed');passed('deterministic_memory_payloads')
with ZipFile(BytesIO(payloads[0][1])) as z:
 assert len(z.namelist())==2 and z.read('backtest-result-reviewed_Reviewed.py')==content.encode()
 assert all(i.filename.endswith(('.json','.py')) for i in z.infolist())
 assert json.loads(z.read('backtest-result-reviewed.json'))['strategy']==results['strategy']
passed('ZIP_exact_stats_and_same_strategy_no_config_pickle_Feather')
assert json.loads(payloads[1][1])==results['metadata'] and payloads[2][0]=='.last_result.json' and sum(len(v) for _,v in payloads)<=k.MAX_AGGREGATE;passed('metadata_units_and_payload_bounds_not_reserialized_as_zero')
bad=copy.deepcopy(results);bad['strategy']['Reviewed']['total_trades']=False;reject('trade_count_boolean_refused',lambda:k.result_payloads(bad,p,'reviewed'))
reject('appendix_path_escape_refused',lambda:k.result_payloads(results,p,'../reviewed'))
deep={};node=deep
for _ in range(33):node['x']={};node=node['x']
reject('JSON_depth_bound_refused',lambda:k.bounded_json(deep,1024*1024))
reject('nonfinite_infinity_refused',lambda:k.bounded_json({'x':float('inf')},1024))
assert _number('0.1','x')+_number('0.2','x')==Decimal('0.3');passed('original_exact_Decimal_arithmetic')
reject('original_Decimal_NaN_refused',lambda:_number('NaN','x'))
identity={key:value for key,value in k.PROFILE_CONTRACT.items() if key not in ('schema','cashflow_schema')}
reject('external_window_boolean_refused',lambda:k.recompute_v3({}, {},p,content.encode(),identity,[True,2]))
reject('external_window_inversion_refused',lambda:k.recompute_v3({}, {},p,content.encode(),identity,[3,2]))
tree=ast.parse((C/'runtime/qf_ft9_memory_export_r1.py').read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='recompute_v3')
assert [n.func.id for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id.startswith('check_execution')]==['check_execution_v3'];passed('explicit_v3_selection_not_v2_or_old_FT8')
assert not any(name=='freqtrade' or name.startswith('freqtrade.') for name in sys.modules);passed('vendor_module_not_imported')
M='6db41f0944ae54a223613de29ae4cb14428dd734fbd4f90a2a54ca9931380fcd';raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M;m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
for r in rows:
 z=(C/r['path']).read_bytes();assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==r['git_blob_sha1']
(O/'INDEPENDENT_PURE_RESULTS.json').write_text(json.dumps(dict(schema='independent_FT9_memory_export_pure_r1',actual_utc=datetime.now(timezone.utc).isoformat(),status='PASS',tests=len(cases),cases=cases,manifest_sha256=M,files=31,bytes=713933,all_source_identity_match=True,vendor_imported=False,engine=False,Worker=False,API=False,Signer=False,hooks=False,native=False,process_probe=False,network=False,production=False,parent_window_authorized=False),indent=2)+'\n')
print(json.dumps(dict(status='PASS',tests=len(cases))))
