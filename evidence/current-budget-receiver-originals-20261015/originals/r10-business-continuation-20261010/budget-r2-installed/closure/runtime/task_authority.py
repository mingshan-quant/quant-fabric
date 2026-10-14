"""Forward Owner100 authority and bounded Main registration; no grant issuance."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import stat

OWNER_SHA = '96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2'
OWNER_BYTES = 10973
STATE = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009')
COMPLETE_TASK = 'QF-GOVERNANCE-ONE-COST-AFTER-RESEARCH-SUCCESSOR-20261009'
RECEIVER = 't_6d3eba11'
CAP = 100000000  # micro-CNY; not a balance, grant or spending target
PER_SEND = 2162688  # independent rectangle2*1048576+8*8192, no discount
REVIEW_STAGE = 'cost-source-independent-review'
REVIEW_SEND = 2228224  # peak2*1048576+8*16384, micro-CNY
HELD_SUCCESSOR_STAGE = 'cost-mature-source-review-r10'
DAILY_REVIEW_STAGE = 'cost-material-review-daily-v1'
HELD_PREDECESSOR_STAGE = 'cost-mature-review-r7'
NEW_REVIEW_ROLES = {
    DAILY_REVIEW_STAGE: ('historical-parent-source-epoch','historical-cashflow-replay'),
    HELD_SUCCESSOR_STAGE: ('historical-parent-source-epoch','historical-cashflow-replay'),
    'cost-cashflow-review-r7': ('historical-cashflow-replay',),
    'cost-parent-review-r7': ('historical-parent-source-epoch',),
    'cost-first-transport-review-r7': ('first-initial-transport',),
    'cost-mature-review-r7': ('historical-parent-source-epoch','historical-cashflow-replay'),
}
REVIEW_STAGES = (REVIEW_STAGE,*NEW_REVIEW_ROLES)
STAGES = ('governance', 'cost-after-research', 'successor-reception',
    *(s for s in REVIEW_STAGES if s != DAILY_REVIEW_STAGE))
def is_review(stage): return stage in REVIEW_STAGES


def need(ok, why):
    if not ok: raise ValueError('shared_task_budget:' + why)


def strict(raw):
    need(type(raw) is bytes and len(raw) <= 131072, 'json_bound')
    def pairs(items):
        out = {}
        for k, v in items:
            need(k not in out, 'duplicate_key'); out[k] = v
        return out
    def bad(v): raise ValueError('shared_task_budget:nonfinite')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)


def integer(value, low=0, high=CAP):
    need(type(value) is int and low <= value <= high, 'integer_bound')
    return value


def money(v):
    need(type(v) is str and re.fullmatch(r'(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?', v), 'money')
    whole, _, fraction = v.partition('.')
    return int(whole) * 1000000 + int(fraction.ljust(6, '0') or '0')


def stamp(v):
    need(type(v) is str, 'aware_timestamp')
    d = datetime.fromisoformat(v.replace('Z', '+00:00'))
    need(d.tzinfo is not None, 'aware_timestamp')
    return d.astimezone(timezone.utc)


def private(path, directory=False):
    path = Path(path)
    need(path.is_absolute() and path.resolve() == path, 'physical_path')
    for p in list(reversed(path.parents)) + [path]:
        need(not stat.S_ISLNK(p.lstat().st_mode), 'symlink')
    st = path.lstat()
    need(st.st_uid == os.getuid() and not st.st_mode & 0o077, 'private_owner_mode')
    need(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'type_links')
    return st


def read(path, maximum=131072):
    p = Path(path); before = private(p)
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        opened = os.fstat(fd)
        with os.fdopen(fd, 'rb', closefd=False) as f: raw = f.read(maximum + 1)
    finally: os.close(fd)
    after = private(p)
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    need(key(before) == key(opened) == key(after) and len(raw) == before.st_size and len(raw) <= maximum, 'source_drift')
    return raw


def ref(directory, value, *, maximum=131072):
    need(type(value) is dict and set(value) == {'file', 'sha256'}, 'ref')
    name = value['file']; sha = value['sha256']
    need(type(name) is str and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name) and '..' not in name, 'ref_filename')
    need(type(sha) is str and re.fullmatch('[0-9a-f]{64}', sha), 'ref_hash')
    need(type(maximum) is int and 1<=maximum<=2097152,'ref_maximum')
    raw = read(Path(directory) / name, maximum)
    need(hashlib.sha256(raw).hexdigest() == sha, 'ref_drift')
    return raw


def registration(directory, now=None, *, require_fresh=True):
    private(directory, True)
    now = now or datetime.now(timezone.utc)
    raw = read(Path(directory) / 'task-budget-registration.json'); v = strict(raw)
    expected = {'schema','complete_task_id','receiver_task_id','owner','account','account_observed_utc',
        'resource_ceiling_micro_cny','deadline_utc','recorded_utc','opening_risks','historical_unknown_refs',
        'all_task_cost_channels_bound','coverage_evidence','governance_source_qualification','resource_binding'}
    need(type(v) is dict and set(v) == expected, 'registration_schema')
    need(v['schema'] == 'qf_complete_task_budget_registration_v1' and v['complete_task_id'] == COMPLETE_TASK
         and v['receiver_task_id'] == RECEIVER, 'same_complete_task')
    owner = ref(directory, v['owner'])
    need(len(owner) == OWNER_BYTES and hashlib.sha256(owner).hexdigest() == OWNER_SHA, 'actual_new_owner_source')
    start, end = stamp(v['recorded_utc']), stamp(v['deadline_utc'])
    need(start <= now < end, 'finite_task_interval')
    observed = stamp(v['account_observed_utc'])
    need(observed <= now and (not require_fresh or (now - observed).total_seconds() <= 900), 'initial_balance_freshness')
    account = strict(ref(directory, v['account']))
    need(account.get('is_available') is True and type(account.get('balance_infos')) is list, 'actual_balance')
    matches = [a for a in account['balance_infos'] if a.get('currency') == 'CNY']
    need(len(matches) == 1, 'cny_account')
    available = money(matches[0]['total_balance'])
    upper = integer(v['resource_ceiling_micro_cny'], 1)
    need(v['all_task_cost_channels_bound'] is True, 'cost_channel_coverage_missing')
    # These are Main-owned actual source records, NOT fake financial grants.
    # Their applicability/independent adoption is a Main native-consumer duty.
    for key in ('coverage_evidence','governance_source_qualification','resource_binding'):
        ref(directory, v[key])
    risks = v['opening_risks']; history = v['historical_unknown_refs']
    need(type(risks) is list and len(risks) <= 64 and type(history) is list and len(history) <= 64, 'opening_inventory')
    identifiers = set(); risk = 0
    for row in risks:
        need(type(row) is dict and set(row) == {'id','reserved_upper_micro_cny','charge_status','source'}, 'opening_risk')
        need(type(row['id']) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,96}', row['id']) and row['id'] not in identifiers, 'opening_id')
        identifiers.add(row['id']); risk += integer(row['reserved_upper_micro_cny'], 1)
        need(row['charge_status'] in ('UNKNOWN','ACTUAL','RESERVED'), 'opening_charge_status')
        ref(directory, row['source'])
    for row in history: ref(directory, row)
    ceiling = min(CAP, available, upper)
    need(risk <= ceiling, 'opening_risk_exceeds_available')
    return {'raw_sha256':hashlib.sha256(raw).hexdigest(), 'owner_sha256':OWNER_SHA,
        'complete_task_id':COMPLETE_TASK,'ceiling_micro_cny':ceiling,'opening_risk_micro_cny':risk,
        'opening_risks':risks,'historical_unknown_refs':history,'account_ref':v['account'],
        'account_observed_utc':v['account_observed_utc'],'deadline_utc':v['deadline_utc'],
        'actual_available_micro_cny':available,'resource_ceiling_micro_cny':upper,
        'prior_unknown_not_zeroed':True,'financial_only_not_resource_or_acceptance':True}


def fresh_balance(directory, registered, now=None):
    """Read Main's pinned GET result; no API, guessed balance or caller cap."""
    now = now or datetime.now(timezone.utc)
    pointer = Path(directory) / 'balance-refresh.json'
    if pointer.exists():
        v = strict(read(pointer))
        need(type(v) is dict and set(v) == {'schema','complete_task_id','account','observed_utc'}, 'balance_refresh_schema')
        need(v['schema'] == 'qf_cny_balance_refresh_v1' and v['complete_task_id'] == COMPLETE_TASK, 'balance_refresh_identity')
        account_ref, observed = v['account'], v['observed_utc']
    else:
        account_ref, observed = registered['account_ref'], registered['account_observed_utc']
    when = stamp(observed)
    need(when <= now and (now-when).total_seconds() <= 900, 'current_balance_stale')
    raw = ref(directory, account_ref); v = strict(raw)
    need(v.get('is_available') is True and type(v.get('balance_infos')) is list, 'actual_balance')
    matches = [r for r in v['balance_infos'] if isinstance(r,dict) and r.get('currency') == 'CNY']
    need(len(matches) == 1, 'cny_account')
    return money(matches[0]['total_balance']), hashlib.sha256(raw).hexdigest()
