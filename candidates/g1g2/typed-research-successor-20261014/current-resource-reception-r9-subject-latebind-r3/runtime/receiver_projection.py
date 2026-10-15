"""Pure projection of the original R2 budget journal; no refund or new ledger."""
from datetime import datetime,timedelta,timezone
import hashlib,json,re
COMPLETE_TASK='QF-GOVERNANCE-ONE-COST-AFTER-RESEARCH-SUCCESSOR-20261009'
CAP=100000000
BASELINE_BYTES=23883
BASELINE_SHA='9e5fdc1039503cb343f903245dcc4b323a39b7a8c87225d49f738ccaca18c0c2'
REGISTRATION_SHA='1bec9069ce434ac8a4d56b1e7927f9fd87fff2ad5d8fa8c4df4235ed8f0c0914'
DAY_KINDS=frozenset(('DAY_AUTHORITY','DAY_HOLD','DAY_WIRE','DAY_CLOSE','DAY_SETTLED'))
def need(ok,code):
 if not ok:raise ValueError('resource_reception_r9:'+code)
def encode(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def strict(raw):
 need(type(raw) is bytes and 0<len(raw)<=1048576,'JSON_BOUND')
 def pairs(items):
  out={}
  for k,v in items:need(k not in out,'DUPLICATE_KEY');out[k]=v
  return out
 def bad(_):need(False,'NONFINITE')
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)
def stamp(v):
 need(type(v) is str,'TIMESTAMP');d=datetime.fromisoformat(v.replace('Z','+00:00'));need(d.tzinfo is not None,'TIMESTAMP');return d

def day(at):return (at.astimezone(timezone(timedelta(hours=8)))-timedelta(hours=6)).date().isoformat()
def amount(v,upper=CAP):need(type(v) is int and 0<=v<=upper,'AMOUNT');return v

