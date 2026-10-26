"""Pure Main candidate data builder, NOT a Root writer or activation command.

Every input must subsequently be protected/read back by Main at the original
host. The unchanged production provider independently rechecks signatures,
all historical DBs, kernels and current target. Output is never an admission.
"""
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
import ast, hashlib, json, re

ROOT='/opt/quant-fabric'
BASE=ROOT+'/14_ledgers/research_consumer_v1'
RELEASES=ROOT+'/06_services/research-executor-v1/releases'
OLD='11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7'
SCOPE='["TEST","binance","qfthin-binance-test"]'
PRODUCER='local-01-qfthin'
PUBKEY='75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26'
BASELINE_PIN={'bytes':214559,'sha256':'b063689a515b7ef64b685acf04ac2899f8a8169d83a8e6df1ad7b510fba7be78'}
REFERENCE_PIN={'bytes':73254,'sha256':'49c13d458f4ee1faed4a046b2088ca8e72fe451977ba36616515b2cb9af9da16'}
STOP_PIN={'bytes':421,'sha256':'bf48037662136d0543db409fa4a7413941ce76d1c520120ed3a3eab5ff29b784'}
JOURNAL_EXPECTED='25690de9034b8849db63f28b73caac951566d3815bc82e231dba7f40e0d3d5cf'
PROVIDER_SHA='c403592b03530b677807fcf1655f7bf13ff4415c639a5dd7070b6bf989fa6c61'
EFFECTIVE=frozenset(('executor/keyless_test_incident_v1.py','executor/account_gate_v1.py',
 'executor/account_native_root.py','executor/freqtrade_native_supervisor.py',
 'executor/freqtrade_bootstrap.py','executor/account_native_client.py','executor/account_native_ordinary.py'))
PROOFS=frozenset(('network_effective','namespace_filesystem','quota_mount',
 'runtime_physical_paths','uid_permissions','cgroup_limits'))
NEGATIVES=frozenset(('loopback','hub_private','hub_public','metadata','unlisted_public','ipv6'))
SDK=frozenset(('configuration/configuration.py','enums/runmode.py','exchange/binance.py',
 'exchange/exchange.py','freqtradebot.py','main.py','persistence/trade_model.py',
 'persistence/wallet_history.py','rpc/rpc_manager.py','strategy/interface.py','wallets.py','worker.py'))

def need(ok,reason):
    if not ok:raise ValueError(reason)
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def encoded(value):return canonical(value)+b'\n'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def pin(raw):return {'bytes':len(raw),'sha256':sha(raw)}
def parse(raw):
    def pairs(rows):
        d={}
        for k,v in rows:need(k not in d,'duplicate_JSON');d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'nonfinite_JSON'))
