import hashlib,json,sqlite3
from pathlib import Path
root=Path('/opt/quant-fabric');cfg=json.loads((root/'09_configs/research_executor_v1/native_live_runtime.json').read_bytes());run=cfg['preflight']['run_id'];p=root/'14_ledgers/research_live_consumer_v1/consumer.sqlite3'
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=2) as db:
 db.execute('pragma query_only=ON')
 rows=db.execute('''SELECT r.revision,r.revision_sha256,r.body FROM live_rule_revisions r JOIN live_rule_publications p USING(scope,revision,revision_sha256) WHERE p.run_id=? ORDER BY r.revision''',(run,)).fetchall()
 result=[]
 for number,pin,body in rows:
  assert hashlib.sha256(body.encode()).hexdigest()==pin
  value=json.loads(body);result.append({'revision':number,'sha256':pin,'previous':value.get('previous_revision_sha256'),
    'rules':[{'package':r['package_sha256'],'strategy':r['strategy_sha256'],'pairs':r['pairs']} for r in value['rules']]})
 print(json.dumps({'run':run,'revisions':result},sort_keys=True))
