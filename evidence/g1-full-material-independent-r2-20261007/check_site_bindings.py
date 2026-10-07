"""Read retained receipts only; no original-node/data/code execution."""
from pathlib import Path
import hashlib
import json
B=Path(__file__).resolve().parent
S=B/'site'
load=lambda p:json.loads(p.read_text())
manifest=load(B/'delivery-manifest.json')
assert (B/'delivery-manifest.json').read_bytes()==(S/'CLOUD_DELIVERY_MANIFEST.json').read_bytes()
assert hashlib.sha256((B/'delivery-manifest.json').read_bytes()).hexdigest()=='0bd98c017a336f4164285fff3b27b64d72e94964d7cc30bcacb61427508acc7a'
old=load(Path('/workspace/shared/g1_full_material_consumer_review_r1_20261007/delivery-manifest.json'))
oldmap={f['path'].split('20261007/')[1]:f for f in old['files']}
newmap={f['path'].split('20261007/')[1]:f for f in manifest['files']}
for runtime in manifest['runtime_closure']:
    rel=runtime.split('20261007/')[1]
    if rel=='consume_full_material.py':continue
    assert all(newmap[rel][k]==oldmap[rel][k] for k in ('size_bytes','sha256'))

def output(name):
    r=load(S/name);assert r['returncode']==0,name
    return json.loads(r['stdout'])
pre=output('REMOTE_PIN_CHECK.json');post=output('ORIGINALS_AFTER.json')
assert pre==post
assert pre['payload_files']==24
assert pre['probe_sha256']==hashlib.sha256((S/'onsite_probe.py').read_bytes()).hexdigest()
actual=load(S/'ACTUAL_CONSUMPTION.json');r=actual['result'];iso=load(S/'ACTUAL_ISOLATION.json');run=load(S/'ONSITE_RUN.json');intent=load(S/'RUN_INTENT.json')
assert run['returncode']==0
records=[json.loads(line) for line in run['stdout'].splitlines() if line.strip()]
assert records==[iso,actual]
assert 'Finished with result: success' in run['stderr'] and 'code=exited/status=0' in run['stderr']
assert all(iso['checks'].values()) and len(iso['checks'])==8
assert iso['uid']==65534 and iso['pid']==3612762 and iso['host_netns']==pre['netns'] and iso['host_netns']!=iso['netns']
assert iso['utc']=='2026-10-07T03:04:55.385466+00:00'
assert intent['source_commit']=='9f3a2cd7eab9858d672ef25ba7e9b2ce8975d5f9'
assert iso['python'] in intent['command']
assert r['outcome']=='FULL_FIXED_MATERIAL_ENGINEERING_CONSUMED_NOT_ADMITTED' and r['full_history_consumed'] is True
assert r['status']=='NOT_QUALIFIED' and r['sample_class']=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'
index=load(Path('/workspace/shared/g1_full_material_consumer_review_r1_20261007/payload/runtime-input-index.json'))
expected={v['path']:v['sha256'] for v in index['references'].values()}
assert len(expected)==7 and {x['path']:x['sha256'] for x in pre['refs']}==expected
assert {x['reference']['path']:x['sha256'] for x in r['read_references']}==expected
assert all(x['reference']['sha256']==x['sha256'] for x in r['read_references'])
assert {x['path']:x['bytes'] for x in pre['refs']}=={x['reference']['path']:x['size_bytes'] for x in r['read_references']}
assert {x['component']:x['row_count'] for x in r['member_scope']}=={'ohlcv':9984,'mark':9984,'funding':1248}
member_pins={'ohlcv':'0bf3b00e2905db4db6e3060b1ab77901194974acf4d24d75350bd2ee2af6e57f','mark':'45607443897aadc7a5c98f28e831c25ab2584d98517fc4c0d86c9c037c389091','funding':'b7f6471034fe145bada1b1220739ad7602d597217b93a9897488b9d964ae43a8'}
assert {x['component']:x['sha256'] for x in r['member_scope']}==member_pins
for x in r['sources']:
    assert x['sha256']==newmap['originals/'+x['role']]['sha256']
    assert x['size_bytes']==newmap['originals/'+x['role']]['size_bytes']
