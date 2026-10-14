"""Forward financial guard on the ORIGINAL journal. No provider or grant API.

All nodes must use this one Hub consumer; a copied state is not a shared cap.
Immutable private Main records are provenance, not cryptographic issuance.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import re
from pathlib import Path
import task_authority as a
from task_ledger import Ledger, DAY_KINDS

OWNER_SHA = 'a9ec162f2b8205b54d3f4d11df7c5b34dc5fd6aa99559ac1d1b6f2434f30e743'
OWNER_BYTES = 26098
DAILY_CAP = 100000000
SHANGHAI = timezone(timedelta(hours=8))
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
# Retained finite Main delegation constraint, not a permanent Owner subbudget.
REVIEW_RISK_LIMIT = 15000000


def stage_channel(stage, channel):
    # Known review identity determines its execution path, never caller labels.
    a.need((channel == 'review') == a.is_review(stage), 'day_stage_channel_binding')
    if a.is_review(stage):
        a.need(stage == a.DAILY_REVIEW_STAGE, 'day_fixed_review_stage')
    return channel


def digest(raw): return hashlib.sha256(raw).hexdigest()


def business_day(when):
    a.need(isinstance(when, datetime) and when.tzinfo is not None, 'day_aware_time')
    return (when.astimezone(SHANGHAI)-timedelta(hours=6)).date().isoformat()


def identity(value):
    a.need(type(value) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,96}', value), 'day_identity')
    return value


def sha(value):
    a.need(type(value) is str and re.fullmatch('[0-9a-f]{64}', value), 'day_sha256')
    return value


def authority(directory, value, now):
    raw = a.ref(directory, value); v = a.strict(raw)
    keys = {'schema','mission','owner','effective_utc','expires_utc','currency',
        'business_timezone','business_day_start','daily_cap_micro_cny','consumer_binding'}
    a.need(type(v) is dict and set(v)==keys and v['schema']=='qf_daily_model_authority_v1'
        and v['mission']==MISSION and v['currency']=='CNY' and
        v['business_timezone']=='Asia/Shanghai' and v['business_day_start']=='06:00'
        and type(v['daily_cap_micro_cny']) is int and v['daily_cap_micro_cny']==DAILY_CAP,
        'day_authority_schema')
    owner = a.ref(directory, v['owner'])
    a.need(len(owner)==OWNER_BYTES and digest(owner)==OWNER_SHA, 'day_owner_source')
    a.need(a.stamp(v['effective_utc'])<=now<a.stamp(v['expires_utc']), 'day_authority_interval')
    binding = a.strict(a.ref(directory, v['consumer_binding']))
    keys = {'schema','mission','owner_sha256','provider','account_identity_sha256',
        'nodes','cost_channels','all_nodes_and_subcalls_bound','original_consumer',
        'coverage_source','resource_source'}
    a.need(type(binding) is dict and set(binding)==keys and
        binding['schema']=='qf_daily_model_consumer_binding_v1' and binding['mission']==MISSION and
        binding['owner_sha256']==OWNER_SHA and binding['provider']=='deepseek' and
        binding['all_nodes_and_subcalls_bound'] is True and binding['original_consumer']=='Main-Hub',
        'day_consumer_coverage')
    sha(binding['account_identity_sha256'])
    for k in ('nodes','cost_channels'):
        a.need(type(binding[k]) is list and 0<len(binding[k])<=32 and
            len(set(binding[k]))==len(binding[k]), 'day_coverage_list')
        for n in binding[k]: identity(n)
    for k in ('coverage_source','resource_source'): a.ref(directory,binding[k])
    return v, binding, digest(raw)


class BusinessDayLedger(Ledger):
    def __init__(self, directory, registration, *, wall=None):
        super().__init__(directory,registration)
        self.wall=wall or (lambda:datetime.now(timezone.utc))

    def _now(self, rows):
        now=self.wall(); business_day(now)
        # Fail closed on clock rollback; no caller day or reset operation.
        a.need(all(a.stamp(r['created_utc'])<=now for r in rows), 'day_clock_rollback')
        return now

    def _append(self, rows, kind, now, **fields):
        # Base append timestamps are recorded by the real system clock. The
        # accounting time is explicit and must be nondecreasing on replay.
        return self.append(rows,kind,accounting_utc=now.isoformat(),**fields)

    def _active(self, rows, now, *, historical=False):
        records=[r for r in rows if r['kind']=='DAY_AUTHORITY']
        a.need(len(records)==1,'day_authority_not_adopted')
        at=a.stamp(records[0]['accounting_utc']) if historical else now
        v,b,h=authority(self.directory,records[0]['authority_ref'],at)
        a.need(h==records[0]['authority_sha256'],'day_authority_drift')
        return v,b,h

    def adopt(self, authority_ref, expected_head):
        with self.locked():
            rows=self.rows(); now=self._now(rows)
            v,b,h=authority(self.directory,authority_ref,now)
            old=[r for r in rows if r['kind']=='DAY_AUTHORITY']
            if old:
                a.need(len(old)==1 and old[0]['authority_sha256']==h and old[0]['authority_ref']==authority_ref,
                    'day_adoption_replay_drift')
                return dict(old[0],replayed=True)
            a.need(rows and rows[-1]['sha256']==expected_head,'day_adoption_CAS')
            old_status=self.status_unlocked(rows)
            a.need(not old_status['busy_stages'],'day_legacy_local_busy')
            return self._append(rows,'DAY_AUTHORITY',now,authority_ref=authority_ref,
                authority_sha256=h,legacy_head_sha256=expected_head,
                legacy_retained_risk_micro_cny=old_status['reserved_or_committed_risk_micro_cny'],
                legacy_actual_charge_micro_cny=None,refund=False)

    def _view(self, rows, now):
        day=business_day(now); holds={}; settlements={}; wires={}; closed={}
        legacy=self.status_unlocked(rows)
        last=None
        for row in rows:
            if row['kind'] not in DAY_KINDS: continue
            at=a.stamp(row['accounting_utc'])
            a.need(at<=now and (last is None or at>=last),'day_accounting_clock')
            last=at
            kind=row['kind']
            if kind=='DAY_AUTHORITY': continue
            key=row['reservation_id']; identity(key)
            if kind=='DAY_HOLD':
                a.need(key not in holds and row['business_day']==business_day(at),'day_duplicate_hold')
                a.integer(row['upper_micro_cny'],1,DAILY_CAP); holds[key]=row
            else:
                a.need(key in holds and row['hold_sha256']==holds[key]['sha256'],'day_hold_binding')
                if kind=='DAY_WIRE':
                    a.need(key not in wires and key not in closed,'day_duplicate_wire'); wires[key]=row
                elif kind=='DAY_CLOSE':
                    a.need(key not in closed,'day_duplicate_close'); closed[key]=row
                elif kind=='DAY_SETTLED':
                    a.need(key not in settlements and key in wires and key in closed and
                        closed[key]['remote_state']=='TERMINAL_OBSERVED','day_settlement_terminal')
                    a.integer(row['actual_charge_micro_cny'],0,holds[key]['upper_micro_cny'])
                    settlements[key]=row
        outstanding=legacy['reserved_or_committed_risk_micro_cny']+sum(
            v['upper_micro_cny'] for k,v in holds.items() if k not in settlements)
        paid_today=sum(v['actual_charge_micro_cny'] for k,v in settlements.items()
            if wires[k]['business_day']==day)
        # Charges stay attributed to the actual physical-send day, even if the
        # bill arrives later. All unknown risk carries across every day.
        return {'business_day':day,'legacy_retained_risk_micro_cny':legacy['reserved_or_committed_risk_micro_cny'],
            'legacy_actual_charge_micro_cny':None,'outstanding_risk_micro_cny':outstanding,
            'confirmed_charges_for_request_day_micro_cny':paid_today,
            'confirmed_charges_all_days_micro_cny':sum(v['actual_charge_micro_cny'] for v in settlements.values()),
            'daily_encumbered_micro_cny':outstanding+paid_today,
            'daily_remaining_micro_cny':max(0,DAILY_CAP-outstanding-paid_today),
            'local_busy':sorted(k for k in holds if k not in closed),
            'remote_unknown':sorted(k for k in wires if k not in closed or closed[k]['remote_state']=='UNKNOWN'),
            'legacy_remote_unknown':legacy['unknown_provider_stages'],
            'legacy_busy':legacy['busy_stages'],'holds':holds,'wires':wires,'closed':closed,
            'settlements':settlements}

    def status_daily(self):
        with self.locked():
            rows=self.rows(); now=self._now(rows); self._active(rows,now,historical=True)
            v=self._view(rows,now)
            return {k:x for k,x in v.items() if k not in ('holds','wires','closed','settlements')}

    def _balance(self, ref, binding, now, *, settled_after=None):
        raw=a.ref(self.directory,ref); v=a.strict(raw)
        a.need(type(v) is dict and set(v)=={'schema','account_identity_sha256','observed_utc','account'} and
            v['schema']=='qf_daily_cny_account_observation_v1' and
            v['account_identity_sha256']==binding['account_identity_sha256'],'day_account_identity')
        at=a.stamp(v['observed_utc']); a.need(at<=now and (now-at).total_seconds()<=900,'day_balance_freshness')
        a.need(settled_after is None or at>=settled_after,'day_balance_predates_bill')
        body=a.strict(a.ref(self.directory,v['account']))
        a.need(body.get('is_available') is True and type(body.get('balance_infos')) is list,'day_account_available')
        matches=[r for r in body['balance_infos'] if type(r) is dict and r.get('currency')=='CNY']
        a.need(len(matches)==1,'day_cny_only')
        return a.money(matches[0]['total_balance']),digest(raw)

    def _stage_record(self, record_ref, binding, auth_sha, now):
        raw=a.ref(self.directory,record_ref); v=a.strict(raw)
        keys={'schema','authority_sha256','reservation_id','node','channel','stage_id','source_task_id',
            'request_sha256','effective_utc','expires_utc','limits','qualification',
            'max_potential_remote_requests','unknown_inventory'}
        a.need(type(v) is dict and set(v)==keys and v['schema']=='qf_daily_model_reservation_v1'
            and v['authority_sha256']==auth_sha and v['node'] in binding['nodes'] and
            v['channel'] in binding['cost_channels'],'day_reservation_identity')
        for k in ('reservation_id','stage_id','source_task_id'): identity(v[k])
        stage_channel(v['stage_id'], v['channel'])
        sha(v['request_sha256'])
        a.need(a.stamp(v['effective_utc'])<=now<a.stamp(v['expires_utc']),'day_resource_interval_or_expiry')
        q=a.strict(a.ref(self.directory,v['qualification']))
        a.need(type(q) is dict and set(q)=={'schema','reservation_id','stage_id','source_task_id','node','channel',
            'request_sha256','authority_sha256','qualified_by','resource_source','scope_source'} and
            q['schema']=='qf_original_daily_stage_qualification_v1' and q['qualified_by']=='Main-Hub' and
            all(q[k]==v[k] for k in ('reservation_id','stage_id','source_task_id','node','channel','request_sha256','authority_sha256')),
            'day_original_stage_qualification')
        for k in ('resource_source','scope_source'): a.ref(self.directory,q[k])
        lim=v['limits']
        a.need(type(lim) is dict and set(lim)=={'provider','model','input_tokens','output_tokens',
            'input_micro_cny_per_token','output_micro_cny_per_token','physical_requests','timeout_seconds'} and
            lim['provider']=='deepseek' and lim['model']=='deepseek-flash' and
            type(lim['input_tokens']) is int and lim['input_tokens']==1048576 and
            type(lim['input_micro_cny_per_token']) is int and lim['input_micro_cny_per_token']==2 and
            type(lim['output_micro_cny_per_token']) is int and lim['output_micro_cny_per_token']==8 and
            type(lim['physical_requests']) is int and lim['physical_requests']==1,
            'day_fixed_peak_limits')
        a.integer(lim['output_tokens'],1,16384); a.integer(lim['timeout_seconds'],1,420)
        upper=lim['input_tokens']*2+lim['output_tokens']*8
        return raw, v, upper

    def reserve(self, record_ref, balance_ref, expected_head, *, preflight_only=False):
        a.need(type(preflight_only) is bool,'day_preflight_type')
        with self.locked():
            rows=self.rows(); now=self._now(rows); _,binding,auth_sha=self._active(rows,now)
            a.need(rows[-1]['sha256']==expected_head,'day_reserve_CAS')
            raw,v,upper=self._stage_record(record_ref,binding,auth_sha,now)
            state=self._view(rows,now)
            legacy=self.status_unlocked(rows)
            if v['channel']=='review':
                a.need(v['stage_id']==a.DAILY_REVIEW_STAGE and v['limits']['output_tokens']==16384,
                    'day_fixed_review_stage')
                prior=sum(r['reserved_upper_micro_cny'] for r in rows if r['kind']=='SESSION' and
                    a.is_review(r.get('stage'))) + sum(r['upper_micro_cny'] for r in state['holds'].values()
                    if r['channel']=='review')
                a.need(prior+upper<=REVIEW_RISK_LIMIT,'day_retained_independent_review_risk_cap')
            a.need(v['stage_id'] not in legacy['consumed_stages'],'day_legacy_stage_consumed')
            a.need(v['reservation_id'] not in state['holds'] and not any(
                r['stage_id']==v['stage_id'] for r in state['holds'].values()),'day_consumed_no_retry')
            a.need(not state['local_busy'] and not state['legacy_busy'],'day_concurrency_one')
            unknown=sorted(state['remote_unknown']+state['legacy_remote_unknown'])
            a.need(v['unknown_inventory']==unknown and type(v['max_potential_remote_requests']) is int and
                1<=v['max_potential_remote_requests']<=2 and len(unknown)+1<=v['max_potential_remote_requests'],
                'day_explicit_unknown_inventory')
            watermark=max((a.stamp(r['accounting_utc']) for r in state['settlements'].values()),default=None)
            available,balance_sha=self._balance(balance_ref,binding,now,settled_after=watermark)
            a.need(state['daily_encumbered_micro_cny']+upper<=DAILY_CAP,'day_cap')
            a.need(state['outstanding_risk_micro_cny']+upper<=available,'day_available_after_unknown_risk')
            if preflight_only: return {'status':'DAILY_FINANCIAL_PREFLIGHT_NOT_AUTHORIZATION','upper_micro_cny':upper}
            return self._append(rows,'DAY_HOLD',now,reservation_id=v['reservation_id'],stage_id=v['stage_id'],
                node=v['node'],channel=v['channel'],source_task_id=v['source_task_id'],
                business_day=business_day(now),upper_micro_cny=upper,
                authority_sha256=auth_sha,request_sha256=v['request_sha256'],record_ref=record_ref,
                record_sha256=digest(raw),balance_sha256=balance_sha,actual_charge_micro_cny=None,refund=False)

    def physical(self, reservation_id, request_sha256, body_sha256, balance_ref, wire_limits, *, final_check=None):
        with self.locked():
            rows=self.rows(); now=self._now(rows); _,binding,auth_sha=self._active(rows,now)
            state=self._view(rows,now); hold=state['holds'].get(reservation_id)
            a.need(hold is not None and reservation_id not in state['wires'] and
                reservation_id not in state['closed'],'day_one_physical_or_replay')
            raw,v,upper=self._stage_record(hold['record_ref'],binding,auth_sha,now)
            a.need(digest(raw)==hold['record_sha256'] and upper==hold['upper_micro_cny'] and
                all(v[k]==hold[k] for k in ('reservation_id','stage_id','node','channel','source_task_id',
                    'authority_sha256','request_sha256')), 'day_send_record_drift_or_expiry')
            a.need(request_sha256==hold['request_sha256'] and wire_limits==v['limits'],'day_final_wire_binding')
            sha(body_sha256)
            # The transport's wire/policy/artifact check runs inside this SAME
            # flock. Fallible callbacks cannot make an earlier source read final.
            if final_check is not None:
                a.need(callable(final_check) and final_check() is True,'day_final_controlled_check')
            now=self._now(rows)
            _,binding,late_auth_sha=self._active(rows,now)
            watermark=max((a.stamp(r['accounting_utc']) for r in state['settlements'].values()),default=None)
            available,_=self._balance(balance_ref,binding,now,settled_after=watermark)
            a.need(state['daily_encumbered_micro_cny']<=DAILY_CAP and
                state['outstanding_risk_micro_cny']<=available,'day_send_cap_or_balance')
            late_raw,late_v,late_upper=self._stage_record(hold['record_ref'],binding,late_auth_sha,now)
            a.need(late_raw==raw and late_v==v and late_upper==upper and late_auth_sha==auth_sha,
                'day_send_stage_sources_late_drift')
            return self._append(rows,'DAY_WIRE',now,reservation_id=reservation_id,hold_sha256=hold['sha256'],
                body_sha256=body_sha256,request_sha256=request_sha256,actual_charge_micro_cny=None,
                business_day=business_day(now),reserved_risk_retained=True)

    def close(self, reservation_id, evidence_ref):
        with self.locked():
            rows=self.rows(); now=self._now(rows); state=self._view(rows,now)
            hold=state['holds'].get(reservation_id); a.need(hold is not None,'day_close_without_hold')
            raw=a.ref(self.directory,evidence_ref); v=a.strict(raw)
            a.need(type(v) is dict and set(v)=={'schema','reservation_id','hold_sha256','local_closed',
                'remote_state','source'} and v['schema']=='qf_daily_local_close_evidence_v1' and
                v['reservation_id']==reservation_id and v['hold_sha256']==hold['sha256'] and
                v['local_closed'] is True and v['remote_state'] in ('NO_SEND','UNKNOWN','TERMINAL_OBSERVED'),
                'day_close_evidence')
            a.ref(self.directory,v['source'])
            a.need((v['remote_state']=='NO_SEND')==(reservation_id not in state['wires']),'day_send_close_consistency')
            if reservation_id in state['closed']:
                old=state['closed'][reservation_id]; a.need(old['evidence_sha256']==digest(raw),'day_close_replay_drift')
                return dict(old,replayed=True)
            return self._append(rows,'DAY_CLOSE',now,reservation_id=reservation_id,hold_sha256=hold['sha256'],
                evidence_sha256=digest(raw),remote_state=v['remote_state'],local_closed=True,
                reserved_risk_retained=True,actual_charge_micro_cny=None,refund=False)

    def settle(self, reservation_id, evidence_ref):
        with self.locked():
            rows=self.rows(); now=self._now(rows); state=self._view(rows,now); hold=state['holds'].get(reservation_id)
            a.need(hold is not None and reservation_id in state['wires'] and reservation_id in state['closed'] and
                state['closed'][reservation_id]['remote_state']=='TERMINAL_OBSERVED','day_bill_requires_terminal')
            raw=a.ref(self.directory,evidence_ref); v=a.strict(raw)
            keys={'schema','reservation_id','hold_sha256','wire_sha256','currency','actual_charge_micro_cny',
                'provider_bill_source','account_identity_sha256','verified_by'}
            _,binding,_=self._active(rows,now,historical=True)
            a.need(type(v) is dict and set(v)==keys and v['schema']=='qf_original_provider_bill_reconciliation_v1' and
                v['reservation_id']==reservation_id and v['hold_sha256']==hold['sha256'] and
                v['wire_sha256']==state['wires'][reservation_id]['sha256'] and v['currency']=='CNY' and
                v['account_identity_sha256']==binding['account_identity_sha256'] and v['verified_by']=='Main-Hub',
                'day_bill_identity_not_usage')
            a.integer(v['actual_charge_micro_cny'],0,hold['upper_micro_cny']); a.ref(self.directory,v['provider_bill_source'])
            if reservation_id in state['settlements']:
                old=state['settlements'][reservation_id];a.need(old['evidence_sha256']==digest(raw),'day_bill_replay_drift')
                return dict(old,replayed=True)
            return self._append(rows,'DAY_SETTLED',now,reservation_id=reservation_id,hold_sha256=hold['sha256'],
                evidence_sha256=digest(raw),actual_charge_micro_cny=v['actual_charge_micro_cny'],
                charge_request_day=state['wires'][reservation_id]['business_day'],refund=False,legacy_risk_unchanged=True)
