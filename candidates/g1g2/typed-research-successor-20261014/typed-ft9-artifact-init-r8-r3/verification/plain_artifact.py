"""Private pure artifact frames/ZIP and source AST; never native materialize."""
import ast,hashlib,io,json,sys,zipfile
from pathlib import Path
sys.dont_write_bytecode=True
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'runtime'))
from qf_ft9_kernel_parent_r7 import artifact as a,model
p={'candidate_id':'synthetic-not-live','pairs':['ETH/USDT:USDT'],'timeframe':'5m','timerange':'20261013-20261014','required_components':['ohlcv']}
name='data/futures/ETH_USDT_USDT-5m-futures.json';data=b'[[1791849600000,1,2,1,2,3]]'
m={'schema_version':'quant_fabric_research_input_artifact_v1','artifact_id':'synthetic-artifact','artifact_version':'v1','research_identity':a.identity(p),'source_mode':'hub_prepared_offline','producer_node':'cloud-hub-01','consumer_nodes':['synthetic-node'],'source_identity':'hub_retained_research_archive','source_provenance':'synthetic fixture not live','acquisition':{'method':'hub_prepared_from_retained_archive','network_fetch_during_packaging':False,'acquired_at_utc':'2026-10-13T00:00:00+00:00'},'semantic_separation':{'file_integrity':'transport/member hashes','data_completeness':'consumer continuity or declared exclusion semantics','time_semantic_validity':'UTC boundaries and declared cadence/event semantics','research_identity_validity':'task-bound identity hash','economic_evidence':'not_proven_by_artifact'},'time_semantics':{'timezone':'UTC','boundary':'start_inclusive_end_exclusive_utc_v1'},'completeness_policy':'complete','duplicate_policy':'reject','missing_data_policy':'reject','fill_policy':'forbidden','components':[{'component':'ohlcv','pair':'ETH/USDT:USDT','timeframe':'5m','expected_cadence_ms':300000,'coverage':{'start_inclusive_ms':1791849600000,'end_exclusive_ms':1791936000000},'first_timestamp_ms':1791849600000,'last_timestamp_ms':1791849600000,'data_completeness':'complete','artifact_path':name,'artifact_type':'freqtrade_json_rows_v1','sha256':model.sha(data),'row_count':1}]}
def bundle(manifest,content,leaf=name):
 raw=model.encoded(manifest);b=io.BytesIO()
 with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr('manifest.json',raw);z.writestr(leaf,content)
 zipraw=b.getvalue();s={'artifact_id':'synthetic-artifact','artifact_version':'v1','bundle_sha256':model.sha(zipraw),'manifest_sha256':model.sha(raw)}
 return zipraw,raw,s
raw,man,s=bundle(m,data);out,files=a.unpack(raw,man,s,p,'synthetic-node');assert files==[(name,data)]
cases=['original_format_bounded_transport_identity_only_not_final_semantic_acceptance']
for label,leaf in [('traversal','data/futures/../../secret.json'),('alternate_dir','data/other/xx.json'),('double_slash','data/futures//xx.json'),('dot_segment','data/futures/./xx.json'),('reserved','data/futures/CON.json')]:
 mm=json.loads(json.dumps(m));mm['components'][0]['artifact_path']=leaf;raw,man,s=bundle(mm,data,leaf)
 try:a.unpack(raw,man,s,p,'synthetic-node')
 except ValueError:pass
 else:raise AssertionError(label)
 cases.append(label)
for label,change in [('wrong_identity',{'research_identity':{}}),('wrong_consumer',{'consumer_nodes':['other']}),('wrong_source',{'source_identity':'untrusted'}),('missing_original_schema',{'acquisition':None})]:
 raw,man,s=bundle(dict(m,**change),data)
 try:a.unpack(raw,man,s,p,'synthetic-node')
 except ValueError:pass
 else:raise AssertionError(label)
 cases.append(label)
short=b'[[1791849600000,1]]';mm=json.loads(json.dumps(m));mm['components'][0]['sha256']=model.sha(short)
raw,man,s=bundle(mm,short)
try:a.unpack(raw,man,s,p,'synthetic-node')
except ValueError:pass
else:raise AssertionError('row_minimum6')
cases.append('original_loader_row_minimum6')
huge=model.encoded({'unused':0})
huge=json.dumps([[1791849600000,2**1024,1,1,1,1]]).encode();mm=json.loads(json.dumps(m));mm['components'][0]['sha256']=model.sha(huge)
raw,man,s=bundle(mm,huge)
try:a.unpack(raw,man,s,p,'synthetic-node')
except ValueError:pass
else:raise AssertionError('original_float_overflow')
cases.append('original_float_overflow_prewrite_refusal')
raw,man,s=bundle(m,b'[[0,NaN]]')
try:a.unpack(raw,man,s,p,'synthetic-node')
except ValueError:pass
else:raise AssertionError('member drift')
cases.append('member_hash_drift_refused')
assert a.url_allowed('https://hub.invalid/api/research-artifact/qf_research_artifact_synthetic.zip','https://hub.invalid')
for url in ('http://hub.invalid/api/research-artifact/qf_research_artifact_synthetic.zip','https://other.invalid/api/research-artifact/qf_research_artifact_synthetic.zip','https://hub.invalid/api/research-artifact/../xx.zip','https://hub.invalid/api/research-artifact/qf_research_artifact_synthetic.zip?token=x'):
 assert not a.url_allowed(url,'https://hub.invalid')
cases.append('pinned_https_authority_endpoint_no_query_no_redirect')
src=(R/'runtime/qf_ft9_kernel_parent_r7/artifact.py').read_text();prep=(R/'runtime/qf_ft9_kernel_parent_r7/preparation.py').read_text();contract=(R/'runtime/qf_typed_migration_r2/contract.py').read_text()
assert src.index("final/'.materialization.json'")>src.index("[('transport.zip',bundle)")
assert src.index('complete_original_readonly_validation=True')>src.index("result=cache.existing_artifact")
assert 'shutil.rmtree' not in src and 'os.replace' not in src and 'automatic_retry=False' in src
assert "12 if version=='2026.9'" in contract and 'MAX_FILES = 6' in contract and 'RESERVATION_BYTES = 96 * 1024**2' in contract
assert '8*1024*1024 if artifact_payload else MAX_NATIVE_PAYLOAD' in prep and 'prepared.window.occupy' in prep
cases.append('marker_last_full_original_validation_no_cleanup_or_rename_and_explicit_numeric_plan')
assert 3*a.MAX_ZIP+3*a.MAX_EXPANDED+2*1048576+8192<64*1024*1024
cases.append('original_cached_reader_three_zip_three_component_reads_within_64MiB')
old_failure=ast.parse((R.parent/'typed-current-eligible-p-r8-r3/runtime/qf_typed_migration_r2/typed_failure.py').read_bytes());new_failure=ast.parse((R/'runtime/qf_typed_migration_r2/typed_failure.py').read_bytes())
assert [ast.dump(n,include_attributes=False) for n in old_failure.body if isinstance(n,ast.FunctionDef)]==[ast.dump(n,include_attributes=False) for n in new_failure.body if isinstance(n,ast.FunctionDef)]
cases.append('original_failure_functions_AST_unchanged_finite_literal_extension_only')
for f in (R/'runtime').rglob('*.py'):compile(f.read_bytes(),str(f),'exec',dont_inherit=True)
report={'schema':'artifact_init_r8_plain_source_author','tests':len(cases),'cases':cases,'original_Worker':False,'native':False,'HTTP':False,'materialize_called':False,'grant':False,'production':False}
(R/'AUTHOR_RESULTS.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