def utc(value):
    need(type(value)is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',value),'UTC_Z_required')
    return datetime.fromisoformat(value[:-1]+'+00:00')
def hash64(value):return type(value)is str and bool(re.fullmatch('[0-9a-f]{64}',value))
def valid_pin(value):return (type(value)is dict and set(value)=={'bytes','sha256'}
    and type(value['bytes'])is int and value['bytes']>0 and hash64(value['sha256']))

def build(*, baseline_raw,reference_raw,stop_raw,manifest_raw,custody_raw,record_raw,
          prepared_at,profile_raw,native_config_raw,archive_pin,sdk_facts,signal_at,
          strategy_window,proof_objects,created_at,ordinary_raw):
    """Return candidate original-schema bytes; no filesystem/network/process IO.

    Unknown target/head/slot/pins are rejected, never substituted with 483c/695.
    journal schema is an EXPECTATION from unchanged client+386, not a new DB fact.
    ``proof_objects`` must be all six complete original cold objects; Main must
    obtain them by the actual Linux probe, not create them to call this function.
    """
    for raw,expected in ((baseline_raw,BASELINE_PIN),(reference_raw,REFERENCE_PIN),(stop_raw,STOP_PIN)):
        need(type(raw)is bytes and pin(raw)==expected,'exact_preserved_legacy_original')
    baseline,reference,stop=map(parse,(baseline_raw,reference_raw,stop_raw))
    need(stop['disposition']=='STOP_UNRECONCILED'and stop['restore_authorized']is False,'preserve_original_incident')
    need(reference['financial_admission']is False and reference['restore_authorized']is False
      and reference['baseline351']==BASELINE_PIN,'reference_not_admission')
    manifest,custody,record,profile,cfg=map(parse,(manifest_raw,custody_raw,record_raw,profile_raw,native_config_raw))
    head=manifest.get('target_source_commit_label');files=manifest.get('files')
    need(type(head)is str and bool(re.fullmatch('[0-9a-f]{40}',head))and type(files)is dict
      and len(files)==27 and all(valid_pin(v)for v in files.values()),'actual_new27_required')
    need(EFFECTIVE<=set(files)and files.get('executor/keyless_test_incident_root_source_v1.py',{}).get('sha256')==PROVIDER_SHA,'reviewed_provider_and_effective_set')
    need(custody['source_commit_label']==head and custody['files']==files
      and custody['release_manifest']==pin(manifest_raw)and custody['strategy_started']is False
      and custody['LIVE']is False,'actual_custody_bound_source_only')
    pkg=record.get('package_sha256');rid=record.get('run_id');scope=record.get('account_gate_scope',{})
    need(hash64(pkg)and pkg!=OLD and rid=='dry-'+sha((pkg+':freqtrade2026.9:v1').encode())[:32],'actual_new_target_identity')
    need(type(ordinary_raw)is bytes and pin(ordinary_raw)==files.get('executor/account_native_ordinary.py'),'actual_ordinary_source_pin')
    constants=[ast.literal_eval(n.value)for n in ast.parse(ordinary_raw).body if isinstance(n,ast.Assign)
      and any(isinstance(t,ast.Name)and t.id=='INCIDENT_TARGET_PACKAGE_SHA256'for t in n.targets)]
    need(constants==[pkg],'fixed_client_target_must_match_actual_new_T')
    history=sorted(baseline['runs']);need(len(history)==6 and rid not in history,'six_legacy_plus_T')
    need(record.get('producer_id')==PRODUCER and record.get('mode')=='DRYRUN'
      and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
      and record.get('pairs')==['ETH/USDT:USDT'],'only_signed_ETH_TEST_target')
    need([scope.get(k)for k in('environment','exchange','account_id')]==['TEST','binance','qfthin-binance-test']
      and scope.get('source_commit')==head and scope.get('signal_ttl_seconds')==60
      and type(scope.get('signal_ttl_seconds'))is int and scope.get('live_enabled')is False
      and scope.get('legacy_run_ids')==history and scope.get('entry_mode')=='STRATEGY'
      and scope.get('max_order_notional')=='50'and scope.get('leverage')=='1','exact_original_TEST_scope')
    need(record.get('native_profile_sha256')==sha(profile_raw)
      and record.get('account_gate_config_sha256')==sha(canonical(scope)),'prepared_record_profile_binding')
    need(profile.get('environment')=='TEST'and profile.get('daily_diagnostic')is False
      and all(profile.get(k)==scope[k]for k in('source_commit','signal_ttl_seconds','legacy_run_ids','exchange','account_id'))
      and profile.get('support_sha256')==record.get('daily_support_sha256'),'original_profile_body')
    need(valid_pin(archive_pin)and archive_pin['bytes']<=50000,'actual_signed_archive_pin')
    need(set(cfg)=={'selected_package_sha256','limits','preflight'}and cfg['selected_package_sha256']==pkg
      and cfg['limits'].get('release_root')==RELEASES+'/'+head,'future_config_only_T')
    original_limits=reference['old_native_config_reference']['limits']
    need(set(cfg['limits'])==set(original_limits)and all(cfg['limits'][k]==v
      for k,v in original_limits.items()if k not in('release_root','local_preflight_sha256')),'original_all_resource_and_mount_limits_unchanged')
    proof=cfg['preflight'];need(proof.get('schema')=='native_freqtrade_preflight_v1'
      and proof.get('run_id')==rid and hash64(proof.get('plan_sha256'))
      and proof.get('uid')==65532 and proof.get('network_mode')=='IPTABLES_OWNER_UID_FROZEN_HOSTS'
      and set(proof.get('proofs',{}))==PROOFS and set(proof_objects)==PROOFS
      and all(proof['proofs'][k]==sha(canonical(proof_objects[k]))for k in PROOFS)
      and cfg['limits'].get('local_preflight_sha256')==sha(canonical(proof)),'complete_actual_six_proofs')
    now=utc(created_at);observed=utc(proof['observed_at']);until=utc(proof['valid_until'])
    need(observed<=now<until<=observed+timedelta(minutes=30)and(now-observed).total_seconds()<=1800,'actual_proof_age')
    need(set(proof.get('network_negatives',{}))==NEGATIVES
      and set(proof['network_negatives'].values())=={'DENIED'}
      and proof.get('binance_public_https')=='TLS_VERIFIED_PUBLIC_DATA','live_network_canary_required')
    need(type(sdk_facts)is dict and set(sdk_facts)=={'sdk_root','sdk_files'}and set(sdk_facts['sdk_files'])==SDK
      and all(valid_pin(v)for v in sdk_facts['sdk_files'].values()),'actual12_SDK_pins')
    sdk=PurePosixPath(sdk_facts['sdk_root']);need(sdk.is_relative_to(ROOT+'/06_services/freqtrade')and sdk.name=='freqtrade','fixed_SDK_path')
    prepared=utc(prepared_at);signal=utc(signal_at);expiry=utc(record['expires_at'])
    need(prepared<=now<signal<expiry and(signal-now).total_seconds()>=120,'future_slot_no_backfill_or_expiry_change')
    need(type(strategy_window)is dict and set(strategy_window)=={'start','end','interval_seconds','signal_offset_seconds'}
      and strategy_window['interval_seconds']==300 and strategy_window['signal_offset_seconds']==60,'verified_V3_slot_contract')
    start,end=utc(strategy_window['start']),utc(strategy_window['end']);offset=(signal-start).total_seconds()-60
    need(start<end and start+timedelta(seconds=60)<=signal<end and offset%300==0,'signed_strategy_window_no_extension')
    client='qf-'+sha((rid+'|ETH/USDT:USDT|'+signal_at+'|long').encode())[:28]
    intent={'intent_id':client,'client_order_id':client,'signal_id':'sig-'+sha(canonical([client,signal_at])),
      'signal_at':signal_at,'run_id':rid,'package_sha256':pkg,'execution_version':head,
      'strategy_id':record['strategy_class'],'pair':'ETH/USDT:USDT','notional':'50','leverage':'1'}
    doc={'schema_version':1,'kind':'SINGLE_KEYLESS_TEST_INCIDENT_R3','scope':SCOPE,
      'baseline_sha256':BASELINE_PIN['sha256'],'stop_result_sha256':STOP_PIN['sha256'],
      'stop_completed_at':stop['at'],'target_record':record,'target_prepared_at':prepared_at,
      'target_intent':intent,'base_policy_source_commit':'5759cbc94d5a63ab80e925f89b687e5f70f23731',
      'effective_source_commit':head,'effective_code_hashes':{n:files[n]['sha256']for n in EFFECTIVE}}
    descriptor={'schema_version':1,'kind':'R41_SINGLE_KEYLESS_TEST_ROOT_DESCRIPTOR_V1',
      'reference386_sha256':REFERENCE_PIN['sha256'],'release_manifest':pin(manifest_raw),
      'effective_source_commit':head,'native_config':pin(native_config_raw),
      'target':{'record_sha256':sha(canonical(record)),'intent_sha256':sha(canonical(intent)),
       'prepared_at':prepared_at,'archive':archive_pin,'public_key_sha256':sha(bytes.fromhex(PUBKEY)),
       'profile':pin(profile_raw),'plan_sha256':proof['plan_sha256'],'journal_schema_sha256':JOURNAL_EXPECTED},
      'intake_db':ROOT+'/14_ledgers/research_intake_v1/intake.sqlite3',**sdk_facts}
    data={'keyless_test_incident_target_profile.json':profile_raw,
      'keyless_test_incident_provider_descriptor_v1.json':encoded(descriptor),
      'keyless_test_incident_r3.json':encoded(doc)}
    data['keyless_test_incident_provider_descriptor_v1.sha256']=(sha(data['keyless_test_incident_provider_descriptor_v1.json'])+'\n').encode()
    data['keyless_test_incident_r3.sha256']=(sha(data['keyless_test_incident_r3.json'])+'\n').encode()
    return {'kind':'CANDIDATE_BYTES_ONLY_NOT_INSTALLED_OR_ADMISSION','actor':'Main_ROOT_only',
      'execution_authorized':False,'root_control':BASE+'/'+OLD+'/control',
      'files':data,'file_pins':{n:pin(b)for n,b in data.items()},'native_config_pin':pin(native_config_raw),
      'journal_schema_claim':'EXPECTED_UNCHANGED_CLIENT_PLUS386; actual_new_database_not_observed',
      'required_next':'protected originals reread; O_EXCL authority; config CAS; original start_or_resume; loaded; one parent serve'}

# v1 build above is preserved byte-for-byte. V2 remains Root Main only.
EXECUTION_SOURCE='89e20756a30d27443376825cf159ec69c0c97a81'
EXECUTION_MANIFEST={'bytes': 5952, 'sha256': 'b64bf696a19af08dea6fecca038aa23473aadf7d2a17f3b84ee9f51de82729bc'}
WARM_REFERENCE={'bytes': 7776, 'sha256': '17aeb811ebc31e16819325abe51626546a17480ab7fb7f247c912db10850dc67'}
FAILURE_GATE={'bytes': 1694, 'sha256': '050f34461bd7a23887a327f68eba0f4db0e12c492f031f3a7832909ad79982bc'}
PRIOR_DOCUMENT={'bytes': 5316, 'sha256': 'efdf227944f642b6e85c4d9f49de07c8509e76129bbf34f97d2c2558e8148e47'}
PRIOR_DESCRIPTOR={'bytes': 2676, 'sha256': '82ca244c2c10cc9a4bb0d3b2354001aaf61bac057657d2843f7a9a58eea3b053'}
WARM_PROVIDER_SHA='6adbc4539da627a9ebd49d05132d755a80a8cf863e8790861bc43fbe3d7098b8'
WARM_PACKAGE='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'
WARM_RUN='dry-2fb8de446a2c0d00ea8ef5245642c9cf'
DONOR_PARENT=(3091492, 169006111)


def _warm_live_witness(baseline_raw,doc,descriptor,nonce):
    """Fixed Root-only read. No caller provider, runner, path or PASS accepted.

    The still-running original failed parent is explicitly identified before
    Main switches it. The future observer must independently pass its OWN
    runtime warm_parent checks after adoption; this receipt cannot prove that.
    """
    import os,time
    from dataclasses import replace
    from types import SimpleNamespace
    from executor import keyless_test_incident_root_source_v1 as P,keyless_test_incident_v1 as I
    need(os.geteuid()==0 and sha(__import__('pathlib').Path(P.__file__).read_bytes())==WARM_PROVIDER_SHA,
      'actual_reviewed_Root_provider_required')
    class BuildProvider(P.RootProvider):
        def donor(self,supervisor=None):
            pid,birth=DONOR_PARENT;unit='qf-native-supervisor.service';row=P._unit(unit)
            P.need(row.get('ActiveState')=='active'and row.get('MainPID')==str(pid)
              and row.get('ControlPID')=='0'and row.get('Restart')=='no'and P._birth(pid)==birth,
              'warm_builder_exact_old_parent')
            cfg=P.parse(P.protected(P.NATIVE_CONFIG,50000,pin=self.d['native_config'],private=True))
            expected=[cfg['limits']['python_entry'].encode(),b'-B',b'-m',b'executor.freqtrade_native_supervisor',b'--supervise-fixed']
            P.need(P._proc_read(P.Path('/proc')/str(pid)/'cmdline').rstrip(b'\0').split(b'\0')==expected,
              'warm_builder_original_parent_command')
            P.need(os.readlink(P.Path('/proc')/str(pid)/'exe')==cfg['limits']['host_python_entry'],
              'warm_builder_original_parent_executable')
            env=P._proc_read(P.Path('/proc')/str(pid)/'environ').split(b'\0')
            P.need([v for v in env if v.startswith(b'PYTHONPATH=')]==[('PYTHONPATH='+RELEASES+'/'+EXECUTION_SOURCE).encode()],
              'warm_builder_original_parent_source')
            limits=self.N.NativeLimits(**cfg['limits'])
            parent=self.N.NativeSupervisor(self.consumer,replace(limits,memory_bytes=128*1024**2,cpu_millis=250,pids=32),runner=P._native_read_command)
            parent._cgroup(pid,'/system.slice/'+unit)
            mem=P.Path('/sys/fs/cgroup/memory/system.slice')/unit
            cap=int((mem/'memory.limit_in_bytes').read_text())
            P.need(0<cap<=128*1024**2 and int((mem/'memory.memsw.limit_in_bytes').read_text())<=cap
              and int((mem/'memory.failcnt').read_text())==0,'warm_builder_original_parent_memory')
            total,available=self.N._host_memory();fs=os.statvfs(P.BASE/WARM_PACKAGE/'state')
            P.need(available>=total//4 and fs.f_bavail*fs.f_frsize>=max(8000000,limits.state_bytes//4),
              'warm_builder_capacity_reserve')
            return pid
        def inventory_processes(self,allowed):
            return super().inventory_processes(set(allowed)|{self.donor()})
        def warm_parent(self,supervisor):self.donor(supervisor)
    consumer=SimpleNamespace(directory=P.BASE,db=P.BASE/'consumer.sqlite3')
    provider=BuildProvider(consumer,doc,descriptor,parse(baseline_raw))
    contract=I.IncidentContract(baseline_raw,doc,provider)
    with P.readonly_db(consumer.db,0)as c:
        facts,_=contract.check(c,doc['target_record'],'view')
        P.need(facts['warm_recovery_pending']is True,'warm_builder_original_UNVERIFIED_required')
        tail=time.monotonic();runtime=provider.target_runtime(c,'view');journal=provider.target_journal()
        provider.warm_health(c,runtime,journal,allow_running=False)
        parent_pid=provider.donor()
        ended=provider.clock()
        P.need(0<=(ended-P.utc(facts['sampled_at'])).total_seconds()<=20
          and 0<=time.monotonic()-tail<=20,'warm_builder_actual_sample_stale')
    return {'schema_version':2,'kind':'ACTUAL_ROOT_SAME_CHILD_WARM_READ_ONLY_NOT_ADOPTION',
      'sampled_at':P.stamp(ended),'facts_sampled_at':facts['sampled_at'],'nonce':nonce,
      'package_sha256':WARM_PACKAGE,'run_id':WARM_RUN,'child_identity':runtime['identity'],
      'donor_parent_pid':parent_pid,'donor_parent_birth':DONOR_PARENT[1],
      'controller_source_commit':doc['effective_source_commit'],'execution_source_commit':EXECUTION_SOURCE,
      'root_logical_sha256':P.WARM_ROOT_LOGICAL_SHA,'target_logical_sha256':P.WARM_TARGET_LOGICAL_SHA,
      'new_parent_runtime_verified':False,'cold_start_authorized':False,'execution_authorized':False}

def build_warm(*, baseline_raw,reference_raw,stop_raw,manifest_raw,custody_raw,record_raw,
          prepared_at,profile_raw,native_config_raw,archive_pin,sdk_facts,signal_at,
          strategy_window,proof_objects,created_at,ordinary_raw,execution_manifest_raw,
          warm_reference_raw,failure_gate_raw,prior_document_raw,prior_descriptor_raw,nonce,health_only=False):
    """Return v2 candidate bytes only after fixed read-only Root sampling.

    Unknown target/head/slot/pins are rejected, never substituted with 483c/695.
    journal schema is an EXPECTATION from unchanged client+386, not a new DB fact.
    ``proof_objects`` are all six RETAINED original cold objects, checked only
    for unchanged identity bytes. No cold probe or fresh cold authority is
    obtained here. The fixed sampler reads current Root/SDK/kernel/source facts
    and uses bounded read-only systemctl/iptables subprocess calls.
    Explicit health_only preserves the expired original intent in full; it
    does not create a new signal or authorize entry, cold start or day change.
    """
    need(type(health_only)is bool,'explicit_health_only_boolean')
    need(type(nonce)is str and re.fullmatch('[0-9a-f]{32}',nonce),'new_Main_nonce_required')
    need(pin(execution_manifest_raw)==EXECUTION_MANIFEST and pin(warm_reference_raw)==WARM_REFERENCE
      and pin(failure_gate_raw)==FAILURE_GATE,'exact_original_execution_and_health_reference')
    need(pin(prior_document_raw)==PRIOR_DOCUMENT and pin(prior_descriptor_raw)==PRIOR_DESCRIPTOR,
      'preserve_previous_authority_full_bytes')
    prior_doc,prior_desc=map(parse,(prior_document_raw,prior_descriptor_raw))
    execution_head=EXECUTION_SOURCE
    for raw,expected in ((baseline_raw,BASELINE_PIN),(reference_raw,REFERENCE_PIN),(stop_raw,STOP_PIN)):
        need(type(raw)is bytes and pin(raw)==expected,'exact_preserved_legacy_original')
    baseline,reference,stop=map(parse,(baseline_raw,reference_raw,stop_raw))
    need(stop['disposition']=='STOP_UNRECONCILED'and stop['restore_authorized']is False,'preserve_original_incident')
    need(reference['financial_admission']is False and reference['restore_authorized']is False
      and reference['baseline351']==BASELINE_PIN,'reference_not_admission')
    manifest,custody,record,profile,cfg=map(parse,(manifest_raw,custody_raw,record_raw,profile_raw,native_config_raw))
    head=manifest.get('target_source_commit_label');files=manifest.get('files')
    need(type(head)is str and bool(re.fullmatch('[0-9a-f]{40}',head))and type(files)is dict
      and len(files)==27 and all(valid_pin(v)for v in files.values()),'actual_new27_required')
    need(EFFECTIVE<=set(files)and files.get('executor/keyless_test_incident_root_source_v1.py',{}).get('sha256')==WARM_PROVIDER_SHA,'reviewed_provider_and_effective_set')
    need(custody['source_commit_label']==head and custody['files']==files
      and custody['release_manifest']==pin(manifest_raw)and custody['strategy_started']is False
      and custody['LIVE']is False,'actual_custody_bound_source_only')
    pkg=record.get('package_sha256');rid=record.get('run_id');scope=record.get('account_gate_scope',{})
    need(hash64(pkg)and pkg!=OLD and rid=='dry-'+sha((pkg+':freqtrade2026.9:v1').encode())[:32],'actual_new_target_identity')
    need(type(ordinary_raw)is bytes and pin(ordinary_raw)==files.get('executor/account_native_ordinary.py'),'actual_ordinary_source_pin')
    constants=[ast.literal_eval(n.value)for n in ast.parse(ordinary_raw).body if isinstance(n,ast.Assign)
      and any(isinstance(t,ast.Name)and t.id=='INCIDENT_TARGET_PACKAGE_SHA256'for t in n.targets)]
    need(constants==[pkg],'fixed_client_target_must_match_actual_new_T')
    history=sorted(baseline['runs']);need(len(history)==6 and rid not in history,'six_legacy_plus_T')
    need(record.get('producer_id')==PRODUCER and record.get('mode')=='DRYRUN'
      and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
      and record.get('pairs')==['ETH/USDT:USDT'],'only_signed_ETH_TEST_target')
    need([scope.get(k)for k in('environment','exchange','account_id')]==['TEST','binance','qfthin-binance-test']
      and scope.get('source_commit')==execution_head and scope.get('signal_ttl_seconds')==60
      and type(scope.get('signal_ttl_seconds'))is int and scope.get('live_enabled')is False
      and scope.get('legacy_run_ids')==history and scope.get('entry_mode')=='STRATEGY'
      and scope.get('max_order_notional')=='50'and scope.get('leverage')=='1','exact_original_TEST_scope')
    need(record.get('native_profile_sha256')==sha(profile_raw)
      and record.get('account_gate_config_sha256')==sha(canonical(scope)),'prepared_record_profile_binding')
    need(profile.get('environment')=='TEST'and profile.get('daily_diagnostic')is False
      and all(profile.get(k)==scope[k]for k in('source_commit','signal_ttl_seconds','legacy_run_ids','exchange','account_id'))
      and profile.get('support_sha256')==record.get('daily_support_sha256'),'original_profile_body')
    need(valid_pin(archive_pin)and archive_pin['bytes']<=50000,'actual_signed_archive_pin')
    need(set(cfg)=={'selected_package_sha256','limits','preflight'}and cfg['selected_package_sha256']==pkg
      and cfg['limits'].get('release_root')==RELEASES+'/'+execution_head,'future_config_only_T')
    original_limits=reference['old_native_config_reference']['limits']
    need(set(cfg['limits'])==set(original_limits)and all(cfg['limits'][k]==v
      for k,v in original_limits.items()if k not in('release_root','local_preflight_sha256')),'original_all_resource_and_mount_limits_unchanged')
    proof=cfg['preflight'];need(proof.get('schema')=='native_freqtrade_preflight_v1'
      and proof.get('run_id')==rid and hash64(proof.get('plan_sha256'))
      and proof.get('uid')==65532 and proof.get('network_mode')=='IPTABLES_OWNER_UID_FROZEN_HOSTS'
      and set(proof.get('proofs',{}))==PROOFS and set(proof_objects)==PROOFS
      and all(proof['proofs'][k]==sha(canonical(proof_objects[k]))for k in PROOFS)
      and cfg['limits'].get('local_preflight_sha256')==sha(canonical(proof)),'complete_actual_six_proofs')
    now=utc(created_at);observed=utc(proof['observed_at']);until=utc(proof['valid_until'])
    need(observed<until<=observed+timedelta(minutes=30),'retained_cold_proof_shape_only')
    need(pin(native_config_raw)==prior_desc['native_config'] and record==prior_doc['target_record']
      and prepared_at==prior_doc['target_prepared_at'] and prior_doc['effective_source_commit']==EXECUTION_SOURCE
      and prior_doc['target_intent']['signal_at']=='2026-10-26T20:06:00Z'
      and prior_desc['target']['profile']==pin(profile_raw),'original_execution_and_cold_bytes_unchanged')
    need(pkg==WARM_PACKAGE and rid==WARM_RUN and head!=EXECUTION_SOURCE,'same_T_distinct_controller')
    need(strategy_window=={'start':'2026-10-26T20:00:00Z','end':'2026-10-26T22:00:00Z',
      'interval_seconds':300,'signal_offset_seconds':60},'original_signed_V3_window_only')
    need(set(proof.get('network_negatives',{}))==NEGATIVES
      and set(proof['network_negatives'].values())=={'DENIED'}
      and proof.get('binance_public_https')=='TLS_VERIFIED_PUBLIC_DATA','live_network_canary_required')
    need(type(sdk_facts)is dict and set(sdk_facts)=={'sdk_root','sdk_files'}and set(sdk_facts['sdk_files'])==SDK
      and all(valid_pin(v)for v in sdk_facts['sdk_files'].values()),'actual12_SDK_pins')
    sdk=PurePosixPath(sdk_facts['sdk_root']);need(sdk.is_relative_to(ROOT+'/06_services/freqtrade')and sdk.name=='freqtrade','fixed_SDK_path')
    prepared=utc(prepared_at);signal=utc(signal_at);expiry=utc(record['expires_at'])
    if health_only:
        # Keep the COMPLETE original frozen intent. Never construct a future
        # signal then edit its timestamp/identity after a successful build.
        intent=parse(canonical(prior_doc['target_intent']))
        need(signal_at==intent['signal_at']=='2026-10-26T20:06:00Z'
          and prepared<=signal<expiry and signal+timedelta(seconds=scope['signal_ttl_seconds'])<=now,
          'health_only_original_expired_intent_required')
    else:
        need(prepared<=now<signal<expiry and(signal-now).total_seconds()>=120,'future_slot_no_backfill_or_expiry_change')
        need(type(strategy_window)is dict and set(strategy_window)=={'start','end','interval_seconds','signal_offset_seconds'}
          and strategy_window['interval_seconds']==300 and strategy_window['signal_offset_seconds']==60,'verified_V3_slot_contract')
        start,end=utc(strategy_window['start']),utc(strategy_window['end']);offset=(signal-start).total_seconds()-60
        need(start<end and start+timedelta(seconds=60)<=signal<end and offset%300==0,'signed_strategy_window_no_extension')
        client='qf-'+sha((rid+'|ETH/USDT:USDT|'+signal_at+'|long').encode())[:28]
        intent={'intent_id':client,'client_order_id':client,'signal_id':'sig-'+sha(canonical([client,signal_at])),
          'signal_at':signal_at,'run_id':rid,'package_sha256':pkg,'execution_version':execution_head,
          'strategy_id':record['strategy_class'],'pair':'ETH/USDT:USDT','notional':'50','leverage':'1'}
    doc={'schema_version':2,'kind':'SINGLE_KEYLESS_TEST_INCIDENT_R44_WARM_V2','scope':SCOPE,
      'baseline_sha256':BASELINE_PIN['sha256'],'stop_result_sha256':STOP_PIN['sha256'],
      'stop_completed_at':stop['at'],'target_record':record,'target_prepared_at':prepared_at,
      'target_intent':intent,'base_policy_source_commit':'5759cbc94d5a63ab80e925f89b687e5f70f23731',
      'effective_source_commit':head,'effective_code_hashes':{n:files[n]['sha256']for n in EFFECTIVE}}
    descriptor={'schema_version':2,'kind':'R44_SAME_CHILD_ROOT_DESCRIPTOR_V2',
      'reference386_sha256':REFERENCE_PIN['sha256'],'release_manifest':pin(manifest_raw),
      'effective_source_commit':head,'native_config':pin(native_config_raw),
      'target':{'record_sha256':sha(canonical(record)),'intent_sha256':sha(canonical(intent)),
       'prepared_at':prepared_at,'archive':archive_pin,'public_key_sha256':sha(bytes.fromhex(PUBKEY)),
       'profile':pin(profile_raw),'plan_sha256':proof['plan_sha256'],'journal_schema_sha256':JOURNAL_EXPECTED},
      'intake_db':ROOT+'/14_ledgers/research_intake_v1/intake.sqlite3',**sdk_facts}
    identity={'execution_source_commit':EXECUTION_SOURCE,'execution_manifest':EXECUTION_MANIFEST,
      'warm_health_reference':WARM_REFERENCE}
    doc.update(identity);descriptor.update(identity)
    # Not a caller-provided PASS or timestamps: this function itself performs
    # all original live Root reads through the reviewed fixed Provider below.
    witness=_warm_live_witness(baseline_raw,doc,descriptor,nonce)
    ended=utc(witness['sampled_at'])
    if health_only:
        need(utc(created_at)<=ended and utc(intent['signal_at'])+timedelta(seconds=scope['signal_ttl_seconds'])<=ended,
          'health_only_actual_sample_after_original_expiry')
    else:
        need(utc(created_at)<=ended and(utc(signal_at)-ended).total_seconds()>=120,
          'future_slot_after_actual_warm_sample_120s')
    need(ended.date().isoformat()=='2026-10-26','original_risk_day26')
    data={'keyless_test_incident_warm7ef_health_v2.json':warm_reference_raw,
      'keyless_test_incident_warm7ef_original_gate.json':failure_gate_raw,
      'keyless_test_incident_target_profile.json':profile_raw,
      'keyless_test_incident_provider_descriptor_v1.json':encoded(descriptor),
      'keyless_test_incident_r3.json':encoded(doc)}
    data['keyless_test_incident_provider_descriptor_v1.sha256']=(sha(data['keyless_test_incident_provider_descriptor_v1.json'])+'\n').encode()
    data['keyless_test_incident_r3.sha256']=(sha(data['keyless_test_incident_r3.json'])+'\n').encode()
    return {'kind':('HEALTH_ONLY_CLOSED_NOT_ENTRY_AUTHORITY' if health_only else 'CANDIDATE_BYTES_ONLY_NOT_INSTALLED_OR_ADMISSION'),'actor':'Main_ROOT_only',
      'execution_authorized':False,'root_control':BASE+'/'+OLD+'/control',
      'files':data,'file_pins':{n:pin(b)for n,b in data.items()},'native_config_pin':pin(native_config_raw),
      'journal_schema_claim':'EXPECTED_UNCHANGED_CLIENT_PLUS386; actual_new_database_not_observed',
      'warm_witness':witness,'new_nonce':nonce,'prior_authority_preserved':{'document':PRIOR_DOCUMENT,'descriptor':PRIOR_DESCRIPTOR},
      'required_next':'preserve prior originals; O_EXCL Main attempt journal; reread witness; exact failed-parent-only switch; never cold start; same-child warm serve'}