def project(registration_raw,journal_raw,now):
 """Original OPEN/legacy/day attribution, conservatively retaining every hold."""
 need(sha(registration_raw)==REGISTRATION_SHA,'ORIGINAL_REGISTRATION_SHA')
 need(len(journal_raw)>=BASELINE_BYTES and sha(journal_raw[:BASELINE_BYTES])==BASELINE_SHA,'ORIGINAL36_PREFIX_NOT_REPLACED')
 reg=strict(registration_raw)
 need(type(reg) is dict and reg.get('schema')=='qf_complete_task_budget_registration_v1' and
  reg.get('complete_task_id')==COMPLETE_TASK and reg.get('receiver_task_id')=='t_6d3eba11','ORIGINAL_REGISTRATION')
 need(type(journal_raw) is bytes and 0<len(journal_raw)<=1048576 and journal_raw.endswith(b'\n'),'JOURNAL_FRAME')
 lines=journal_raw.splitlines();need(1<=len(lines)<=1024,'JOURNAL_COUNT')
 rows=[];previous='0'*64
 for line in lines:
  need(len(line)<=131072,'JOURNAL_ROW_BOUND');row=strict(line);need(type(row) is dict,'JOURNAL_ROW');digest=row.pop('sha256',None)
  need(row.get('seq')==len(rows)+1 and row.get('previous')==previous and row.get('complete_task_id')==COMPLETE_TASK and
   sha(encode(row))==digest,'JOURNAL_CHAIN')
  row['sha256']=digest;rows.append(row);previous=digest
 need(rows[0].get('kind')=='OPEN' and rows[0].get('registration_sha256')==sha(registration_raw),'ORIGINAL_OPEN_NO_RESET')
 need(all(stamp(r['created_utc'])<=now for r in rows),'CLOCK_ROLLBACK')
 ceiling=amount(rows[0]['ceiling_micro_cny']);legacy=amount(rows[0]['opening_risk_micro_cny'])
 busy=set();consumed=set();unknown=set();holds={};wires={};closed={};settled={};last=None;authority_rows=0
 for r in rows[1:]:
  k=r['kind']
  if k in ('SESSION','EXTERNAL'):
   if k=='SESSION':need(r['stage'] not in consumed,'DUPLICATE_STAGE');consumed.add(r['stage']);busy.add(r['stage'])
   legacy+=amount(r['reserved_upper_micro_cny'])
  elif k=='TERMINAL':busy.discard(r['stage'])
  elif k=='QUARANTINE':busy.discard(r['stage']);unknown.add(r['stage'])
  elif k=='PROVIDER_RECOVERED':
   need(r['stage'] in consumed and r['stage'] not in busy and r.get('provider_terminal_observed') is True and
    r.get('reserved_risk_retained') is True,'PROVIDER_RECOVERY');unknown.discard(r['stage'])
  elif k=='BALANCE':ceiling=min(ceiling,amount(r['risk_ceiling_micro_cny']))
  elif k=='PHYSICAL':pass
  elif k not in DAY_KINDS:need(False,'UNKNOWN_KIND')
  if k not in DAY_KINDS:continue
  at=stamp(r['accounting_utc']);need(at<=now and (last is None or at>=last),'DAY_CLOCK');last=at
  if k=='DAY_AUTHORITY':authority_rows+=1;need(authority_rows<=1,'ORIGINAL_R2_AUTHORITY_COUNT');continue
  key=r['reservation_id']
  if k=='DAY_HOLD':
   need(key not in holds and r['business_day']==day(at),'DAY_HOLD');need(type(r['upper_micro_cny']) is int and 1<=r['upper_micro_cny']<=CAP,'DAY_HOLD_AMOUNT');holds[key]=r
  else:
   need(key in holds and r['hold_sha256']==holds[key]['sha256'],'DAY_HOLD_BINDING')
   if k=='DAY_WIRE':need(key not in wires and key not in closed,'DAY_WIRE');wires[key]=r
   elif k=='DAY_CLOSE':need(key not in closed,'DAY_CLOSE');closed[key]=r
   elif k=='DAY_SETTLED':
    need(key not in settled and key in wires and key in closed and closed[key]['remote_state']=='TERMINAL_OBSERVED','DAY_SETTLED')
    amount(r['actual_charge_micro_cny'],holds[key]['upper_micro_cny']);settled[key]=r
 need(legacy<=ceiling<=CAP,'ORIGINAL_LEGACY_CAP')
 outstanding=legacy+sum(r['upper_micro_cny'] for key,r in holds.items() if key not in settled)
 paid_today=sum(r['actual_charge_micro_cny'] for key,r in settled.items() if wires[key]['business_day']==day(now))
 return dict(schema='original_R2_budget_readback_projection_r9',registration_sha256=sha(registration_raw),journal_sha256=sha(journal_raw),
  baseline_journal_sha256=BASELINE_SHA,baseline_bytes=BASELINE_BYTES,observed_utc=now.isoformat(),journal_head=previous,rows=len(rows),complete_task_id=COMPLETE_TASK,business_day=day(now),legacy_retained_risk_micro_cny=legacy,
  day_unsettled_hold_upper_micro_cny=outstanding-legacy,all_retained_risk_micro_cny=outstanding,
  confirmed_day_charges_micro_cny=paid_today,actual_legacy_charge_micro_cny=None,
  original_legacy_ceiling_micro_cny=ceiling,conditional_day_upper_micro_cny=max(0,CAP-outstanding-paid_today),
  conditional_stricter_upper_micro_cny=max(0,min(ceiling,CAP)-outstanding-paid_today),
  available_balance_micro_cny=None,new_reservation_micro_cny=None,legacy_busy=sorted(busy),legacy_remote_unknown=sorted(unknown),
  day_busy=sorted(key for key in holds if key not in closed),day_remote_unknown=sorted(key for key in wires if key not in closed or closed[key]['remote_state']=='UNKNOWN'),
  consumed_stages=sorted(consumed),refund=False,old_unknown_released=False,financial_authorization=False)
