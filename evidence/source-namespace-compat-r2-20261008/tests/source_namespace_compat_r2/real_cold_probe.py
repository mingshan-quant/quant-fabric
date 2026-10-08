"""Actual source cold-import qualification, no real authority or consumers run."""
from pathlib import Path
import hashlib
import importlib
import importlib.util
import json
import sys
import time

HERE=Path(__file__).resolve().parent
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--actual-sources',default=str(HERE/'actual-sources'))
args,_=parser.parse_known_args()
spec=importlib.util.spec_from_file_location('bounded_successor_fixture',HERE/'test_b1_successor.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
case=t.SuccessorTests('test_whole40_and_current20_with_real_execution_records');case.setUp()
c=case.c
record={'schema':'qf_real_source_cold_probe_v1','scope':'ENGINEERING_COLD_IMPORT_ONLY_NO_ACTUAL_ACCEPTANCE',
        'network_operations':0,'provider_calls':0,'worker_calls':0,'consumer_execution':False}
denied=[]
def audit(event,args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','sqlite3.connect'}:
        denied.append(event);raise PermissionError('zero_execution_boundary:'+event)
    if event=='open' and isinstance(args[0],(str,bytes)):
        path=Path(args[0]).resolve();mode=args[1];flags=args[2]
        writing=isinstance(mode,str) and any(x in mode for x in 'wax+') or isinstance(flags,int) and bool(flags & (1|2|64|512|1024))
        if writing and c.root not in path.parents or str(path).startswith(('/opt/quant-fabric/','/root/')):
            denied.append('file_boundary');raise PermissionError('zero_execution_boundary:file')
sys.addaudithook(audit)
started=time.monotonic()
try:
    source=Path(args.actual_sources).resolve()
    delivery=HERE/'delivery' if (HERE/'delivery').is_dir() else HERE.parents[1]
    references=json.loads((delivery/'ACTUAL_REFERENCE_PINS.json').read_text())['files']
    expected={row['name']:row['sha256'] for row in references}
    if len(references)!=40 or len(expected)!=40:raise ValueError('actual_reference_exact40')
    identity=[]
    for name in c.pins:
        raw=((t.SOURCE/name).read_bytes()
             if name in {'research_supply_migration.py','research_supply_versions.py'}
             else (source/name).read_bytes())
        if hashlib.sha256(raw).hexdigest()!=expected[name]:raise ValueError('actual_reference_hash:'+name)
        (c.sources/name).write_bytes(raw);c.pins[name]=hashlib.sha256(raw).hexdigest()
        identity.append({'name':name,'size_bytes':len(raw),'sha256':c.pins[name]})
    for name,pin in c.overlay['execution_source_pins'].items():
        raw=(c.sources/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected[name]:raise ValueError('actual_reference_hash:'+name)
        identity.append({'name':name,'size_bytes':len(raw),'sha256':pin})
    # Keep the preparation base coherent when replacing the namespace stubs
    # with actual sources. No mock acceptance labels it an actual live Root.
    for name in c.names:
        if name in {'research_supply_migration.py','research_supply_versions.py'}:
            raw=(t.OLD/'live-preimages'/name).read_bytes()
        elif name in {'research_consumer_bootstrap.py','research_program_controller.py'}:
            raw=b'SYNTHETIC_CANONICAL_PREDECESSOR_ONLY=True\n'
        else:
            raw=(source/name).read_bytes()
        (c.root/'10_scripts'/name).write_bytes(raw);c.current[name]=hashlib.sha256(raw).hexdigest()
        c.original[name]=hashlib.sha256(raw+b'# synthetic prior replacement\n').hexdigest() if name in c.M.INITIAL_TRANSPORT_CHANGED else c.current[name]
    for key in c.M.DESCRIPTORS:
        c.policy[key]=c.put('old-'+key+'.json',c.desc(key,c.original))
        c.base['replacement_descriptors'][key]=c.put('base-'+key+'.json',c.desc(key,c.current))
    c.policy_ref=c.put('policy.json',c.policy)
    c.base.update(policy=dict(c.policy_ref,bytes=len(t.t.encoded(c.policy))),
                  original_descriptors={key:c.policy[key] for key in c.M.DESCRIPTORS},
                  original_source_pins=c.original,replacement_source_pins=c.current)
    prior=c.base['prior_rejection']['request']
    prior_body=json.loads((c.root/prior['path']).read_text())
    prior_body['policy_sha256']=t.t.digest(c.policy)
    c.base['prior_rejection']['request']=c.put(prior['path'],prior_body)
    c.base_ref=c.put('base-migration.json',dict(schema_version=c.M.INITIAL_TRANSPORT_SCHEMA,
                                             scope=c.base,acceptance=c.base_accept))
    c.pointer.update(c.policy_ref);c.pointer['consumer_migration']=c.base_ref
    c.overlay.update(policy=c.base['policy'],base_migration=c.base_ref,
                     base_scope_sha256=hashlib.sha256(t.t.encoded(c.base)).hexdigest())
    for key in c.M.DESCRIPTORS:c.overlay['replacement_descriptors'][key]=c.put('namespace-'+key+'.json',c.desc(key,c.pins))
    c.overlay['loader']['sha256']=c.pins['research_supply_migration.py'];c.save_overlay()
    finder=case.prepare()
    # Authority callback mocks below are explicit parser coverage only.
    with case.authority():
        c.M.resolve(c.root,c.policy)
        record['genuine_all40_executed']=finder.attest(c.root,c.overlay,complete=True)
        record['consumer20_verified']=c.V.verify_current(c.root,c.policy)==c.desc('consumer_version',c.pins)
    record.update(status='PASS_ENGINEERING_ONLY',identities=identity,
                  synthetic_signed_callbacks=True,real_signed_acceptance=False)
except BaseException as exc:
    record.update(status='HELD',error_type=type(exc).__name__,error=str(exc))
finally:
    record['seconds']=time.monotonic()-started;record['boundary_denials']=denied
    case.doCleanups()
print(json.dumps(record,sort_keys=True))
raise SystemExit(0 if record['status']=='PASS_ENGINEERING_ONLY' and not denied else 2)
