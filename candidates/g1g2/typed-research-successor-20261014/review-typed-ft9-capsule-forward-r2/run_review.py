"""Independent bounded pure-data review. No application or runtime replacements."""
import ast, base64, copy, hashlib, io, json, subprocess, sys, zipfile
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
sys.dont_write_bytecode = True
B = Path('/workspace/typed-research-successor-20261014')
C = B/'typed-ft9-capsule-forward-r2'
OUT = Path(__file__).parent
def digest(raw): return hashlib.sha256(raw).hexdigest()
def save(name, value):
    (OUT/name).write_text(json.dumps(value, indent=2, sort_keys=True)+'\n')
def integrity():
    raw=(C/'MANIFEST.json').read_bytes()
    assert digest(raw)=='61eb5abd9e5babbf590e5706ca18f59a046a822490a086cf6ec9351097c4b445'
    m=json.loads(raw)
    assert len(m['files'])==17 and sum(r['bytes'] for r in m['files'])==125936
    for row in m['files']:
        data=(C/row['path']).read_bytes()
        assert len(data)==row['bytes'] and digest(data)==row['sha256'],row['path']
        assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==row['git_blob_sha1']
    return m
manifest=integrity()
reuse=json.loads((C/'EXACT_REUSE_INDEX.json').read_bytes())
for r in reuse['files']:
    assert (C/r['path']).read_bytes()==(B/'typed-ft9-memory-export-r1'/r['path']).read_bytes()
assert (C/'PREDECESSOR_MANIFEST_R1.json').read_bytes()==(B/'typed-ft9-memory-export-r1'/'MANIFEST.json').read_bytes()
source=C/'verification/capsule_cost_data.py'
tree=ast.parse(source.read_bytes())
removed=[]; body=[]
for node in tree.body:
    if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Attribute) and node.value.func.attr=='write_text':
        removed.append(ast.unparse(node.value.func.value))
    else: body.append(node)
assert len(removed)==2,removed
tree.body=body
env={'__file__':str(source),'__name__':'independent_pure_author_replay'}
capture=io.StringIO()
with redirect_stdout(capture):exec(compile(tree,str(source),'exec'),env)
assert env['value']==json.loads((C/'AUTHOR_RESULTS.json').read_bytes())
save('AUTHOR_PURE_REPLAY.json',dict(status='PASS',tests=17,actual_utc=datetime.now(timezone.utc).isoformat(),results=env['value'],instrumentation='Only two top-level frozen-output write_text statements omitted; assertions retained',removed_output_paths=removed))
c=env['c']; raw=env['raw']; p=env['p']; ctx=env['context']; window=env['window']
cases=[]
def reject(name, fn, suffix=None):
    try:fn()
    except ValueError as e:
        text=str(e)
        assert suffix is None or text.endswith(':'+suffix),(name,text)
        cases.append(dict(case=name,status='REFUSED',predicate=text.split(':',1)[-1]))
    else:raise AssertionError(name+' accepted')
def record(name):cases.append(dict(case=name,status='PASS'))
def rebuild(changes=None, extra=None, compression=zipfile.ZIP_STORED, symlink=None):
    with zipfile.ZipFile(io.BytesIO(raw)) as a:parts={n:a.read(n) for n in a.namelist()}
    parts.update(changes or {})
    if extra:parts.update(extra)
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',compression=compression) as a:
        for n,data in parts.items():
            info=zipfile.ZipInfo(n)
            if n==symlink:info.external_attr=0o120777<<16
            a.writestr(info,data,compress_type=compression)
    return output.getvalue()
reject('non_archive',lambda:c.read_capsule(b'not a zip'),'invalid_archive')
reject('extra_traversal_member',lambda:c.read_capsule(rebuild(extra={'../outside':b'x'})),'exact_capsule_members')
reject('deflate_not_stored',lambda:c.read_capsule(rebuild(compression=zipfile.ZIP_DEFLATED)),'capsule_member_shape')
reject('symlink_member',lambda:c.read_capsule(rebuild(symlink='strategy.py')),'capsule_member_shape')
reject('part_bytes_tampered',lambda:c.read_capsule(rebuild({'strategy.py':b'class Different: pass\n'})),'capsule_file_identity')
reject('empty_capsule',lambda:c.read_capsule(b''),'capsule_byte_bound')
reject('bool_window_not_seconds',lambda:c.execution_window([True,window[1]]),'execution_window')
reject('reversed_window',lambda:c.execution_window(window[::-1]),'execution_window')
reject('null_context',lambda:c.context(None),'context_fields')
bad=dict(ctx);bad['grant_sha256']='secret/not-hash'
reject('malformed_grant_digest',lambda:c.context(bad),'context_digest_grant_sha256')
for key in ('task_id','claim_id','worker_generation','grant_sha256','runtime_ready_sha256','parent_window_sha256'):
    bad=dict(ctx);bad[key]='different' if key.endswith('_id') or key=='worker_generation' else 'f'*64
    reject('external_'+key+'_mismatch',lambda bad=bad:c.recompute_paired(raw,p,bad,window),'external_context_or_window_mismatch')
