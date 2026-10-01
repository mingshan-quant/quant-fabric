"""Read-only scoped inspection of native migration publication failure."""
import importlib.util
import json
from pathlib import Path

D=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('_diagnosis_context',D.parent.parent/'context.py')
c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
CODE=r'''
import datetime,difflib,hashlib,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
import operating_report as m
F=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
end=m.stamp('2026-09-19T22:00:00+00:00')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'checks':{}}
for n in ['current.json','seal.json','revisions/0001.json','revisions/0001.md','revisions/0002.json','revisions/0002.md','delivery.json','delivery_message.md']:
 p=F/n;out['files'][n]={'exists':p.exists()}
 if p.is_file():
  raw=p.read_bytes();out['files'][n].update(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),text=raw.decode())
out['runtime']={name:hashlib.sha256((R/'10_scripts'/name).read_bytes()).hexdigest() for name in ['operating_report.py','reporting_snapshot.py','reporting_dimensions.py']}
p=json.loads((F/'current.json').read_bytes());j=json.loads((F/p['json']['path']).read_bytes());md=(F/p['md']['path']).read_text()
out['pointer']=p
out['checks']={'pointer_report_id':p['report_id']==m.report_id(end),'report_id':j['report_id']==m.report_id(end),
 'window':j['window']==m.window_for(end),'schema':j['schema_version'] in (m.SCHEMA,'operating_snapshot_v2'),
 'seal':j.get('seal')==json.loads((F/'seal.json').read_bytes()),'source_identity':p.get('source_identity')==j['source_identity'],
 'json_hash':hashlib.sha256((F/p['json']['path']).read_bytes()).hexdigest()==p['json']['sha256'],
 'md_hash':hashlib.sha256((F/p['md']['path']).read_bytes()).hexdigest()==p['md']['sha256']}
try:
 rendered=m.render_markdown(j)
 out['checks']['render_equal']=rendered==md
 out['render_diff']=list(difflib.unified_diff(md.splitlines(),rendered.splitlines(),fromfile='stored',tofile='rerendered'))
 out['rendered_characters']=len(rendered);out['stored_characters']=len(md)
 out['rendered_text']=rendered
except Exception as e:out['render_exception']={'type':type(e).__name__,'message':str(e)[:500]}
try:out['read_ready']=m.read_ready(F,end) is not None
except Exception as e:out['read_ready_exception']={'type':type(e).__name__,'message':str(e)[:500]}
out['correction_files']=[str(p.relative_to(F)) for p in (F/'revision_delivery').glob('*/*') if p.is_file()]
print(json.dumps(out))
'''
v=c.run(CODE,45)
p=c.save('terminal-release-integrity/report-migration-diagnosis/native-readonly.json',v)
print(json.dumps({'path':str(p),'at':v['at'],'checks':v['checks'],'read_ready':v.get('read_ready'),
 'render_diff':v.get('render_diff'),'render_exception':v.get('render_exception'),
 'stored_characters':v.get('stored_characters'),'rendered_characters':v.get('rendered_characters'),
 'correction_files':v['correction_files']},indent=2))
