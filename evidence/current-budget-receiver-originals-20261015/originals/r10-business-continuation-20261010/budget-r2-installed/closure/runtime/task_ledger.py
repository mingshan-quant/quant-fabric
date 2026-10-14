"""Small versioned journal in Main's existing private state, all actors one cap.

Append-only, process lock, fsync before reservation returns. No refund API.
No scheduler, economic ledger, credential, deployment or grant operations.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
from task_authority import CAP, COMPLETE_TASK, PER_SEND, STAGES, integer, need, private, stamp

DAY_KINDS = frozenset(('DAY_AUTHORITY','DAY_HOLD','DAY_WIRE','DAY_CLOSE','DAY_SETTLED'))


def encode(v): return (json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


class Ledger:
    def __init__(self, directory, registration):
        self.directory = Path(directory); private(self.directory, True)
        self.registration = registration
        self.path = self.directory / 'task-budget-journal-v1.jsonl'
        self.lock_path = self.directory / 'task-budget-journal-v1.lock'

    @contextmanager
    def locked(self):
        private(self.directory, True)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            private(self.lock_path)
            need(os.fstat(fd).st_ino == self.lock_path.stat().st_ino, 'lock_identity')
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)

    def rows(self):
        if not self.path.exists(): return []
        before = private(self.path)
        need(before.st_size <= 1048576, 'journal_size')
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            need((st.st_dev,st.st_ino)==(before.st_dev,before.st_ino),'journal_identity')
            with os.fdopen(fd, 'rb', closefd=False) as f: raw = f.read(1048577)
        finally: os.close(fd)
        need(len(raw) == before.st_size and raw.endswith(b'\n'), 'partial_journal_unknown')
        rows = []; previous = '0'*64
        from task_authority import strict
        for line in raw.splitlines():
            row = strict(line); digest = row.pop('sha256', None)
            need(row.get('seq') == len(rows)+1 and row.get('previous') == previous
                 and row.get('complete_task_id') == COMPLETE_TASK
                 and hashlib.sha256(encode(row)).hexdigest() == digest, 'journal_chain')
            row['sha256'] = digest; rows.append(row); previous = digest
        need(len(rows) <= 1024, 'journal_count')
        if rows:
            need(rows[0]['kind'] == 'OPEN' and rows[0]['registration_sha256'] == self.registration['raw_sha256'], 'registration_identity_no_reset')
        return rows

    def append(self, rows, kind, **fields):
        # Once forward daily authority is adopted, legacy cost writers may
        # finish/recover old work but cannot reserve/send outside the same cap.
        if any(r['kind']=='DAY_AUTHORITY' for r in rows):
            need(kind in DAY_KINDS or kind in ('TERMINAL','QUARANTINE','PROVIDER_RECOVERED'),
                'daily_authority_requires_daily_adapter')
        need(len(rows) < 1024, 'journal_count')
        row = dict(fields, kind=kind, seq=len(rows)+1, previous=rows[-1]['sha256'] if rows else '0'*64,
            complete_task_id=COMPLETE_TASK, created_utc=datetime.now(timezone.utc).isoformat())
        row['sha256'] = hashlib.sha256(encode(row)).hexdigest(); raw = encode(row)
        flags = os.O_WRONLY | os.O_NOFOLLOW | (os.O_APPEND if rows else os.O_CREAT | os.O_EXCL)
        fd = os.open(self.path, flags, 0o600)
        try:
            private(self.path)
            st = os.fstat(fd); need(st.st_ino == self.path.stat().st_ino, 'append_identity')
            need(st.st_size + len(raw) <= 1048576, 'journal_size')
            with os.fdopen(fd, 'ab', closefd=False) as f: f.write(raw); f.flush(); os.fsync(fd)
        finally: os.close(fd)
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
        return row

    def initialize(self):
        with self.locked():
            rows = self.rows()
            if not rows:
                r = self.registration
                self.append(rows, 'OPEN', registration_sha256=r['raw_sha256'],owner_sha256=r['owner_sha256'],
                    ceiling_micro_cny=r['ceiling_micro_cny'],opening_risk_micro_cny=r['opening_risk_micro_cny'],
                    opening_risks=r['opening_risks'],historical_unknown_refs=r['historical_unknown_refs'],
                    actual_charge_micro_cny=None,refund=False)
            return self.status_unlocked(self.rows())

    def status_unlocked(self, rows):
        need(rows, 'not_initialized')
        ceiling = rows[0]['ceiling_micro_cny']; used = rows[0]['opening_risk_micro_cny']
        busy = set(); consumed = set(); unknown_provider = set()
        for row in rows[1:]:
            kind = row['kind']
            if kind in ('SESSION','EXTERNAL'):
                if kind == 'SESSION':
                    need(row['stage'] not in consumed, 'duplicate_stage')
                    consumed.add(row['stage']); busy.add(row['stage'])
                used += row['reserved_upper_micro_cny']
            elif kind == 'TERMINAL': busy.discard(row['stage'])
            elif kind == 'QUARANTINE':
                busy.discard(row['stage']); unknown_provider.add(row['stage'])
            elif kind == 'PROVIDER_RECOVERED':
                need(row['stage'] in consumed and row['stage'] not in busy and
                    row.get('provider_terminal_observed') is True and row.get('reserved_risk_retained') is True,
                    'invalid_recovery_row')
                unknown_provider.discard(row['stage'])
            elif kind == 'BALANCE': ceiling = min(ceiling, row['risk_ceiling_micro_cny'])
            elif kind != 'PHYSICAL' and kind not in DAY_KINDS: raise ValueError('shared_task_budget:unknown_journal_kind')
        need(used <= ceiling <= CAP, 'journal_exceeds_cap')
        return {'schema':'qf_shared_task_budget_status_v1','complete_task_id':COMPLETE_TASK,
            'ceiling_micro_cny':ceiling,'reserved_or_committed_risk_micro_cny':used,
            'remaining_micro_cny':ceiling-used,'busy_stages':sorted(busy),'consumed_stages':sorted(consumed),
            'unknown_provider_stages':sorted(unknown_provider),
            'actual_charge_micro_cny':None,'unknown_not_refunded':True,'grant_effective':False}

    def status(self):
        with self.locked(): return self.status_unlocked(self.rows())

    def reserve_session(self, stage, request_sha256, actor, *, provider_required=True):
        from task_authority import is_review
        need(not is_review(stage),'review_requires_fixed_continuation')
        need(type(provider_required) is bool,'provider_required')
        need(stage in STAGES and type(actor) is str and 0<len(actor)<=80,'stage_actor')
        need(type(request_sha256) is str and len(request_sha256)==64 and all(c in '0123456789abcdef' for c in request_sha256),'request_hash')
        need(datetime.now(timezone.utc)<stamp(self.registration['deadline_utc']),'task_deadline')
        with self.locked():
            rows=self.rows(); s=self.status_unlocked(rows)
            need(not s['busy_stages'],'global_concurrency_one')
            need(not provider_required or not s['unknown_provider_stages'],'unknown_provider_flight_blocks_new_send')
            need(stage not in s['consumed_stages'],'stage_consumed_no_retry')
            need(PER_SEND<=s['remaining_micro_cny'],'cumulative_cap_or_balance')
            # Startup, crash or no-send ambiguity cannot refill the once-stage slot.
            return self.append(rows,'SESSION',stage=stage,actor=actor,request_sha256=request_sha256,
                reserved_upper_micro_cny=PER_SEND,physical_sends_max=1 if provider_required else 0,
                provider_required=provider_required,actual_charge_micro_cny=None,refund=False)

    def reserve_repair(self, proof):
        """Append quarantine and one repair reservation; old consumed/risk stay.

        Proof is reloaded from Main private originals while holding the same
        journal lock. At most one previous unknown flight plus this new request.
        A crash between quarantine/reservation is recoverable from these rows;
        a crash after SESSION is consumed, never automatically retried.
        """
        import repair_contract as repair
        need(datetime.now(timezone.utc)<stamp(self.registration['deadline_utc']),'task_deadline')
        with self.locked():
            current=repair.load(self.directory,self.registration)
            need(current==proof,'repair_proof_drift')
            rows=self.rows();s=self.status_unlocked(rows)
            original=next((r for r in rows if r['sha256']==repair.SESSION_SHA),None)
            physical=next((r for r in rows if r['sha256']==repair.PHYSICAL_SHA),None)
            need(original is not None and original['kind']=='SESSION' and original['stage']=='governance' and
                 original['request_sha256']==proof['prior_request_sha256'] and original['reserved_upper_micro_cny']==PER_SEND,
                 'repair_previous_session')
            need(physical is not None and physical['kind']=='PHYSICAL' and physical['stage']=='governance',
                 'repair_previous_physical')
            need(sum(r['kind']=='PHYSICAL' for r in rows)==1,'repair_physical_inventory')
            need(repair.ATTEMPT not in s['consumed_stages'],'repair_consumed_no_retry')
            need(set(s['busy_stages'])<= {'governance'} and set(s['unknown_provider_stages'])<= {'governance'},
                 'repair_local_concurrency_or_unknown_inventory')
            need(repair.UPPER_MICRO_CNY<=s['remaining_micro_cny'],'cumulative_cap_or_balance')
            if 'governance' in s['busy_stages']:
                self.append(rows,'QUARANTINE',stage='governance',status='UNKNOWN',local_sdk_closed=True,
                    provider_terminal_observed=False,provider_state='UNKNOWN_QUARANTINED',
                    source_receipt_sha256=proof['receipt_sha256'],reserved_risk_retained=True,
                    actual_charge_micro_cny=None,refund=False)
                rows=self.rows();s=self.status_unlocked(rows)
            need(not s['busy_stages'] and s['unknown_provider_stages']==['governance'],
                 'repair_requires_previous_unknown_quarantine')
            return self.append(rows,'SESSION',stage=repair.ATTEMPT,actor='Main-explicit-qualified-repair',
                request_sha256=proof['request_sha256'],reserved_upper_micro_cny=repair.UPPER_MICRO_CNY,
                physical_sends_max=1,provider_required=True,max_potential_provider_requests=2,
                repair_qualification_sha256=proof['qualification_sha256'],source_receipt_sha256=proof['receipt_sha256'],
                previous_session_sha256=repair.SESSION_SHA,previous_physical_sha256=repair.PHYSICAL_SHA,
                actual_charge_micro_cny=None,refund=False,automatic_retry=False)

    def physical(self, stage, body_sha256):
        need(datetime.now(timezone.utc)<stamp(self.registration['deadline_utc']),'task_deadline')
        need(type(body_sha256) is str and len(body_sha256)==64 and all(c in '0123456789abcdef' for c in body_sha256),'body_hash')
        with self.locked():
            rows=self.rows(); s=self.status_unlocked(rows)
            need(stage in s['busy_stages'],'session_not_reserved')
            session=next(r for r in rows if r['kind']=='SESSION' and r['stage']==stage)
            unknown_allowed=(stage=='governance-repair-02' and s['unknown_provider_stages']==['governance'] and
                session.get('max_potential_provider_requests')==2 and session.get('repair_qualification_sha256'))
            if session.get('continuation_ref') is not None:
                from ledger_recovery import continuation
                previous = rows[:next(i for i,r in enumerate(rows) if r['sha256']==session['sha256'])]
                proof = continuation(self.directory,self.registration,previous,session['continuation_ref'])
                need(proof['proof_sha256']==session['continuation_sha256'] and proof['stage']==stage and
                    len(s['unknown_provider_stages'])+1<=proof['max_potential_provider_requests'],
                    'continuation_physical_inventory')
                from task_authority import fresh_balance
                available,_=fresh_balance(self.directory,self.registration)
                need(s['reserved_or_committed_risk_micro_cny']<=available,'physical_fresh_balance_retained_risk')
                unknown_allowed=True
            need(session.get('provider_required',True) is True and (not s['unknown_provider_stages'] or unknown_allowed),
                 'nonprovider_stage_or_unknown_provider_flight')
            need(not any(r['kind']=='PHYSICAL' and r['stage']==stage for r in rows),'second_physical_or_replay')
            return self.append(rows,'PHYSICAL',stage=stage,body_sha256=body_sha256,
                actual_charge_micro_cny=None,charge_status='UNKNOWN_RESERVED_UPPER_NOT_REFUNDED')

    def terminal(self, stage, status, *, local_sdk_closed, provider_terminal_observed=False):
        need(status in ('COMPLETE','HELD','UNKNOWN') and local_sdk_closed is True,'terminal_or_local_close_unknown')
        with self.locked():
            rows=self.rows(); s=self.status_unlocked(rows)
            need(stage in s['busy_stages'],'terminal_without_active_stage')
            # Runtime close, permanent stage consumption and cost risk differ.
            # Complete length/filter/error responses are terminal, NOT success.
            sent=any(r['kind']=='PHYSICAL' and r['stage']==stage for r in rows)
            need(type(provider_terminal_observed) is bool,'provider_terminal_evidence')
            need(status!='COMPLETE' or sent and provider_terminal_observed,'complete_without_provider_terminal')
            unknown=sent and not provider_terminal_observed
            return self.append(rows,'QUARANTINE' if unknown else 'TERMINAL',stage=stage,
                status='UNKNOWN' if unknown else status,local_sdk_closed=True,
                provider_state='UNKNOWN_QUARANTINED' if unknown else 'TERMINAL_OBSERVED' if sent else 'NO_PHYSICAL_RESERVATION',
                provider_terminal_observed=provider_terminal_observed,
                reserved_risk_retained=True,actual_charge_micro_cny=None,refund=False)

    def reconcile_provider(self, stage, *, legacy_review=None):
        """Re-derive original capture under lock, append once; never refund/retry."""
        from ledger_recovery import observation
        with self.locked():
            rows=self.rows();s=self.status_unlocked(rows)
            need(stage in s['consumed_stages'] and stage not in s['busy_stages'], 'recovery_local_still_busy')
            proof=observation(self.directory,stage,legacy_review=legacy_review)
            physical=[r for r in rows if r['kind']=='PHYSICAL' and r['stage']==stage]
            closed=[r for r in rows if r['kind'] in ('TERMINAL','QUARANTINE') and r['stage']==stage]
            need(len(physical)==1 and closed and closed[-1].get('local_sdk_closed') is True and
                proof['registration_sha256']==self.registration['raw_sha256'] and
                physical[0]['body_sha256']==proof['physical_body_sha256'], 'recovery_original_journal_binding')
            evidence_sha=hashlib.sha256(encode(proof)).hexdigest()
            previous=[r for r in rows if r['kind']=='PROVIDER_RECOVERED' and r['stage']==stage]
            if previous:
                need(len(previous)==1 and previous[0]['evidence_sha256']==evidence_sha, 'recovery_replay_drift')
                return dict(previous[0],replayed=True,provider_called=False)
            need(stage in s['unknown_provider_stages'], 'recovery_not_unknown')
            row=self.append(rows,'PROVIDER_RECOVERED',stage=stage,evidence_sha256=evidence_sha,
                physical_row_sha256=physical[0]['sha256'],local_close_row_sha256=closed[-1]['sha256'],
                observation=proof['observation'],local_sdk_closed=True,provider_terminal_observed=True,
                original_terminal_sha256=proof['terminal_sha256'],reserved_risk_retained=True,
                actual_charge_micro_cny=None,refund=False,grant_effective=False)
            return dict(row,replayed=False,provider_called=False)

    def reserve_next_stage(self, record_ref, *, preflight_only=False):
        """Explicit original-consumer handoff, one local actor, <=2 remote risk.

        Financial reservation does not authorize the actual stage. The original
        governing stage consumer must independently validate its grant/resource.
        """
        from ledger_recovery import continuation
        from task_authority import fresh_balance
        need(type(preflight_only) is bool,'preflight_type')
        need(datetime.now(timezone.utc)<stamp(self.registration['deadline_utc']),'task_deadline')
        with self.locked():
            rows=self.rows();s=self.status_unlocked(rows)
            proof=continuation(self.directory,self.registration,rows,record_ref)
            stage=proof['stage']
            from task_authority import is_review, REVIEW_SEND
            upper=REVIEW_SEND if is_review(stage) else PER_SEND
            if is_review(stage):
                review_risk=sum(r['reserved_upper_micro_cny'] for r in rows if r['kind']=='SESSION' and is_review(r['stage']))
                need(review_risk+upper<=15000000,'independent_review_total_risk_bound')
            need(not s['busy_stages'],'global_concurrency_one')
            need(stage not in s['consumed_stages'],'stage_consumed_no_retry')
            need(len(s['unknown_provider_stages'])+1<=proof['max_potential_provider_requests'],
                'potential_remote_concurrency_bound')
            need(all(any(r['stage']==old and r['kind']=='QUARANTINE' and r.get('local_sdk_closed') is True
                for r in rows if 'stage' in r) for old in s['unknown_provider_stages']), 'old_local_close_unknown')
            need(upper<=s['remaining_micro_cny'],'cumulative_cap_or_balance')
            available,balance_sha=fresh_balance(self.directory,self.registration)
            need(s['reserved_or_committed_risk_micro_cny']+upper<=available,'fresh_balance_retained_risk')
            if preflight_only:
                return {'status':'FINANCIAL_PREFLIGHT_NOT_STAGE_AUTHORIZATION','stage':stage,
                    'proof_sha256':proof['proof_sha256'],'budget':s,'provider_called':False,'grant_effective':False}
            return self.append(rows,'SESSION',stage=stage,actor=proof['actor'],request_sha256=proof['request_sha256'],
                reserved_upper_micro_cny=upper,physical_sends_max=1,provider_required=True,
                max_potential_provider_requests=proof['max_potential_provider_requests'],
                continuation_ref=record_ref,continuation_sha256=proof['proof_sha256'],
                balance_source_sha256=balance_sha,available_micro_cny=available,
                unknown_provider_inventory=s['unknown_provider_stages'],
                actual_charge_micro_cny=None,refund=False,automatic_retry=False,grant_effective=False)

    def external(self, cost_id, upper, proof_sha256):
        need(datetime.now(timezone.utc)<stamp(self.registration['deadline_utc']),'task_deadline')
        integer(upper,1)
        need(type(cost_id) is str and 0<len(cost_id)<=96 and type(proof_sha256) is str
             and len(proof_sha256)==64 and all(c in '0123456789abcdef' for c in proof_sha256),'external_cost_identity')
        with self.locked():
            rows=self.rows(); s=self.status_unlocked(rows)
            need(not any(r['kind']=='EXTERNAL' and r['cost_id']==cost_id for r in rows),'external_replay')
            need(upper<=s['remaining_micro_cny'],'cumulative_cap_or_balance')
            return self.append(rows,'EXTERNAL',cost_id=cost_id,reserved_upper_micro_cny=upper,
                proof_sha256=proof_sha256,actual_charge_micro_cny=None,refund=False)

    def refresh_balance(self, available, source_sha256):
        integer(available,0,10**15)
        need(type(source_sha256) is str and len(source_sha256)==64 and all(c in '0123456789abcdef' for c in source_sha256),'balance_source')
        with self.locked():
            rows=self.rows();s=self.status_unlocked(rows)
            # Conservatively all retained risk remains unbilled: do not subtract
            # it from one channel and spend it again via another actor.
            need(available>=s['reserved_or_committed_risk_micro_cny'],'refresh_below_retained_risk')
            return self.append(rows,'BALANCE',risk_ceiling_micro_cny=min(s['ceiling_micro_cny'],available),
                balance_source_sha256=source_sha256,actual_charge_micro_cny=None)