with zipfile.ZipFile(io.BytesIO(raw)) as a: header=json.loads(a.read('source.json'));stats=a.read('stats.json');meta=a.read('export_metadata.json')
assert stats==env['encoded'](env['export']) and meta==env['encoded'](env['meta']);record('raw_stats_and_metadata_byte_preservation')
header['files']['stats.json']['bytes']=True
reject('bool_index_size_rejected',lambda:c.read_capsule(rebuild({'source.json':json.dumps(header).encode()})),'capsule_file_identity')
a=dict(env['audit']);a['installed_at']='2026-10-14T14:00:01'
reject('naive_audit_time',lambda:c.recompute_paired(env['make'](a=a),p,ctx,window),'audit_execution_window')
a=dict(env['audit']);a['historical_truth']=True
reject('historical_audit_not_replay',lambda:env['make'](a=a),'offline_audit_shape')
a=dict(env['audit']);a['unexpected_path_secret']='secret'
reject('extra_audit_key',lambda:env['make'](a=a),'offline_audit_shape')
e=copy.deepcopy(env['export']);e['strategy']['Minimal']['trades'][0]['funding_fees']=None
report=c.recompute_paired(env['make'](e),p,ctx,window)['report']['cashflow']
assert not report['valid'] and report['totals'] is None;record('null_funding_no_zero_fallback')
result=c.recompute_paired(raw,p,ctx,window)
for key in ('archive_or_audit_authentication','loaded_runtime_proven','resource_qualification','execution_eligible','economic_admission'):assert result[key] is False
record('association_does_not_promote_authority')
save('INDEPENDENT_PURE_RESULTS.json',dict(status='PASS',tests=len(cases),cases=cases,actual_utc=datetime.now(timezone.utc).isoformat(),application=False,vendor=False,native=False))
request=json.loads((C/'verification/SYNTHETIC_REQUEST.json').read_bytes())
entry=C/'runtime/qf_ft9_verifier_entry_r2.py'
def run(name, data, flags=('-I','-B','-S'), args=(), expected=None):
    command=[sys.executable,*flags,str(entry),*args]
    r=subprocess.run(command,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    assert not r.stderr,(name,r.stderr)
    value=json.loads(r.stdout)
    if expected is None:
        assert r.returncode==0 and value['execution_eligible'] is False
    else:
        assert r.returncode==2 and value['stage']==expected[0] and value['predicate']==expected[1],(name,r.returncode,value)
        assert value['raw_error_exported'] is False and value['first_failure_preserved'] is True
        assert value['execution_eligible'] is False and value['resource_qualification'] is False
    (OUT/(name+'.stdout.json')).write_bytes(r.stdout)
    return dict(case=name,argv=command,exit_code=r.returncode,stdout_bytes=len(r.stdout),stdout_sha256=digest(r.stdout),stderr_bytes=len(r.stderr),stage=value.get('stage'),predicate=value.get('predicate'))
encoded=lambda obj:json.dumps(obj,separators=(',',':'),allow_nan=False).encode()
isolated=[run('isolated_positive',encoded(request)),run('empty_input',b'',expected=('INPUT','input_byte_bound')),run('bad_JSON',b'not json SECRET',expected=('INPUT','UNMAPPED')),run('duplicate_request_key',b'{"params":{},"params":{}}',expected=('INPUT','duplicate_JSON_key')),run('missing_request_fields',b'{}',expected=('INPUT','request_fields')),run('nonfinite_input',b'{"a":NaN}',expected=('INPUT','nonfinite_input')),run('wrong_isolation_flags',b'',flags=('-B','-S'),expected=('SOURCE','isolated_no_site_no_bytecode_required')),run('extra_argv',b'',args=('untrusted-secret',),expected=('SOURCE','no_arbitrary_arguments'))]
bad=copy.deepcopy(request);bad['capsule_b64']='SECRET!';isolated.append(run('invalid_base64',encoded(bad),expected=('INPUT','UNMAPPED')))
bad=copy.deepcopy(request);bad['context']['claim_id']='different';isolated.append(run('different_claim',encoded(bad),expected=('CONSUMER','external_context_or_window_mismatch')))
bad=copy.deepcopy(request);bad['window']=[True,window[1]];isolated.append(run('bool_seconds',encoded(bad),expected=('CONSUMER','execution_window')))
bad=copy.deepcopy(request);bad['capsule_b64']=base64.b64encode(b'badzip').decode();isolated.append(run('invalid_archive',encoded(bad),expected=('CONSUMER','UNMAPPED')))
save('ISOLATED_ENTRY_RESULTS.json',dict(status='PASS',tests=len(isolated),cases=isolated,actual_utc=datetime.now(timezone.utc).isoformat(),scope='Fixed fresh isolated pure verifier only, not application or native process qualification'))
integrity()
assert not list(C.rglob('__pycache__'))
save('INTEGRITY_RESULTS.json',dict(status='PASS',manifest_sha256=digest((C/'MANIFEST.json').read_bytes()),files=17,bytes=125936,all_size_sha256_gitblob_match=True,r1_runtime_exact_reuse=5,predecessor_manifest_exact=True,after_review_unchanged=True))
print(json.dumps(dict(status='PASS',author_tests=17,independent_pure=len(cases),isolated_entry=len(isolated))))
