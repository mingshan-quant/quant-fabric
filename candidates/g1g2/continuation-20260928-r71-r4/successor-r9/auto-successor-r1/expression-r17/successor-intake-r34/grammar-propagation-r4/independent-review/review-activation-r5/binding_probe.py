import hashlib,json,pathlib
g=pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
prefix="04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/"
sha=lambda b:hashlib.sha256(b).hexdigest()
bundle_path=g/"deployment-activation-r5/bundle.json"
bundle=json.loads(bundle_path.read_bytes())
rows=[]
for r in bundle["files"]:
    assert r["path"].startswith(prefix)
    p=g/r["path"][len(prefix):]
    b=p.read_bytes()
    assert p.resolve()==p and len(b)==r["bytes"] and sha(b)==r["sha256"]
    rows.append({"path":r["path"],"sha256":sha(b),"bytes":len(b)})
source=json.loads((g/"deployment/review/manifest.json").read_bytes())
runtime=json.loads((g/"deployment/runtime-review/manifest.json").read_bytes())
keys=("consumer_migration_scope","consumer_owner_scope","original_source_pins","candidate_sources","launcher_plan","scoped_review_resource","scoped_review_resource_reference","history_unchanged")
assert all(runtime[k]==source[k] for k in keys)
actor=json.loads((g/"deployment/runtime-accepted/actor-receipt.json").read_bytes())
event_bytes=(g/"deployment/runtime-accepted/registry-event.json").read_bytes()
assert sha(event_bytes)==actor["registry_readback"]["sha256"]
event=json.loads(event_bytes)
consumption_path=g/"qualification/native/runtime/consumption.json"
consumption=json.loads(consumption_path.read_bytes())
assert consumption["registry_event_id"]==event["event_id"]
assert consumption["actor_receipt"]["sha256"]==sha((g/"deployment/runtime-accepted/actor-receipt.json").read_bytes())
assert consumption["manifest"]["sha256"]==sha((g/"deployment/runtime-review/manifest.json").read_bytes())
assert consumption["resource"]==runtime["scoped_review_resource_reference"]
native=consumption["native_capture"]
assert native["path"].startswith(prefix)
native_bytes=(g/native["path"][len(prefix):]).read_bytes()
assert sha(native_bytes)==native["sha256"]
proof=json.loads((g/"qualification/native/runtime/capture-proof.json").read_bytes())
assert proof["files"]["receipt"]==native
assert proof["binding"]["authorization_ref"]=="manifest-sha256:"+consumption["manifest"]["sha256"]
assert proof["execution"]["reason"]=="exited" and proof["execution"]["raw_complete"] is True
print(json.dumps({"bundle_sha256":sha(bundle_path.read_bytes()),"bundle_rows":rows,"eight_fields_equal":True,"current24_pin_count":len(runtime["consumer_migration_scope"]["replacement_source_pins"]),"event_id":event["event_id"],"consumption_sha256":sha(consumption_path.read_bytes()),"native_receipt_bound":True,"capture_scope_bound":True,"local_only":True,"live_HMAC_or_latest_registry_verified":False},sort_keys=True))
