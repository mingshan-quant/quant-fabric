import hashlib,json,sqlite3
from pathlib import Path
root=Path('/opt/quant-fabric');cfg=json.loads((root/'09_configs/research_executor_v1/native_live_runtime.json').read_bytes());run=cfg['preflight']['run_id'];book=root/'14_ledgers/research_live_consumer_v1';target='1eb73720a148f6289fd91ce98debbc96d64c8353bf1a6ff4f1a2819ce871964d';sha='0206167e67de405cc874314a4b716643e8e483d1c89e566193f4c2914af0fc65'
with sqlite3.connect((book/'consumer.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2) as db:
 db.execute('PRAGMA query_only=ON')
 row=db.execute('''SELECT p.revision_sha256,r.body FROM live_rule_publications p JOIN live_rule_revisions r USING(scope,revision,revision_sha256) WHERE run_id=? ORDER BY p.revision DESC LIMIT 1''',(run,)).fetchone()
 if not row:print(json.dumps({'run':run,'revision':'MISSING'}));raise SystemExit(0)
 pin,body=row;revision=json.loads(body);rules=revision.get('rules',[])
 print(json.dumps({'run':run,'revision':revision.get('revision'),'revision_sha256':pin,'body_sha256_matches':hashlib.sha256(body.encode()).hexdigest()==pin,'rule_count':len(rules),'target_package_present':any(r.get('package_sha256')==target for r in rules),'target_source_present':any(r.get('strategy_sha256')==sha for r in rules)},sort_keys=True))
