"""One pure R3 prepare using fixed actual source bodies and synthetic Root context."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('fixed_integration_builder',HERE/'build_definition.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
parser=argparse.ArgumentParser()
for key in ('scope24','refs40','runtime','actual-sources','support-sources','math-sources','descriptors'):
    parser.add_argument('--'+key,required=True,type=Path)
args=parser.parse_args()
start=time.monotonic()
record={'schema':'qf_r3_integration_pure_prepare_evidence_v1',
    'scope':'SYNTHETIC_ROOT_ACTUAL_SOURCE_PREPARATION_ONLY',
    'real_owner_root_policy_or_signature':False,'actor_imports':0,'consumer_calls':0,
    'provider_calls':0,'worker_calls':0,'production_execution':False,'runtime_trust_qualified':False}
temporary=tempfile.TemporaryDirectory(prefix='qf-r3-integration-prepare-')
root=Path(temporary.name).resolve();original_meta=list(sys.meta_path);denied=[]

def guard(event,values):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','sqlite3.connect'}:
        denied.append(event);raise RuntimeError('integration_fixture_forbidden:'+event)
    if event=='open' and isinstance(values[0],(str,bytes)):
        path=Path(values[0]).resolve();mode,flags=values[1:3]
        writing=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and bool(flags&(1|2|64|512|1024))
        if writing and root not in path.parents:
            denied.append('write_outside_temporary_root');raise RuntimeError('integration_fixture_write_boundary')

sys.addaudithook(guard)
try:
    raws=[args.scope24.read_bytes(),args.refs40.read_bytes(),
          (args.runtime/'research_supply_migration.py').read_bytes(),
          (args.runtime/'research_supply_versions.py').read_bytes()]
    graph=b.build_definition(*raws)
    source=root/'04_reports/SYNTHETIC_ONLY/source';source.mkdir(parents=True)
    for row in graph['source_rows']:
        name=row['name']
        directory=args.runtime if name in {'research_supply_migration.py','research_supply_versions.py'} else args.support_sources if row['role']=='EAGER_EXECUTION_SUPPORT' else args.math_sources if row['role']=='SHARED_MATH' else args.actual_sources
        path=directory/(Path(name).name if row['role']=='SHARED_MATH' else name)
        raw=path.read_bytes();b.require(b.sha(raw)==row['sha256'],'source_materialization_pin:'+name)
        target=source/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    base=b.decode(raws[0]);descriptors={key:(args.descriptors/(key+'.json')).read_bytes() for key in base['replacement_descriptors']}
    for key,raw in descriptors.items():
        target=root/base['replacement_descriptors'][key]['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    owners=b.encoded({'schema_version':'research_consumer_owner_scope_v1','entrypoints':{},'import_modules':{}})
    def ref(path,digest='1'*64):return {'path':path,'sha256':digest}
    context={'schema':'qf_r3_integration_context_v1','root':str(root),'source_root':str(source),
        'base_migration':ref('04_reports/SYNTHETIC_ONLY/original-wrapper.json'),
        'pointer':ref('09_configs/research_programs_v1.json'),
        'original_owner_scope':ref('04_reports/SYNTHETIC_ONLY/old-owner.json',b.sha(owners)),
        'active_root':ref('04_reports/SYNTHETIC_ONLY/root.json'),
        'installer':ref('04_reports/SYNTHETIC_ONLY/installer.py'),
        'readonly_entry':ref('04_reports/SYNTHETIC_ONLY/entry.py'),
        'lock_contract':ref('04_reports/SYNTHETIC_ONLY/lock.json')}
    result=b.build_definition(*raws,context_raw=b.encoded(context),owner_scope_raw=owners,descriptor_raws=descriptors)
    scope=result['consumer_migration_scope']
    for key,value in result['generated_descriptors'].items():
        target=root/scope['replacement_descriptors'][key]['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b.encoded(value))
    loader_path=source/'research_supply_migration.py'
    specification=importlib.util.spec_from_file_location('r3_constructor_only',loader_path)
    module=importlib.util.module_from_spec(specification);specification.loader.exec_module(module)
    finder=module.prepare_namespace_loader(root,{'policy_id':base['policy_id']},base,context['base_migration'],scope)
    b.require(finder in sys.meta_path,'genuine_finder_not_installed')
    b.require(not any(name[:-3] in sys.modules for name in {**graph['primary36'],**graph['execution_support4']}),'actor_or_project_imported')
    record.update(status='PURE_PREPARE_COMPATIBLE_NOT_RUNTIME_QUALIFIED',materialized_sources=42,
        primary36=36,support4=4,shared_math=2,canonical24_runtime_not_executed=True,
        policy_fixture='policy_id_only_not_original_policy_execution',
        owner_and_cas_context='SYNTHETIC_NO_INSTALLATION_AUTHORITY',
        genuine_r3_factory_sha256=b.sha(loader_path.read_bytes()),future_receipt_consumed=False)
except BaseException as error:
    record.update(status='HELD',error_type=type(error).__name__,error=str(error))
finally:
    sys.meta_path[:]=original_meta;temporary.cleanup()
    record.update(seconds=time.monotonic()-start,boundary_denials=denied,finder_removed=True)
print(json.dumps(record,sort_keys=True))
raise SystemExit(0 if record.get('status')=='PURE_PREPARE_COMPATIBLE_NOT_RUNTIME_QUALIFIED' and not denied else 2)
