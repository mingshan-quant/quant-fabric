#!/usr/bin/env python3
"""Bounded read-only r1 receipt and exact-query session metadata probe."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inspect_auth_shape as audit

BODY = r'''
import datetime,sqlite3,signal,os,re,collections
signal.alarm(25)
identity()
root=Path('/opt/quant-fabric');home=root/'09_configs/hermes'
mission='CODEX-QUANT-ROOT-ASCENT-20260909'
d=root/'04_reports'/mission
attempt=d/'research/hermes-component-review-904e55b5c15a872e-native-route-r1'
query=bounded_read(d/'research/HERMES_REVIEW_QUERY_MAIN.txt',131072)
qsha='904e55b5c15a872e4824056f0961e4417ffa0234423125a32fd73973c04d91e6'
if digest(query)!=qsha: raise ValueError('QUERY_IDENTITY_CHANGED')
receipt_raw=bounded_read(attempt/'execution_receipt.json',32768)
receipt=json.loads(receipt_raw)
if receipt.get('request_sha256')!=qsha: raise ValueError('RECEIPT_QUERY_MISMATCH')
started_raw=bounded_read(attempt/'started.json',32768);started=json.loads(started_raw)
stdout=bounded_read(attempt/'native_stdout.txt',2097152)
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':mission,
    'host_identity_verified':True,'query_sha256':qsha,'model_calls_by_probe':0,'hub_writes_by_probe':0,
    'receipt_path':str(attempt/'execution_receipt.json'),'receipt_sha256':digest(receipt_raw),
    'receipt':{k:receipt.get(k) for k in ['status','started_at','finished_at','returncode','request_sha256',
        'response_path','response_sha256','response_bytes','canonical_acceptance','route','supersedes_attempt']},
    'stdout_hash_matches':digest(stdout)==receipt.get('response_sha256'),'stdout_bytes':len(stdout),
    'started_sha256':digest(started_raw),'started_pid':started.get('pid'),
    'started_pid_exists':Path('/proc/'+str(started.get('pid'))).exists(),
    'stderr_recorded':False}
start=datetime.datetime.fromisoformat(receipt['started_at']).timestamp()
finish=datetime.datetime.fromisoformat(receipt['finished_at']).timestamp()
if not 0<finish-start<300: raise ValueError('ATTEMPT_TIME_BOUND_MISMATCH')
result['elapsed_seconds']=finish-start
dbpath=home/'state.db'
result['state_db_path']=str(dbpath)
connection=sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True,timeout=1)
connection.row_factory=sqlite3.Row
connection.execute('PRAGMA query_only=ON')
connection.set_progress_handler(lambda: 1 if datetime.datetime.now().timestamp()-probe_begin>6 else 0,10000)
probe_begin=datetime.datetime.now().timestamp()
tables={r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('sessions','messages','session_model_usage')")}
result['native_tables_present']=sorted(tables)
matched=[]
if {'sessions','messages'}<=tables:
    candidates=connection.execute("SELECT count(*) FROM sessions WHERE source='cli' AND started_at BETWEEN ? AND ?",(start-2,finish+2)).fetchone()[0]
    result['cli_session_candidates_in_window']=candidates
    if candidates>12: raise ValueError('SESSION_CANDIDATE_BOUND')
    # Compare only the scoped query inside SQLite; no unrelated message content is returned.
    matched=connection.execute("""SELECT s.id FROM sessions s WHERE s.source='cli'
        AND s.started_at BETWEEN ? AND ? AND EXISTS
        (SELECT 1 FROM messages m WHERE m.session_id=s.id AND m.role='user'
         AND (m.content=? OR trim(m.content)=?)) ORDER BY s.started_at LIMIT 3""",
        (start-2,finish+2,query.decode(),query.decode().strip())).fetchall()
    result['exact_query_matched_sessions']=[r['id'] for r in matched]
    result['unmatched_cli_candidates_not_opened']=candidates-len(matched)
    columns={r['name'] for r in connection.execute('PRAGMA table_info(sessions)')}
    allowed=['id','source','started_at','ended_at','end_reason','message_count','tool_call_count',
        'input_tokens','output_tokens','cache_read_tokens','cache_write_tokens','reasoning_tokens',
        'estimated_cost_usd','actual_cost_usd','cost_status','cost_source','last_activity_at','api_call_count']
    selected=[k for k in allowed if k in columns]
    result['matched_session_metadata']=[]
    for hit in matched:
        sid=hit['id']
        row=dict(connection.execute('SELECT '+','.join(selected)+' FROM sessions WHERE id=?',(sid,)).fetchone())
        row['message_role_counts']=[dict(r) for r in connection.execute(
            'SELECT role,count(*) AS rows,min(timestamp) AS first_timestamp,max(timestamp) AS last_timestamp FROM messages WHERE session_id=? GROUP BY role',(sid,))]
        row['tool_name_counts']=[dict(r) for r in connection.execute(
            "SELECT tool_name,count(*) AS rows FROM messages WHERE session_id=? AND tool_name IS NOT NULL GROUP BY tool_name LIMIT 24",(sid,))]
        if 'session_model_usage' in tables:
            usagecols={r['name'] for r in connection.execute('PRAGMA table_info(session_model_usage)')}
            numeric=[k for k in ['api_call_count','input_tokens','output_tokens','cache_read_tokens','cache_write_tokens','reasoning_tokens','estimated_cost_usd','actual_cost_usd'] if k in usagecols]
            row['native_usage_totals']=dict(connection.execute('SELECT count(*) AS usage_rows,'+','.join('sum('+k+') AS '+k for k in numeric)+' FROM session_model_usage WHERE session_id=?',(sid,)).fetchone())
            row['native_usage_rows']=[dict(r) for r in connection.execute(
                'SELECT task,api_call_count,input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,reasoning_tokens,estimated_cost_usd,actual_cost_usd,cost_status,cost_source,first_seen,last_seen FROM session_model_usage WHERE session_id=? LIMIT 8',(sid,))]
        events=[]
        for message in connection.execute("SELECT id,role,timestamp,tool_calls,tool_name,length(content) AS content_characters FROM messages WHERE session_id=? ORDER BY id LIMIT 64",(sid,)):
            item={k:message[k] for k in ['id','role','timestamp','tool_name','content_characters']}
            if message['tool_calls']:
                calls=json.loads(message['tool_calls'])
                item['calls']=[]
                for call in calls[:24]:
                    function=call.get('function',{})
                    args=function.get('arguments') or '{}'
                    if isinstance(args,str): args=json.loads(args)
                    data=json.dumps(args,ensure_ascii=False)
                    paths=sorted(set(re.findall(r'/opt/quant-fabric/[A-Za-z0-9_./-]+',data)))
                    approved=[];other=0
                    for path in paths:
                        # Only return paths whose full identity or parent appears in the approved query.
                        if (path in query.decode() or str(Path(path).parent)+'/' in query.decode()) and not re.search(r'(?:secret|credential|\.env|auth\.json|config\.yaml)',path,re.I):
                            approved.append(path)
                        else: other+=1
                    item['calls'].append({'name':function.get('name'),
                        'query_scoped_paths':approved,'other_paths_not_emitted':other,
                        'code_operation_presence':{k:k in data for k in ['zipfile','sha256','read_csv','fundingRate','balance','trades']}})
            events.append(item)
        row['message_metadata_no_content']=events
        row['execution_result_shapes']=[]
        for message in connection.execute("SELECT id,tool_name,content FROM messages WHERE session_id=? AND role='tool' AND tool_name IN ('terminal','execute_code') ORDER BY id LIMIT 8",(sid,)):
            content=message['content'] or ''
            if len(content)>32768: raise ValueError('TOOL_RESULT_SHAPE_BOUND')
            try: payload=json.loads(content)
            except ValueError: payload={}
            if not isinstance(payload,dict): payload={}
            item={'id':message['id'],'tool_name':message['tool_name'],
                'structured_result':bool(payload),'error_field_nonempty':bool(payload.get('error')),
                'numeric_or_boolean_status':{k:payload[k] for k in ['exit_code','returncode','success','is_error','timed_out']
                    if k in payload and isinstance(payload[k],(bool,int,float))},
                'error_terms_present':[term for term in ['not found','No such file or directory','Permission denied','Operation not permitted',
                    'approval','blocked','disabled','read-only','timeout','SyntaxError','NameError','FileNotFoundError',
                    'ModuleNotFoundError','sandbox','denied','missing','unsupported','python','parameter','import','subprocess'] if term.lower() in content.lower()]}
            row['execution_result_shapes'].append(item)
        result['matched_session_metadata'].append(row)
connection.close()
result['log_file_metadata']=[]
result['matched_log_events']=[]
local_start=datetime.datetime.fromtimestamp(start-2).strftime('%Y-%m-%d %H:%M:%S')
local_end=datetime.datetime.fromtimestamp(finish+2).strftime('%Y-%m-%d %H:%M:%S')
result['native_log_local_time_window']=[local_start,local_end]
categories={
    'tool_execution':r'(?i)(executing tool|tool call|tool result|running tool)',
    'api_request':r'(?i)(api request|api call|request to|completion request)',
    'api_response':r'(?i)(api response|response received|response from|finish_reason)',
    'budget':r'(?i)(run.budget|budget.exceeded|time.budget)',
    'timeout':r'(?i)(timeout|timed out)',
    'interrupt':r'(?i)(interrupt|SIGTERM|SIGINT|cancelled|canceled)',
    'shutdown':r'(?i)(shutdown|cleanup|cli_close|session.end|close)',
    'usage':r'(?i)(tokens|usage|estimated.cost)',
    'authentication_error':r'(?i)(HTTP 401|AuthenticationError|Missing Authentication header)',
    'warning_or_error':r'(?i)(error|failed|warning|exception)',
    'compression':r'(?i)(compress|summari)',
}
for name in ['agent.log','agent.log.1','errors.log','errors.log.1']:
    path=home/'logs'/name
    if path.is_file():
        st=path.stat();result['log_file_metadata'].append({'path':str(path),'bytes':st.st_size,'mtime':st.st_mtime})
        if st.st_mtime<start-2: continue
        if st.st_size>6291456: raise ValueError('LOG_FILE_BOUND')
        with path.open(errors='replace') as stream:
            for line_number,line in enumerate(stream,1):
                if not local_start<=line[:19]<=local_end: continue
                sid=next((r['id'] for r in matched if r['id'] in line),None)
                if not sid: continue
                if len(result['matched_log_events'])>=128: raise ValueError('LOG_EVENT_BOUND')
                header=re.match(r'^(.{23}) (DEBUG|INFO|WARNING|ERROR|CRITICAL)(?: \[[^\]]+\])? ([A-Za-z0-9_.]+):',line)
                event={'path':str(path),'line':line_number,'session_id':sid,
                    'time':line[:23],'level':header[2] if header else None,'logger':header[3] if header else None,
                    'categories':[k for k,pattern in categories.items() if re.search(pattern,line)],
                    'error_class_names':sorted(set(re.findall(r'\b[A-Z][A-Za-z]{1,40}(?:Error|Exception)\b',line)))}
                budget=re.search(r'Run budget wrap-up notice injected \(budget=(\d+)s, elapsed=(\d+)s\)',line)
                if budget: event['run_budget_wrapup']={'budget_seconds':int(budget[1]),'elapsed_seconds':int(budget[2])}
                tool=re.search(r'[Tt]ool ([a-z_]+) (returned error|completed) \(([0-9.]+)s',line)
                if tool: event['tool_result']={'name':tool[1],'status':tool[2],'duration_seconds':float(tool[3])}
                result['matched_log_events'].append(event)
print(json.dumps(result))
'''

if __name__ == '__main__':
    prefix = audit.code().split(audit.PROBE)[0]
    process = subprocess.run(audit.SSH, input=prefix+BODY, text=True, capture_output=True, timeout=40)
    if process.returncode or len(process.stdout)>131072:
        print(json.dumps({'status':'R1_READ_ONLY_PROBE_FAILED','returncode':process.returncode}))
        raise SystemExit(3)
    result = json.loads(process.stdout)
    audit.write_json(HERE/'r1-runtime-metadata.json', result)
    print(json.dumps(result, indent=2))
