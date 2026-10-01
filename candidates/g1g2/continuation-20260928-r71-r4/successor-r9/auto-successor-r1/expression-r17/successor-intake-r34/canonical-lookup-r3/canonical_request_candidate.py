"""Candidate only. No production loader or source-pin identity is asserted."""
import json
import re
import sqlite3
import time


def canonical_request(root,task_id,floor):
    # A policy watermark is a search hint, never evidence ownership. Exact task
    # identity plus the authenticated request/claim bindings below define scope.
    if not isinstance(task_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,160}',task_id):
        raise ValueError('supply_request_task_identity')
    deadline=time.monotonic()+10
    c=sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
    c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
    try:
        c.execute('BEGIN')
        out={}
        ledger_scope=','.join("'"+str(root/'14_ledgers'/f'{name}.jsonl').replace("'","''")+"'"
            for name in ('tasks','evidence_index'))
        for name in ('tasks','evidence_index'):
            # Require the qualified identity index; do not fall back to a scan.
            # Keep the original lexical guard as a residual for escaped JSON.
            values=c.execute("SELECT payload_json,commit_seq FROM outbox INDEXED BY outbox_request_task_v1 "
                "WHERE ledger_path IN ("+ledger_scope+") AND ledger_path=? "
                "AND json_extract(payload_json,'$.task_id')=? "
                "AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,'$.task_id') "
                "ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101",
                (str(root/'14_ledgers'/f'{name}.jsonl'),task_id,task_id,task_id)).fetchall()
            if len(values)>100:raise ValueError('supply_request_history_limit')
            out[name]=[dict(json.loads(v),_v8_commit_seq=seq) for v,seq in values]
        return out
    finally:c.close()


