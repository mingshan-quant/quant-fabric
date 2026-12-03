"""Root adapter in the ORIGINAL native observer; no new process or database."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json,os,re,sqlite3,stat
from pathlib import Path
from producer.contract_v1 import ContractError, sha256
from executor.account_gate_v1 import AccountGate,POLICY,HELD,WAIT_REASONS,encoded,digest,stamp,utc,number
from executor.account_native_client import (read_fixed,atomic,h,cancel_entry_side,cancel_pair,
    cancel_model_pair,unposted_model,MODEL_DELETE_SDK_FILES,model_sdk_files,native_paper_engine,
    hub_engine_for, MINI_PAPER_PROFILE)
from executor.freqtrade_supervisor import collect_native,risk_control
from executor.position_policy import DAILY_PROBE_EXPOSURE,RULE_PROBE,policy_for,is_dynamic


def need(ok,why):
    if not ok:raise ContractError(why)


def connect_ro(path,owner):
    path=Path(path);st=path.lstat()
    need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_nlink==1
         and st.st_uid==owner and not st.st_mode&0o022,'account_original_SQLite_identity')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)
    c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');return c


def native_time(value):
    need(type(value) is str,'account_native_time_missing')
    value=datetime.fromisoformat(value.replace('Z','+00:00'))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def native_target_trade_identity(trade,birth):
    need(birth['ft_trade_id']==trade['id'] and birth['ft_pair']==trade['pair'],
         'account_original_target_entry_leg_binding')
    return dict(id=trade['id'],pair=trade['pair'],is_short=bool(trade['is_short']),
        open_date=native_time(trade['open_date']).isoformat(),entry_order_id=str(birth['order_id']),
        strategy=trade['strategy'],exchange=trade['exchange'],
        leverage=format(number(str(trade['leverage'])).normalize(),'f'))


def _pending_paper_entry_cash(order, intent):
    plan=intent['order_plan']
    amount, filled=number(str(order['amount'])), number(str(order['filled']))
    price, leverage, fee=number(plan['price']), number(intent['leverage']), number(plan['fee_rate'])
    need(plan['ordertype']=='limit' and amount==number(plan['amount']) and 0<=filled<=amount
         and number(str(order['price']))==price and price>0 and leverage>=1 and 0<=fee<1,
         'paper_pending_entry_bound_to_original_limit')
    remaining=(amount-filled)*price
    return remaining/leverage+remaining*fee


# The two pre-account records have no scope field. Their original bytes and
# foreign ownership were read from the existing Hub account reference. Keep
# those records immutable; an unknown or changed record remains fail-closed.
_LEGACY_FOREIGN_RECORDS = {
    'dry-0c19ee321aaef9b9092dd8068f9823c3': '0d81a7d10de002cabe917cbde85ad0a01624ecc024aa5f9bf60d1470915c06e9',
    'dry-833f91e9ef15da4a9e9c42b986d58e8a': '17d27b00f25368643b8de3c81df143e85e3fa3a1ac9e5710eaaa3ba02cbd5794',
}


def ordinary_test_record(record):
    """Official Hub execution has no dependency on the historical F70 upgrade."""
    profile = record.get('execution_profile')
    return (hub_engine_for(record.get('freqtrade_version_required')) is not None
            and (type(profile) is not dict or profile.get('scope') != MINI_PAPER_PROFILE))


def retained_scope(record, raw):
    cfg = record.get('account_gate_scope')
    if cfg is not None:
        return encoded([cfg[k] for k in ('environment', 'exchange', 'account_id')])
    expected = _LEGACY_FOREIGN_RECORDS.get(record.get('run_id'))
    if expected is None:
        return None
    need(sha256(raw.encode() if isinstance(raw, str) else raw) == expected,
         'account_legacy_ownership_record_changed')
    return encoded(['TEST', 'binance', 'qfthin-binance-test'])


def ordinary_slot(consumer, record, connection):
    """Caller holds the original single_bot flock; no account state is reset."""
    from executor.native_prepare_profile import check_execution_binding
    from executor.execution_environment import environment
    need(ordinary_test_record(record) and check_execution_binding(record) == record['freqtrade_version_required']
         and record['account_gate_scope']['environment'] == environment(record), 'account_ordinary_environment_required')
    scope = encoded([record['account_gate_scope'][k]
                     for k in ('environment', 'exchange', 'account_id')])
    rows = connection.execute('SELECT run_id,status,record FROM runs ORDER BY run_id')
    current = False
    for rid, status, raw in rows:
        other = json.loads(raw)
        need(other.get('run_id') == rid, 'account_retained_run_identity')
        assigned = retained_scope(other, raw)
        need(assigned is not None or status == 'PREPARED', 'account_unassigned_executed_run')
        if rid == record['run_id']:
            need(other == record and status in ('PREPARED', 'STARTING', 'RUNNING', 'UNVERIFIED'),
                 'account_ordinary_current_record_changed')
            current = True
        elif assigned == scope or rid in record['account_gate_scope']['legacy_run_ids']:
            need(status not in ('STARTING', 'RUNNING', 'UNVERIFIED'), 'single_bot_slot_occupied')
    need(current, 'account_ordinary_current_record_missing')


def account_state_packages(consumer, record):
    """Only same-account executed ledgers are required for ordinary recovery."""
    scope = encoded([record['account_gate_scope'][k]
                     for k in ('environment', 'exchange', 'account_id')])
    with consumer.connect() as c:
        for rid,status,raw in c.execute('SELECT run_id,status,record FROM runs ORDER BY run_id'):
            r = json.loads(raw)
            if rid == record['run_id'] or status == 'PREPARED':
                continue
            if retained_scope(r, raw) == scope or rid in record['account_gate_scope']['legacy_run_ids']:
                need(re.fullmatch('[0-9a-f]{64}', r.get('package_sha256', '')), 'account_retained_package_path')
                yield r['package_sha256']


class NativeAccountRoot:
    def scoped_order_id(self,oid,pair):
        return pair.split('/')[0]+'USDT:'+str(oid) if self.record['mode']=='LIVE' else str(oid)
    def __init__(self,consumer,record,*,worker_uid=65532,clock=None):
        self.consumer,self.record=consumer,record;self.cfg=record['account_gate_scope']
        self.uid=worker_uid;self.clock=clock or (lambda:datetime.now(timezone.utc))
        from executor.keyless_test_incident_v1 import load_optional
        self.incident=load_optional(consumer,record)
        profile = record.get('execution_profile')
        mini_paper = type(profile) is dict and profile.get('scope') == MINI_PAPER_PROFILE
        if mini_paper:
            native_paper_engine(record)
        self.retired_history=(_isolated_reference(consumer,record)
            if self.incident is None and not mini_paper and not ordinary_test_record(record) else None)
        self.entry_mode=self.cfg.get('entry_mode','DAILY')
        role_ok=(self.entry_mode=='DAILY' and record.get('daily_execution_role')=='OWNER_DAILY_DIAGNOSTIC'
            or self.entry_mode=='STRATEGY' and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
                and ('daily_config_sha256' not in record or record.get('daily_execution_role')=='OWNER_DAILY_DIAGNOSTIC'))
        need(role_ok
             and record['mode']=='DRYRUN' and self.cfg['environment']=='TEST'
             and self.cfg['adapter_status'] in ('TEST_DAILY_NATIVE_BRIDGE_V1','TEST_NATIVE_SHARED_BRIDGE_V2'),'account_original_TEST_daily_only')
        policy=policy_for(self.cfg)
        self.gate=AccountGate(consumer.db,environment='TEST',exchange=self.cfg['exchange'],
                              account_id=self.cfg['account_id'],policy=policy,clock=self.clock,incident=self.incident,
                              commission_quote_check=self._commission_quote_check)
        self.owner=Path(consumer.db).stat().st_uid
        self.base=Path(consumer.directory)/record['package_sha256']

    def select_equivalent_entry(self, prepared, *, expected_previous=None):
        """Root-only handoff of an equivalent source on the same official TEST writer."""
        writer = self.consumer._authoritative(self.record)
        now = self.clock()
        candidate = self.consumer.prepare(prepared['package_sha256'], now=now, execution_mode='DRYRUN')
        source = self.consumer._authoritative(candidate)
        version = writer.get('freqtrade_version_required')
        engine = hub_engine_for(version) if version in ('2026.10', '2026.11') else None
        writer_profile = writer.get('execution_profile')
        source_profile = source.get('execution_profile')
        need(source == self.consumer._authoritative(prepared) and writer['mode'] == 'DRYRUN'
             and writer['run_id'] != source['run_id'] and self.incident is None
             and engine is not None and source.get('freqtrade_version_required') == version
             and isinstance(writer_profile, dict) and writer_profile.get('engine') == engine
             and isinstance(source_profile, dict) and source_profile.get('engine') == engine
             and writer.get('account_execution_role') == 'ORIGINAL_STRATEGY'
             and not writer.get('daily_execution_role') and writer.get('params_mode') == 'OFFICIAL_SIDECAR'
             and not is_dynamic(self.cfg)
             and now < utc(source['expires_at']),
             'held_TEST_entry_source_ineligible')

        # Compare the entire verified prepared recipe. Only the receipt, lifetime
        # and the two derived identifiers differ. Even a changed ROI is ineligible.
        def recipe(r):
            fields = dict(r)
            for k in ('run_id', 'package_sha256', 'receipt_id', 'expires_at', 'account_gate_config_sha256'):
                fields.pop(k)
            fields['account_gate_scope'] = {k:v for k,v in r['account_gate_scope'].items()
                                            if k not in ('run_id','package_sha256')}
            artifacts = dict(r['native_prepared_files'])
            need(artifacts.pop('account_gate_config.json')==r['account_gate_config_sha256']==digest(r['account_gate_scope']),
                 'held_TEST_prepared_account_config_changed')
            fields['native_prepared_files'] = artifacts
            return fields
        need(recipe(source) == recipe(writer), 'held_TEST_entry_recipe_changed')
        # A rolling Root upgrade cannot make an older compiled worker publish B.
        for name in ('account_native_ordinary.py','account_native_client.py'):
            compiled = writer['native_prepared_files'].get('qf_daily_support/executor/'+name)
            need(compiled == sha256(Path(__file__).with_name(name).read_bytes()), 'held_TEST_writer_support_changed')
        from executor.account_native_client import read_fixed_bytes
        from executor.freqtrade_bootstrap import NATIVE_BOOTSTRAP_BYTES
        bootstrap=read_fixed_bytes(self.base/'input/qf_runtime_bootstrap.py',self.owner,NATIVE_BOOTSTRAP_BYTES)
        need(bootstrap==Path(__file__).with_name('freqtrade_bootstrap.py').read_bytes(),
             'held_TEST_writer_support_changed')
        with self.gate.tx() as c:
            ordinary_slot(self.consumer, writer, c)
            for rec,status in ((writer,'RUNNING'),(source,'PREPARED')):
                row = c.execute('SELECT status,record FROM runs WHERE run_id=? AND digest=?',
                                (rec['run_id'],rec['package_sha256'])).fetchone()
                need(row and row[0] == status and json.loads(row[1]) == rec, 'held_TEST_selection_changed')
            account = self.gate._state(c)
            now = self.clock()
            need(now < utc(source['expires_at']), 'held_TEST_entry_source_expired')
            previous = account.get('entry_source')
            if previous and previous['writer_run_id'] != writer['run_id']:
                previous = None
            if previous and previous['package_sha256'] == source['package_sha256']:
                need(previous['run_id'] == source['run_id'] and previous['prepared_sha256'] == digest(source),
                     'held_TEST_selection_changed')
                return previous
            need(previous == expected_previous, 'held_TEST_selection_changed')
            if previous:
                need(previous.get('entry_authority_version') == 1 and now >= utc(previous['expires_at'])
                     and self.gate.selected_test_entry_record(c, previous, utc(previous['selected_at'])) is not None,
                     'held_TEST_source_already_selected')
            observation = account.get('observation')
            need(observation and observation['reconciled'] and observation['unknown_orders'] == 0
                 and 0 <= (now-utc(observation['observed_at'])).total_seconds() <= 20
                 and number(observation['position_margin']) > 0, 'held_TEST_current_observation_required')
            pending = c.execute("SELECT 1 FROM account_gate_intents WHERE scope=? AND state IN "
                                "('RESERVED','SUBMITTING','UNKNOWN') LIMIT 1",(self.gate.scope,)).fetchone()
            with closing(connect_ro(self.base/'state/entry_attempts.sqlite3',self.uid)) as local:
                unreturned = local.execute("SELECT 1 FROM account_native_requests WHERE phase IN "
                                           "('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN') LIMIT 1").fetchone()
            snapshot = collect_native(self.base/'state', writer)
            need(not pending and not unreturned and not any(o['ft_is_open'] for o in snapshot['orders'])
                 and any(t['is_open'] for t in snapshot['trades']), 'held_TEST_unresolved_or_flat')
            choice = dict(entry_authority_version=1,writer_run_id=writer['run_id'],run_id=source['run_id'],
                          package_sha256=source['package_sha256'],prepared_sha256=digest(source),
                          selected_at=stamp(now),expires_at=source['expires_at'])
            if previous:
                published = read_fixed(self.base/'control/entry_gate.json', self.owner)
                projection = published.get('account_gate')
                need(published.get('run_id') == writer['run_id']
                     and published.get('package_sha256') == writer['package_sha256']
                     and published.get('snapshot_sha256') == snapshot['snapshot_sha256']
                     and isinstance(projection, dict) and projection.get('entry_source') == previous
                     and projection.get('source_sha256') == observation['source_sha256']
                     and projection.get('observed_at') == observation['observed_at'],
                     'held_TEST_current_observation_required')
                known = c.execute("SELECT order_id,receipt FROM account_gate_intents WHERE scope=? AND state='ORDER_KNOWN'",
                                  (self.gate.scope,))
                for order_id, raw in known:
                    exposure = json.loads(raw) if raw else {}
                    need(exposure.get('source') == 'ORIGINAL_ENTRY_EXPOSURE' and exposure.get('order_id') == order_id
                         and exposure.get('source_sha256') == observation['source_sha256']
                         and number(exposure['unfilled_notional']) == 0, 'held_TEST_unresolved_or_flat')
                c.execute('CREATE TABLE IF NOT EXISTS held_test_entry_handoffs (scope TEXT,writer_run_id TEXT,'
                          'previous_digest TEXT,previous_choice TEXT NOT NULL,next_choice TEXT NOT NULL,'
                          'PRIMARY KEY(scope,writer_run_id,previous_digest))')
                c.execute('INSERT INTO held_test_entry_handoffs VALUES(?,?,?,?,?)',
                          (self.gate.scope,writer['run_id'],previous['package_sha256'],encoded(previous),encoded(choice)))
            account['entry_source'] = choice
            self.gate._save(c,account)
            return choice

    def expired_writer_control(self,controller,snapshot,quotes,prior):
        """Compute the original risk gate for selected B, retaining A as account writer.

        Called before capacity, reconciliation and administrative closes are applied.
        An unresolved source leaves expired A closed and still managing its trades.
        """
        now=self.clock()
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            c.execute('BEGIN')
            choice=self.gate._state(c).get('entry_source')
            source=(self.gate.selected_test_entry_record(c,choice,now) if choice
                    and choice.get('entry_authority_version')==1 and choice['writer_run_id']==self.record['run_id'] else None)
        if source is None or not any(t['is_open'] for t in snapshot['trades']):
            return controller(snapshot,quotes,self.record,prior)
        result=controller(snapshot,quotes,source,prior)
        need((result['run_id'],result['package_sha256'])==(source['run_id'],source['package_sha256']),
             'held_TEST_risk_source_changed')
        return dict(result,run_id=self.record['run_id'],package_sha256=self.record['package_sha256'],
                    entry_authority=choice)

    def _commission_original(self):
        from executor.account_native_client import read_fixed_bytes
        return read_fixed_bytes(Path(self.consumer.directory)/'live_sources/COMMISSION_CURRENT.json',
                                self.owner,50_000)

    def _publish_commission_quotes(self,control):
        if self.record.get('execution_commission_read') is None:return
        from executor.current_commission import quotes
        try:
            value=quotes(self._commission_original(),self.record['execution_commission_read'],
                         at=stamp(self.clock()))
            control.update(commission_quotes=value,commission_quote_status='CURRENT'if value else'UNKNOWN_PAIRS')
        except (OSError,ValueError,KeyError,TypeError,ArithmeticError):
            # Optional fee acquisition cannot interrupt account/exit observation.
            control.update(commission_quotes={},commission_quote_status='UNKNOWN_CURRENT_SOURCE')

    def _commission_quote_check(self,connection,record,body,now):
        from executor.current_commission import quotes,check_quote,base_quote
        need(record==self.record and self.incident is None,'commission_original_writer_only')
        need(type(body.get('fee_rate'))is str,'commission_request_fee_rate_required')
        quote=body.get('commission_quote')
        if (record['mode'] == 'LIVE' and self.cfg.get('account_policy', {}).get('algorithm') == RULE_PROBE
                and (body['client_order_id'].startswith('qf-dp-') or
                     'daily_diagnostic' in body.get('position_plan', {}))):
            self._check_registered_daily(record,body,now)
        check_quote(record,quote,body['pair'],body['signal_at'],now=now,fee_rate=body.get('fee_rate'))
        raw=self._commission_original()
        actual=quotes(raw,record['execution_commission_read'],at=stamp(self.clock())).get(body['pair'])
        need(actual is not None and actual==base_quote(quote)
             and self._current_entry_control.get('commission_quotes',{}).get(body['pair'])==actual,
             'commission_original_quote_mismatch')
        # The existing Gate transaction and backup API cover this original.
        # CURRENT/PREVIOUS and an unbacked sidecar are not durable recovery.
        self._retain_commission_original(connection,actual['source_sha256'],raw)
        check_quote(record,quote,body['pair'],body['signal_at'],now=self.clock(),fee_rate=body.get('fee_rate'))

    def _check_registered_daily(self,record,body,now):
        from executor.daily_native_bridge import read_protected,registered_daily_entry
        config=read_protected(self.base/'input/daily_config.json',owner=self.owner)
        command=read_protected(self.base/'control/daily_enable.json',owner=self.owner)
        proof=registered_daily_entry(record,config,command,client_id=body['client_order_id'],
                                     pair=body['pair'],slot=body['signal_at'],now=now)
        position=body.get('position_plan',{})
        order=body.get('order_plan',{})
        need(body['intent_id']==body['client_order_id'] and position.get('daily_diagnostic')==proof
             and body.get('leverage')==position.get('leverage')=='1' and position.get('side')=='long'
             and position.get('exposure_basis')==DAILY_PROBE_EXPOSURE
             and order.get('ordertype')=='market' and order.get('amount')==position.get('amount')
             and order.get('notional')==position.get('notional'),'account_registered_daily_plan')
        with closing(connect_ro(self.base/'state/entry_attempts.sqlite3',self.uid)) as local:
            rows=local.execute("SELECT body FROM daily_probe_cycles WHERE json_extract(body,'$.entry_id')=? LIMIT 2",
                               (body['client_order_id'],)).fetchall()
        need(len(rows)==1,'account_registered_daily_cycle_required')
        cycle=json.loads(rows[0][0])
        need(cycle['status'] in ('PLANNED','RETRY','ENTRY_INTENT') and cycle['slot']==proof['slot']
             and cycle['pair']==body['pair'],'account_registered_daily_cycle_binding')

    def _retain_commission_original(self,connection,source_sha256,raw):
        connection.execute('CREATE TABLE IF NOT EXISTS account_gate_commission_originals('
            'source_sha256 TEXT PRIMARY KEY,body BLOB NOT NULL CHECK(length(body)<=50000))')
        row=connection.execute('SELECT body FROM account_gate_commission_originals WHERE source_sha256=?',
                               (source_sha256,)).fetchone()
        if row is None:
            connection.execute('INSERT INTO account_gate_commission_originals VALUES(?,?)',(source_sha256,raw))
        else:need(row[0]==raw,'commission_original_archive_mismatch')
    def _record_scope(self,r):
        cfg=r.get('account_gate_scope')
        return None if cfg is None else encoded([cfg[k] for k in ('environment','exchange','account_id')])
    def full_scope(self,current_snapshot,current_control,quote_source,*,collector=collect_native,quotes=None):
        if self.incident is not None:return self.incident.full_scope(self,current_snapshot,current_control,quote_source,collector,quotes)
        now=self.clock();day=now.date().isoformat();root=Path(self.consumer.directory)
        retired=getattr(self,'retired_history',None)
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            if retired is not None:
                c.execute('BEGIN')
                _isolated_history_guard(self.consumer,self.record,c,retired,stage='view',uid=self.uid)
            rows=c.execute('SELECT run_id,status,record FROM runs ORDER BY run_id LIMIT 129').fetchall()
            root_events={r[0] for r in c.execute('SELECT DISTINCT run_id FROM order_events')}
        if retired is not None:now=self.clock();day=now.date().isoformat()
        need(len(rows)<=128,'account_scope_run_bound')
        legacy=set(self.cfg['legacy_run_ids']);ids={r[0] for r in rows}
        need(legacy<=ids,'account_legacy_scope_ID_missing')
        bundle={};required_pairs=set();evidence=[]
        for rid,status,raw in rows:
            r=json.loads(raw)
            need(type(r.get('package_sha256')) is str and re.fullmatch('[0-9a-f]{64}',r['package_sha256']), 'account_retained_package_path')
            base=root/r['package_sha256'];state=base/'state'
            scope=self._record_scope(r)
            if scope is None:
                scope = retired['ownership'].get(rid) if retired is not None else retained_scope(r, raw)
            assigned=scope==self.gate.scope or rid in legacy
            has_db=(state/'trades.dryrun.sqlite').exists()
            never_started=status=='PREPARED' and not has_db and not (state/'loaded_runtime.json').exists() and rid not in root_events
            if not assigned:
                need(scope is not None or never_started,'account_unassigned_executed_run')
                continue
            need(r.get('mode')=='DRYRUN' and r.get('run_id')==rid,'account_retained_run_identity')
            if never_started:
                evidence.append({'run_id':rid,'state':'PREPARED_NOT_RUN','record_sha256':digest(r)});continue
            need(has_db,'account_retained_native_ledger_missing')
            snap=current_snapshot if rid==self.record['run_id'] else collector(state,r)
            need(snap.get('source')=='native_freqtrade_sqlite_readonly','account_original_collector_required')
            if not (snap['trades'] or snap['orders']) and rid in root_events:
                self.cancelled_empty_history(r,state)
            if rid==self.record['run_id']:prior=current_control
            else:
                path=base/'control/entry_gate.json'
                prior=read_fixed(path,self.owner) if path.exists() else None
                if retired is not None and retired.get('schema_version')==3 and rid==_F70_RUN:
                    # The original expired gate remains untouched. This is the
                    # separately recomputed post-cleanup, flat final risk basis.
                    prior=retired['engine_upgrade']['stop']['final_risk']
                if snap['trades'] or snap['orders']:
                    need(prior and prior.get('run_id')==rid and prior.get('package_sha256')==r['package_sha256']
                         and prior.get('snapshot_sha256')==snap['snapshot_sha256'], 'account_retained_risk_basis_unbound')
            required_pairs.update(r['pairs'])
            need(len(required_pairs)<=32,'account_scope_pair_bound')
            bundle[rid]={'record':r,'snapshot':snap,'prior':prior,'state_path':state,'status':status}
        need(self.record['run_id'] in bundle,'account_current_native_ledger_missing')
        # Independent run peaks may occur at different times. Without a prior
        # whole-account observation, only one traded history has a provable
        # inherited peak. Existing scope state is never re-bootstrapped here.
        if self.gate.snapshot()['account']['observation'] is None:
            need(sum(bool(x['snapshot']['trades'] or x['snapshot']['orders'])
                     for x in bundle.values()) <= 1,
                 'account_cold_multirun_peak_basis_unproven')
        quotes=dict(quotes or {})
        missing=required_pairs-set(quotes)
        if missing:quotes.update(quote_source(sorted(missing)))
        seed=number(self.cfg.get('simulation_wallet',POLICY['capital_usdt']))
        equity=seed;day_base=seed;peak=seed;margin=Decimal(0)
        notionals={};unknown=0;halt=False;dd_halt=False
        for rid,item in bundle.items():
            r,snap,prior=item['record'],item['snapshot'],item['prior']
            view=risk_control(snap,quotes,r,prior,now=now)
            need(view['reconciliation']=='PASS','account_native_reconciliation_failed')
            run_seed=number(r.get('account_gate_scope',{}).get('simulation_wallet',POLICY['capital_usdt']))
            eq=number(view['equity']);equity+=eq-run_seed
            if prior and prior.get('risk_date')==day:
                day_base+=number(prior['day_start_equity'])-run_seed
            elif not snap['trades']:
                pass
            else:
                need(all(not bool(t['is_open']) and native_time(t.get('close_date'))<now.replace(hour=0,minute=0,second=0,microsecond=0)
                         for t in snap['trades']),'account_day_basis_unknown')
                day_base+=eq-run_seed
            peak+=max(run_seed,eq,number((prior or {}).get('peak_equity',str(run_seed))))-run_seed
            halt=halt or bool(prior and prior.get('risk_date')==day and prior.get('day_halt'))
            dd_halt=dd_halt or bool(prior and prior.get('drawdown_halt'))
            for t in snap['trades']:
                if bool(t['is_open']):
                    position=snap.get('filled_positions',{}).get(str(t['id']))
                    margin+=number(position['margin'] if position else t['stake_amount'])
                    value=number(position['amount'] if position else t['amount'])*number(quotes[t['pair']]['mark'])
                    notionals[t['pair']]=notionals.get(t['pair'],Decimal(0))+abs(value)
            opened=[o for o in snap['orders'] if o['ft_is_open']]
            if opened:
                with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as local:
                    unknown+=sum(not local.execute('SELECT 1 FROM order_bindings WHERE pair=? AND order_id=?',
                        (o['ft_pair'],str(o['order_id']))).fetchone() for o in opened)
            evidence.append({'run_id':rid,'record_sha256':digest(r),'snapshot_sha256':snap['snapshot_sha256'],
                             'retained_risk_basis':prior,'equity':str(eq),
                             'filled_positions_sha256':snap.get('filled_positions_sha256')})
        quote_evidence={p:{k:str(v) if isinstance(v,Decimal) else v for k,v in q.items()} for p,q in quotes.items()}
        source_inputs={'scope':self.gate.scope,'runs':evidence,'quotes':quote_evidence}
        reflected, pending = set(), {}
        if self.gate.dynamic:
            portfolio='paper_development_request' in self.record
            if portfolio:
                need(self.record['mode']=='DRYRUN' and self.record['execution_profile']['scope']==MINI_PAPER_PROFILE,
                     'paper_portfolio_root_scope')
            for item in bundle.values():
                orders={(o['ft_pair'],str(o['order_id'])):o for o in item['snapshot']['orders']}
                with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid))as local:
                    for cid,raw,oid in local.execute('SELECT client_id,body,order_id FROM account_native_requests WHERE order_id IS NOT NULL'):
                        intent=json.loads(raw)
                        order=orders.get((intent['pair'],str(oid)))
                        if order is not None:
                            if portfolio and order['ft_is_open']:
                                # Equity already charges filled legs. Deduct only the unfilled
                                # cash before treating this original request as reflected.
                                need(cid not in pending,'paper_pending_entry_identity')
                                pending[cid]=str(_pending_paper_entry_cash(order,intent))
                            reflected.add(cid)
            if portfolio:
                source_inputs['pending_entry_cash']=pending
        source=digest(source_inputs)
        observation={'environment':'TEST','exchange':self.cfg['exchange'],'account_id':self.cfg['account_id'],
            'source_kind':'SIMULATOR_ALL_RUNS','source_sha256':source,'observed_at':stamp(now),
            'equity':str(equity),'position_margin':str(margin),'pair_notionals':{p:str(v) for p,v in notionals.items()},
            'unknown_orders':unknown,'reconciled':True,'execution_version':self.cfg['source_commit']}
        if self.gate.dynamic:
            pending_cash=sum((number(cash) for cash in pending.values()),Decimal(0))
            observation.update(available_balance=str(max(Decimal(0),equity-margin-pending_cash)),
                               reflected_client_order_ids=sorted(reflected))
        basis={'source_sha256':source,'risk_day':day,'day_start_equity':str(day_base),'peak_equity':str(max(peak,equity)),
               'day_halt':halt,'drawdown_halt':dd_halt}
        self.gate.initialize_observed_basis(observation,basis)
        account=self.gate.observe_account(observation)
        return observation,account,bundle
    def worker_row(self,item,client_id):
        with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            mode=item['record'].get('account_gate_scope',{}).get('entry_mode','DAILY')
            required={'account_native_requests','order_bindings'}
            if mode=='DAILY':required.add('daily_native_intents')
            need(required<=tables,'account_worker_journal_schema_missing')
            row=c.execute('SELECT body,phase,order_id FROM account_native_requests WHERE client_id=?',(client_id,)).fetchone()
            if mode=='DAILY':native=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(client_id,)).fetchone()
            elif row:
                body=json.loads(row[0])
                target=(body.get('position_plan') or {}).get('live_target_order')
                if item['record'].get('mode') == 'LIVE' and target is not None:
                    # Two target orders can have the same original decision slot.
                    # A prior order at that slot cannot satisfy this client's request.
                    bound=c.execute('''SELECT order_id FROM order_bindings
                        WHERE pair=? AND order_id=? AND signal_at=? AND kind='ENTRY' ''',
                        (body['pair'],row[2],body['signal_at'])).fetchall()
                else:
                    bound=c.execute("SELECT order_id FROM order_bindings WHERE pair=? AND signal_at=? AND kind='ENTRY' LIMIT 2",(body['pair'],body['signal_at'])).fetchall()
                need(len(bound)<=1,'account_original_signal_order_ambiguous')
                native=('ORDINARY_BOUND',str(bound[0][0])) if bound else None
            else:native=None
        return (None if row is None else {'body':json.loads(row[0]),'phase':row[1],'order_id':row[2]}),native

    def _target_entry_leg(self,item,trade,oid,quantity,root,worker):
        from executor.execution_environment import order_id_valid

        record=item['record']
        require='account_original_target_entry_leg_binding'
        need(record.get('mode')=='LIVE' and record.get('account_gate_scope',{}).get('entry_mode')=='STRATEGY'
             and type(trade['id']) is int and trade['id']>0 and order_id_valid(oid,'LIVE'),require)
        need(worker.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='live_wire_v1'").fetchone(),
             require)
        rows=worker.execute('''SELECT r.client_id,r.body,r.phase,w.body,w.seed,w.state,w.returned,b.signal_at,b.kind
            FROM account_native_requests r
            JOIN live_wire_v1 w ON w.client_id=r.client_id
            JOIN order_bindings b ON b.pair=? AND b.order_id=r.order_id
            WHERE r.order_id=? AND json_extract(r.body,'$.pair')=? LIMIT 2''',
            (trade['pair'],oid,trade['pair'])).fetchall()
        need(len(rows)==1,require)
        client,request,phase,wire,seed,state,returned,signal_at,kind=rows[0]
        need(phase=='ORDER_RETURNED' and state in ('RETURNED','ADOPTED') and returned is not None
             and kind=='ENTRY',require)
        request,wire,seed,returned=map(json.loads,(request,wire,seed,returned))
        target=seed.get('live_target_order')
        original=self.gate._row(root,request['intent_id'])
        need(original and original['state'] in ('SUBMITTING','UNKNOWN','ORDER_KNOWN','SETTLED')
             and original['order_id'] in (None,self.scoped_order_id(oid,trade['pair']))
             and all(original['body'].get(key)==value for key,value in request.items()),require)
        side='sell' if trade['is_short'] else 'buy'
        need(type(target) is dict and target==(request.get('position_plan') or {}).get('live_target_order')
             and all(request.get(key)==record[key] for key in ('run_id','package_sha256'))
             and request.get('client_order_id')==target.get('client_order_id')==client
             and wire.get('run_id')==record['run_id']
             and seed.get('kind')=='ENTRY'
             and request.get('pair')==target.get('pair')==seed.get('pair')==wire.get('symbol')
             ==returned.get('symbol')==trade['pair']
             and request.get('signal_at')==target.get('signal_at')==seed.get('signal_at')==signal_at
             and target.get('side')==wire.get('side')==returned.get('side')==side
             and target.get('reduce_only') is False
             and (wire.get('params') or {}).get('reduceOnly') is not True
             and (wire.get('params') or {}).get('newClientOrderId')==returned.get('clientOrderId')==client
             and str(returned.get('id'))==oid
             and number(target['amount'])==number(wire['amount'])==number(str(returned['amount']))==quantity>0,
             require)
        action=target.get('action')
        if action=='OPEN':
            need(target.get('trade_id') is None and seed.get('trade_id') is None,require)
        else:
            need(action=='ADD' and type(target.get('trade_id')) is int and type(seed.get('trade_id')) is int
                 and seed['trade_id']==target['trade_id']==trade['id'],require)
        return dict(client=client,request=request,wire=wire,seed=seed,state=state,returned=returned)

    def _target_trade_entry_legs(self,item,trade,entries):
        """Join every native entry leg to its own original worker and exchange IDs."""
        require='account_original_target_entry_leg_binding'
        legs={}
        births=0
        side='sell' if trade['is_short'] else 'buy'
        birth=min(entries,key=lambda entry:entry['id'])
        identity=native_target_trade_identity(trade,birth)
        with self.gate.tx() as root, closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as worker:
            worker.execute('BEGIN')
            for entry in entries:
                oid=str(entry['order_id'])
                need(oid not in legs and entry['ft_pair']==trade['pair'] and entry['ft_order_side']==side,require)
                proof=self._target_entry_leg(item,trade,oid,number(str(entry['amount'])),root,worker)
                is_birth=proof['seed']['live_target_order']['action']=='OPEN'
                need(is_birth is (entry is birth) and (is_birth or proof['seed'].get('target_trade')==identity),require)
                births+=is_birth
                legs[oid]=proof['client']
        need(births==1 and len(set(legs.values()))==len(legs),require)
        return legs

    def terminal_target_add(self,item,local,native):
        return None

    def terminal_cancel(self,item,local,native):
        if local is None or local['phase'] not in ('ORDER_RETURNED','UNKNOWN') or not local['order_id']:
            return None
        body=local['body'];oid=local['order_id'];client=body['client_order_id']
        with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as c:
            if not c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='account_native_cancel_terminal'").fetchone():
                return None  # Existing run: no retroactive evidence manufactured.
            row=c.execute('SELECT client_id,body FROM account_native_cancel_terminal WHERE order_id=?',(oid,)).fetchone()
        if row is None:return None
        need(len(row[1].encode())<=14000,'account_cancel_proof_bound')
        proof=json.loads(row[1]);r=item['record'];cfg=r.get('account_gate_scope',{})
        fields={'schema_version','source','scope','client_order_id','order_id','run_id','package_sha256',
                'execution_version','signal_at','pair','side','observed_at','before','after','before_sha256','after_sha256'}
        model_v2=type(proof) is dict and proof.get('source')=='ORIGINAL_TEST_MODEL_DELETE'
        if model_v2:fields|={'model_before','model_delete','model_sha256','sdk_sha256','delete_route','phase'}
        side = 'buy' if model_v2 else cancel_entry_side(r, body)
        need(type(proof) is dict and set(proof)==fields and type(proof['schema_version']) is int
             and (model_v2 and proof['schema_version']==2 or not model_v2 and proof['schema_version']==1
                  and proof['source']=='ORIGINAL_TEST_CANCEL_WITH_PRE_FETCH')
             and proof['scope']==self.gate.scope and row[0]==client
             and proof['client_order_id']==client and proof['order_id']==oid
             and all(proof[k]==body[k] for k in ('run_id','package_sha256','execution_version','signal_at','pair'))
             and proof['run_id']==r['run_id'] and proof['package_sha256']==r['package_sha256']
             and proof['execution_version']==cfg.get('source_commit') and proof['pair'] in r['pairs']
             and side is not None and proof['side']==side and native is not None and native[1]==oid,
             'account_cancel_original_binding')
        need(h(proof['before'])==proof['before_sha256'] and h(proof['after'])==proof['after_sha256'],
             'account_original_model_delete_required' if model_v2 else 'account_cancel_zero_fill_original_required')
        if model_v2:
            expected_sdk=model_sdk_files(r)
            loaded=read_fixed(item['state_path']/'loaded_runtime.json',self.uid)
            need(cfg.get('terminal_model_delete_v2') is True and cfg.get('environment')=='TEST'
                 and r['mode']=='DRYRUN' and proof['sdk_sha256']==expected_sdk
                 and proof['delete_route']=='FreqtradeBot.handle_cancel_enter/Trade.delete'
                 and proof['phase']=='BEFORE_ORIGINAL_DELETE'
                 and loaded.get('model_delete_terminal_v2')=={'sdk_sha256':expected_sdk}
                 and (r.get('freqtrade_version_required','2026.9')=='2026.9' or (loaded.get('freqtrade_version')==r.get('freqtrade_version_required')
                      and loaded.get('execution_profile_sha256')==r['execution_profile_sha256']))
                 and loaded.get('account_gate_source_commit')==cfg['source_commit']
                 and loaded.get('run_id')==r['run_id'] and loaded.get('package_sha256')==r['package_sha256']
                 and proof['model_before']==proof['model_delete']
                 and h(proof['model_delete'])==proof['model_sha256']
                 and unposted_model(proof['model_delete'],oid,body['pair'])
                 and cancel_model_pair(proof['before'],proof['after'],oid,body['pair']),
                 'account_original_model_delete_required')
        else:
            need(cancel_pair(proof['before'], proof['after'], oid, body['pair'], side=side),
                 'account_cancel_zero_fill_original_required')
        need(utc(body['signal_at'])<=utc(proof['observed_at'])<=self.clock(),'account_cancel_fact_time')
        return proof
    def cancelled_empty_history(self,record,state):
        # FT deletes a wholly unfilled entry. Permit that exact omission only
        # when EVERY historical Root order is covered by an original durable
        # cancel proof; an unrelated disappeared closed/filled order still fails.
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            events=c.execute('SELECT body FROM order_events WHERE run_id=? LIMIT 4097',(record['run_id'],)).fetchall()
            roots=[json.loads(r[0]) for r in c.execute('SELECT body FROM account_gate_intents WHERE scope=?',(self.gate.scope,))]
        need(0<len(events)<=4096,'account_native_history_missing')
        item={'state_path':state,'record':record};covered={}
        for body in roots:
            if body['run_id']!=record['run_id']:continue
            local,native=self.worker_row(item,body['client_order_id'])
            if local is None:continue
            need(local['body']=={k:body[k] for k in local['body']},'account_local_intent_conflict')
            proof=self.terminal_cancel(item,local,native)
            if proof is not None:covered[proof['order_id']]=proof
        for row in events:
            e=json.loads(row[0]);proof=covered.get(e.get('order_id'))
            need(proof is not None and e.get('run_id')==record['run_id']
                 and e.get('package_sha256')==record['package_sha256']
                 and e.get('strategy_class')==record['strategy_class'] and e.get('mode')=='DRYRUN'
                 and e.get('pair')==proof['pair'] and e.get('signal_at')==proof['signal_at']
                 and e.get('status') in ('open','canceled'), 'account_native_history_missing')
    def reconcile(self,bundle):
        with self.gate.tx() as c:
            held=[json.loads(r[0]) for r in c.execute("SELECT body FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.gate.scope,))]
        if self.incident is not None:held=self.incident.reconcile_targets(self,held,bundle)
        for body in held:
            item=bundle.get(body['run_id'])
            if item is None:continue
            client=body['client_order_id'];local,native=self.worker_row(item,client)
            if local is None:continue
            expected={k:body[k] for k in local['body']}
            need(local['body']==expected,'account_local_intent_conflict')
            snap=item['snapshot']
            pair_flat=all(not any(bool(t['is_open']) and t['pair']==body['pair'] for t in x['snapshot']['trades'])
                and not any(bool(o['ft_is_open']) and o['ft_pair']==body['pair'] for o in x['snapshot']['orders'])
                for x in bundle.values())
            if item['record'].get('account_gate_scope',{}).get('entry_mode','DAILY')=='STRATEGY':
                ids={v for v in (local['order_id'],native[1] if native else None) if v is not None}
                need(len(ids)<=1,'account_ordinary_return_UUID_conflict')
                matched=[o for o in snap['orders'] if o['ft_pair']==body['pair'] and str(o['order_id']) in ids]
                need(len(matched)<=1,'account_original_order_UUID_ambiguous')
                trades=[t for t in snap['trades'] if matched and t['id']==matched[0]['ft_trade_id']]
            else:trades=[t for t in snap['trades'] if t.get('enter_tag')==client]
            need(len(trades)<=1,'account_native_client_trade_ambiguous')
            source=digest({'snapshot_sha256':snap['snapshot_sha256'],'local':local,'native':native})
            if local['phase']=='ABORTED_BEFORE_CREATE' and not trades and native in (None,('NO_CREATE',None)):
                self.gate.settle_confirmed_no_create(body['intent_id'],dict(source='ORIGINAL_NATIVE_CONFIRMED_NO_CREATE',
                    source_sha256=source,scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,
                    run_id=body['run_id'],package_sha256=body['package_sha256'],observed_at=stamp(self.clock()),
                    worker_phase=local['phase'],native_dispatch_state='ABSENT' if native is None else native[0],native_matching_orders=0))
                continue
            if not trades:
                target=(body.get('position_plan') or {}).get('live_target_order')
                if item['record']['mode']=='LIVE' and target and target.get('action')=='ADD':
                    proof=self.terminal_target_add(item,local,native)
                    if proof is not None:
                        self.gate.settle_zero_fill_target_add(body['intent_id'],proof)
                    elif local['phase'] in ('UNKNOWN','CREATE_ATTEMPTED','ORDER_RETURNED','REJECTED_NO_ORDER'):
                        self.gate.unknown(body['intent_id'])
                    continue
                proof=self.terminal_cancel(item,local,native)
                if proof is not None and pair_flat:
                    if proof['schema_version']==2:
                        need(not any(t['id']==proof['model_delete']['trade_id'] for t in snap['trades']),
                             'account_model_original_trade_still_present')
                    need(not any(o['ft_pair']==body['pair'] and str(o['order_id'])==proof['order_id'] for o in snap['orders']),
                         'account_cancel_order_still_present')
                    scope_source={rid:x['snapshot']['snapshot_sha256'] for rid,x in bundle.items()}
                    self.gate.settle(body['intent_id'],dict(source='ORIGINAL_NATIVE_ORDER_RECONCILIATION',
                        source_sha256=digest({'kind':('TEST_MODEL_TERMINAL_NO_POSTING' if proof['schema_version']==2 else 'CANCELED_ZERO_FILL_RECONCILIATION'),
                            'cancel_proof':proof,'scope_snapshots':scope_source,'local':local,'native':native}),
                        scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,
                        order_id=self.scoped_order_id(proof['order_id'],body['pair']),run_id=body['run_id'],package_sha256=body['package_sha256'],
                        observed_at=stamp(self.clock()),terminal=True,position_flat=True,pending_orders=0,reconciled=True))
                elif local['phase'] in ('UNKNOWN','CREATE_ATTEMPTED','ORDER_RETURNED'):
                    self.gate.unknown(body['intent_id'])
                continue
            t=trades[0];orders=[o for o in snap['orders'] if o['ft_trade_id']==t['id']]
            entry_side='sell' if t['is_short'] else 'buy'
            entries=[o for o in orders if o['ft_order_side']==entry_side]
            need(t['pair']==body['pair'] and t['strategy']==body['strategy_id']
                 and (self.gate.dynamic or self.record['mode']=='LIVE' or not t['is_short'])
                 and entries,'account_original_trade_order_identity')
            target=(local['body'].get('position_plan') or {}).get('live_target_order')
            if len(entries)==1 and target is None:
                entry=entries[0]
            else:
                legs=self._target_trade_entry_legs(item,t,entries)
                matched=[leg for leg in entries if legs[str(leg['order_id'])]==client]
                need(len(matched)==1,'account_original_target_entry_leg_binding')
                entry=matched[0]
            oid=str(entry['order_id'])
            need(local['order_id'] in (None,oid) and (native is None or native[1] in (None,oid)), 'account_original_UUID_conflict')
            self.gate.order_returned(body['intent_id'],self.scoped_order_id(oid,body['pair']))
            amount,filled=Decimal(str(entry['amount'])),Decimal(str(entry['filled']))
            need(amount>0 and 0<=filled<=amount,'account_entry_fill_quantity')
            unfilled=(number(body['notional'])*(amount-filled)/amount if entry['ft_is_open'] else Decimal(0))
            obs=self.gate.snapshot()['account']['observation']
            self.gate.observe_entry(body['intent_id'],dict(source='ORIGINAL_ENTRY_EXPOSURE',
                source_sha256=obs['source_sha256'],intent_id=body['intent_id'],
                order_id=self.scoped_order_id(oid,body['pair']),pair=body['pair'],
                observed_at=obs['observed_at'],unfilled_notional=str(unfilled)))
            if not t['is_open'] and not any(o['ft_is_open'] for o in orders):
                if 'paper_development_request' in item['record']:
                    from producer.nr_paper_portfolio import settled_round_source

                    source=settled_round_source(t,orders,local,native)
                self.gate.settle(body['intent_id'],dict(source='ORIGINAL_NATIVE_ORDER_RECONCILIATION',source_sha256=source,
                    scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,order_id=self.scoped_order_id(oid,body['pair']),
                    run_id=body['run_id'],package_sha256=body['package_sha256'],observed_at=stamp(self.clock()),
                    terminal=True,position_flat=True,pending_orders=0,reconciled=True))
    def _incident_request(self,body,control,quote_source,collector):
        outcome=self.gate.authorize_incident_request(body,self,control,quote_source,collector)
        # No publication before the original Root transaction has committed.
        now=self.incident.final_sample_fresh();frame=self.incident.frame
        deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        allowed=outcome['allowed'] and utc(body['signal_at'])<=now<deadline
        account=self.incident.risk_view({'local_phase':'REQUESTED','local_request_body':body,
          'local_order_id':None,'signal_consumed':False,'native_dispatches':[]})
        state=self._incident_projection(account,frame)
        permit={'schema_version':1,'scope':self.gate.scope,'intent_sha256':h(body),'intent_id':body['intent_id'],
          'run_id':body['run_id'],'package_sha256':body['package_sha256'],'execution_version':body['execution_version'],
          'expires_at':stamp(deadline),'observed_at':stamp(now),
          'valid_until':stamp(min(now+timedelta(seconds=15),utc(frame['deadline']),deadline)),
          'risk_day':account['risk_day'],'state':'AUTHORIZED' if allowed else 'REJECTED',
          'reason':outcome['reason'],'source_sha256':state['source_sha256']}
        self.incident.final_sample_fresh()
        atomic(self.base/'control/account_permit.json',permit,mode=0o444)
        try:
            self.incident.final_sample_fresh()
            need(not allowed or self.clock()<utc(permit['valid_until']),'incident_permit_write_expired')
        except Exception:
            atomic(self.base/'control/account_permit.json',{**permit,'state':'REJECTED','reason':'FINAL_SAMPLE_EXPIRED_DURING_WRITE'},mode=0o444)
            from executor.keyless_test_incident_v1 import FinalSampleExpired
            raise FinalSampleExpired('incident_final_sample_expired') from None
        state.update(last_intent_id=body['intent_id'],permit_state=permit['state'])
        return state

    def _incident_projection(self,account,frame):
        result={k:account[k] for k in ('equity','day_start_equity','peak_equity','day_halt','drawdown_halt','live_enabled',
          'risk_kind','historical_reconciliation','native_history_reconciled','incident_held_notional',
          'base_policy_source_commit','effective_source_commit','target_dispatch_state','incident_new_entries_allowed','incident_request_offer')}
        result.update(scope=self.gate.scope,observed_at=frame['at'],source_sha256=digest({'history':self.incident.doc['baseline_sha256'],'frame':frame}),
          scope_run_ids=sorted(self.incident.hids|{self.record['run_id']}),risk_day_utc=account['risk_day'])
        return result

    def final_incident_control(self):
        need(self.incident is not None,'incident_final_control_only')
        self.incident.final_sample_fresh()
        return json.loads(json.dumps(self.incident.frame['target_view']))

    def update(self,current_snapshot,current_control,quote_source,*,collector=collect_native,quotes=None):
        self._current_entry_control=current_control
        self._publish_commission_quotes(current_control)
        if self.incident is not None:
            pending=self.base/'state/account_request.json'
            if pending.exists():
                req=read_fixed(pending,self.uid)
                need(set(req)=={'schema_version','intent'} and type(req['schema_version']) is int and req['schema_version']==1,'account_request_schema')
                need(req['intent']==self.incident.target,'incident_one_frozen_signal_only')
                local,native=self.worker_row({'record':self.record,'state_path':self.base/'state'},req['intent']['client_order_id'])
                if (local is not None and local['phase']=='REQUESTED' and native is None
                  and current_control.get('new_entries_allowed') is True and not current_control.get('capacity_blocker')):
                    return self._incident_request(req['intent'],current_control,quote_source,collector)
        observation,account,bundle=self.full_scope(current_snapshot,current_control,quote_source,collector=collector,quotes=quotes)
        self.reconcile(bundle)
        request_path=self.base/'state/account_request.json'
        state={'scope':self.gate.scope,'observed_at':observation['observed_at'],'source_sha256':observation['source_sha256'],
            'scope_run_ids':(sorted(self.incident.hids|{self.record['run_id']}) if self.incident is not None else list(bundle)),'equity':observation['equity'],'day_start_equity':account['day_start_equity'],
            'peak_equity':account['peak_equity'],'risk_day_utc':account['risk_day'],
            'day_halt':account['day_halt'],'drawdown_halt':account['drawdown_halt'],'live_enabled':False}
        if is_dynamic(self.cfg):
            state.update(available_balance=observation['available_balance'],
                unreflected_reservations=str(self.gate.unreflected_reservations()))
        if self.incident is not None:
            required={'risk_kind','historical_reconciliation','native_history_reconciled','incident_held_notional',
              'base_policy_source_commit','effective_source_commit','target_dispatch_state','incident_new_entries_allowed','incident_request_offer'}
            need(required<=set(account) and account['risk_kind']=='KEYLESS_TEST_SINGLE_INCIDENT_R3'
              and type(account['incident_new_entries_allowed']) is bool,'incident_complete_account_projection')
            state.update({k:account[k] for k in required})
        choice=account.get('entry_source')
        if choice and choice['writer_run_id']==self.record['run_id']:state['entry_source']=choice
        if not request_path.exists():return state
        req=read_fixed(request_path,self.uid);need(set(req)=={'schema_version','intent'} and type(req['schema_version']) is int and req['schema_version']==1,'account_request_schema')
        body=req['intent'];need(type(body) is dict and body.get('run_id')==self.record['run_id']
            and body.get('package_sha256')==self.record['package_sha256'],
            'account_request_runtime_binding')
        if self.incident is not None:need(body==self.incident.target,'incident_one_frozen_signal_only')
        local,native=self.worker_row(bundle[self.record['run_id']],body['client_order_id'])
        if local is None:
            # Request file can become visible before the original SQLite
            # transaction commits. Wait; never manufacture a grant or mark the
            # healthy run UNVERIFIED because of this expected atomic boundary.
            return {**state,'permit_state':'WAIT_LOCAL_COMMIT','reason':'ORIGINAL_REQUEST_JOURNAL_NOT_COMMITTED'}
        need(local['body']==body,'account_request_original_journal_required')
        if body.get('execution_version')!=self.cfg['source_commit']:
            return {**state,'permit_state':'OLD_EXECUTION_RECONCILING_ONLY'}
        if self.record['mode']=='LIVE' and local['phase']=='REQUESTED' and is_dynamic(self.cfg):
            self.entry_evidence_plan=body.get('position_plan')
        now=self.clock();deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        permit={'schema_version':1,'scope':self.gate.scope,'intent_sha256':h(body),'intent_id':body['intent_id'],
            'run_id':body['run_id'],'package_sha256':body['package_sha256'],'execution_version':body['execution_version'],
            'expires_at':stamp(deadline),'observed_at':stamp(now),'valid_until':stamp(now+timedelta(seconds=15)),
            'risk_day':account['risk_day'],'state':'WAIT','reason':'WAIT_ORIGINAL_JOURNAL','source_sha256':observation['source_sha256']}
        if 'commission_quote' in body:
            permit['commission_quote']=body['commission_quote']
        protected_live = self.record['mode'] == 'LIVE' and self.record.get('live_entry_admission') is not None
        target = (body.get('position_plan') or {}).get('live_target_order') if self.record['mode'] == 'LIVE' else None
        net_deadline = None
        if local['phase']=='REQUESTED' and native is None:
            if self.record['mode']=='LIVE':
                from executor.account_native_client import net_activation_enabled, net_entry_deadline

                control_path = self.base/'control/entry_gate.json'
                if target is not None:
                    try:
                        net_deadline = min(utc(target['valid_until']),net_entry_deadline(
                            self.record,current_control,control_path,self.owner))
                    except (OSError, ValueError, KeyError, TypeError):
                        permit['reason'] = 'SIGNED_NET_AUTHORITY_UNAVAILABLE'
                        atomic(self.base/'control/account_permit.json',permit,mode=0o444)
                        return {**state,'last_intent_id':body['intent_id'],'permit_state':permit['state']}
                elif net_activation_enabled(control_path,self.owner,self.record):
                    permit.update(state='REJECTED',reason='ORIGINAL_ENTRY_REPLACED_BY_SIGNED_NET')
                    atomic(self.base/'control/account_permit.json',permit,mode=0o444)
                    return {**state,'last_intent_id':body['intent_id'],'permit_state':permit['state']}
            if 'paper_development_request' in self.record:
                from producer.nr_paper_portfolio import original_planning_gate

                try:
                    plan_control=original_planning_gate(self.base/'control',self.record,body,now=now)
                except (OSError,KeyError,ValueError,TypeError,ArithmeticError):
                    plan_control=None
                if plan_control is None:
                    permit.update(reason='PAPER_PORTFOLIO_ORIGINAL_CONTROL_UNAVAILABLE')
                    atomic(self.base/'control/account_permit.json',permit,mode=0o444)
                    return {**state,'last_intent_id':body['intent_id'],'permit_state':permit['state']}
                permit['paper_portfolio_control']=plan_control
            if (current_control['new_entries_allowed'] and
                    (now < net_deadline if net_deadline is not None else
                     not protected_live or self.consumer.live_entry_authorized(self.record, now)) and
                    (self.record['mode']!='DRYRUN' or self.clock()<utc(self.record['expires_at'])
                     or (body.get('entry_source') is not None and
                         body['entry_source']==current_control.get('entry_authority')==state.get('entry_source')))):
                row=self.gate.reserve_intent(body)
                if row['state']=='RESERVED':row=self.gate.begin_submit(body['intent_id'])
                if row['state']=='SUBMITTING':
                    fresh=self.gate.revalidate_unconsumed_permit(body['intent_id'])
                    permit.update(state='AUTHORIZED' if fresh['allowed'] else 'WAIT' if fresh['reason'] in WAIT_REASONS else 'REJECTED',
                        reason='DURABLE_RESERVED_ORIGINAL_WRITER_ONLY' if fresh['allowed'] else fresh['reason'])
                elif row['state'] in ('WAIT','RESERVED'):permit.update(reason=row['reason'])
                elif row['state'] in ('REJECTED','EXPIRED','NO_CREATE','SETTLED'):permit.update(state='REJECTED',reason=row['reason'])
            else:permit['reason']='ORIGINAL_ENTRY_GATE_CLOSED'
        elif self.record['mode']=='LIVE'and local['phase']=='REJECTED_NO_ORDER':
            permit.update(state='REJECTED',reason='WAIT_ROOT_ORIGINAL_NO_ORDER_RECONCILIATION')
        elif local['phase']=='ARMED':
            # Never turn this into another authorization. The already-read grant
            # remains valid only for its original short validity and signal TTL.
            return state
        if permit['state']=='AUTHORIZED' and self.record['mode']=='DRYRUN':
            source=body.get('entry_source',{})
            effective_expiry=(utc(source['expires_at']) if source.get('entry_authority_version')==1
                              else min(utc(self.record['expires_at']),utc(source.get('expires_at',self.record['expires_at']))))
            permit['valid_until']=stamp(min(utc(permit['valid_until']),effective_expiry))
        if permit['state'] == 'AUTHORIZED' and net_deadline is not None:
            permit['valid_until'] = stamp(min(utc(permit['valid_until']),net_deadline))
        elif permit['state'] == 'AUTHORIZED' and protected_live:
            from executor.execution_environment import entry_deadline

            permit['valid_until'] = stamp(min(utc(permit['valid_until']), entry_deadline(self.record)))
        if permit['state']=='AUTHORIZED' and 'commission_quote' in body:
            from executor.current_commission import check_quote
            try:
                end=check_quote(self.record,body['commission_quote'],body['pair'],body['signal_at'],
                                now=self.clock(),fee_rate=body['fee_rate'])
                permit['valid_until']=stamp(min(utc(permit['valid_until']),deadline,end))
            except (ValueError,KeyError,TypeError,ArithmeticError):
                permit.update(state='REJECTED',reason='COMMISSION_QUOTE_EXPIRED_BEFORE_PERMIT')
        atomic(self.base/'control/account_permit.json',permit,mode=0o444)
        state['last_intent_id']=body['intent_id'];state['permit_state']=permit['state']
        return state


# Read-only, fixed-root stopped-history facts for a separately prepared TEST.
# This is not an authority/intent/proof replacement. Missing files keep v1.
_ISOLATED_NAME = 'isolated_test_stopped_history_v1.json'
_ISOLATED_PIN_NAME = 'isolated_test_stopped_history_v1.sha256'
_ISOLATED_PROFILE_NAME = 'isolated_test_legacy11def_profile.json'
_ISOLATED_ROOT_NAME = 'isolated_test_original573.json'
_ISOLATED_TABLES = {
    'runs': ('digest',), 'order_events': ('event_id',),
    'account_gate_scope': ('scope',), 'account_gate_intents': ('scope', 'intent_id')}
_ISOLATED_FILES = {}  # Only stopped immutable files; never a live DB/checkpoint.
_ISOLATED_KIND = 'R44_STOPPED_HISTORY_FACTS_V1'
_ISOLATED_UID = 65532


def _isolated_source():
    from executor import keyless_test_incident_root_source_v1 as p
    return p


def _isolated_scope(record):
    cfg = record.get('account_gate_scope')
    return None if cfg is None else encoded([cfg[k] for k in ('environment','exchange','account_id')])


def _isolated_target(record, old_scope):
    p=_isolated_source()
    from executor.native_prepare_profile import execution_run_id,check_execution_binding
    version=check_execution_binding(record)
    cfg=record.get('account_gate_scope', {})
    need(record.get('mode')=='DRYRUN' and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
      and 'daily_config_sha256' not in record and cfg.get('entry_mode')=='STRATEGY'
      and cfg.get('environment')=='TEST' and cfg.get('exchange')=='binance'
      and cfg.get('live_enabled') is False and cfg.get('legacy_run_ids')==[]
      and cfg.get('adapter_status')=='TEST_NATIVE_SHARED_BRIDGE_V2'
      and cfg.get('max_order_notional')=='50' and cfg.get('leverage')=='1'
      and type(cfg.get('signal_ttl_seconds')) is int and 1<=cfg['signal_ttl_seconds']<=120
      and type(cfg.get('account_id')) is str
      and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',cfg['account_id'])
      and re.fullmatch(r'[0-9a-f]{40}',cfg.get('source_commit',''))
      and re.fullmatch(r'[0-9a-f]{64}',record.get('package_sha256',''))
      and record.get('run_id')==execution_run_id(record['package_sha256'],version)
      and _isolated_scope(record)!=old_scope, 'isolated_distinct_prepared_TEST_scope_required')
    need(record.get('account_gate_config_sha256')==digest(cfg),'isolated_target_config_binding')


def _isolated_old_ownership(baseline, profile_raw, old_rows):
    """Derive missing scope from original protected 11def profile, not caller IDs."""
    p=_isolated_source();history=baseline['runs'];old=history[p.OLD_RUN]['run']['record']
    need(len(history)==6 and p.sha(profile_raw)==old['native_profile_sha256'],'isolated_original_profile_pin')
    profile=p.parse(profile_raw);cfg=old['account_gate_scope']
    keys=('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids')
    need(all(profile[k]==cfg[k] for k in keys) and profile['daily_diagnostic'] is False
      and profile['support_sha256']==old['daily_support_sha256']
      and _isolated_scope(old)==p.SCOPE
      and set(profile['legacy_run_ids'])==set(history)-{p.OLD_RUN},
      'isolated_original_unique_legacy_ownership')
    rows={r['run_id']:r for r in old_rows};need(set(history)<=set(rows),'isolated_history_row_missing')
    owners={}
    for rid,item in history.items():
        original=item['run'];row=rows[rid];rec=p._json_sql(row['record'])
        need(rec==original['record'] and row['status']==original['status']
          and row['prepared_at']==original['prepared_at'],'isolated_H6_record_changed')
        scope=_isolated_scope(rec)
        if scope is None:
            need(rid in profile['legacy_run_ids'],'isolated_unassigned_history')
            owners[rid]=p.SCOPE
        else:
            need(scope==p.SCOPE,'isolated_conflicting_history_scope')
        for target in rec.get('account_gate_scope',{}).get('legacy_run_ids',[]):
            need(target in history and scope==p.SCOPE,'isolated_conflicting_legacy_claim')
    need(len(owners)==2,'isolated_exact_two_legacy_rows')
    return owners


def _isolated_new_delta(table,row,record,*,recheck_current=False,shared_scope=False):
    """Only full native identities may be removed from the old-root projection."""
    need(type(recheck_current)is bool,'isolated_recheck_mode')
    p=_isolated_source();rid,pkg=record['run_id'],record['package_sha256'];scope=_isolated_scope(record)
    cfg=record['account_gate_scope'];policy=digest({**POLICY,'signal_ttl_seconds':cfg['signal_ttl_seconds']})
    if table=='runs':
        touches=row.get('run_id')==rid or row.get('digest')==pkg
        if touches:
            need(row['run_id']==rid and row['digest']==pkg
              and p._json_sql(row['record'])==record
              and row['status'] in (('PREPARED','STARTING','RUNNING','UNVERIFIED')
                if recheck_current else ('PREPARED','STARTING','RUNNING')),
              'isolated_new_run_binding_or_status')
        return touches
    if table=='account_gate_scope':
        if row['scope']!=scope:return False
        body=p._json_sql(row['body'])
        need(row['policy_hash']==policy and type(body) is dict and set(body)=={
          'observation','risk_day','day_start_equity','peak_equity','day_halt','drawdown_halt'},
          'isolated_new_scope_policy')
        return True
    body=p._json_sql(row['body'])
    need(type(body) is dict,'isolated_Root_body_object')
    touches=(row.get('run_id')==rid or body.get('run_id')==rid or body.get('package_sha256')==pkg
      or not shared_scope and (row.get('scope')==scope or body.get('scope')==scope))
    if not touches:return False
    need(body.get('run_id')==rid and body.get('package_sha256')==pkg,
      'isolated_cross_target_delta')
    if table=='order_events':
        need(set(body)=={'package_sha256','run_id','strategy_class','pair','order_id','trade_id',
          'status','signal_at','order_at','snapshot_sha256','mode'}
          and row['run_id']==rid and row['event_id']==p.sha(p.canonical(body))
          and body['strategy_class']==record['strategy_class'] and body['mode']=='DRYRUN'
          and body['pair'] in record['pairs'],'isolated_event_identity')
    else:
        need(set(body)=={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256',
          'execution_version','strategy_id','pair','notional','leverage','expires_at','policy_sha256','scope'}
          and row['scope']==body['scope']==scope and body['policy_sha256']==policy
          and body['strategy_id']==record['strategy_class'] and body['pair'] in record['pairs']
          and body['execution_version']==cfg['source_commit']
          and all(row[k]==body[k] for k in ('intent_id','client_order_id','strategy_id','signal_id')),
          'isolated_intent_identity')
    return True


def _isolated_summary(schema, table_rows, record=None,*,recheck_current=False,shared_scope=False):
    """Typed, length-framed SHA256 in unique PK order; all tables/rows covered."""
    import hashlib
    need(type(recheck_current)is bool,'isolated_recheck_mode')
    p=_isolated_source()
    names={r['name'] for r in schema if r['type']=='table'}
    need(names==set(_ISOLATED_TABLES) and len(schema)<=128,'isolated_root_schema')
    result={'encoding':'typed-canonical-length-u64-PK-v1','schema_sha256':p.sha(p.post_bytes(schema)),'tables':{}}
    # Preserve dump_connection's complete JSON+LF bound, including framing.
    size=len(p.post_bytes({'schema':schema,'tables':{name:[] for name in names}}))
    need(size<=16000000,'isolated_original_logical_bound')
    for name,keys in _ISOLATED_TABLES.items():
        digestor=hashlib.sha256();count=0;seen=0;last=None
        for row in table_rows(name):
            seen+=1;need(seen<=8192,'isolated_original_table_bound')
            typed={k:p.typed(v) for k,v in row.items()}
            identity=tuple(row[k] for k in keys)
            need(all(type(x) is str for x in identity) and (last is None or last<identity),
              'isolated_PK_order_or_duplicate')
            last=identity
            raw=p.canonical(typed);size+=len(raw)+int(seen>1)
            need(size<=16000000,'isolated_original_logical_bound')
            if record is not None:
                own=(_isolated_new_delta(name,typed,record,recheck_current=True,shared_scope=True)
                  if recheck_current and shared_scope else
                  _isolated_new_delta(name,typed,record,shared_scope=True) if shared_scope else
                  _isolated_new_delta(name,typed,record,recheck_current=True) if recheck_current else
                  _isolated_new_delta(name,typed,record))
                if own:continue
            digestor.update(len(raw).to_bytes(8,'big'));digestor.update(raw);count+=1
        result['tables'][name]={'rows':count,'sha256':digestor.hexdigest()}
    return result


def _isolated_logical_summary(logical):
    return _isolated_summary(logical['schema'],lambda name:iter(sorted(logical['tables'][name],
      key=lambda row:tuple(row[k] for k in _ISOLATED_TABLES[name]))))


def _isolated_stream_root(c,record,ref,*,recheck_current=False):
    p=_isolated_source()
    need(c.in_transaction,'isolated_consistent_transaction_required')
    need(any(x[1]=='main' and Path(x[2])==p.BASE/'consumer.sqlite3'
      for x in c.execute('PRAGMA database_list')),'isolated_original_consumer_database')
    schema=p._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
    def rows(name):
        cursor=c.execute('SELECT * FROM "'+name+'" ORDER BY '+','.join(_ISOLATED_TABLES[name]))
        columns=[x[0] for x in cursor.description]
        for row in cursor:yield dict(zip(columns,row))
    need(type(recheck_current)is bool,'isolated_recheck_mode')
    shared=ref.get('schema_version')==3
    if shared:
        scope=c.execute('SELECT policy_hash,body FROM account_gate_scope WHERE scope=?',(_F70_SCOPE,)).fetchone()
        need(scope is not None and scope[0]==digest({**POLICY,'signal_ttl_seconds':120}),
             'engine_upgrade_same_account_policy')
        _engine_upgrade_basis(json.loads(scope[1]),json.loads(ref['engine_upgrade']['stop']['account_scope_final']['body']))
    actual=(_isolated_summary(schema,rows,record,recheck_current=recheck_current,shared_scope=True) if shared else
      _isolated_summary(schema,rows,record,recheck_current=True) if recheck_current else
      _isolated_summary(schema,rows,record))
    need(actual==ref['root_summary'],'isolated_old_root_projection_changed')
    rows=p._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs ORDER BY digest LIMIT 129')
    need(len(rows)==len(ref['rows'])+1 and len(rows)<=128,'isolated_unknown_run')
    target=[r for r in rows if r['run_id']==record['run_id']]
    need(len(target)==1 and target[0]['prepared_at']==ref['target_prepared_at'],
      'isolated_target_preparation_changed')
    old=[{k:p.typed(v) for k,v in r.items()} for r in rows if r['run_id']!=record['run_id']]
    need(old==ref['rows'],'isolated_old_rows_changed')


def _isolated_file_pin(pin,allow_empty=False):
    need(type(pin) is dict and set(pin)=={'bytes','sha256'}
      and type(pin['bytes']) is int and int(not allow_empty)<=pin['bytes']<=160000000
      and type(pin['sha256']) is str and re.fullmatch('[0-9a-f]{64}',pin['sha256']),
      'isolated_file_pin')
    return pin


def _isolated_file(path,expected,owner):
    """One streaming rehash per stopped-file physical identity. No live caches."""
    import hashlib
    p=_isolated_source();path=Path(path)
    _isolated_file_pin(expected,allow_empty=True)
    need(path.resolve(strict=True)==path,'isolated_stopped_physical_file')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd);identity=p._stat(st)
        need(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
          and not st.st_mode&0o022 and st.st_size==expected['bytes'] and st.st_size<=160000000,
          'isolated_stopped_file_protection')
        key=(str(path),expected['bytes'],expected['sha256'],owner)
        if _ISOLATED_FILES.get(key)!=identity:
            digestor=hashlib.sha256();count=0
            while True:
                raw=os.read(fd,65536)
                if not raw:break
                count+=len(raw);need(count<=expected['bytes'],'isolated_stopped_file_growth');digestor.update(raw)
            need(count==expected['bytes'] and digestor.hexdigest()==expected['sha256'],
              'isolated_stopped_file_changed')
            need(len(_ISOLATED_FILES)<128 or key in _ISOLATED_FILES,'isolated_cache_bound')
            _ISOLATED_FILES[key]=identity
        need(identity==p._stat(os.fstat(fd))==p._stat(path.lstat()),'isolated_stopped_file_race')
    finally:os.close(fd)


# Proposed insertion in executor/account_native_root.py, existing isolated facts.
# Full original provider constants and Root financial state remain unchanged.
_ISOLATED_7EF_WALLET_PIN = {'bytes':6907,'sha256':'0414de13d7ebae30ed18721644f52f703cbff94d682be1901279f77d25fa2874'}
_ISOLATED_7EF_OLD_TRADE_PIN = {'bytes':6692,'sha256':'f66d4a20b3d98bd4ec436a9c52988554833276d86231e8fe6741e40ed3192fd8'}
_ISOLATED_7EF_WALLET_ROW = {'id':1,'timestamp':'2026-10-27 00:00:00.000000','currency':'USDT',
    'rate':1.0,'quote_currency':'USDT','balance':500.0,'total_quote':500.0,
    'total_position_value':None,'collateral':None,'leverage':1.0,'bot_managed':1}


def _isolated_7ef_ledger_pin(name,logical):
    """Exact retained 7ef fact only; never reconcile or rewrite a database.

    The sole admitted forward delta is the already observed SDK daily wallet
    row. Its complete current hash and its lossless old-preimage projection are
    both required. The projection is an in-memory comparison, never a DB write.
    """
    p=_isolated_source()
    need(name in p.STATE_NAMES and type(logical)is dict and set(logical)=={'schema','tables'},
      'isolated_7ef_exact_logical_shape')
    raw=p.post_bytes(logical);got={'bytes':len(raw),'sha256':p.sha(raw)}
    if name=='entry_attempts.sqlite3':
        need(set(logical['tables'])==p.STOPPED098_JOURNAL
          and all(rows==[]for rows in logical['tables'].values())
          and got['sha256']==p.WARM_TARGET_LOGICAL_SHA[name],
          'isolated_7ef_complete_original_journal')
        return got
    zero={'trades','orders','pairlocks','trade_custom_data'};tables=logical['tables']
    need(set(tables)==zero|{'KeyValueStore','wallet_history'} and all(tables[n]==[]for n in zero)
      and len(tables['KeyValueStore'])==4,'isolated_7ef_zero_transactional_tables')
    if tables['wallet_history']==[]:
        need(got['sha256']==p.WARM_TARGET_LOGICAL_SHA[name],'isolated_7ef_original_full_SDK')
    else:
        need(p.canonical(tables['wallet_history'])==p.canonical([_ISOLATED_7EF_WALLET_ROW])
          and got==_ISOLATED_7EF_WALLET_PIN,'isolated_7ef_exact_observed_daily_wallet')
        before={'schema':logical['schema'],'tables':dict(tables,wallet_history=[])}
        old=p.post_bytes(before)
        need({'bytes':len(old),'sha256':p.sha(old)}==_ISOLATED_7EF_OLD_TRADE_PIN
          and p.sha(old)==p.WARM_TARGET_LOGICAL_SHA[name],
          'isolated_7ef_daily_wallet_preserves_original_preimage')
    return got


def _isolated_stop_certificate675(p,certificate):
    old={'PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json'}
    if set(certificate)==old:return True
    if set(certificate)!=(old-{'RESULT.json'})|{'POSTSTOP_COMPLETION.json'}:return False
    work=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE')
    need(not os.path.lexists(work/'RESULT.json')and not os.path.lexists(work/'RESUME_SUCCESS.json'),'isolated675_original_success_must_remain_absent')
    raw=p.protected(work/'POSTSTOP_COMPLETION.json',100000,pin=certificate['POSTSTOP_COMPLETION.json'],private=True)
    d=p.parse(raw)
    need(d.get('kind')=='R44_675_INDEPENDENT_POSTCLOSE_COMPLETION'and d.get('original_close_check')=='UNKNOWN'
      and d.get('original_result_absent')is d.get('resume_success_absent')is True
      and d.get('actuators')is d.get('additional_retry_authorized')is False
      and d.get('conclusion')=={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
        'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False},
      'isolated675_independent_completion_only')
    exact={'FAILURE.json':{'bytes': 112, 'sha256': 'c58c9b187280c235275ead720737fde6ef928c7185d1ae69e53d6461ec726cb1'},'RESUME_FAILURE.json':{'bytes': 228, 'sha256': 'b2a56521df705bb4fca8ba4cfcddfd5d29c0f1615323dc2ac8dc6ea629005c96'}}
    need(all(d['original_event'].get(n)==v for n,v in exact.items()),'isolated675_exact_preserved_failures')
    for n,v in exact.items():p.protected(work/n,1000,pin=v,private=True)
    need(all(d['original_event'].get(n)==certificate[n]for n in old-{'RESULT.json'}),'isolated675_original_four_members')
    return True


# Exact never-started AF5 fact; no general retired-run whitelist.
_ISOLATED_AF5_PACKAGE='af5f71a98711c74bded211fae5c4a6f8bc3928952a2c24f4347e24a2d7127003'
_ISOLATED_AF5_RUN='dry-7370a9306bdcab6b9926a7c41a3f62e9'
_ISOLATED_AF5_PREPARED='2026-10-27T01:40:53.896479Z'
_ISOLATED_AF5_RECORD={'bytes':3276,'sha256':'0cbe623cf16ac5560897ea458817fa55bb391022005e437f89d0b7df9dcb2f42'}
_ISOLATED_AF5_ROW={'bytes':6773,'sha256':'df483a69c19cb73e6de850cc886dd02b6858a299d793b2cfe09f8a1e21ee8483'}
_ISOLATED_AF5_700={'bytes':4001,'sha256':'996801ebf293e5b2f6aaf91f077f9296490a5716a47178ac30fe70e83b4bf768'}
_ISOLATED_AF5_702={'bytes':12359,'sha256':'feac59e6e85f3bcbecf49e882ec69276ed5a8b0640be470f8d22a11f031ce8b6'}
_ISOLATED_AF5_PROFILE={'bytes':1117,'sha256':'e506ed9fe2582416585dea481cff9f49aac809e09482ad4891825ca31cf7b6da'}
_ISOLATED_AF5_ROOT10={'bytes':8721664,'sha256':'4eeafa2c082569252bde551c3bb9cec7dca4cdd3cb5a95a53e1591d7eae26977'}
_ISOLATED_AF5_NAMES=('R44_AF5_EXPIRED_UNUSED_PREPARED700.json','R44_AF5_UNUSED_PREPARED_FULL702.json','R44_AF5_ORIGINAL_PROFILE626.json')


def _isolated_af5_reference():
    """Fixed Root copies of original facts, never an authorization or expiry extension."""
    p=_isolated_source();p.root_tree(p.CONTROL)
    aux=p.parse(p.protected(p.CONTROL/_ISOLATED_AF5_NAMES[0],20000,pin=_ISOLATED_AF5_700,private=True))
    ref=p.parse(p.protected(p.CONTROL/_ISOLATED_AF5_NAMES[1],20000,pin=_ISOLATED_AF5_702,private=True))
    raw=p.protected(p.CONTROL/_ISOLATED_AF5_NAMES[2],2000,pin=_ISOLATED_AF5_PROFILE,private=True)
    row=ref['row'];blob=row['record'];need(type(blob)is dict and set(blob)=={'sqlite_blob_hex'},'isolated_af5_BLOB_required')
    original=bytes.fromhex(blob['sqlite_blob_hex']);record=p.parse(original)
    need(set(row)=={'digest','run_id','status','prepared_at','record'}
      and (row['digest'],row['run_id'],row['status'],row['prepared_at'])==
        (_ISOLATED_AF5_PACKAGE,_ISOLATED_AF5_RUN,'PREPARED',_ISOLATED_AF5_PREPARED)
      and {'bytes':len(original),'sha256':p.sha(original)}==_ISOLATED_AF5_RECORD
      and {'bytes':len(p.canonical(row)),'sha256':p.sha(p.canonical(row))}==_ISOLATED_AF5_ROW
      and p.canonical(record)==original,'isolated_af5_exact_typed_row')
    need(ref['kind']=='R44_EXACT_AF5_UNUSED_PREPARED_FULL_READONLY_FACTS'and ref['storage_type']=='blob'
      and ref['record_pin']==_ISOLATED_AF5_RECORD and ref['financial_reconciliation']=='UNVERIFIED'
      and ref['research_completed']is ref['restore_authorized']is ref['LIVE']is False
      and ref['zero_events']=={'account_gate_scope':0,'account_gate_intents':0,'order_events':0}
      and ref['proc_token_absent']is True and ref['scope']==_isolated_scope(record)
      and ref['profile']==dict(_ISOLATED_AF5_PROFILE,path='/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_ISOLATED62_PREPARE_PREREQUISITES/NATIVE_PROFILE.json')
      and p.sha(raw)==record['native_profile_sha256'],'isolated_af5_fixed702_contract')
    need(aux['row']['record']==record and aux['row']['record_pin']==_ISOLATED_AF5_RECORD
      and all(aux['row'][k]==row[k]for k in('digest','run_id','status','prepared_at'))
      and aux['counts']==ref['zero_events']and aux['state_files']=={}and aux['read_only']is True and aux['LIVE']is False,
      'isolated_af5_aux700_bridge')
    # Original700 uses +00:00. Parse that fixed original as-is; never rewrite it.
    t=datetime.fromisoformat(aux['at']);need(t.tzinfo is not None and t.utcoffset()==timedelta(0)
      and t<=p.utc(ref['at'])<=p.now()and p.utc('2026-10-27T05:00:00Z')<p.now(),
      'isolated_af5_original_window_ended')
    return ref


def _isolated_af5_retention(ref):
    return {'kind':'EXACT_AF5_UNUSED_PREPARED_RETAINED','facts702':_ISOLATED_AF5_702,
      'aux700':_ISOLATED_AF5_700,'profile626':_ISOLATED_AF5_PROFILE}


def _isolated_af5_no_events(p,c):
    ref=_isolated_af5_reference();scope=ref['scope']
    for table in('order_events','account_gate_intents'):
        rows=p._rows(c,'SELECT * FROM '+table+' LIMIT 8193');need(len(rows)<=8192,'isolated_af5_event_bound')
        for row in rows:
            body=p._json_sql(row['body']);need(type(body)is dict,'isolated_af5_event_body')
            need(row.get('run_id')!=_ISOLATED_AF5_RUN and body.get('run_id')!=_ISOLATED_AF5_RUN
              and body.get('package_sha256')!=_ISOLATED_AF5_PACKAGE
              and row.get('scope')!=scope and body.get('scope')!=scope,'isolated_af5_execution_or_scope_changed')
    need(not c.execute('SELECT 1 FROM account_gate_scope WHERE scope=?',(scope,)).fetchall(),
      'isolated_af5_scope_initialized')


def _isolated_af5_fresh_guard(target,c):
    """Same current Root transaction plus exact inactive files/kernel, no DB writes."""
    import importlib,subprocess
    from types import SimpleNamespace
    p=_isolated_source();ref=_isolated_af5_reference();base=p.BASE/_ISOLATED_AF5_PACKAGE
    need(c.in_transaction and target['run_id']!=_ISOLATED_AF5_RUN
      and target['package_sha256']!=_ISOLATED_AF5_PACKAGE
      and _isolated_scope(target) not in (None,ref['scope'],p.SCOPE),'isolated_af5_distinct_target_scope')
    rows=p._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=? OR run_id=?',
      (_ISOLATED_AF5_PACKAGE,_ISOLATED_AF5_RUN))
    need(len(rows)==1 and type(rows[0]['record'])is bytes
      and {k:p.typed(v)for k,v in rows[0].items()}==ref['row'],'isolated_af5_retained_row_changed')
    _isolated_af5_no_events(p,c);p.root_tree(base)
    paths=list(base.rglob('*'));need(len(paths)==21 and {str(x.relative_to(base))for x in paths}==set(ref['paths']),
      'isolated_af5_paths_changed')
    identities={}
    for path in paths:
        name=str(path.relative_to(base));want=ref['paths'][name];s=path.lstat()
        need(path.resolve(strict=True)==path and not path.is_symlink()
          and (stat.S_ISDIR(s.st_mode)if want['directory']else stat.S_ISREG(s.st_mode))
          and (s.st_mode,s.st_uid,s.st_nlink,s.st_size)==(want['mode'],want['uid'],want['nlink'],want['bytes']),
          'isolated_af5_path_identity')
        identities[path]=p._stat(s)
        if want['sha256']is not None:p.protected(path,200000,owner=want['uid'],pin={k:want[k]for k in('bytes','sha256')})
    consumer=importlib.import_module('executor.freqtrade_consumer')
    need(Path(consumer.__file__).resolve()==Path(p.__file__).with_name('freqtrade_consumer.py').resolve(),
      'isolated_af5_consumer_source')
    record=p._json_sql(ref['row']['record'])
    consumer.Consumer._check_prepared(SimpleNamespace(directory=p.BASE,db=p.BASE/'consumer.sqlite3'),record)
    gate=p.parse(p.protected(base/'control/entry_gate.json',2000,pin=ref['gate_pin']))
    need(gate.get('run_id')==_ISOLATED_AF5_RUN and gate.get('package_sha256')==_ISOLATED_AF5_PACKAGE
      and gate.get('new_entries_allowed')is False,'isolated_af5_closed_gate')
    state=base/'state';need({v.name for v in state.iterdir()}=={'lost+found'},'isolated_af5_state_not_empty')
    fs=os.statvfs(state);need(os.path.ismount(state)and fs.f_blocks*fs.f_frsize==ref['quota']['fs_bytes']
      and 0<fs.f_blocks*fs.f_frsize<=134217728,'isolated_af5_quota')
    def mount_view():
        mounts=[line for line in p._proc_read(Path('/proc/self/mountinfo'),1000000).decode().splitlines()
          if line.split(' - ',1)[0].split()[4]==str(state)]
        need(len(mounts)==1,'isolated_af5_mount_changed')
        return mounts[0]
    def mount_semantics(line):
        parts=line.split(' - ',1);need(len(parts)==2,'isolated_af5_mount_changed')
        left,right=parts[0].split(),parts[1].split()
        need(len(left)>=6 and len(right)>=3 and left[0].isdigit()and left[1].isdigit(),
          'isolated_af5_mount_changed')
        # Mount IDs, major/minor and loop allocation may change after boot.
        # Only after current kernel device -> the exact fixed backing is proved
        # below may those allocation labels be excluded from historical equality.
        # Root, target, filesystem and every protection/superblock option stay.
        return(tuple(left[3:5]),frozenset(left[5].split(',')),right[0],frozenset(right[2].split(',')))
    current_mount=mount_view()
    _,right=current_mount.split(' - ',1);kind,device=right.split()[:2]
    need(kind=='ext4'and re.fullmatch(r'/dev/loop[0-9]+',device)
      and {'rw','nosuid','nodev','noexec'}<=set(current_mount.split(' - ',1)[0].split()[5].split(',')),
      'isolated_af5_mount_changed')
    device_id=p._proc_read(Path('/sys/block')/Path(device).name/'dev',64).decode().strip()
    need(current_mount.split(' - ',1)[0].split()[2]==device_id,'isolated_af5_mount_changed')
    backing_path=Path('/sys/block')/Path(device).name/'loop/backing_file'
    current_backing=p._proc_read(backing_path,1024).decode().strip()
    need(current_backing==ref['quota']['backing']==str(base/'state.ext4'),'isolated_af5_loop_backing')
    need(mount_semantics(current_mount)==mount_semantics(ref['quota']['mount']),
      'isolated_af5_mount_changed')
    current_quota=(fs.f_blocks,fs.f_frsize)
    native='qf-native-'+_ISOLATED_AF5_RUN+'.service';probe='qf-r44-cold-'+_ISOLATED_AF5_RUN[4:]+'.service'
    u=p._unit(native);need(u.get('LoadState')=='not-found'and u.get('MainPID')==u.get('ControlPID')=='0'
      and not p._cgroup_members(native),'isolated_af5_native_exists')
    q=subprocess.run(['/usr/bin/systemctl','show',probe,'--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'],
      capture_output=True,timeout=4,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
    need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'isolated_af5_probe_unknown')
    u=dict(line.split('=',1)for line in q.stdout.decode().splitlines()if'='in line)
    need(u.get('LoadState')=='not-found'and u.get('MainPID')==u.get('ControlPID')=='0'
      and not p._cgroup_members(probe),'isolated_af5_probe_exists')
    # These Root-only work paths are builder evidence. Runtime cannot infer
    # their absence through ProtectHome; immutable copies plus live guards bind it.
    cfg=p.parse(p.protected(p.NATIVE_CONFIG,50000,private=True))
    need(cfg.get('selected_package_sha256')!=_ISOLATED_AF5_PACKAGE,'isolated_af5_selected_config')
    procs=[x for x in Path('/proc').iterdir()if x.name.isdigit()];need(len(procs)<=8192,'isolated_af5_proc_bound')
    for proc in procs:
        try:cmd=p._proc_read(proc/'cmdline');group=p._proc_read(proc/'cgroup')
        except FileNotFoundError:continue
        need(not any(token in cmd or token in group for token in(_ISOLATED_AF5_RUN.encode(),_ISOLATED_AF5_PACKAGE.encode())),
          'isolated_af5_live_process')
    tail_fs=os.statvfs(state)
    need(mount_view()==current_mount and (tail_fs.f_blocks,tail_fs.f_frsize)==current_quota
      and p._proc_read(backing_path,1024).decode().strip()==current_backing,
      'isolated_af5_mount_changed_at_tail')
    need(all(p._stat(path.lstat())==identity for path,identity in identities.items()),'isolated_af5_files_changed_at_tail')
    need(_isolated_af5_reference()==ref,'isolated_af5_reference_changed_at_tail')
    return ref


def _isolated_reference(consumer,record):
    if hub_engine_for(record.get('freqtrade_version_required')) is not None:
        if 'engine_upgrade_f70_v1' in record:
            need(record['freqtrade_version_required'] == '2026.10', 'engine_upgrade_reference3_contract')
            return _engine_upgrade_reference(consumer,record)
        return None
    p=_isolated_source();a=p.CONTROL/_ISOLATED_NAME;b=p.CONTROL/_ISOLATED_PIN_NAME
    if not os.path.lexists(a) and not os.path.lexists(b):
        return None
    need(Path(consumer.directory)==p.BASE and Path(consumer.db)==p.BASE/'consumer.sqlite3'
      and os.geteuid()==0,'isolated_fixed_Root_consumer')
    p.root_tree(p.CONTROL)
    need(os.path.lexists(a) and os.path.lexists(b),'isolated_partial_reference')
    pin=p.protected(b,65,private=True)
    need(re.fullmatch(rb'[0-9a-f]{64}\n',pin),'isolated_reference_pin')
    raw=p.protected(a,200000,private=True)
    need(p.sha(raw)==pin.decode().strip(),'isolated_reference_bytes')
    ref=p.parse(raw)
    required={'schema_version','kind','baseline','reference386','root573','ownership_profile',
      'rows','ownership','scope','root_summary','target_record','target_prepared_at',
      'databases','certificate','pid_births','financial_reconciliation','admission_authorized','restore_authorized','LIVE'}
    retained=ref.get('schema_version')==2
    af5=_isolated_af5_reference()if retained else None
    if retained:
        required.add('retained_prepared')
        need(ref.get('retained_prepared')==_isolated_af5_retention(af5),'isolated_af5_retention_schema')
        need(_isolated_scope(record)not in(None,af5['scope'],p.SCOPE),'isolated_af5_distinct_target_scope')
    need(set(ref)==required and type(ref['schema_version']) is int and ref['schema_version']==(2 if retained else 1)and ref['kind']==_ISOLATED_KIND
      and ref['scope']==p.SCOPE and ref['baseline']=={'bytes':214559,'sha256':p.BASELINE_SHA}
      and ref['reference386']==p.REFERENCE_PIN
      and ref['root573']=={'bytes':8714890,'sha256':p.WARM_ROOT_LOGICAL_SHA}
      and ref['target_record']==record and ref['financial_reconciliation']=='UNVERIFIED'
      and ref['admission_authorized'] is False and ref['restore_authorized'] is False
      and ref['LIVE'] is False,'isolated_fact_reference_schema')
    _isolated_target(record,p.SCOPE)
    baseline=p.parse(p.read_original_baseline(p.BASELINE_SHA))
    profile=p.protected(p.CONTROL/_ISOLATED_PROFILE_NAME,16384,private=True,pin=ref['ownership_profile'])
    need(ref['ownership']==_isolated_old_ownership(baseline,profile,ref['rows']),
      'isolated_ownership_reference')
    oldids=set(baseline['runs'])|{p.STOPPED098_RUN,p.WARM_RUN,p.INACTIVE_RUN}
    if retained:oldids.add(_ISOLATED_AF5_RUN)
    need(len(ref['rows'])==(10 if retained else 9)and {r['run_id'] for r in ref['rows']}==oldids
      and all(r['status'] in ('STOPPED','UNVERIFIED','PREPARED') for r in ref['rows']),
      'isolated_exact_retained_history')
    need(record['run_id'] not in oldids,'isolated_new_target_required')
    original=p.parse(p.fixed_copy(p.REFERENCE_NAME,p.REFERENCE_PIN))
    byid={r['run_id']:r for r in ref['rows']}
    if retained:need(byid[_ISOLATED_AF5_RUN]==af5['row'],'isolated_af5_retained_row_changed')
    for item in original['all_original_runs']:
        row=byid[item['run_id']];blob=row['record']
        need(type(blob) is dict and set(blob)=={'sqlite_blob_hex'}
          and p.sha(bytes.fromhex(blob['sqlite_blob_hex']))==item['record_sha256']
          and (row['digest'],row['status'],row['prepared_at'])==
            (item['package_sha256'],item['status'],item['prepared_at']),
          'isolated_original_H6_typed_rows')
    inactive=p.inactive_reference();stopped=p.stopped098_reference()
    need(inactive is not None and stopped is not None
      and byid[p.INACTIVE_RUN]==inactive['row'] and byid[p.STOPPED098_RUN]==stopped['row'],
      'isolated_original_retained_references')
    p._stopped098_record(byid[p.STOPPED098_RUN])
    need(p.sha(p.canonical(byid[p.WARM_RUN]))==p.WARM_TYPED_ROW_SHA,
      'isolated_original_7ef_UNVERIFIED')
    need(set(ref['certificate'])=={'old380','stopped098','stopped7ef'}
      and ref['certificate']['old380']=={'reference':p.REFERENCE_PIN,'result_sha256':p.RESULT_SHA}
      and ref['certificate']['stopped098']==p.STOPPED098_CERTIFICATE
      and _isolated_stop_certificate675(p,ref['certificate']['stopped7ef']),
      'isolated_complete_stop_provenance')
    for pin in ref['certificate']['stopped7ef'].values():p._pin_row(pin)
    need(type(ref['pid_births']) is dict and 0<len(ref['pid_births'])<=32
      and all(type(k) is str and k.isdigit() and type(v) is int and v>0 for k,v in ref['pid_births'].items()),
      'isolated_old_kernel_identities')
    known={str(pid):birth for pid,birth in p.OLD_KERNEL}
    known.update(stopped['pid_births']);known.update({'3063039':167162753,
      '3091492':169006111,'3090099':168926207})
    need(all(ref['pid_births'].get(pid)==birth for pid,birth in known.items()),
      'isolated_complete_known_births')
    packages={r['run_id']:r['digest'] for r in ref['rows']}
    inactive_ids={p.INACTIVE_RUN}|({_ISOLATED_AF5_RUN}if retained else set())
    expected={rid+'/'+name for rid in oldids-inactive_ids for name in p.STATE_NAMES}
    need(set(ref['databases'])==expected,'isolated_complete16_stopped_databases')
    for key,info in ref['databases'].items():
        rid,name=key.split('/');need(set(info)=={'logical','files'},'isolated_stopped_database_metadata')
        p._pin_row(info['logical'])
        need(name in info['files'] and set(info['files'])<={name,name+'-wal',name+'-shm',name+'-journal'},
          'isolated_stopped_sidecar_set')
        for member,fp in info['files'].items():_isolated_file_pin(fp,allow_empty=member!=name)
    original_dbs={v['run_id']+'/'+Path(v['source']).name:v['logical_sha256']
      for v in original['history_databases']}
    original_dbs.update({p.STOPPED098_RUN+'/'+name:v['sha256'] for name,v in stopped['databases'].items()})
    original_dbs.update({p.WARM_RUN+'/'+name:value for name,value in p.WARM_TARGET_LOGICAL_SHA.items()})
    # The only forward SDK fact is the exact643 daily wallet snapshot.
    # Builder verifies its lossless original preimage; original Root/H6 stay pinned.
    warm_trade=p.WARM_RUN+'/trades.dryrun.sqlite'
    if ref['databases'][warm_trade]['logical']==_ISOLATED_7EF_WALLET_PIN:
        original_dbs[warm_trade]=_ISOLATED_7EF_WALLET_PIN['sha256']
    need(set(original_dbs)==expected and all(ref['databases'][k]['logical']['sha256']==v
      for k,v in original_dbs.items()),'isolated_all16_original_logical_pins')
    return ref


def _isolated_kernel(ref,record,stage,uid):
    """Fresh unit/cgroup/whole-UID inventory; no stop/start/kill command."""
    p=_isolated_source()
    need(uid==_ISOLATED_UID and stage in ('native_slot','after_start','view'),
      'isolated_kernel_scope')
    for pid,tick in ref['pid_births'].items():
        try:need(p._birth(int(pid))!=tick,'isolated_old_birth_live')
        except FileNotFoundError:pass
    oldids={r['run_id'] for r in ref['rows']}
    for rid in oldids:
        unit='qf-native-'+rid+'.service';u=p._unit(unit)
        need(u.get('LoadState') in ('not-found','loaded') and u.get('ActiveState') in ('inactive','failed')
          and u.get('MainPID')=='0' and u.get('ControlPID')=='0' and not p._cgroup_members(unit),
          'isolated_old_unit_live_or_unknown')
        if u['LoadState']=='loaded':
            need(u.get('Restart')=='no' and u.get('Transient')=='yes'
              and all(u.get(k)=='' for k in ('SourcePath','DropInPaths','Triggers','TriggeredBy',
                'OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),
              'isolated_old_restart_source')
    target='qf-native-'+record['run_id']+'.service';members=p._cgroup_members(target)
    if stage in ('view','after_start'):
        need(0<len(members)<=128,'isolated_current_child_missing')
    need(len(members)<=128,'isolated_current_member_bound')
    tokens=[r['digest'].encode() for r in ref['rows']]+[r.encode() for r in oldids]
    procs=[v for v in Path('/proc').iterdir() if v.name.isdigit()]
    need(len(procs)<=8192,'isolated_process_inventory_bound')
    actual=set()
    for proc in procs:
        try:
            cmd=p._proc_read(proc/'cmdline');group=p._proc_read(proc/'cgroup')
            status=p._proc_read(proc/'status').decode()
        except FileNotFoundError:continue
        need(not any(t in cmd or t in group for t in tokens),'isolated_old_process_reappeared')
        uids=next((line.split()[1:] for line in status.splitlines() if line.startswith('Uid:')),None)
        need(uids is not None and len(uids)==4 and all(v.isdigit() for v in uids),'isolated_process_UID_unknown')
        if str(uid) in uids:
            need(uids==[str(uid)]*4 and int(proc.name) in members,'isolated_extra_UID_writer')
            actual.add(int(proc.name))
        if b'executor.freqtrade_native_supervisor' in cmd:
            need(int(proc.name) in members or int(proc.name)==os.getpid(),'isolated_extra_supervisor')
    # Root bootstrap may coexist briefly before UID drop only at the slot check;
    # Native's original strict verifier still proves final all-UID membership.
    if stage in ('view','after_start'):need(actual==members,'isolated_child_UID_membership')
    return members


def _isolated_history_guard(consumer,record,c,ref,*,stage,uid):
    p=_isolated_source()
    need(_isolated_reference(consumer,record)==ref and ref is not None,'isolated_reference_changed')
    # A current live child's observer may recheck an UNVERIFIED target. This is
    # only removal from the immutable OLD-history projection: it grants no entry
    # and writes no status. All history/kernel/risk checks still have to pass;
    # only the original serve writer can promote after a fresh PASS. Start-slot
    # and after-start checks deliberately keep the original status restriction.
    _isolated_stream_root(c,record,ref,recheck_current=stage=='view')
    inactive=p.inactive_reference();p.inactive_fresh_guard(inactive,c)
    if ref.get('schema_version')in(2,3):_isolated_af5_fresh_guard(record,c)
    byid={r['run_id']:r for r in ref['rows']};identities={}
    for key,item in ref['databases'].items():
        rid,name=key.split('/');base=p.BASE/byid[rid]['digest']/'state'
        names={name+suffix for suffix in ('','-wal','-shm','-journal') if os.path.lexists(base/(name+suffix))}
        need(names==set(item['files']),'isolated_stopped_sidecar_changed')
        for member,pin in item['files'].items():
            path=base/member;_isolated_file(path,pin,uid);identities[path]=p._stat(path.lstat())
    current=_isolated_kernel(ref,record,stage,uid)
    p.inactive_fresh_guard(inactive,c)
    if ref.get('schema_version')in(2,3):_isolated_af5_fresh_guard(record,c)
    # Close the read/slow-unit-query seam without caching writable checkpoints.
    need(all(p._stat(path.lstat())==identity for path,identity in identities.items()),
      'isolated_stopped_file_changed_at_tail')
    need(_isolated_reference(consumer,record)==ref,'isolated_reference_changed_at_tail')
    return current


# One forward transition, not a general stopped-run admission mechanism. The
# original ref2, old run/SDK/source and all UNVERIFIED history remain immutable.
_F70_PACKAGE='f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6'
_F70_RUN='dry-fa4f2ad1abc175d95d5e1c42e05223d7'
_F70_RECORD_SHA='f865ba5e78dfa6213451a582d769a2e31048b9fc8ade3c9b6dab4005fc1d04f4'
_F70_REF2_PIN={'bytes':74429,'sha256':'f6dd68132b10b0a2d0e35c147db03677c1c846e5334adbb37d7e93c089ca6e43'}
_F70_SCOPE='["TEST","binance","qfthin-isolated-20261027-r2"]'
_F70_BIRTHS={'3209920':173023173,'3209927':173023193,'3209928':173023193}
_F70_REF3_NAME='f70_engine_upgrade_reference_v3.json'
_F70_STOP_NAME='f70_engine_upgrade_stop_v1.json'
_F70_KIND='F70_ENGINE_UPGRADE_STOPPED_V1'
_F70_ACTUAL_SDK_ROOT='/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.9-20261007-candidate/freqtrade'
_F70_ACTUAL_SOURCE_PINS={
    'freqtradebot.py':{'bytes':123483,'sha256':'74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'},
    'strategy/interface.py':{'bytes':81628,'sha256':'5d0faa6da85bd223bcea2281bd173c7ffc54c3a9647ae136e4ebc7d5685dea02'}}

# One captured F70 stop whose transient units were garbage-collected. These
# originals prove manager stop completion, NOT a numeric process exit status.
_F70_GC_EVIDENCE={
    'cleanup':{'file':'f70_gc_cleanup_original_v1.json',
      'bytes':29996,'sha256':'ed0adeac6106794cdf48d138a62a5fcbbeaeb2942714ff19357ca83f0396c7e6'},
    'graceful':{'file':'f70_gc_graceful_original_v1.json',
      'bytes':10951,'sha256':'8a9fafd247ae59fec46cc8d817ecb099f92c0e44cc9bb59a22bb17cbc9fa7831'}}
_F70_GC_BASIS='F70_GC_SAFE_STOP_V1'


def _engine_upgrade_gc_evidence(consumer,*,current_work=False):
    """Fixed historical custody only; live boundary checks stay in F70 class.

    May be rechecked after the new run starts, so never assert that the reused
    parent unit or every process of the worker UID must still be absent here.
    The original history guard separately fences all retired births/writers.
    """
    p=_isolated_source()
    need(type(current_work)is bool,'engine_upgrade_gc_work_check_mode')
    need(os.geteuid()==0 and consumer.directory==p.BASE and consumer.db==p.BASE/'consumer.sqlite3',
         'engine_upgrade_gc_fixed_Root_consumer')
    docs={}
    for key,item in _F70_GC_EVIDENCE.items():
        docs[key]=p.parse(p.protected(p.CONTROL/item['file'],item['bytes'],
          pin={k:item[k]for k in('bytes','sha256')},private=True))
    facts=docs['cleanup'];boot='71259fa8-1ce1-4f3d-9610-c5b7ce23bee5'
    need(facts['boot_id']==boot,'engine_upgrade_gc_original_boot')
    for pid,birth in {**_F70_BIRTHS,'471149':214623242}.items():
        captured=facts['old_births'][pid]
        need(captured=={'exists':False,'expected':birth,'same_birth':False},'engine_upgrade_gc_captured_birth')
        if current_work:
            try:need(p._birth(int(pid))!=birth,'engine_upgrade_gc_original_birth_reappeared')
            except FileNotFoundError:pass
    units=('qf-native-supervisor.service','qf-native-'+_F70_RUN+'.service')
    times={}
    for unit in units:
        item=facts['unit'][unit];rows=dict(line.split('=',1)for line in item['stdout'].splitlines()if'='in line)
        need(item['rc']==0 and item['stderr']=='' and rows['LoadState']=='not-found'
          and rows['ActiveState']=='inactive'and rows['MainPID']==rows['ControlPID']=='0'
          and rows['Result']=='success'and rows['NRestarts']=='0'
          and rows['ExecMainCode']==rows['ExecMainStatus']=='0'
          and all(v=='0'for k,v in rows.items()if k.endswith('TimestampMonotonic')),
          'engine_upgrade_gc_snapshot_not_collected')
        journal=facts['journal'][unit]
        need(journal['rc']==0 and journal['stderr']=='' and len(journal['rows'])==4,'engine_upgrade_gc_manager_journal')
        entries=journal['rows']
        need(all(r['_BOOT_ID']==boot.replace('-','')and r['_PID']=='1'and r['_UID']=='0'
          and r['_SYSTEMD_UNIT']=='init.scope'and r['UNIT']==unit for r in entries),
          'engine_upgrade_gc_manager_identity')
        need(entries[0]['MESSAGE'].startswith('Stopping ')and entries[1]['MESSAGE']==unit+': Succeeded.'
          and entries[2].get('JOB_TYPE')=='stop'and entries[2].get('JOB_RESULT')=='done'
          and entries[2]['MESSAGE'].startswith('Stopped '),'engine_upgrade_gc_manager_stop_not_complete')
        stamps=[int(r['__REALTIME_TIMESTAMP'])for r in entries]
        need(stamps==sorted(stamps),'engine_upgrade_gc_stop_order');times[unit]=stamps
    work=p.CONTROL/'f70_engine_upgrade_v1';originals={}
    for name in ('INTENT.json','PARENT_STOP_SENT.json','FENCE_CONFIRMED.json','CHILD_STOP_SENT.json'):
        item=facts['work'][name];raw=p.post_bytes(item['body'])
        need({'bytes':len(raw),'sha256':p.sha(raw)}=={k:item[k]for k in('bytes','sha256')},
             'engine_upgrade_gc_captured_intent_binding')
        if current_work:
            need(p.protected(work/name,200000,pin={k:item[k]for k in('bytes','sha256')},private=True)==raw,
                 'engine_upgrade_gc_original_intent_changed')
        originals[name]=item['body']
    intent=originals['INTENT.json'];spec=intent['spec'];row=intent['original_row']
    need(intent['LIVE']is False and intent['profile_sha256']==spec['native_profile_sha256']
      and spec['package_sha256']=='c7f54ef3b6fef41c7e86018327bb9033908062e721f2695837834c98a0414c19'
      and spec['parent_pid']==471149 and spec['parent_birth']==214623242
      and spec['original_runtime_sha256']=='3aa60d5982dedd92d0d1747ddca711f3bb8eefdb4fa5b833abc3eac1264fdc32'
      and spec['next_runtime_sha256']=='0'*64 and row['status']=='RUNNING'
      and(row['digest'],row['run_id'])==(_F70_PACKAGE,_F70_RUN), 'engine_upgrade_gc_exact_original_F70_attempt')
    _engine_upgrade_old(p._json_sql(row['record']))
    sent=[]
    for name,unit in (('PARENT_STOP_SENT.json',units[0]),('CHILD_STOP_SENT.json',units[1])):
        event=originals[name]
        need(set(event)=={'unit','at','one_send_only'}and event['unit']==unit and event['one_send_only']is True,
             'engine_upgrade_gc_one_original_send')
        at=native_time(event['at']);need(int(at.timestamp()*1000000)<=times[unit][0],'engine_upgrade_gc_send_before_manager_stop')
        sent.append(at)
    fence=originals['FENCE_CONFIRMED.json'];prior=fence['prior_risk']
    need(prior['run_id']==_F70_RUN and prior['package_sha256']==_F70_PACKAGE and prior['reconciliation']=='PASS'
      and sent[0]<=utc(prior['valid_until'])<=native_time(fence['at'])<=sent[1]
      and times[units[0]][2]<times[units[1]][0],'engine_upgrade_gc_expired_original_fence')
    graceful=docs['graceful']
    need(set(graceful['databases'])==set(p.STATE_NAMES)
      and all(v['integrity_check']==[['ok']]for v in graceful['databases'].values()),
      'engine_upgrade_gc_original_database_integrity')
    # The actual tail is PARTIAL (SIGINT received), never a fabricated complete
    # marker or exit0. It provides context; current integrity/flat/quiet checks
    # and the original risk/account derivation establish the stop boundary.
    need(set(graceful['logs'])=={'freqtrade.log','native_stderr.log'}
      and all(any('SIGINT received, aborting' in line for line in item['tail_lines'])
              for item in graceful['logs'].values()),'engine_upgrade_gc_partial_cleanup_context')
    return {key:dict(path=str(p.CONTROL/value['file']),bytes=value['bytes'],sha256=value['sha256'])
            for key,value in _F70_GC_EVIDENCE.items()}


def _engine_upgrade_old(record):
    p=_isolated_source()
    need(record.get('freqtrade_version_required')=='2026.9'
      and record.get('package_sha256')==_F70_PACKAGE and record.get('run_id')==_F70_RUN
      and p.sha(p.canonical(record))==_F70_RECORD_SHA,'engine_upgrade_exact_F70_original')
    return record


def _engine_upgrade_basis(current, stopped):
    """Only the original Gate may evolve this existing scope, never bootstrap it."""
    fields={'observation','risk_day','day_start_equity','peak_equity','day_halt','drawdown_halt'}
    need(type(current)is dict and type(stopped)is dict and set(current)==set(stopped)==fields
      and current['observation']is not None and stopped['observation']is not None
      and current['risk_day']>=stopped['risk_day']
      and number(current['peak_equity'])>=number(stopped['peak_equity'])
      and (not stopped['drawdown_halt']or current['drawdown_halt']is True),
      'engine_upgrade_peak_or_scope_reset')
    if current['risk_day']==stopped['risk_day']:
        need(number(current['day_start_equity'])==number(stopped['day_start_equity'])
          and (not stopped['day_halt']or current['day_halt']is True),
          'engine_upgrade_UTC_day_basis_reset')
    for state in (current,stopped):
        observation=state['observation']
        need(encoded([observation[k]for k in('environment','exchange','account_id')])==_F70_SCOPE
          and observation['source_kind']=='SIMULATOR_ALL_RUNS'and observation['reconciled']is True
          and state['risk_day']==utc(observation['observed_at']).date().isoformat(),
          'engine_upgrade_observation_scope')
    need(utc(current['observation']['observed_at'])>=utc(stopped['observation']['observed_at']),
         'engine_upgrade_observation_moved_backwards')


def _engine_upgrade_stop(consumer, certificate):
    """Validate recomputed final risk, not an old PASS copied after cleanup."""
    p=_isolated_source()
    keys={'schema_version','kind','reason','run_id','package_sha256','record_sha256','reference2',
      'stopped_at','pid_births','quiet','clean_exit','no_auto_revive','databases','snapshot',
      'prior_risk','final_risk','quotes','initial_equity','account_scope_before','account_scope_final',
      'row','financial_reconciliation','restore_authorized','LIVE'}
    need(type(certificate)is dict and type(certificate.get('schema_version'))is int,
         'engine_upgrade_stop_contract')
    if certificate['schema_version']==1:
        need(set(certificate)==keys and certificate['clean_exit']is True,'engine_upgrade_stop_contract')
    else:
        gc_keys=(keys-{'clean_exit'})|{'stop_boundary_verified','clean_basis','exec_status','gc_evidence'}
        need(certificate['schema_version']==2 and set(certificate)==gc_keys
          and certificate['stop_boundary_verified']is True and certificate['clean_basis']==_F70_GC_BASIS
          and certificate['exec_status']=='UNKNOWN_UNIT_GC'
          and certificate['gc_evidence']==_engine_upgrade_gc_evidence(consumer),
          'engine_upgrade_gc_stop_contract')
    need(certificate['kind']==_F70_KIND and certificate['reason']=='ENGINE_UPGRADE'
      and certificate['run_id']==_F70_RUN and certificate['package_sha256']==_F70_PACKAGE
      and certificate['record_sha256']==_F70_RECORD_SHA and certificate['reference2']==_F70_REF2_PIN
      and certificate['pid_births']==_F70_BIRTHS
      and all(certificate[k]is True for k in('quiet','no_auto_revive'))
      and certificate['financial_reconciliation']=='UNVERIFIED_HISTORY_RETAINED'
      and certificate['restore_authorized']is certificate['LIVE']is False,'engine_upgrade_stop_contract')
    row=certificate['row'];old=_engine_upgrade_old(p._json_sql(row['record']))
    need(set(row)=={'digest','run_id','status','prepared_at','record'}
      and type(row['record'])is dict and set(row['record'])=={'sqlite_blob_hex'}
      and(row['digest'],row['run_id'],row['status'])==(_F70_PACKAGE,_F70_RUN,'STOPPED'),
      'engine_upgrade_stopped_row')
    snapshot=certificate['snapshot'];prior=certificate['prior_risk'];final=certificate['final_risk']
    need(snapshot['source']=='native_freqtrade_sqlite_readonly'
      and not any(bool(t['is_open'])for t in snapshot['trades'])
      and not any(bool(o['ft_is_open'])or o['status']=='open'for o in snapshot['orders'])
      and snapshot['snapshot_sha256']==p.sha(p.canonical({k:snapshot[k]for k in('trades','orders')})),
      'engine_upgrade_final_not_flat')
    need(prior['run_id']==_F70_RUN and prior['package_sha256']==_F70_PACKAGE
      and prior['reconciliation']=='PASS'and utc(prior['valid_until'])<=utc(certificate['stopped_at']),
      'engine_upgrade_prior_gate_not_expired')
    expected=risk_control(snapshot,certificate['quotes'],old,prior,now=utc(final['observed_at']))
    expected.update(new_entries_allowed=False,reason='ENGINE_UPGRADE_STOPPED')
    need(final==expected and utc(final['observed_at'])>=utc(certificate['stopped_at'])
      and certificate['initial_equity']==final['equity'] and number(final['equity'])>0,
      'engine_upgrade_final_risk_not_recomputed')
    need(set(certificate['databases'])==set(p.STATE_NAMES),'engine_upgrade_two_final_databases')
    for name,item in certificate['databases'].items():
        need(set(item)=={'logical','files'}and name in item['files']
          and set(item['files'])<={name,name+'-wal',name+'-shm',name+'-journal'},'engine_upgrade_database_pins')
        p._pin_row(item['logical'])
        for member,pin in item['files'].items():_isolated_file_pin(pin,allow_empty=member!=name)
    before,after=certificate['account_scope_before'],certificate['account_scope_final']
    policy=digest({**POLICY,'signal_ttl_seconds':120})
    need(set(before)==set(after)=={'scope','policy_hash','body'}
      and before['scope']==after['scope']==_F70_SCOPE
      and before['policy_hash']==after['policy_hash']==policy,'engine_upgrade_account_policy_changed')
    _engine_upgrade_basis(json.loads(after['body']),json.loads(before['body']))
    observation=json.loads(after['body'])['observation']
    expected_source=digest({'record_sha256':_F70_RECORD_SHA,'databases':certificate['databases'],
      'final_risk':final,'snapshot_sha256':snapshot['snapshot_sha256']})
    need(observation['source_sha256']==expected_source and observation['equity']==final['equity']
      and observation['position_margin']=='0'and observation['unknown_orders']==0
      and observation['pair_notionals']=={}and observation['observed_at']==final['observed_at'],
      'engine_upgrade_final_account_observation')
    return old


def _engine_upgrade_wallet(consumer, record, stop):
    p=_isolated_source();binding=record.get('engine_upgrade_f70_v1')
    need(type(binding)is dict and set(binding)=={'stop_sha256','previous_run_id','initial_equity','scope'}
      and binding=={'stop_sha256':p.sha(p.post_bytes(stop)),'previous_run_id':_F70_RUN,
        'initial_equity':stop['initial_equity'],'scope':_F70_SCOPE},'engine_upgrade_initial_wallet_binding')
    old=_engine_upgrade_old(p._json_sql(stop['row']['record']))
    cfg=record['account_gate_scope'];oldcfg=old['account_gate_scope']
    need(_isolated_scope(record)==_F70_SCOPE and cfg['signal_ttl_seconds']==oldcfg['signal_ttl_seconds']==120
      and cfg['legacy_run_ids']==[],'engine_upgrade_same_account_and_TTL_required')
    from executor.freqtrade_consumer import config_for
    raw=p.protected(consumer.directory/record['package_sha256']/'input/config.json',50000)
    conf=p.parse(raw);equity=number(stop['initial_equity']);wallet=float(equity)
    need(Decimal(str(wallet))==equity,'engine_upgrade_wallet_precision_loss')
    expected=config_for({'timeframe':conf['timeframe'],'pairs':record['pairs']})
    expected['dry_run_wallet']=wallet
    need(conf==expected and p.sha(raw)==record['config_sha256'],'engine_upgrade_dry_wallet_reset_or_config')


def _engine_upgrade_reference(consumer, record):
    p=_isolated_source();path=p.CONTROL/_F70_REF3_NAME;pinpath=p.CONTROL/(_F70_REF3_NAME+'.sha256')
    need(os.path.lexists(path)and os.path.lexists(pinpath),'ft10_forward_history_reference_required')
    need(Path(consumer.directory)==p.BASE and Path(consumer.db)==p.BASE/'consumer.sqlite3'
      and os.geteuid()==0,'isolated_fixed_Root_consumer')
    p.root_tree(p.CONTROL);pin=p.protected(pinpath,65,private=True)
    need(re.fullmatch(rb'[0-9a-f]{64}\n',pin),'isolated_reference_pin')
    raw=p.protected(path,200000,private=True);need(p.sha(raw)==pin.decode().strip(),'isolated_reference_bytes')
    ref=p.parse(raw);upgrade=ref.get('engine_upgrade',{})
    stopraw=p.protected(p.CONTROL/_F70_STOP_NAME,200000,private=True)
    stop=p.parse(stopraw);old=_engine_upgrade_stop(consumer,stop)
    need(p.post_bytes(stop)==stopraw,'engine_upgrade_stop_canonical')
    original=p.protected(p.CONTROL/_ISOLATED_NAME,200000,private=True,pin=_F70_REF2_PIN)
    base=_isolated_reference(consumer,old)
    need(base['schema_version']==2 and p.parse(original)==base,'engine_upgrade_original_ref2_required')
    required=set(base)|{'engine_upgrade'}
    need(type(ref)is dict and set(ref)==required and ref['schema_version']==3
      and upgrade=={'reference2':_F70_REF2_PIN,'stop':stop}
      and ref['target_record']==record and record.get('freqtrade_version_required')=='2026.10',
      'engine_upgrade_reference3_contract')
    changed={'schema_version','rows','root_summary','target_record','target_prepared_at','databases','pid_births','engine_upgrade'}
    need(all(ref[k]==v for k,v in base.items()if k not in changed),'engine_upgrade_original_history_changed')
    want=sorted(base['rows']+[stop['row']],key=lambda x:x['digest'])
    need(ref['rows']==want and len(ref['rows'])==11,'engine_upgrade_old_ten_and_F70_required')
    databases=dict(base['databases'])
    databases.update({_F70_RUN+'/'+name:item for name,item in stop['databases'].items()})
    births=dict(base['pid_births']);births.update(_F70_BIRTHS)
    need(ref['databases']==databases and ref['pid_births']==births,'engine_upgrade_complete_history_pins')
    _isolated_target(record,p.SCOPE);_engine_upgrade_wallet(consumer,record,stop)
    return ref
