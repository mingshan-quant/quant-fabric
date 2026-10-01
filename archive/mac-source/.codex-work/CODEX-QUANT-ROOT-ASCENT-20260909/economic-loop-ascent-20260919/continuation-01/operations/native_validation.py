"""Execute candidate read-only modules in memory, never install on the Hub."""
import base64
import json
import sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from context import run

payload={n:base64.b64encode((BASE/'candidate/10_scripts'/f'{n}.py').read_bytes()).decode()
         for n in ('reporting_snapshot','reporting_dimensions','operating_report','mission_live_facts','observer_knowledge_projection')}
tests=base64.b64encode((BASE/'test_operations.py').read_bytes()).decode()
CODE='PAYLOAD='+repr(payload)+'\nTESTS='+repr(tests)+r'''
import base64,datetime,hashlib,io,json,sys,time,types,unittest
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'load_mode':'IN_MEMORY_NO_DEPLOYMENT',
     'cache_scope':'NEW_PYTHON_PROCESS_OS_PAGE_CACHE_UNCONTROLLED_NO_DROP_CACHES'}
out['candidate_source_hashes']={n:hashlib.sha256(base64.b64decode(v)).hexdigest() for n,v in PAYLOAD.items()}
before={n:hashlib.sha256((R/'10_scripts'/f'{n}.py').read_bytes()).hexdigest() for n in PAYLOAD}
for name,encoded in PAYLOAD.items():
 module=types.ModuleType(name);module.__file__=str(R/'10_scripts'/f'{name}.py');sys.modules[name]=module
 exec(compile(base64.b64decode(encoded),module.__file__,'exec'),module.__dict__)
test=types.ModuleType('operations_tests');test.__file__='/tmp/qf-operations-memory-test.py'
exec(compile(base64.b64decode(TESTS),test.__file__,'exec'),test.__dict__)
stream=io.StringIO();suite=unittest.defaultTestLoader.loadTestsFromModule(test)
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
out['tests']={'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'output':stream.getvalue()}
s=sys.modules['reporting_snapshot'];observed=datetime.datetime.now(datetime.timezone.utc)
rows,source=s._read_canonical_once(R,observed,timeout_seconds=18)
events,active,gaps=s.project_events(rows)
out['candidate']={'source':source,'rows':len(rows),'events':events,'active':active,'gaps':gaps}
end=s.stamp(s.window_for(observed)['end'])+datetime.timedelta(days=1)
out['incomplete_current_window_probe']=s._read_execution_separations_once(R,end-datetime.timedelta(days=1),end,observed,timeout_seconds=12)
out['incomplete_current_window_probe']['not_sealed_daily']=True
out['production_sources_unchanged']=before=={n:hashlib.sha256((R/'10_scripts'/f'{n}.py').read_bytes()).hexdigest() for n in PAYLOAD}
out['production_source_hashes']=before
old=types.ModuleType('reporting_snapshot_baseline');old.__file__=str(R/'10_scripts/reporting_snapshot.py')
exec(compile((R/'10_scripts/reporting_snapshot.py').read_bytes(),old.__file__,'exec'),old.__dict__)
oldrows,oldsource=old._read_canonical_once(R,observed,timeout_seconds=18)
oldevents,_,_=old.project_events(oldrows)
out['same_process_comparison']={'cache_scope':'SHARED_UNCONTROLLED_OS_CACHE_NO_COLD_SPEEDUP_CLAIM',
 'baseline':oldsource,'old_event_identities_preserved':{e['event_id']:e for e in oldevents}==
 {e['event_id']:e for e in events if e['event_id'] in {v['event_id'] for v in oldevents}},
 'candidate_additional_events':[e['identity'] for e in events if e['event_id'] not in {v['event_id'] for v in oldevents}]}
latest_end=s.window_for(observed)['end']
snapshot=s.collect_snapshot(R,window_end=latest_end,observed_at=observed)
report=sys.modules['operating_report'].project_report(snapshot,as_of=latest_end,
 generated_at=datetime.datetime.now(datetime.timezone.utc))
out['readonly_closed_window_projection']={'report':report,
 'markdown':sys.modules['operating_report'].render_markdown(report),
 'natural_seal_or_delivery':False,'scope':'READ_ONLY_PREVIEW_EXISTING_LAST_CLOSED_WINDOW_NO_PUBLICATION'}
knowledge=sys.modules['observer_knowledge_projection']
projection=knowledge.project_status(R,now=observed)
out['readonly_knowledge_projection']={'supply':projection['payload']['runtime_facts'].get('research_supply'),
 'semantic_sha256':projection['semantic_sha256'],'render_sha256':hashlib.sha256(knowledge.render(projection,1)).hexdigest(),
 'publication_executed':False}
print(json.dumps(out))
'''
out=run(CODE,limit=120)
target=BASE/(sys.argv[1] if len(sys.argv)>1 else 'native-validation-final.json')
with target.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps({'tests':out['tests'],'source':out['candidate']['source'],
    'new_events':[e for e in out['candidate']['events'] if e['identity']['task_id'].startswith('economic-loop-')],
    'separations':out['incomplete_current_window_probe'],
    'production_sources_unchanged':out['production_sources_unchanged']},ensure_ascii=False,indent=2))
