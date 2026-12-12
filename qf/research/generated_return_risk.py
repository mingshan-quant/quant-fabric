"""Reconcile the retained native paper lifecycle before using its high/low risk bound."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re

from producer import forward_paper_eligibility as E
# The checkout and flat Mini release use different import names for the same Git blob.
try:
    from producer.signed_wire_contract_v1 import strict_json
except ModuleNotFoundError as error:
    if error.name != 'producer.signed_wire_contract_v1':
        raise
    from producer.contract_v1 import strict_json
from producer.generated_return_probe import original_paper_engine
from producer.paper_account_snapshot import drawdown_bound, native_profit
import generated_return_replay as R
import supply_core as S


class ExpiredPolicyObservation(E.MissingOriginal):
    """A previously valid observation of this exact account and candidate needs a new read."""
    def __init__(self, validate):
        super().__init__('return_prepare_current_risk_selection_expired')
        self.validate = validate


def _original_account_policy(document, account, *, registered):
    E._need(type(document) is dict, 'return_prepare_current_risk_policy')
    if 'account_policy' in document or not registered:
        source = '14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy'
        E._need(document.get('source') == source and document.get('account_scope_sha256') == S.digest(account)
                and account[:2] == ['LIVE', 'binance'], 'return_prepare_current_risk_scope')
        policy = document.get('account_policy')
        E._need(type(policy) is dict and S.digest(policy) == document.get('account_policy_sha256'),
                'return_prepare_current_risk_policy')
    else:
        E._need(document.get('maximum_drawdown_source') == 'existing_account_drawdown_fraction'
                and document.get('account_scope') == account, 'return_prepare_registered_risk_scope')
        policy = document.get('policy', document)
    E._need(type(policy) is dict and policy.get('schema_version') == 2
            and policy.get('capital_source') == 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE',
            'return_prepare_current_risk_policy')
    return policy


def below_policy_limit(observed, limit):
    return 0 <= Decimal(str(observed)) < Decimal(str(limit))


def _policy_limit(policy):
    fraction = policy.get('drawdown_fraction')
    E._need(type(fraction) is str and 0 < len(fraction) <= 80, 'return_prepare_original_drawdown_limit')
    try:
        bound = Decimal(fraction)
    except InvalidOperation as error:
        raise E.MissingOriginal('return_prepare_original_drawdown_limit') from error
    E._need(bound.is_finite() and 0 < bound < 1, 'return_prepare_original_drawdown_limit')
    # Preserve the original proof's numeric representation when it round-trips.
    rounded = float(bound)
    return rounded if Decimal(str(rounded)) == bound else bound


def scoped_policy_limit(document, registration, scope, status, at, proof, *, pending_drawdown=None, require_reconciled=True):
    """Use the preregistered threshold or a protected, currently selected LIVE original."""
    registered = registration['result']['promotion'].get('drawdown_policy_sha256')
    if type(document) is bytes:
        if registered is not None:
            E.verify_drawdown_policy_digest(registered, S.digest(document))
        document = strict_json(document) if require_reconciled else json.loads(document)
    if registered is not None and not require_reconciled:
        # Historical signed evidence without the new drawdown binding retains its original reader.
        E._need(document.get('maximum_drawdown_source', 'existing_account_drawdown_fraction')
                == 'existing_account_drawdown_fraction' and
                ('account_scope' not in document or document['account_scope'] == scope['account_scope']),
                'return_prepare_registered_risk_scope')
        value = E._number(document.get('policy', document)['drawdown_fraction'])
    elif registered is not None:
        # The caller verifies the original byte pin. Use the same two document forms
        # and finite decimal strings as the execution consumer before making a checkpoint.
        policy = _original_account_policy(document, scope['account_scope'], registered=True)
        value = _policy_limit(policy)
        if pending_drawdown is not None:
            E._need(below_policy_limit(pending_drawdown, value), 'return_prepare_original_drawdown_limit')
    else:
        policy = _original_account_policy(document, scope['account_scope'], registered=False)
        identity = (document['run_id'], document['package_sha256'])
        record, loaded = document['record_source'], document['loaded_runtime_source']
        E._need(type(proof) is dict and proof.get('original_matches_record_and_loaded') is True
                and all((obj.get('run_id'), obj.get('package_sha256')) == identity for obj in (record, loaded, proof))
                and re.fullmatch(r'[0-9a-f]{64}', identity[1])
                and re.fullmatch(r'[0-9a-f]{40}', record['source_commit'])
                and record['source_commit'] == loaded.get('account_gate_source_commit') == proof.get('source')
                and re.fullmatch(r'[0-9a-f]{64}', proof.get('account_gate_config_sha256',''))
                and proof['account_gate_config_sha256'] == loaded.get('account_gate_config_sha256')
                and all(re.fullmatch(r'[0-9a-f]{64}', document.get(k,'')) and document[k] == proof.get(k)
                        for k in ('record_sha256','loaded_runtime_sha256','account_policy_sha256','account_scope_sha256')),
                'return_prepare_current_risk_loaded_binding')
        # The native control can be closed to new entries and still provide
        # the actual selection. A second active row makes that selection unknown.
        sim = status.get('simulation', {})
        active = [r for r in sim.get('prepared_runs', []) if r.get('status') in ('RUNNING','STARTING','UNVERIFIED')]
        controls = [r for r in sim.get('native_observations', [])
                    if (r.get('run_id'), r.get('package_sha256')) == identity]
        E._need(len(active) == len(controls) == 1 and active[0].get('mode') == 'LIVE'
                and (active[0].get('run_id'), active[0].get('package_sha256')) == identity
                and controls[0].get('run_status') == active[0]['status'] and controls[0].get('fresh') is True
                and re.fullmatch(r'[0-9a-f]{64}', controls[0].get('source_sha256','')),
                'return_prepare_current_risk_selected')
        account = controls[0].get('account_reconciliation') or {}
        if require_reconciled:
            E._need(account.get('state') == 'PASS' and account.get('fresh') is True,
                    'return_prepare_current_risk_account_unreconciled')
        E._need(account.get('scope') == S.canonical(scope['account_scope']).decode()
                and account.get('run_record_sha256') == document['record_sha256']
                and account.get('account_policy_sha256') == document['account_policy_sha256'],
                'return_prepare_current_risk_account_binding')
        generated = R._utc(status['generated_at'])
        until = R._utc(controls[0]['valid_until'])
        E._need(max(R._utc(document['at']), R._utc(proof['at']), R._utc(controls[0]['source_at'])) <= generated <= at
                and generated < until, 'return_prepare_current_risk_selection_expired')
        value = _policy_limit(policy) if require_reconciled else E._number(policy['drawdown_fraction'])
        if pending_drawdown is not None:
            E._need(below_policy_limit(pending_drawdown, value), 'return_prepare_original_drawdown_limit')
            if at >= until:
                def validate(refreshed, received):
                    return scoped_policy_limit(document, registration, scope, refreshed, received, proof)
                raise ExpiredPolicyObservation(validate)
        E._need(at < until, 'return_prepare_current_risk_selection_expired')
    E._need(0 < value < 1, 'return_prepare_original_drawdown_limit')
    return value


def require_pinned_risk(root, registration_sha, source_sha, proof_ref):
    """The resident verifies this separately mounted config against its Host SHA before startup."""
    path = root / 'config/forward_prepare.json'
    E._need(path == path.resolve() and path.is_file() and path.stat().st_nlink == 1 and
            os.statvfs(path).f_flag & os.ST_RDONLY, 'return_prepare_readonly_risk_binding_required')
    config = S.load(path)
    E._need(config.get('generated_return_selection', {}).get('prereg_sha256') == registration_sha and
            config.get('eligibility_inputs', {}).get('risk_original_sha256') == source_sha and
            type(proof_ref) is dict and set(proof_ref) == {'path','sha256'} and
            config['eligibility_inputs'].get('risk_scope_proof') == proof_ref,
            'return_prepare_readonly_risk_binding_changed')


def retained_book_bound(raws, *, config, freeze, trades, orders, prepared_at):
    """Accept three original lifecycle readbacks plus the raw timestamped Docker log.

    A complete native book can contain trades. Unmatched initial/replacement
    attempts, missing marks/settlements or unavailable lifecycle evidence stay unknown.
    """
    engine, image = original_paper_engine(freeze)
    start_read, initial, observation = (json.loads(raws[k]) for k in ('start','initial','observation'))
    c = observation['container']
    log = raws['log']
    base = Path(config['db_url'].removeprefix('sqlite:///')).parent
    start, prepared, cutoff = map(R._utc,(freeze['forward_start'],prepared_at,observation['checked_until']))
    E._need(start_read.get('returncode')==0 and start_read['container']==c['id']
            and re.fullmatch('[0-9a-f]{64}',c['id'])
            and start_read['image']==c['image']==image.split('@')[1]
            and start_read['config']==str(base/'config.json') and start_read['freeze_sha256']==config['qf_return_paper']['freeze_sha256']
            and initial['frozen_id']==start_read['freeze_sha256'] and initial['cfg_sha256']==start_read['config_sha256']
            and initial['backup_ref']==base.name and initial['valid_from']==start_read['start']==freeze['forward_start']
            and initial['dry_run'] is True and initial['pid1_is_freqtrade'] is True
            and initial['sqlite_owner_matches'] is True and initial['pairs']==config['exchange']['pair_whitelist']
            and all(type(initial[k]) is int and initial[k]==0 for k in ('orders','all_trades','open_trades')),
            'return_prepare_lifecycle_start_binding')
    E._need(config['dry_run'] is True and config['force_entry_enable'] is False and not config.get('api_server')
            and not config.get('telegram') and config['position_adjustment_enable'] is False
            and c['running'] is True and c['restarts']==0 and c['log']['Type']=='json-file'
            and c['log']['Config'].get('mode','blocking')=='blocking'
            and R._utc(c['started'])<=R._utc(initial['observed'])<=start<=cutoff<=prepared, 'return_prepare_lifecycle_coverage')
    E._need(observation['raw_size']==len(log) and S.digest(log)==observation['sha256']
            and start_read['config_sha256']==S.digest(raws['paper_config']), 'return_prepare_lifecycle_original_changed')
    text=log.decode().splitlines()
    E._need(bool(text) and len(text)==observation['line_count'], 'return_prepare_lifecycle_log_size')
    timed=[]
    for line in text:
        stamp,separator,body=line.partition(' ')
        E._need(separator and stamp.endswith('Z'),'return_prepare_lifecycle_clock')
        timed.append((R._utc(stamp),body))
    E._need(timed[0][0]==R._utc(observation['first']) and timed[-1][0]==R._utc(observation['last'])
            and R._utc(c['started'])<=timed[0][0]<=R._utc(initial['observed']) and timed[-1][0]<=cutoff
            and re.search(r'\bfreqtrade ' + re.escape(engine) + r'(?![\w.-])', timed[0][1])
            and all(t<=cutoff for t,_ in timed) and c['created']<=c['started'],
            'return_prepare_lifecycle_log_coverage')
    beats=[t for t,line in timed if 'freqtrade.worker - INFO - Bot heartbeat' in line and 'RUNNING' in line]
    # An entire heartbeat period can be consumed by ordinary work; an
    # unobserved second period is not corroboration of uninterrupted coverage.
    interval=config.get('internals',{}).get('heartbeat_interval',60)
    E._need(type(interval) is int and interval>0 and beats and beats[0]<=start and beats[-1]<=cutoff
            and all(timedelta(0)<=b-a<=timedelta(seconds=2*interval) for a,b in zip(beats,beats[1:]+[cutoff])),
            'return_prepare_lifecycle_heartbeat_gap')
    E._need(not any(any(x in line.lower() for x in ('logging error','dropping log','truncated log','missed log','runtime log level'))
                    for _,line in timed),'return_prepare_lifecycle_log_loss')
    # Unsupported logger or operational failures leave this proof unresolved.
    for index,(when,body) in enumerate(timed):
        if ' - CRITICAL - ' in body:
            raise E.MissingOriginal('return_prepare_lifecycle_unclassified_error')
        if ' - ERROR - ' in body:
            E._need(body.endswith('freqtrade.exchange.exchange - ERROR - Could not load markets.'),
                    'return_prepare_lifecycle_unclassified_error')
            stack=[]
            for ts,line in timed[index+1:]:
                if ' - INFO - ' in line or ' - WARNING - ' in line or ' - ERROR - ' in line:break
                stack.append(line)
            E._need(any('load_markets' in line for line in stack) and any('RequestTimeout' in line for line in stack)
                    and not any('create_order' in line for line in stack),'return_prepare_lifecycle_unclassified_error')
    attempts=Counter(); recorded=Counter()
    pairs=set(config['exchange']['pair_whitelist'])
    for at,line in timed:
        if at<R._utc(initial['observed']):continue
        if 'freqtrade.freqtradebot - INFO - ' in line:
            message=line.split('freqtrade.freqtradebot - INFO - ',1)[1]
            if message.startswith(('Position adjust: about to create a new order','Replacing buy order:','Replacing sell order:')):
                raise E.MissingOriginal('return_prepare_lifecycle_unattributed_adjustment')
            if 'signal found: about create a new trade for ' in message:
                trade_pair=message.split('signal found: about create a new trade for ',1)[1].split(' ',1)[0]
                E._need(trade_pair in pairs,'return_prepare_lifecycle_pair')
                attempts[trade_pair]+=1
        if 'Sending rpc message:' in line and re.search(r"['\"]type['\"]:\s*(?:['\"]entry['\"]|entry)[,}]",line):
            identity=re.search(r"['\"]trade_id['\"]:\s*(\d+)",line)
            pair=re.search(r"['\"]pair['\"]:\s*['\"]([^'\"]+)['\"]",line)
            E._need(identity and pair and pair[1] in pairs,'return_prepare_lifecycle_order_identity')
            recorded[(int(identity[1]),pair[1])]+=1
    E._need(attempts==Counter(t['pair'] for t in trades)
            and recorded==Counter((t['id'],t['pair']) for t in trades),
            'return_prepare_lifecycle_unattributed_entry')
    prices,funding={},{}
    if trades or orders:
        E._need('prices' in raws and 'funding' in raws,'return_prepare_per_pair_price_and_funding_required')
        p=json.loads(raws['prices'])
        f=json.loads(raws['funding'])
        E._need(p['status']=='COMPLETE' and p['registration_record_id']==raws['registration_id']
                and R._utc(p['capture_asof'])==timed[-1][0] and set(p['pairs'])==pairs,
                'return_prepare_lifecycle_market_identity')
        for t in trades:
            E._need(all(E._number(c['volume'])>0 for c in p['pairs'][t['pair']]),
                    'return_prepare_lifecycle_market_volume')
        prices,funding=p['pairs'],f
    result=drawdown_bound(trades,orders,prices,funding,wallet=config['dry_run_wallet'],
                          start=freeze['forward_start'],end=observation['last'],profit_for=native_profit)
    E._need(result['status']=='KNOWN','return_prepare_conservative_bound:'+result.get('reason','UNKNOWN'))
    return dict(scope=result['scope'],first=result['start'],last=result['end'],trade_count=result['trade_count'],
                native_orders=len(orders),drawing_basis='CONSERVATIVE_UPPER_BOUND',drawdown_fraction=result['drawdown_upper_bound'])
