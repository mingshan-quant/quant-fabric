import contextlib,hashlib,io,json,runpy,sys
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;C=B/'typed-ft8-parent-forward-r2';O=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='b709ee8f5361530dfcff783af79ba6c1eb5e8fa99e7d08b2a339fe95e0973f63';m=json.loads(raw);rows=[]
for row in m['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
assert len(rows)==82 and sum(r['bytes'] for r in rows)==1072055
with contextlib.redirect_stdout(io.StringIO()) as cap:e=runpy.run_path(str(C/'verification/private_ft8_graph.py'))
author=json.loads(cap.getvalue());assert author['tests']==24;(O/'AUTHOR_PRIVATE_GRAPH_REPLAY.json').write_text(cap.getvalue())
graph=e['graph'];loaded=e['loaded'];original=graph.scoped_import;cases=[]
loaded.module(graph);cases.append({'name':'actual_fixed_private_graph_qualifies','status':'PASS'})
try:
 graph.scoped_import=contextlib.contextmanager(original)
 accepted=loaded.module(graph) is graph
 result=graph.scoped_import('qf_research_d_io',fromlist=('validate_derived_strategy_filename',))
 assert accepted and type(result).__name__=='_GeneratorContextManager'
 cases.append({'name':'ordinary_scoped_import_wrapped_in_genuine_contextmanager','status':'COUNTEREXAMPLE','actual_qualified':True,'original_AST_decorator_list_empty':True,'changed_call_result':'_GeneratorContextManager instead of original private IO view','original_function_executed':False})
finally:graph.scoped_import=original
try:
 original.__wrapped__=None
 assert loaded.module(graph) is graph
 cases.append({'name':'ordinary_function_added_wrapped_None','status':'COUNTEREXAMPLE','actual_qualified':True})
finally:delattr(original,'__wrapped__')
# Same actual-ordinary method boundary on the source-selected IO checks.
from qf_typed_migration_r2 import io as typed_module,current
for name,checker in [('typed_io_sources',typed_module.sources),('current_sources',current.sources)]:
 checker()
 klass=e['base'].ResearchDIO;method=klass._validate_task
 try:
  klass._validate_task=contextlib.contextmanager(method)
  checker()
  cases.append({'name':name+'_ordinary_base_method_context_wrapped','status':'COUNTEREXAMPLE','actual_qualified':True,'original_disk_source_unchanged':True})
 finally:klass._validate_task=method

(O/'SOURCE_READBACK.json').write_text(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'rows':rows},indent=2)+'\n')
(O/'LOADED_COUNTEREXAMPLES.json').write_text(json.dumps({'schema':'independent_typed_private_decorator_CE_r2','verdict':'NO_GO_LOADED_WRAPPER_DECLARATION_MISSING','cases':cases,'source_modified':False,'qualification_actual_function':True,'native':False,'production':False,'public180_modules_changed':False},indent=2)+'\n')
print(json.dumps({'verdict':'NO_GO','author_graph_replay':24,'counterexamples':sum(x['status']=='COUNTEREXAMPLE' for x in cases)}))
