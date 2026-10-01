"""Close the one-shot allocation after a native stale claim, without retry."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/calendar-control-20260911'
T='root-ascent-20260909-v10-calendar-control-001'
sys.path[:0]=[str(R/'10_scripts'),str(D.parent)]
from deploy_api_pin_guard import host_identity
from build_frozen_program import freeze
from v8_canonical_kernel import submit_command


def sha(raw):return hashlib.sha256(raw).hexdigest()


def latest(conn):
    return conn.execute("SELECT payload_json,payload_sha256 FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 1",(str(R/'14_ledgers/tasks.jsonl'),T)).fetchone()


def no_result(conn):
    return conn.execute("SELECT count(*) FROM outbox WHERE ledger_path IN (?,?) AND json_extract(payload_json,'$.task_id')=?",(str(R/'14_ledgers/results.jsonl'),str(R/'14_ledgers/evidence_index.jsonl'),T)).fetchone()[0]==0


host_identity()
allocation=json.loads((D/'allocation.json').read_bytes())
assert sha((D/'OWNER_GRANT.txt').read_bytes())==allocation['owner_grant_sha256']
assert allocation['allocation']==1 and allocation['historical_charges']==6 and allocation['automatic_retries']==0
intent_path=D/'settlement-intent.json'
if intent_path.exists():
    intent=json.loads(intent_path.read_bytes())
else:
    c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
    raw,pin=latest(c);old=json.loads(raw)
    assert old['status']=='stale_claim' and old['retry_after_stale_claim'] is True
    assert no_result(c)
    claims=c.execute("SELECT count(distinct json_extract(payload_json,'$.claim_id')) FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=?",(str(R/'14_ledgers/tasks.jsonl'),T)).fetchone()[0]
    c.close()
    assert claims==1 and datetime.fromisoformat(old['lease_expires_at'])<datetime.now(timezone.utc)
    node=json.loads((R/'14_ledgers/latest_node_state.json').read_text())['workers']['local-01']
    assert not node.get('current_task') and node['runtime_instance_id']==old['worker_generation']
    update={k:v for k,v in old.items() if not k.startswith('_v8_')}
    update.update(event='task_lifecycle',status='expired',previous_status='stale_claim',
        timestamp=datetime.now(timezone.utc).isoformat(),result_status='no_result_received',
        retry_after_stale_claim=False,automatic_retry_authorized=False,
        closed_by='Owner one-shot grant settlement through existing v8 kernel',
        closure_reason='Native lease expired with no result/evidence; this single charged allocation is spent. Local engine start is UNKNOWN, not an economic Reject.',
        owner_grant_sha256=allocation['owner_grant_sha256'],charged_attempts=1,
        historical_charges_preserved=6,remaining_allocation=0,refund=0,
        engine_execution_proven=False,economic_outcome_class='UNAVAILABLE_NOT_ECONOMIC_REJECTION')
    intent={'task':update,'before_payload_sha256':pin,'command_id':'owner_one_shot_settlement:'+T,
            'allocation_sha256':sha((D/'allocation.json').read_bytes())}
    freeze(intent_path,intent)


def guard(conn):
    assert latest(conn)[1]==intent['before_payload_sha256'],'task_changed_do_not_override'
    assert no_result(conn),'late_result_requires_separate_truthful_settlement'
    assert sha((D/'allocation.json').read_bytes())==intent['allocation_sha256']


receipt=submit_command(intent['command_id'],'owner_one_shot_budget_settlement',
    [(R/'14_ledgers/tasks.jsonl',intent['task'])],root=R,
    metadata={'owner_grant_sha256':allocation['owner_grant_sha256'],
              'allocation_sha256':intent['allocation_sha256'],'research_retry':False,
              'economic_evidence':False,'independent_acceptance':False},precommit_check=guard)
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
after=json.loads(latest(c)[0]);c.close()
assert after['status']=='expired' and after['retry_after_stale_claim'] is False
result={'status':'ONE_ALLOCATION_SPENT_LEASE_EXPIRED_NO_RESULT','receipt':receipt,
        'task_id':T,'historical_charges':6,'new_charged_attempts':1,'refunds':0,
        'remaining':0,'actual_freqtrade_execution':'UNKNOWN','economic_result':None,
        'new_independent_economic_evidence':0,'new_live_profit_evidence':0,
        'next_action':'Resolve Windows claim receipt/local persistence/dispatch-to-engine or outbox evidence gap before any separately authorized retry; do not infer its cause from heartbeat.',
        'native_acceptance_session':'REMAINS_STOPPED','automatic_retry':False}
freeze(D/'settlement.json',result)
print(json.dumps(result))
