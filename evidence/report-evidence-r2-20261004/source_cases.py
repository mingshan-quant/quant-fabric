"""Shared synthetic parser cases; native scope differs from the index when asked."""
import hashlib
from pathlib import Path
import tempfile
import reporting_snapshot as S

def observe(module,category,value,*,native_scope='SERVICE_A_ONLY',index_scope='SERVICE_A_ONLY',
            bind_scope=True,corrupt_pin=False,**extra):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        def write(path,document):
            raw=S.json_bytes(document);q=root/path;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(raw)
            return {'path':path,'sha256':hashlib.sha256(raw).hexdigest()}
        document={'identity':'ID0','event_at':'2026-10-03T20:00:00Z','known_at':'2026-10-03T21:00:00Z',
                  'value':value,'synthetic':True,'not_a_signature':True,**extra}
        if native_scope is not None:document['scope']=native_scope
        source=write('04_reports/SYNTHETIC_ID0.json',document)
        if corrupt_pin:source['sha256']='0'*64
        fields={key:[key] for key in ['identity','value','event_at','known_at']}
        fields.update({key:[key] for key in extra if key in ['unit','coverage_complete','is_billed_cost']})
        if bind_scope:fields['scope']=['scope']
        row={'id':'ID0','category':category,'scope':index_scope,'source':source,'fields':fields}
        index=write('04_reports/SYNTHETIC_INDEX.json',{'schema':module.SCHEMA,'records':[row]})
        return module.read_sources(root,index,observed_at='2026-10-03T22:05:00Z')
