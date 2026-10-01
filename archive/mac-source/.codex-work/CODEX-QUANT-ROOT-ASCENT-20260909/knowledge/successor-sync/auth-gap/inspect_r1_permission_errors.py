#!/usr/bin/env python3
"""Read only the four exact-query permission errors; never execute their calls."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inspect_auth_shape as audit

BODY = r'''
import os,re,sqlite3,signal,datetime,contextlib,io
stage='identity'
signal.alarm(20)
identity()
root=Path('/opt/quant-fabric');runtime=root/'06_services/hermes/hermes-agent';home=root/'09_configs/hermes'
mission='CODEX-QUANT-ROOT-ASCENT-20260909';d=root/'04_reports'/mission
q=bounded_read(d/'research/HERMES_REVIEW_QUERY_MAIN.txt',131072)
qsha='904e55b5c15a872e4824056f0961e4417ffa0234423125a32fd73973c04d91e6'
if digest(q)!=qsha: raise ValueError('QUERY_IDENTITY_CHANGED')
sid='20260909_205429_a32ebe'
connection=sqlite3.connect('file:'+str(home/'state.db')+'?mode=ro',uri=True,timeout=1)
connection.row_factory=sqlite3.Row
connection.execute('PRAGMA query_only=ON')
if not connection.execute("SELECT 1 FROM messages WHERE session_id=? AND role='user' AND (content=? OR trim(content)=?) LIMIT 1",(sid,q.decode(),q.decode().strip())).fetchone():
    raise ValueError('EXACT_SESSION_QUERY_MISMATCH')
sys.path.insert(0,str(runtime.resolve()))
stage='redactor_import'
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    from agent import redact
# Full replacements apply only to this readback process, not production config or guards.
redact._mask_token=lambda value:'[REDACTED]'
redact._mask_token_nonreusable=lambda value:'[REDACTED]'
def clean(text,argument_values):
    for value in sorted(argument_values,key=len,reverse=True):
        if len(value)>32: text=text.replace(value,'[REDACTED_CALL_ARGUMENT]')
    text=redact.redact_sensitive_text(text,force=True,redact_url_credentials=True)
    text=re.sub(r'https?://[^\s<>]+','[REDACTED_URL]',text)
    text=re.sub(r'/opt/quant-fabric/[^\s<>\x22\x27]+','[SCOPED_PATH_REDACTED]',text)
    text=re.sub(r'(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9_-])','[OPAQUE_VALUE_REDACTED]',text)
    if len(text)>4096: raise ValueError('ERROR_TEXT_BOUND')
    return text
arguments={}
for row in connection.execute("SELECT tool_calls FROM messages WHERE session_id=? AND role='assistant' AND tool_calls IS NOT NULL LIMIT 8",(sid,)):
    for call in json.loads(row['tool_calls'] or '[]'):
        value=call.get('function',{}).get('arguments') or '{}'
        if isinstance(value,str): value=json.loads(value)
        arguments[call.get('id')]=[v for v in value.values() if isinstance(v,str)]
errors=[]
for mid,name in [(92113,'terminal'),(92116,'execute_code'),(92120,'terminal'),(92124,'terminal')]:
    stage='error_message_'+str(mid)
    row=connection.execute("SELECT id,tool_name,tool_call_id,content,timestamp FROM messages WHERE session_id=? AND id=? AND role='tool'",(sid,mid)).fetchone()
    if row is None or row['tool_name']!=name: raise ValueError('TOOL_IDENTITY_MISMATCH')
    content=row['content'] or ''
    if len(content)>32768: raise ValueError('TOOL_RESULT_BOUND')
    payload,end=json.JSONDecoder().raw_decode(content.lstrip())
    error=payload.get('error') if isinstance(payload,dict) else None
    if not isinstance(error,str) or not error: raise ValueError('STRUCTURED_PERMISSION_ERROR_REQUIRED')
    safe=clean(error,arguments.get(row['tool_call_id'],[]))
    errors.append({'message_id':mid,'tool_name':name,'timestamp':row['timestamp'],
        'exact_error_redacted':safe,'trailing_non_error_content_omitted':bool(content.lstrip()[end:].strip())})
connection.close()
stage='existing_helper_file_identity'
paths=[runtime/'venv/bin/hermes',root/'10_scripts/hub_canonical_accept.py',
    home/'scripts/canonical_delivery_notification_dispatch.py']
helpers=[]
for path in paths:
    item={'path':str(path),'regular_file_exists':path.is_file()}
    if path.is_file():
        resolved=path.resolve()
        if root not in resolved.parents: raise ValueError('HELPER_OUTSIDE_EXISTING_HUB_ROOT')
        item['resolved_path']=str(resolved)
        item['source_sha256']=digest(bounded_read(resolved,262144))
    helpers.append(item)
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'mission':mission,'query_sha256':qsha,'native_session_id':sid,'host_identity_verified':True,
    'model_calls_by_probe':0,'hub_writes_by_probe':0,'approval_changes':0,'errors':errors,
    'known_existing_helper_presence_only':helpers,'existing_home_path':str(home),
    'separate_acceptor_profile_or_recompute_authority_proven':False,
    'redactor_source_sha256':digest(bounded_read(runtime.resolve()/'agent/redact.py',131072)),
    'scope':'Exact-query error metadata only; no tool retry, approval decision, runtime authentication, or signer invocation.'}))
'''

if __name__ == '__main__':
    prefix = audit.code().split(audit.PROBE)[0]
    wrapped = '\ntry:\n    exec('+repr(BODY)+')\nexcept Exception as error:\n    print(json.dumps({"error_class":type(error).__name__,"stage":globals().get("stage")}))\n'
    run = subprocess.run(audit.SSH, input=prefix+wrapped, text=True, capture_output=True, timeout=30)
    if run.returncode or len(run.stdout)>32768:
        print(json.dumps({'status':'SCOPED_PERMISSION_ERROR_READ_FAILED','returncode':run.returncode}))
        raise SystemExit(3)
    result = json.loads(run.stdout)
    if 'error_class' in result:
        print(json.dumps(result))
        raise SystemExit(3)
    audit.write_json(HERE/'r1-permission-errors.json', result)
    print(json.dumps(result, indent=2))