e=r['execution'];assert e['input_rows']==9984 and e['rows_lost']==0 and e['rows_before_startup']==240
assert e['after_startup_window_rows']==e['eligible_all_feature_rows']==e['rows_in_research_window']==9744
assert e['finite_rows_by_feature']=={'basis_compression':9982,'basis_value':9983,'futures_direction':9982,'futures_lag1':9983,'mark_lag1':9983}
assert e['signals']['enter_long']['after_startup_window_finite_events']==800
assert e['signals']['enter_short']['after_startup_window_finite_events']==106
assert all(x['first_eligible_signal_candle_close_ms']-x['first_eligible_signal_candle_open_ms']==3600000 for x in e['signals'].values())
assert r['method_identity']['semantic_ast_sha256']==r['method_identity']['interpreter_ast_sha256']==r['rendered_methods_ast_sha256']=='0119442470ef1042471c99e3db6d7e4d80eff26a488044cc4dc87976f4dde1a5'
assert r['method_identity']['rendered_source_sha256']==r['source_sha256']=='8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de'
assert r['runtime_dependencies']=={'python':'3.11.15','pandas':'3.0.5','numpy':'2.4.6'}
assert r['pnl'] is None and r['provider_worker_calls']==r['reservation_ledger_queue_writes']==0
assert not r['worker_backtest'] and not r['orders_simulated'] and not r['request002_released']
assert r['financial_admission']=='HELD' and r['historical_fees']=='UNKNOWN'
view=output('PRIVATE_VIEW_PREPARE.json');copies=[x for x in view['maps'] if x['copied']]
assert len(copies)==4 and sum(x['bytes'] for x in copies)==114507
assert {x['destination'].removeprefix('/opt/quant-fabric/'):x['sha256'] for x in view['maps']}==expected
assert output('TEMPORARY_INPUT_CLEANUP.json')=={'temporary_input_copies_removed':4,'bytes':114507,'originals_removed':0}
props=load(S/'SYSTEMD_PROPERTIES.json')['stdout']
assert all(x in props for x in ('ExecMainPID=0','MemoryMax=infinity','PrivateNetwork=no','ActiveState=inactive'))
stop=load(S/'STOP_TEMPORARY_UNIT.json');assert stop['returncode']==5 and 'not loaded' in stop['stderr']
out={'verdict':'ACTUAL_FIXED_FULL_ENGINEERING_CONSUMPTION_SUPPORTED_NOT_ADMITTED','payload_commit':manifest['commit'],'metadata_commit':intent['source_commit'],'site_commit':'7cdadd7b717cd6104cc787affb0ff394ddff0938','retained_runtime_members_identical_to_r1':13,'fixed_input_refs':7,'all_input_before_after_equal':True,'stdout_records_exactly_match_isolation_and_consumption':True,'pid':iso['pid'],'utc':iso['utc'],'elapsed_seconds':actual['elapsed_seconds'],'execution':e,'runtime_dependencies':r['runtime_dependencies'],'isolation_observations':iso['checks'],'caps_assessment':'RUN_INTENT declares30s/512MiB/TasksMax16/CPUQuota100%; post-exit SYSTEMD_PROPERTIES is inactive/default, not live-cap proof','stop_assessment':'Unit already not loaded; not an execution failure','copies_removed':4,'copy_bytes_removed':114507,'originals_removed':0,'no_data_vectors_recomputed':True,'no_site_rerun':True,'remaining_limits':['NOT_QUALIFIED','No actual Freqtrade informative merge','No admission or canonical parent acceptance','No independent OOS','No orders or PnL','Financial HELD; historical fees UNKNOWN']}
(B/'site-binding-results.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps({'verdict':out['verdict'],'refs':7,'runtime_retained':13,'site_rerun':False,'live_cap_proof':False}))
