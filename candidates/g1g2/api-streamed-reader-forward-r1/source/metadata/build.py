"""Create-only two-member RUN reader forward; no deployed file is edited."""
from pathlib import Path
import copy, hashlib, json

R = Path(__file__).resolve().parents[2]
OUT = R / 'metadata/d-api-streamed-reader-forward-r1/assembly'
sha = lambda b: hashlib.sha256(b).hexdigest()
j = lambda v: (json.dumps(v, ensure_ascii=False, indent=2) + '\n').encode()
base_raw = (R / 'metadata/RUN-multiprocessing-alias-r3/profile.json').read_bytes()
assert sha(base_raw) == 'ad4a7a704069cc26a64e42019edeb0d8e14956109bef5fbe31f1934f1b7459e2'
base = json.loads(base_raw)
plan = json.loads((R / 'metadata/RUN-multiprocessing-alias-r3/SOURCE_COPY_PLAN.json').read_bytes())
originals = {}
for row in plan['rows']:
    raw = (R / row['source_member']).read_bytes()
    assert len(raw) == row['bytes'] and sha(raw) == row['sha256']
    originals[row['name']] = raw
pins = {name: pin for role in base['profiles'].values() for name, pin in role.items()}
assert set(pins) == set(originals) and len(pins) == 84
assert all(sha(originals[n]) == pin for n, pin in pins.items())
src = R / 'candidate/runtime/d_hub_commitment_cut_r2'
reader = (src / 'deterministic_preengine_snapshot_diagnostic_v2.py').read_bytes()
query = (src / 'deterministic_snapshot_query_diagnostic_v2.py').read_bytes()
assert sha(reader) == 'a07cf805a463e1aa0d745618ba95a647104f9d33728bf67a9b3cd0cf6dc92964'
assert sha(query) == '24604cf9f24fb7f703eae87d42885d0a966c42ce512d88a9febfbbf06f99c4f5'
old_name = b'deterministic_snapshot_query_diagnostic_v2.py'
assert reader.count(old_name) == 5
reader = reader.replace(old_name, b'deterministic_snapshot_query.py')
changed = {'deterministic_preengine_snapshot.py': reader,
           'deterministic_snapshot_query.py': query}
new = copy.deepcopy(base)
for name, raw in changed.items():
    assert name in new['profiles']['control']
    new['profiles']['control'][name] = sha(raw)
identity = sha(json.dumps({'profiles':new['profiles'], 'dependencies':new['dependencies']},
    sort_keys=True, separators=(',', ':')).encode())
new['source_directory'] = '11_packages/research_supply/run-source-' + identity + '/runtime'
OUT.mkdir(exist_ok=False)
runtime = OUT / new['source_directory']
runtime.mkdir(parents=True)
rows = []
for name, old in sorted(originals.items()):
    raw = changed.get(name, old)
    p = runtime / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    rows.append(dict(name=name, path=str(p.relative_to(OUT)), bytes=len(raw), sha256=sha(raw),
        git_blob_sha1=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),
        action='FULL' if name in changed else 'REUSE',
        from_base_path=base['source_directory']+'/'+name))
profile = j(new)
(OUT / 'profile.json').write_bytes(profile)
(OUT / 'SOURCE_COPY_PLAN.json').write_bytes(j(dict(source_directory=new['source_directory'],
    base_profile_sha256=sha(base_raw), profile_sha256=sha(profile), changed_sources=sorted(changed),
    unchanged_source_count=82, rows=rows)))
for name, raw in changed.items():
    target = R / 'candidate/runtime/d_api_streamed_reader_forward_r1' / name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(raw)
cut = dict(schema='actual_API_streamed_task_reader_forward_cut_v1',
    base_profile_sha256=sha(base_raw), profile_sha256=sha(profile),
    base_source_directory=base['source_directory'], source_directory=new['source_directory'],
    profiles_count={role:len(v) for role,v in new['profiles'].items()},
    changed_members=[row for row in rows if row['action']=='FULL'],
    consumer_functions=['main.deterministic_preengine_check', 'main.canonical_d_task_inventory'],
    API_consumer_edit_required=False, API_import_name='deterministic_preengine_snapshot',
    query_helper_name='deterministic_snapshot_query.py',
    source_pin_rebinds=['source_pins.deterministic_preengine_snapshot.py',
        'source_pins.deterministic_snapshot_query.py', 'consumer_load_profile'],
    scope_and_entry_rebinds='New source directory/profile for future scope and affected RUN launchers. Preserve old accepted scope and tickets; fresh exact preimages required for any later production transaction.',
    unchanged_issuer_source=sha(originals['research_deterministic_grant.py']),
    issuer_latest_tasks_changed=False, unchanged_sandbox=sha(originals['deterministic_snapshot_sandbox.py']),
    loader_and_bootstrap_unchanged=True, graph_unchanged=new['dependencies']==base['dependencies'],
    SQL_and_seccomp_semantics_unchanged=True,
    caller_diagnostic_import_overlay_forbidden=True, profile_whitelist_only_fix=False,
    delegated_intake_source_phase='live=False needs final fixed profile/Worker identity, not future grant or D deployment',
    deployment=False, native_actual_API_execution=False, fullD=False, signing=False,
    integration='Main exact method-preserving assembly and original publishers only. Root provides offline source identities, not a production apply command.')
(OUT / 'ADOPTION_CUT.json').write_bytes(j(cut))
print(json.dumps(dict(profile_bytes=len(profile), profile_sha256=sha(profile),
    source_directory=new['source_directory'], changed=[dict(name=n,bytes=len(b),sha256=sha(b)) for n,b in changed.items()])))
