"""Candidate account gate inside the EXISTING protected consumer.sqlite3.

No service, scheduler, trade API, trading key, new database or implicit install.
Main-owned supervisor supplies independently validated account observations;
the sole native writer must bind reserve -> begin_submit -> original order.
A TEST run wallet is never accepted as a LIVE account source. Until that real
source and every writer are verified, LIVE submissions remain hard disabled.
"""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import stat


class GateError(ValueError): pass


class LiveTargetAccountFeeUnavailable(GateError):
    """The original request can wait for a fresh signed account fee."""


class LiveTargetOpenRiskUnavailable(GateError):
    """The original request can wait for a fresh signed initial risk bracket."""


def need(ok, why):
    if not ok: raise GateError(why)


def number(v):
    need(type(v) is str and 0 < len(v) <= 80, 'decimal_string_required')
    try: d=Decimal(v)
    except InvalidOperation: raise GateError('invalid_decimal') from None
    need(d.is_finite(), 'finite_decimal_required')
    return d


def utc(v):
    need(type(v) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',v), 'UTC_Z_required')
    return datetime.fromisoformat(v[:-1]+'+00:00')


def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encoded(v).encode()).hexdigest()
def stamp(v):return v.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def ident(v):return type(v) is str and bool(re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',v))
def sha(v):return type(v) is str and bool(re.fullmatch(r'[0-9a-f]{64}',v))

from executor.position_policy import (LEGACY_POLICY as POLICY, is_dynamic, validate_policy, liquidation_outside_stop,
                                      drawdown_hit, rescale_for_flow)

# Binance USD-M income types that move capital in or out of the futures wallet
# without trading. The drawdown stop must measure trading loss, so these shift
# the peak and day basis instead of counting as profit or loss (12-09 a
# withdrawal of the owner's own funds latched the 20% stop with zero fills).
EXTERNAL_FLOW_TYPES = frozenset({'TRANSFER', 'INTERNAL_TRANSFER', 'CROSS_COLLATERAL_TRANSFER',
                                 'STRATEGY_UMFUTURES_TRANSFER', 'COIN_SWAP_DEPOSIT', 'COIN_SWAP_WITHDRAW'})
# A balance read within this of a transfer may or may not show it yet.
FLOW_SETTLE_MS = 5_000
FLOW_RECENT_MS = 60_000
# Transfer records can show up after the balance. Each read re-reads this much
# history (deduped by tranId), and a new drawdown trigger only closes new entries
# until the ledger has covered the trigger by this much; then it latches or clears.
FLOW_LATE_MS = 600_000
HELD=('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')
WAIT_REASONS=frozenset(('EXECUTION_SLOT_FULL','UNRECONCILED_OR_UNKNOWN_ORDER',
                        'ACCOUNT_SOURCE_STALE_OR_UNKNOWN','LIVE_TARGET_ADD_UNVERIFIED',
                        'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE','LIVE_TARGET_OPEN_RISK_UNAVAILABLE'))


class AccountGate:
    def __init__(self, existing_db, *, environment, exchange, account_id, policy, clock=None, incident=None,
                 commission_quote_check=None,live_target_order_check=None):
        self.path=Path(existing_db).absolute()
        need(self.path.is_file() and self.path.resolve()==self.path and not self.path.is_symlink(), 'existing_consumer_database_required')
        st=self.path.stat()
        need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and not st.st_mode & 0o022,'protected_consumer_database_required')
        need(environment in ('TEST','LIVE') and ident(exchange) and ident(account_id), 'account_scope_required')
        self.scope=encoded([environment,exchange,account_id]);self.mode=environment;self.incident=incident
        self.commission_quote_check=commission_quote_check
        self.live_target_order_check=live_target_order_check
        dynamic=is_dynamic(policy)
        if dynamic:
            validate_policy(policy)
            caps={'drawdown_fraction':number(policy['drawdown_fraction'])}
        else:
            need(type(policy) is dict and set(policy)==set(POLICY),'complete_finite_policy_required')
            need(policy['schema_version']==POLICY['schema_version'] and policy['risk_day']=='UTC','frozen_risk_day_required')
            caps={k:number(policy[k]) for k in ('capital_usdt','max_total_margin','max_pair_notional','max_order_notional','max_leverage','daily_loss_fraction','drawdown_fraction')}
            need(all(x>0 for x in caps.values()) and caps['capital_usdt']<=number(POLICY['capital_usdt'])
                 and caps['max_total_margin']<=caps['capital_usdt']
                 and caps['max_pair_notional']<=caps['max_order_notional']
                 and caps['max_order_notional']<=min(number(POLICY['max_order_notional']),caps['capital_usdt'])
                 and caps['max_leverage']==number(POLICY['max_leverage'])
                 and caps['daily_loss_fraction']<=number(POLICY['daily_loss_fraction'])
                 and caps['drawdown_fraction']<=number(POLICY['drawdown_fraction']),'legacy_financial_boundary_required')
        need(type(policy['signal_ttl_seconds']) is int and 1<=policy['signal_ttl_seconds']<=120
             and policy['max_pending_intents']==1 and policy['max_execution_concurrency']==1,
             'single_writer_submission_required')
        self.dynamic=dynamic
        self.policy=json.loads(encoded(policy));self.policy_hash=digest(policy);self.caps=caps
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        with self.tx() as c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            need({'runs','order_events'}<=tables,'existing_consumer_schema_required')
            c.execute('CREATE TABLE IF NOT EXISTS account_gate_scope(scope TEXT PRIMARY KEY,policy_hash TEXT NOT NULL,body TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS account_gate_intents(scope TEXT,intent_id TEXT,body TEXT NOT NULL,state TEXT NOT NULL,reason TEXT NOT NULL,order_id TEXT,receipt TEXT,client_order_id TEXT NOT NULL,strategy_id TEXT NOT NULL,signal_id TEXT NOT NULL,PRIMARY KEY(scope,intent_id),UNIQUE(scope,client_order_id),UNIQUE(scope,strategy_id,signal_id))')
            c.execute('CREATE UNIQUE INDEX IF NOT EXISTS account_gate_order_identity ON account_gate_intents(scope,order_id)')
            c.execute('CREATE INDEX IF NOT EXISTS account_gate_held ON account_gate_intents(scope,state)')
            if environment=='LIVE':  # TEST history checkers pin the four original tables
              c.execute('CREATE TABLE IF NOT EXISTS account_gate_flows(scope TEXT,tran_id TEXT,income_type TEXT,time_ms INTEGER NOT NULL,amount TEXT NOT NULL,equity_before TEXT,PRIMARY KEY(scope,tran_id,income_type))')
              if 'equity_before' not in {r[1] for r in c.execute('PRAGMA table_info(account_gate_flows)')}:
                  c.execute('ALTER TABLE account_gate_flows ADD COLUMN equity_before TEXT')
              c.execute('CREATE TABLE IF NOT EXISTS account_gate_flow_cursor(scope TEXT PRIMARY KEY,through_ms INTEGER NOT NULL,peak_ms INTEGER,day_ms INTEGER,unbound_peak TEXT,unbound_ms INTEGER)')
              c.execute('CREATE TABLE IF NOT EXISTS account_gate_crossings(scope TEXT,at_ms INTEGER,equity TEXT NOT NULL,peak TEXT NOT NULL,peak_ms INTEGER NOT NULL,candidates TEXT NOT NULL,explained INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(scope,at_ms))')
              if 'explained' not in {r[1] for r in c.execute('PRAGMA table_info(account_gate_crossings)')}:
                  c.execute('ALTER TABLE account_gate_crossings ADD COLUMN explained INTEGER NOT NULL DEFAULT 0')
              c.execute('CREATE TABLE IF NOT EXISTS account_gate_equity(scope TEXT,at_ms INTEGER,equity TEXT NOT NULL,PRIMARY KEY(scope,at_ms))')
              c.execute('CREATE TABLE IF NOT EXISTS account_gate_peaks(scope TEXT,at_ms INTEGER,value TEXT NOT NULL,PRIMARY KEY(scope,at_ms))')
              # pos_ms: the USDT wallet's own last-change time at that read,
              # when the venue gave it. Transfers dated after it are not in that
              # balance whatever the read time says (Main on 88d4acb5).
              for table in ('account_gate_equity','account_gate_peaks'):
                  if 'pos_ms' not in {r[1] for r in c.execute(f'PRAGMA table_info({table})')}:
                      c.execute(f'ALTER TABLE {table} ADD COLUMN pos_ms INTEGER')
            old=c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(self.scope,)).fetchone()
            need(old is None or old[0]==self.policy_hash,'policy_change_requires_explicit_migration')
            if old is None:
                c.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',(self.scope,self.policy_hash,encoded({'observation':None,'risk_day':None,'day_start_equity':None,'peak_equity':None,'day_halt':False,'drawdown_halt':False})))

    @contextmanager
    def tx(self):
        # mode=rw forbids creating a typo-path database. This is not exposed as
        # a remotely callable transaction or an untrusted worker file mount.
        c=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=5,isolation_level=None)
        try:
            c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()

    def _state(self,c):return json.loads(c.execute('SELECT body FROM account_gate_scope WHERE scope=?',(self.scope,)).fetchone()[0])
    def _save(self,c,state):c.execute('UPDATE account_gate_scope SET body=? WHERE scope=?',(encoded(state),self.scope))
    def _row(self,c,key):
        r=c.execute('SELECT body,state,reason,order_id,receipt FROM account_gate_intents WHERE scope=? AND intent_id=?',(self.scope,key)).fetchone()
        return None if r is None else dict(body=json.loads(r[0]),state=r[1],reason=r[2],order_id=r[3],receipt=None if r[4] is None else json.loads(r[4]))

    def _expire_never_dispatched(self,c):
        # Only RESERVED is proven never submitted. SUBMITTING/UNKNOWN remains
        # held across expiry, restart and new package adoption.
        rows=c.execute("SELECT intent_id,body FROM account_gate_intents WHERE scope=? AND state='RESERVED'",(self.scope,)).fetchall()
        for key,raw in rows:
            if utc(json.loads(raw)['expires_at'])<=self.clock():
                c.execute("UPDATE account_gate_intents SET state='EXPIRED',reason='SIGNAL_EXPIRED' WHERE scope=? AND intent_id=? AND state='RESERVED'",(self.scope,key))

    def initialize_observed_basis(self, observation, basis):
        """Root whole-scope adapter supplies retained ledger/risk evidence once.

        Do not erase a historical loss by starting a new run's 500-USDT wallet.
        Existing scope state is never replaced by this bootstrap operation.
        """
        need(encoded([observation[k] for k in ('environment','exchange','account_id')])==self.scope
             and observation['source_kind']==('SIMULATOR_ALL_RUNS' if self.mode=='TEST' else 'OWNER_ACCOUNT_ALL_WRITERS')
             and 0<=(self.clock()-utc(observation['observed_at'])).total_seconds()<=20,
             'fresh_whole_scope_basis_observation_required')
        required={'source_sha256','risk_day','day_start_equity','peak_equity','day_halt','drawdown_halt'}
        need(type(basis) is dict and set(basis)==required
             and basis['source_sha256']==observation['source_sha256']
             and basis['risk_day']==utc(observation['observed_at']).date().isoformat()
             and type(basis['day_halt']) is bool and type(basis['drawdown_halt']) is bool,
             'whole_scope_risk_basis_required')
        day,peak=number(basis['day_start_equity']),number(basis['peak_equity'])
        need(day>0 and peak>=max(number(observation['equity']),self.caps.get('capital_usdt',number(observation['equity']))),
             'conservative_historical_risk_basis_required')
        with self.tx() as c:
            state=self._state(c)
            if state['observation'] is not None:return False
            state.update(risk_day=basis['risk_day'],day_start_equity=str(day),peak_equity=str(peak),
                day_halt=basis['day_halt'],drawdown_halt=basis['drawdown_halt'])
            self._save(c,state)
            return True

    def observe_account(self, observation, *, flows=None):
        """Protected executor caller only; observation must cover the whole scope.

        flows (LIVE): {'records', 'through_ms'} from the same balance read. They
        are netted in the same transaction as the observation, so a crash never
        leaves a moved cursor or rescaled peak beside the previous balance.

        Deliberately rejects native_run_wallet. A simulator adapter must retain
        all run deltas and pending/unknown orders before calling this method;
        this core must not turn one 500-USDT wallet into a claimed total account.
        """
        req={'environment','exchange','account_id','source_kind','source_sha256','observed_at',
             'equity','position_margin','pair_notionals','unknown_orders','reconciled','execution_version'}
        if self.dynamic:req|={'available_balance','reflected_client_order_ids'}
        need(type(observation) is dict and set(observation)==req,'complete_account_observation_required')
        if self.dynamic:
            need(number(observation['available_balance'])>=0 and type(observation['reflected_client_order_ids']) is list
                 and all(type(x) is str for x in observation['reflected_client_order_ids']),'available_balance_source_required')
        need(encoded([observation[k] for k in ('environment','exchange','account_id')])==self.scope,'account_observation_scope_mismatch')
        need(observation['source_kind']==('SIMULATOR_ALL_RUNS' if self.mode=='TEST' else 'OWNER_ACCOUNT_ALL_WRITERS'), 'whole_account_source_required')
        need(sha(observation['source_sha256']) and ident(observation['execution_version'])
             and type(observation['unknown_orders']) is int and observation['unknown_orders']>=0
             and type(observation['reconciled']) is bool,'account_observation_fields')
        now=self.clock();at=utc(observation['observed_at'])
        need(0<=(now-at).total_seconds()<=20,'fresh_account_observation_required')
        eq=number(observation['equity']);margin=number(observation['position_margin'])
        need(eq>0 and margin>=0 and type(observation['pair_notionals']) is dict,'account_exposure_fields')
        need(all(type(k) is str and re.fullmatch(r'[A-Z0-9]+/USDT:USDT',k) and number(v)>=0 for k,v in observation['pair_notionals'].items()),'pair_exposure_fields')
        with self.tx() as c:
            if flows is not None:
                need(type(flows) is dict and set(flows)>={'records','through_ms'},'external_flow_cursor')
                asset_ms=flows.get('asset_ms')
                need(asset_ms is None or (type(asset_ms) is int and asset_ms>0),'asset_clock')
                self._apply_flows(c,flows['records'],through_ms=flows['through_ms'],equity=observation['equity'])
            else:asset_ms=None
            state=self._state(c);old=state['observation']
            if old:
                need(at>=utc(old['observed_at']),'out_of_order_account_observation')
                if at==utc(old['observed_at']):
                    need(old==observation,'conflicting_account_observation');return dict(state,drawdown_pending=self._blocked(c))
            day=at.date().isoformat()
            at_ms=int(at.timestamp()*1000)
            # Where this balance sits among transfers: its read time, or the
            # wallet's last change if that is earlier. The wallet clock dates
            # the wallet only; with a position open, equity also holds floating
            # PnL that has no clock, so the read time stands.
            flat=margin==0 and all(number(v)==0 for v in observation['pair_notionals'].values())
            pos=None if asset_ms is None or not flat else min(at_ms,asset_ms)
            if self.mode=='LIVE':c.execute('INSERT OR IGNORE INTO account_gate_equity(scope,at_ms,equity,pos_ms) VALUES(?,?,?,?)',(self.scope,at_ms,str(eq),pos))
            if state['risk_day']!=day:
                state.update(risk_day=day,day_start_equity=str(eq),day_halt=False);self._mark(c,'day_ms',at_ms if pos is None else pos)
            prior_peak=number(state['peak_equity']) if state['peak_equity'] is not None else None
            peak=max(eq,prior_peak if prior_peak is not None else (eq if self.mode=='LIVE' else self.caps.get('capital_usdt',eq)))
            if prior_peak is None or peak>prior_peak:self._mark(c,'peak_ms',at_ms if pos is None else pos)
            # Every balance is a peak candidate: a withdrawal recorded late
            # scales the old peak down, and a balance read after it may then
            # be the real peak.
            if self.mode=='LIVE':c.execute('INSERT OR IGNORE INTO account_gate_peaks(scope,at_ms,value,pos_ms) VALUES(?,?,?,?)',(self.scope,at_ms,str(peak if peak>(prior_peak or 0) else eq),pos))
            state['peak_equity']=str(peak)
            start=number(state['day_start_equity'])
            if self.dynamic:
                state['day_halt']=False  # historical day loss remains in ledger, no longer an entry rule
                state['drawdown_halt']=state['drawdown_halt'] or self._drawdown_trigger(c,at,eq,peak)
            else:
                day_base=min(start,self.caps['capital_usdt'])if self.mode=='LIVE'else start
                peak_base=min(peak,self.caps['capital_usdt'])if self.mode=='LIVE'else peak
                state['day_halt']=state['day_halt'] or drawdown_hit(eq,start,self.caps['daily_loss_fraction'],cap=day_base)
                state['drawdown_halt']=state['drawdown_halt'] or self._drawdown_trigger(c,at,eq,peak)
            self._settle_unbound(c,eq)
            state['observation']=json.loads(encoded(observation));self._save(c,state)
            return dict(state,drawdown_pending=self._blocked(c))

    def _pending(self,c):
        if self.mode!='LIVE':return None
        return c.execute('SELECT MIN(at_ms) FROM account_gate_crossings WHERE scope=? AND explained=0',(self.scope,)).fetchone()[0]

    def _unbound(self,c):
        if self.mode!='LIVE':return None
        row=c.execute('SELECT unbound_peak,unbound_ms FROM account_gate_flow_cursor WHERE scope=?',(self.scope,)).fetchone()
        return None if row is None or row[0] is None else (number(row[0]),row[1])

    def _blocked(self,c):
        """New entries stay closed while a crossing is unexplained or unverifiable."""
        return self._pending(c) is not None or self._unbound(c) is not None

    def _settle_unbound(self,c,eq):
        """A transfer batch whose equity-before could not be tied to an observation
        keeps the worst-case peak. Entries stay closed (exits open) until equity
        clears the line against that peak; it never latches by itself."""
        held=self._unbound(c)
        if held is not None and not self._drawdown_hit(eq,held[0]):
            c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=NULL,unbound_ms=NULL WHERE scope=?',(self.scope,))

    def _mark(self,c,column,ms):
        """Remember when a level (peak or day start) was set: flows before it are already in it."""
        if self.mode=='LIVE':
            c.execute(f'UPDATE account_gate_flow_cursor SET {column}=? WHERE scope=?',(ms,self.scope))

    def _drawdown_trigger(self,c,at,eq,peak):
        """Latch only once the transfer ledger has covered the trigger.

        Before the flow cursor exists (TEST, or the first LIVE cycle) this is the
        plain test. Otherwise every crossing closes new entries at once and is
        kept with the peak it was measured against. A rebound never clears one;
        only transfers dated at or before that crossing that explain it do (in
        _apply_flows), so a later transfer can never excuse an earlier loss.
        Once the cursor is FLOW_LATE_MS past the earliest unexplained crossing,
        it latches.
        """
        hit=self._drawdown_hit(eq,peak)
        row=None if self.mode!='LIVE' else c.execute(
            'SELECT through_ms,peak_ms FROM account_gate_flow_cursor WHERE scope=?',(self.scope,)).fetchone()
        if row is None:return hit
        through,peak_ms=row
        if hit:
            # Keep every peak candidate as it stood at the crossing: later
            # transfers rescale the live rows, and must not judge this loss.
            cands=c.execute('SELECT COALESCE(pos_ms,at_ms),value,pos_ms IS NOT NULL FROM account_gate_peaks WHERE scope=? ORDER BY at_ms',(self.scope,)).fetchall()
            c.execute('INSERT OR IGNORE INTO account_gate_crossings(scope,at_ms,equity,peak,peak_ms,candidates) VALUES(?,?,?,?,?,?)',
                      (self.scope,int(at.timestamp()*1000),str(eq),str(peak),peak_ms or 0,json.dumps([list(x) for x in cands])))
        first=self._pending(c)
        if first is not None and through>=first+FLOW_LATE_MS:
            c.execute('DELETE FROM account_gate_crossings WHERE scope=?',(self.scope,))
            return True
        return False

    def _drawdown_hit(self,eq,peak):
        cap=None if self.dynamic or self.mode!='LIVE' else self.caps['capital_usdt']
        return drawdown_hit(eq,peak,self.caps['drawdown_fraction'],cap=cap)

    def _flows(self,c,records,start_ms,end_ms,write=True):
        """USDT external flows with start_ms < time <= end_ms not netted before, oldest first."""
        new_flows=[]
        for r in records:
            need(type(r) is dict and {'tranId','time','incomeType','income','asset'}<=set(r),'external_flow_record')
            if r['incomeType'] not in EXTERNAL_FLOW_TYPES:continue
            t=int(r['time'])
            if not start_ms<t<=end_ms:continue
            if r['asset']!='USDT':continue  # single-asset margin (venue check): not in USDT equity
            amount=number(str(r['income']))
            key=(self.scope,str(r['tranId']),r['incomeType'])
            if write:new=c.execute('INSERT OR IGNORE INTO account_gate_flows(scope,tran_id,income_type,time_ms,amount) VALUES(?,?,?,?,?)',(*key,t,str(amount))).rowcount
            else:new=c.execute('SELECT 1 FROM account_gate_flows WHERE scope=? AND tran_id=? AND income_type=?',key).fetchone() is None
            if new:new_flows.append((t,amount,key[1:]))
        return sorted(new_flows,key=lambda x:x[0])

    @staticmethod
    def _rescaled(levels,befores,flows,since=None,drop=0,known=None):
        """Rescale each level by the flows after it was set (since[i], ms); befores[i] is equity just before flows[i].

        A balance read at or up to FLOW_SETTLE_MS after a transfer may or may
        not show it yet. The first `drop` levels are peak candidates: such a
        reading is dropped (0) rather than counted once or twice, unless its
        position came from the wallet's own clock (known[i]): then it is exact.
        """
        since=since or [0]*len(levels);known=known or [False]*len(levels)
        for (t,amount),before in zip(flows,befores):
            need(before>0 and before+amount>0,'external_flow_equity')
            levels=[Decimal(0) if i<drop and not k and 0<=m-t<=FLOW_SETTLE_MS else rescale_for_flow(x,before,amount) if t>m else x
                    for i,(x,m,k) in enumerate(zip(levels,since,known))]
        return levels

    def _unnet(self,c,new,state,day_ms):
        """Take back netted transfers whose equity-before missed a new, earlier one.

        A transfer recorded late and dated before one already netted, with no
        balance read between them, belongs in that one's equity-before. Undo the
        later one on every level it scaled so it is netted again with the new
        one, in time order; the result then does not depend on arrival order.
        """
        def read_between(t,g):
            return c.execute('SELECT 1 FROM account_gate_equity WHERE scope=? AND COALESCE(pos_ms,at_ms)>=? AND COALESCE(pos_ms,at_ms)<? LIMIT 1',(self.scope,t,g)).fetchone() is not None
        redo=[]
        for tran,kind,g,amount,before in c.execute(
                'SELECT tran_id,income_type,time_ms,amount,equity_before FROM account_gate_flows WHERE scope=? AND equity_before IS NOT NULL AND time_ms>?',
                (self.scope,min(t for t,_,_ in new))).fetchall():
            if all(t>=g or read_between(t,g) for t,_,_ in new):continue
            a,b=number(amount),number(before)
            undo=lambda v,m:v*b/(b+a) if m<g else v
            for key,m,v in c.execute('SELECT at_ms,COALESCE(pos_ms,at_ms),value FROM account_gate_peaks WHERE scope=?',(self.scope,)).fetchall():
                c.execute('UPDATE account_gate_peaks SET value=? WHERE scope=? AND at_ms=?',(str(undo(number(v),m)),self.scope,key))
            if state['day_start_equity'] is not None:
                state['day_start_equity']=str(undo(number(state['day_start_equity']),day_ms or 0))
            c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=CASE WHEN unbound_ms<? THEN ? ELSE unbound_peak END WHERE scope=?',
                      (g,None if self._unbound(c) is None else str(undo(*self._unbound(c))),self.scope))
            for at_ms,peak_c,peak_ms_c,cands_c in c.execute(
                    'SELECT at_ms,peak,peak_ms,candidates FROM account_gate_crossings WHERE scope=? AND at_ms>=?',(self.scope,g)).fetchall():
                c.execute('UPDATE account_gate_crossings SET peak=?,candidates=? WHERE scope=? AND at_ms=?',
                          (str(undo(number(peak_c),peak_ms_c)),json.dumps([[x[0],str(undo(number(x[1]),x[0])),*x[2:]] for x in json.loads(cands_c)]),self.scope,at_ms))
            c.execute('UPDATE account_gate_flows SET equity_before=NULL WHERE scope=? AND tran_id=? AND income_type=?',(self.scope,tran,kind))
            redo.append((g,a,(tran,kind)))
        return redo

    def _anchor(self,c,t):
        """The last balance that does not hold the transfer at t (ms): (position, equity, read time).

        Placed by the wallet's clock where known, else by read time. With no
        clock nothing bounds how soon a read shows a transfer, so a read after
        earlier transfers may not hold the latest of them yet. If it could stand
        either way, it cannot anchor: the one before it does, with those
        transfers between (which leaves the batch unbound). Transfers older than
        FLOW_LATE_MS are taken as shown, as the ledger already takes the venue
        to have settled by then (a crossing latches at that age).
        """
        lim=t
        while True:
            seen=c.execute('SELECT COALESCE(pos_ms,at_ms) AS p,equity,at_ms,pos_ms IS NULL FROM account_gate_equity WHERE scope=? AND p<? ORDER BY p DESC,at_ms DESC LIMIT 1',
                           (self.scope,lim)).fetchone()
            if seen is None or not seen[3]:return None if seen is None else seen[:3]
            amb=[number(a) for (a,) in c.execute('SELECT amount FROM account_gate_flows WHERE scope=? AND time_ms<? AND time_ms BETWEEN ? AND ? ORDER BY time_ms',
                                                 (self.scope,t,seen[2]-FLOW_LATE_MS,seen[2])).fetchall()]
            # Not holding the last k of them, the balance would be the equity
            # before those k; the reading is possible if every step stays positive.
            def possible(k):
                level=number(seen[1])
                for a in amb[len(amb)-k:]:
                    level+=a
                    if level<=0:return False
                return True
            if not any(possible(k) for k in range(1,len(amb)+1)):return seen[:3]
            lim=seen[0]

    @staticmethod
    def _chain(start,flows):
        out=[]
        for _,amount in flows:out.append(start);start+=amount
        return out

    def flow_cursor(self):
        """Exchange time (ms) through which external flows are already netted, or None."""
        need(self.mode=='LIVE','external_flow_cursor')
        with self.tx() as c:
            row=c.execute('SELECT through_ms FROM account_gate_flow_cursor WHERE scope=?',(self.scope,)).fetchone()
            return None if row is None else row[0]

    def flow_seed_ms(self):
        """Before the first cursor: time (ms) of the last persisted balance, or None.

        The first income read must reach back past it, so a transfer made while
        the process was stopped scales the carried peak.
        """
        need(self.mode=='LIVE','external_flow_cursor')
        with self.tx() as c:
            prior=self._state(c)['observation']
            return None if prior is None else int(utc(prior['observed_at']).timestamp()*1000)

    def apply_external_flows(self, records, *, through_ms, equity):
        """Rescale peak and day basis for deposits/withdrawals up to through_ms (unit NAV).

        The caller reads income after the balance and passes only flows the
        balance already reflects. The first call only starts the cursor; flows
        before it are already in the balance it starts from. The latch is
        never cleared here: a real trading loss still stops at the same line.
        """
        with self.tx() as c:
            return self._apply_flows(c,records,through_ms=through_ms,equity=equity)

    def _apply_flows(self, c, records, *, through_ms, equity):
        need(self.mode=='LIVE' and type(through_ms) is int and through_ms>0,'external_flow_cursor')
        equity=number(equity)
        row=c.execute('SELECT through_ms FROM account_gate_flow_cursor WHERE scope=?',(self.scope,)).fetchone()
        if row is None:
            # Seed what the first balance already reflects so the overlap
            # re-read never counts it again, and carry the persisted peak and
            # last balance in, so a transfer recorded later still scales them.
            # Flows after the last persisted balance are not in it: leave them
            # to the normal path below, which scales the carried peak.
            prior=self._state(c)['observation']
            if prior is None:
                self._flows(c,records,0,through_ms)
                c.execute('INSERT INTO account_gate_flow_cursor(scope,through_ms) VALUES(?,?)',(self.scope,through_ms));return Decimal(0)
            state=self._state(c);prior_ms=int(utc(prior['observed_at']).timestamp()*1000)
            seed=min(prior_ms,through_ms)
            self._flows(c,records,0,seed)
            c.execute('INSERT INTO account_gate_flow_cursor(scope,through_ms) VALUES(?,?)',(self.scope,seed))
            c.execute('INSERT OR IGNORE INTO account_gate_equity(scope,at_ms,equity) VALUES(?,?,?)',(self.scope,prior_ms,str(number(prior['equity']))))
            if state['peak_equity'] is not None:
                c.execute('INSERT OR IGNORE INTO account_gate_peaks(scope,at_ms,value) VALUES(?,?,?)',(self.scope,prior_ms,state['peak_equity']))
                self._mark(c,'peak_ms',prior_ms)
            row=(seed,)
        need(through_ms>=row[0],'external_flow_cursor_backwards')
        rows=self._flows(c,records,row[0]-FLOW_LATE_MS,through_ms)
        net=sum((a for _,a,_ in rows),Decimal(0))
        state=self._state(c)
        if rows and state['peak_equity'] is not None:
            marks=c.execute('SELECT peak_ms,day_ms FROM account_gate_flow_cursor WHERE scope=?',
                            (self.scope,)).fetchone()
            rows=sorted(rows+self._unnet(c,rows,state,marks[1]),key=lambda x:x[0])
            flows=[(t,a) for t,a,_ in rows]
            # Every recent peak is a candidate: a late deposit dated before a
            # newer peak still scales the peak before it, which can be higher.
            peaks=c.execute('SELECT at_ms,value,COALESCE(pos_ms,at_ms),pos_ms IS NOT NULL FROM account_gate_peaks WHERE scope=? ORDER BY at_ms',(self.scope,)).fetchall() \
                or [(marks[0] or 0,state['peak_equity'],marks[0] or 0,False)]
            levels=[number(v) for _,v,_,_ in peaks];since=[m for _,_,m,_ in peaks];known=[bool(k) for *_,k in peaks];n=len(peaks)
            if state['day_start_equity'] is not None:levels.append(number(state['day_start_equity']));since.append(marks[1] or 0);known.append(True)
            # Equity just before each transfer is not reported. Take the last
            # observation before it plus the other transfers in between. The
            # estimate is bound to the transfer only when that observation is
            # within one trading cycle and no other transfer lies between;
            # otherwise trading may have moved equity in between and the
            # batch is unbound (see below).
            prior=state['observation']
            if prior is None:start=equity-net
            else:
                # A late record dated before the last observation is already
                # in that equity: start the walk before it.
                prior_ms=int(utc(prior['observed_at']).timestamp()*1000)
                pos=c.execute('SELECT pos_ms FROM account_gate_equity WHERE scope=? AND at_ms=?',(self.scope,prior_ms)).fetchone()
                prior_ms=prior_ms if pos is None or pos[0] is None else pos[0]
                start=number(prior['equity'])-sum((a for t,a in flows if t<=prior_ms),Decimal(0))
            chain=self._chain(start,flows);befores=[];bound=[]
            for i,((t,_),fallback) in enumerate(zip(flows,chain)):
                # The anchor is the last balance that does not hold this
                # transfer: by the wallet's clock where known, else read time.
                seen=self._anchor(c,t)
                if seen is None:befores.append(fallback);bound.append(False);continue
                gap=c.execute('SELECT time_ms,amount FROM account_gate_flows WHERE scope=? AND time_ms>? AND time_ms<?',
                              (self.scope,seen[0],t)).fetchall()
                between=[number(a) for _,a in gap]
                # Transfers at the same millisecond are one instant: each one's
                # equity-before includes those ordered ahead of it (ones netted
                # in an earlier cycle first, then this batch in order).
                same=sum((number(a) for (a,) in c.execute('SELECT amount FROM account_gate_flows WHERE scope=? AND time_ms=?',
                                                          (self.scope,t)).fetchall()),Decimal(0))
                batch=[x for u,x in flows if u==t]
                ahead=same-sum(batch,Decimal(0))+sum((x for u,x in flows[:i] if u==t),Decimal(0))
                befores.append(number(seen[1])+sum(between,Decimal(0))+ahead)
                # Transfers the anchor's wallet clock shows it does not hold
                # yet are exact, not trading; only ones after its read time
                # leave trading unknown in between.
                bound.append(not [u for u,_ in gap if u>seen[2]] and abs(t-seen[2])<=FLOW_RECENT_MS)
            for (_,_,key),before in zip(rows,befores):
                c.execute('UPDATE account_gate_flows SET equity_before=? WHERE scope=? AND tran_id=? AND income_type=?',(str(before),self.scope,*key))
            def walk(lv,k,sn,drop,kn=None):
                return self._rescaled(lv,befores[:k],flows[:k],sn,drop,kn)
            held=self._unbound(c)
            if held is not None:levels.append(held[0]);since.append(held[1]);known.append(True)
            new=walk(levels,len(flows),since,n,known)
            if held is not None:held=new.pop()
            if not all(bound):
                # Unbound: trading between the anchor and a transfer is
                # unknown. Crossings are still judged on the best estimate
                # and latch as usual. Beside it keep the largest peak any
                # placement of the batch's trading result could give (all of
                # it before each transfer in turn, from the current balance
                # backwards); entries stay closed until equity clears it.
                # With no trading every placement gives the same peak.
                back=self._chain(equity-sum((a for _,a in flows),Decimal(0)),flows);worst=max(new[:n])
                options=[befores[:k]+back[k:] for k in range(len(flows))]
                for b in options:
                    if all(x>0 and x+a>0 for x,(_,a) in zip(b,flows)):
                        worst=max(worst,*self._rescaled(levels[:n],b,flows,since[:n],n,known[:n]))
                held=max(worst,held) if held is not None else worst
            if held is not None:
                c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=?,unbound_ms=? WHERE scope=?',
                          (str(held),flows[-1][0],self.scope))
            # Each crossing is explained only if transfers dated at or before it
            # explain it against the peak it was measured with. An explained one
            # is kept until no late record can still arrive (see the pruning
            # below): a later-recorded earlier transfer re-nets these, and the
            # crossing is judged again.
            for at_ms,eq_c,peak_c,peak_ms_c,cands_c in c.execute(
                    'SELECT at_ms,equity,peak,peak_ms,candidates FROM account_gate_crossings WHERE scope=?',(self.scope,)).fetchall():
                early=[(t,a) for t,a in flows if t<=at_ms]
                if not early:continue
                then=[[peak_ms_c,peak_c]]+json.loads(cands_c)
                # The peak itself is known exactly if a clocked candidate sits at its position.
                kn=[any(len(x)>2 and x[2] and x[0]==peak_ms_c for x in then[1:])]+[len(x)>2 and bool(x[2]) for x in then[1:]]
                now_c=walk([number(x[1]) for x in then],len(early),[x[0] for x in then],len(then),kn)
                c.execute('UPDATE account_gate_crossings SET peak=?,candidates=?,explained=? WHERE scope=? AND at_ms=?',
                          (str(now_c[0]),json.dumps([[x[0],str(v),*x[2:]] for x,v in zip(then[1:],now_c[1:])]),
                           0 if self._drawdown_hit(number(eq_c),max(now_c)) else 1,self.scope,at_ms))
            for (m,*_),v in zip(peaks,new[:n]):
                c.execute('UPDATE account_gate_peaks SET value=? WHERE scope=? AND at_ms=?',(str(v),self.scope,m))
            state['peak_equity']=str(max(new[:n]))
            if len(new)>n:state['day_start_equity']=str(new[n])
            self._save(c,state)
        c.execute('UPDATE account_gate_flow_cursor SET through_ms=? WHERE scope=?',(through_ms,self.scope))
        # Flows older than the next overlap window are never read again. Every
        # later flow scales all peaks before the window by the same factor, so
        # only the largest can still matter; of the balances only the latest.
        cut=through_ms-FLOW_LATE_MS
        c.execute('DELETE FROM account_gate_crossings WHERE scope=? AND explained=1 AND at_ms<=?',(self.scope,cut))
        old=c.execute('SELECT at_ms,value FROM account_gate_peaks WHERE scope=? AND at_ms<?',(self.scope,cut)).fetchall()
        if len(old)>1:
            keep=max(old,key=lambda r:number(r[1]))[0]
            c.execute('DELETE FROM account_gate_peaks WHERE scope=? AND at_ms<? AND at_ms<>?',(self.scope,cut,keep))
        c.execute('DELETE FROM account_gate_equity WHERE scope=? AND at_ms<(SELECT MAX(at_ms) FROM account_gate_equity WHERE scope=? AND at_ms<?)',
                  (self.scope,self.scope,cut))
        return net

    def reserve_intent(self, intent):
        req={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256','execution_version','strategy_id','pair','notional','leverage'}
        need(type(intent) is dict and req<=set(intent)<=req|{'fee_rate','order_plan','position_plan','commission_quote','entry_source'},'complete_intent_required')
        if 'entry_source' in intent:need(self.mode=='TEST' and self.incident is None,'TEST_entry_source_only')
        need(0<=number(intent.get('fee_rate','0'))<=1,'entry_fee_rate_required')
        plan=intent.get('order_plan')
        if plan is not None:
            need(type(plan) is dict and set(plan)=={'amount','price','notional','fee_rate','ordertype'}
                 and plan['ordertype'] in ('limit','market')
                 and all(type(plan[k]) is str for k in ('amount','price','notional','fee_rate'))
                 and number(plan['amount'])>0 and number(plan['price'])>0
                 and number(plan['amount'])*number(plan['price'])==number(plan['notional'])==number(intent['notional'])
                 and (self.dynamic or number(plan['notional'])<=self.caps['max_order_notional']) and number(plan['fee_rate'])==number(intent.get('fee_rate','0')),
                 'frozen_order_plan_required')
        need(all(ident(intent[k]) for k in ('intent_id','signal_id','run_id','execution_version','strategy_id'))
             and type(intent['client_order_id']) is str and re.fullmatch(r'qf-[A-Za-z0-9_-]{1,30}',intent['client_order_id'])
             and sha(intent['package_sha256']) and re.fullmatch(r'[A-Z0-9]+/USDT:USDT',intent['pair']), 'intent_identity_required')
        amount,leverage=number(intent['notional']),number(intent['leverage']);utc(intent['signal_at'])
        body={**intent,'expires_at':stamp(utc(intent['signal_at'])+timedelta(seconds=self.policy['signal_ttl_seconds'])),
              'policy_sha256':self.policy_hash,'scope':self.scope}
        with self.tx() as c:
            return self._reserve_intent_in(c,intent)

    def _reserve_intent_in(self,c,intent):
        req={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256','execution_version','strategy_id','pair','notional','leverage'}
        need(type(intent) is dict and req<=set(intent)<=req|{'fee_rate','order_plan','position_plan','commission_quote','entry_source'},'complete_intent_required')
        if 'entry_source' in intent:need(self.mode=='TEST' and self.incident is None,'TEST_entry_source_only')
        need(0<=number(intent.get('fee_rate','0'))<=1,'entry_fee_rate_required')
        plan=intent.get('order_plan')
        if plan is not None:
            need(type(plan) is dict and set(plan)=={'amount','price','notional','fee_rate','ordertype'}
                 and plan['ordertype'] in ('limit','market')
                 and all(type(plan[k]) is str for k in ('amount','price','notional','fee_rate'))
                 and number(plan['amount'])>0 and number(plan['price'])>0
                 and number(plan['amount'])*number(plan['price'])==number(plan['notional'])==number(intent['notional'])
                 and (self.dynamic or number(plan['notional'])<=self.caps['max_order_notional']) and number(plan['fee_rate'])==number(intent.get('fee_rate','0')),
                 'frozen_order_plan_required')
        need(all(ident(intent[k]) for k in ('intent_id','signal_id','run_id','execution_version','strategy_id'))
             and type(intent['client_order_id']) is str and re.fullmatch(r'qf-[A-Za-z0-9_-]{1,30}',intent['client_order_id'])
             and sha(intent['package_sha256']) and re.fullmatch(r'[A-Z0-9]+/USDT:USDT',intent['pair']), 'intent_identity_required')
        amount,leverage=number(intent['notional']),number(intent['leverage']);utc(intent['signal_at'])
        body={**intent,'expires_at':stamp(utc(intent['signal_at'])+timedelta(seconds=self.policy['signal_ttl_seconds'])),
              'policy_sha256':self.policy_hash,'scope':self.scope}
        self._expire_never_dispatched(c)
        old=self._row(c,intent['intent_id'])
        if old:
            need(old['body']==body,'intent_id_binding_conflict');return old
        # Same signal or client ID must never get a second order identity.
        duplicate=c.execute('SELECT 1 FROM account_gate_intents WHERE scope=? AND (client_order_id=? OR (strategy_id=? AND signal_id=?)) LIMIT 1',
            (self.scope,intent['client_order_id'],intent['strategy_id'],intent['signal_id'])).fetchone()
        need(duplicate is None,'signal_or_client_id_already_attempted')
        reason=self._entry_reason(c,body,amount,leverage)
        if reason in WAIT_REASONS and self.incident is None:
            return dict(body=body,state='WAIT',reason=reason,order_id=None,receipt=None)
        c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,NULL,NULL,?,?,?)',
                  (self.scope,intent['intent_id'],encoded(body),'REJECTED' if reason else 'RESERVED',reason or 'PASS',intent['client_order_id'],intent['strategy_id'],intent['signal_id']))
        return self._row(c,intent['intent_id'])

    def selected_test_entry_record(self,c,choice,now):
        if self.mode!='TEST' or self.incident is not None or not isinstance(choice,dict):return None
        try:
            row=c.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(choice['package_sha256'],)).fetchone()
            if not row or row[:2]!=(choice['run_id'],'PREPARED'):return None
            record=json.loads(row[2])
            if (record['mode']=='DRYRUN' and record['run_id']==choice['run_id']
                    and record['package_sha256']==choice['package_sha256']
                    and digest(record)==choice['prepared_sha256'] and record['expires_at']==choice['expires_at']
                    and now<utc(record['expires_at'])):
                return record
        except (ValueError, KeyError, TypeError):
            pass
        return None

    def _live_target_add_reason(self,c,record,body,obs,held,target,notional,leverage,now):
        """A trusted Root proof may classify completed legs as held exposure."""
        try:
            plan=body['position_plan'];trade=target['target_trade']
            quantity,rate,holding=(number(target[k]) for k in ('amount','rate','position_quantity'))
            desired=number(target['target_quantity']);short=holding<0
            direction=-1 if short else 1
            order_type=target['order_type'];limit=target['limit_price']
            from executor.execution_environment import order_id_valid

            if (not self.dynamic or record['account_gate_scope'].get('entry_mode')!='STRATEGY'
                    or target['run_id']!=body['run_id'] or target['writer_package_sha256']!=body['package_sha256']
                    or target['pair']!=body['pair'] or target['client_order_id']!=body['client_order_id']
                    or target['signal_at']!=body['signal_at'] or not sha(target['revision_sha256'])
                    or not sha(target['decision_sha256']) or utc(target['valid_until'])<=now
                    or type(target['trade_id']) is not int or target['trade_id']<=0
                    or type(trade['id']) is not int or trade['id']!=target['trade_id']
                    or trade['pair']!=body['pair'] or trade['strategy']!=body['strategy_id']
                    or trade['exchange']!=obs['exchange'] or trade['is_short'] is not short
                    or not order_id_valid(trade['entry_order_id'],'LIVE')
                    or number(trade['leverage'])!=leverage or number(target['leverage'])!=leverage
                    or target['side']!=('sell' if short else 'buy') or plan['side']!=('short' if short else 'long')
                    or target['reduce_only'] is not False or holding==0 or number(target['in_flight_quantity'])!=0
                    or not 0<quantity<=(desired-holding)*direction or rate<=0 or quantity*rate!=notional
                    or number(plan['price'])!=rate or order_type not in ('market','limit')
                    or (limit is not None if order_type=='market' else number(limit)!=rate)):
                return 'LIVE_TARGET_ADD_INVALID'
            order=body.get('order_plan')
            if order is not None and (number(order['amount'])!=quantity or number(order['price'])!=rate
                                      or order['ordertype']!=order_type):
                return 'LIVE_TARGET_ADD_INVALID'
        except (KeyError,TypeError,ValueError,ArithmeticError):
            return 'LIVE_TARGET_ADD_INVALID'
        if number(obs['pair_notionals'].get(body['pair'],'0'))<=0 or self.live_target_order_check is None:
            return 'LIVE_TARGET_ADD_UNVERIFIED'
        try:
            proof=self.live_target_order_check(c,record,body,obs,now)
            if (type(proof) is not dict or proof.get('target_order')!=target
                    or proof.get('source_sha256')!=obs['source_sha256']
                    or number(proof['held_quantity'])!=holding or number(proof['held_leverage'])!=leverage
                    or proof.get('combined_risk_pass') is not True):
                return 'LIVE_TARGET_ADD_UNVERIFIED'
            approved=proof['position_intent_ids']
            existing={item['intent_id'] for item,_,_,_ in held}
            if type(approved) is not list or not all(ident(k) for k in approved) or set(approved)!=existing or len(approved)!=len(existing):
                return 'LIVE_TARGET_ADD_UNVERIFIED'
            birth=body['pair'].split('/')[0]+'USDT:'+trade['entry_order_id']
            original_count=0
            for item,status,receipt,order_id in held:
                if (status!='ORDER_KNOWN' or not order_id or not receipt
                        or receipt.get('source')!='ORIGINAL_ENTRY_EXPOSURE' or receipt.get('source_sha256')!=obs['source_sha256']
                        or receipt.get('observed_at')!=obs['observed_at'] or receipt.get('order_id')!=order_id
                        or receipt.get('intent_id')!=item['intent_id'] or receipt.get('pair')!=body['pair']
                        or number(receipt['unfilled_notional'])!=0
                        or any(item.get(key)!=body[key] for key in ('run_id','package_sha256','strategy_id'))):
                    return 'LIVE_TARGET_ADD_UNVERIFIED'
                prior=(item.get('position_plan') or {}).get('live_target_order') or {}
                if order_id==birth and prior.get('action')=='OPEN' and prior.get('trade_id') is None:
                    original_count+=1
                elif prior.get('action')!='ADD' or prior.get('trade_id')!=trade['id'] or prior.get('target_trade')!=trade:
                    return 'LIVE_TARGET_ADD_UNVERIFIED'
            if original_count!=1:
                return 'LIVE_TARGET_ADD_UNVERIFIED'
        except LiveTargetAccountFeeUnavailable:
            return 'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE'
        except (OSError,KeyError,TypeError,ValueError,ArithmeticError,sqlite3.Error):
            return 'LIVE_TARGET_ADD_UNVERIFIED'
        now=self.clock()
        if now>=utc(body['expires_at']):return 'SIGNAL_EXPIRED'
        if now>=utc(target['valid_until']) or not 0<=(now-utc(obs['observed_at'])).total_seconds()<=20:
            return 'LIVE_TARGET_ADD_UNVERIFIED'
        return None

    def _entry_reason(self,c,body,notional,leverage,*,executing=False,checkpoint=None):
        now=self.clock();state=self._state(c);obs=state['observation']
        if self.mode=='LIVE' and state.get('live_enabled')is not True:return 'LIVE_DISABLED'
        if self.incident is not None:return self.incident.entry_reason(self,c,body,notional,leverage,executing,checkpoint or 'reserve')
        current=c.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(body['package_sha256'],)).fetchone()
        if not current or current[0]!=body['run_id'] or current[1]!='RUNNING':return 'RUN_NOT_CURRENT_AUTHORITATIVE'
        r=json.loads(current[2])
        if (r.get('run_id')!=body['run_id'] or r.get('package_sha256')!=body['package_sha256']
                or r.get('strategy_class')!=body['strategy_id'] or r.get('mode')!=('LIVE'if self.mode=='LIVE'else'DRYRUN')
                or body['pair'] not in r.get('pairs',[])):return 'RUN_BINDING_OR_EXPIRY_CHANGED'
        plan=body.get('position_plan')
        target=plan.get('live_target_order') if isinstance(plan,dict) else None
        protected_net = (self.mode == 'LIVE' and isinstance(target,dict)
                         and target.get('action') in ('OPEN','ADD') and self.live_target_order_check is not None)
        choice=state.get('entry_source')
        use_choice=choice and choice['writer_run_id']==body['run_id']
        if 'entry_source' in body or use_choice:
            if (self.mode!='TEST' or not use_choice or body.get('entry_source')!=choice
                    or utc(body['signal_at'])<utc(choice['selected_at'])):
                return 'ENTRY_SOURCE_NOT_SELECTED'
            if self.selected_test_entry_record(c,choice,now) is None:
                return 'ENTRY_SOURCE_CHANGED_OR_EXPIRED'
            if utc(r['expires_at'])<=now:
                if choice.get('entry_authority_version')!=1:return 'RUN_BINDING_OR_EXPIRY_CHANGED'
                if not obs or number(obs['position_margin'])<=0:return 'HELD_TEST_POSITION_NOT_OBSERVED'
        elif utc(r['expires_at'])<=now and not protected_net:
            return 'RUN_BINDING_OR_EXPIRY_CHANGED'
        if r.get('execution_commission_read') is not None or 'commission_quote' in body:
            if self.commission_quote_check is None:return 'COMMISSION_QUOTE_READER_NOT_INSTALLED'
            try:
                self.commission_quote_check(c,r,body,now)
                now=self.clock()
                from executor.current_commission import check_quote
                check_quote(r,body.get('commission_quote'),body['pair'],body['signal_at'],
                    now=now,fee_rate=body.get('fee_rate'))
            except (OSError,ValueError,KeyError,TypeError,ArithmeticError,sqlite3.Error):return 'COMMISSION_QUOTE_INVALID'
        if self.dynamic:
            plan=body.get('position_plan',{})
            scope=r.get('account_gate_scope',{})
            if not isinstance(plan,dict) or not isinstance(scope,dict):return 'POSITION_PLAN_INVALID'
            try:
                sizing=scope.get('entry_sizing')
                if (plan.get('entry_sizing')!=sizing
                        or (sizing is not None and number(plan['original_allocation_notional'])<=0)
                        or notional<=0 or leverage<1 or number(plan['leverage'])!=leverage
                        or number(plan['notional'])!=notional or plan['policy']!=self.policy
                        or number(plan['margin'])!=notional/leverage
                        or not liquidation_outside_stop(price=plan['price'],stop=plan['stop_price'],
                            liquidation=plan['liquidation_price'],side=plan['side'])):
                    return 'POSITION_PLAN_INVALID'
            except (KeyError,ValueError,TypeError):return 'POSITION_PLAN_INVALID'
        elif not 0<notional<=self.caps['max_order_notional'] or leverage!=self.caps['max_leverage']:return 'ORDER_LIMIT'
        if utc(body['signal_at'])>now:return 'SIGNAL_FUTURE'
        if utc(body['expires_at'])<=now:return 'SIGNAL_EXPIRED'
        if not obs or not 0<=(now-utc(obs['observed_at'])).total_seconds()<=20:return 'ACCOUNT_SOURCE_STALE_OR_UNKNOWN'
        if obs['execution_version']!=body['execution_version']:return 'EXECUTION_VERSION_CHANGED'
        if not obs['reconciled'] or obs['unknown_orders']>0:return 'UNRECONCILED_OR_UNKNOWN_ORDER'
        if not self.dynamic and state['day_halt']:return 'DAILY_LOSS_HALT'
        if state['drawdown_halt']:return 'DRAWDOWN_HALT'
        held=[]
        for raw,status,receipt,order_id in c.execute("SELECT body,state,receipt,order_id FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.scope,)):
            item=json.loads(raw)
            if item['intent_id']==body['intent_id']:continue
            held.append((item,status,None if receipt is None else json.loads(receipt),order_id))
        # The single slot belongs to submission, not to an accepted position.
        if sum(status!='ORDER_KNOWN' for _,status,_,_ in held)>=self.policy['max_pending_intents']:
            return 'EXECUTION_SLOT_FULL'
        same_pair=[row for row in held if row[0]['pair']==body['pair']]
        if self.mode=='LIVE' and isinstance(target,dict) and target.get('action')=='ADD':
            reason=self._live_target_add_reason(c,r,body,obs,same_pair,target,notional,leverage,now)
            if reason:return reason
        elif number(obs['pair_notionals'].get(body['pair'],'0'))>0 or same_pair:
            return 'SAME_PAIR_ALREADY_OWNED'
        elif target is not None:
            if self.mode!='LIVE' or not isinstance(target,dict) or target.get('action')!='OPEN' or self.live_target_order_check is None:
                return 'LIVE_TARGET_OPEN_UNVERIFIED'
            try:
                proof=self.live_target_order_check(c,r,body,obs,now)
                if proof.get('target_order')!=target or proof.get('source_sha256')!=obs['source_sha256']:
                    return 'LIVE_TARGET_OPEN_UNVERIFIED'
            except LiveTargetAccountFeeUnavailable:
                return 'LIVE_TARGET_ACCOUNT_FEE_UNAVAILABLE'
            except LiveTargetOpenRiskUnavailable:
                return 'LIVE_TARGET_OPEN_RISK_UNAVAILABLE'
            except (OSError,KeyError,TypeError,ValueError,ArithmeticError,sqlite3.Error):
                return 'LIVE_TARGET_OPEN_UNVERIFIED'
        reserved=Decimal(0)
        for item,status,receipt,_ in held:
            remaining=number(item['notional'])
            if self.dynamic and item['client_order_id'] in obs['reflected_client_order_ids']:
                continue  # venue available already excludes its fill AND resting-order margin
            if (status=='ORDER_KNOWN' and receipt and receipt.get('source')=='ORIGINAL_ENTRY_EXPOSURE'
                    and receipt.get('source_sha256')==obs['source_sha256']):
                remaining=number(receipt['unfilled_notional'])
            reserved+=remaining/number(item['leverage'])+remaining*number(item.get('fee_rate','0'))
        required=reserved+notional/leverage+notional*number(body.get('fee_rate','0'))
        if self.dynamic:
            if required>min(number(obs['equity']),number(obs['available_balance'])):return 'INSUFFICIENT_AVAILABLE_BALANCE'
        elif number(obs['position_margin'])+required>min(self.caps['max_total_margin'],number(obs['equity'])):return 'ACCOUNT_OR_PAIR_CAP'
        return None

    def unreflected_reservations(self):
        """Available balance already excludes acknowledged venue margin/fees."""
        with self.tx() as c:
            obs=self._state(c)['observation'] or {}
            reflected=set(obs.get('reflected_client_order_ids',[]))
            total=Decimal(0)
            for raw, in c.execute("SELECT body FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.scope,)):
                body=json.loads(raw)
                if body['client_order_id'] not in reflected:
                    total+=number(body['notional'])/number(body['leverage'])+number(body['notional'])*number(body.get('fee_rate','0'))
            return total

    def begin_submit(self, intent_id):
        """Durable transition before the sole original writer's order call.

        Caller may submit ONLY when submit_once is true. Crash before/after the
        call remains SUBMITTING; repeated calls query the same clientOrderId.
        """
        with self.tx() as c:
            return self._begin_submit_in(c,intent_id)

    def _begin_submit_in(self,c,intent_id):
        row=self._row(c,intent_id);need(row is not None,'intent_not_reserved')
        if row['state']!='RESERVED':return {**row,'submit_once':False}
        reason=self._entry_reason(c,row['body'],number(row['body']['notional']),number(row['body']['leverage']),executing=True,checkpoint='begin_submit')
        if reason in WAIT_REASONS and self.incident is None:
            c.execute("UPDATE account_gate_intents SET reason=? WHERE scope=? AND intent_id=?",
                      (reason,self.scope,intent_id))
            return {**self._row(c,intent_id),'submit_once':False}
        c.execute('UPDATE account_gate_intents SET state=?,reason=? WHERE scope=? AND intent_id=?',
                  ('EXPIRED' if reason=='SIGNAL_EXPIRED' else 'REJECTED' if reason else 'SUBMITTING',reason or 'AWAITING_ORIGINAL_ORDER_RECEIPT',self.scope,intent_id))
        return {**self._row(c,intent_id),'submit_once':reason is None}

    def revalidate_unconsumed_permit(self,intent_id):
        """Recheck a still-held pre-dispatch grant; never creates another send.

        Root must separately prove original worker REQUESTED + no native
        dispatch. This does not refund, re-arm, or alter an UNKNOWN intent.
        """
        with self.tx() as c:
            return self._revalidate_unconsumed_permit_in(c,intent_id)

    def _revalidate_unconsumed_permit_in(self,c,intent_id):
        row=self._row(c,intent_id)
        need(row and row['state']=='SUBMITTING' and row['order_id'] is None,
             'unconsumed_original_permit_only')
        reason=self._entry_reason(c,row['body'],number(row['body']['notional']),number(row['body']['leverage']),executing=True,checkpoint='revalidate')
        return {'allowed':reason is None,'reason':reason or 'PASS','reservation_held':True}

    def authorize_incident_request(self,intent,adapter,control,quote_source,collector):
        """One original Root transaction; no nested tx override or worker API."""
        need(self.incident is not None and adapter.gate is self
          and adapter.incident is self.incident and Path(adapter.consumer.db)==self.path
          and intent==self.incident.target,'incident_batch_original_adapter_only')
        need(control.get('new_entries_allowed') is True and not control.get('capacity_blocker'),
          'incident_batch_original_control_closed')
        try:
            with self.tx() as c:
                with self.incident.request_batch(c,adapter,control,quote_source,collector):
                    row=self._reserve_intent_in(c,intent)
                    if row['state']=='RESERVED':row=self._begin_submit_in(c,intent['intent_id'])
                    fresh=(self._revalidate_unconsumed_permit_in(c,intent['intent_id'])
                           if row['state']=='SUBMITTING' else {'allowed':False,'reason':row['reason']})
                    if fresh['allowed']:
                        self.incident.refresh_request_batch(c,adapter,control,quote_source,collector)
                        fresh=self._revalidate_unconsumed_permit_in(c,intent['intent_id'])
                    self.incident.finish_request_batch(c,fresh['allowed'])
                    result={'row':row,'allowed':fresh['allowed'],'reason':fresh['reason']}
        except BaseException:
            self.incident.frame=None;self.incident._frame_mono=None
            raise
        # tx has COMMITTED before the caller can mint or publish a permit.
        return result

    def order_returned(self,intent_id,order_id):
        if self.incident is not None:self.incident.assert_mutable_intent(intent_id)
        need(type(order_id) is str and 0<len(order_id)<=128,'original_order_id_required')
        with self.tx() as c:
            row=self._row(c,intent_id);need(row and row['state'] in ('SUBMITTING','UNKNOWN','ORDER_KNOWN'),'order_not_dispatched')
            need(row['order_id'] in (None,order_id),'original_order_id_changed')
            c.execute("UPDATE account_gate_intents SET state='ORDER_KNOWN',order_id=?,reason='AWAITING_RECONCILIATION' WHERE scope=? AND intent_id=?",(order_id,self.scope,intent_id))

    def unknown(self,intent_id):
        if self.incident is not None:self.incident.assert_mutable_intent(intent_id)
        with self.tx() as c:
            row=self._row(c,intent_id);need(row and row['state'] in ('SUBMITTING','UNKNOWN','ORDER_KNOWN'),'unknown_without_dispatch')
            c.execute("UPDATE account_gate_intents SET state='UNKNOWN',reason='UNKNOWN_ORDER_RESERVATION_HELD' WHERE scope=? AND intent_id=?",(self.scope,intent_id))

    def observe_entry(self,intent_id,receipt):
        """Move only proven fills to observed exposure; unknowns stay reserved."""
        fields={'source','source_sha256','intent_id','order_id','pair','observed_at','unfilled_notional'}
        need(type(receipt)is dict and set(receipt)==fields and receipt['source']=='ORIGINAL_ENTRY_EXPOSURE'
             and receipt['intent_id']==intent_id and sha(receipt['source_sha256'])
             and 0<=(self.clock()-utc(receipt['observed_at'])).total_seconds()<=20,'original_entry_exposure_required')
        with self.tx()as c:
            row=self._row(c,intent_id);obs=self._state(c)['observation']
            need(row and row['state']=='ORDER_KNOWN' and row['order_id']==receipt['order_id']
                 and row['body']['pair']==receipt['pair'] and obs and obs['reconciled']
                 and obs['source_sha256']==receipt['source_sha256']
                 and 0<=number(receipt['unfilled_notional'])<=number(row['body']['notional']),
                 'entry_exposure_original_binding')
            c.execute('UPDATE account_gate_intents SET receipt=? WHERE scope=? AND intent_id=?',
                (encoded(receipt),self.scope,intent_id))

    def settle(self,intent_id,receipt):
        if self.incident is not None:self.incident.assert_mutable_intent(intent_id)
        """Trusted original order/reconciliation adapter only; no timeout release."""
        req={'source','source_sha256','scope','intent_id','client_order_id','order_id','run_id','package_sha256',
             'observed_at','terminal','position_flat','pending_orders','reconciled'}
        need(type(receipt) is dict and set(receipt)==req and receipt['source']=='ORIGINAL_NATIVE_ORDER_RECONCILIATION'
             and sha(receipt['source_sha256']) and receipt['scope']==self.scope,'original_reconciliation_required')
        need(0<=(self.clock()-utc(receipt['observed_at'])).total_seconds()<=20,'fresh_reconciliation_required')
        need(receipt['terminal'] is True and receipt['position_flat'] is True and receipt['reconciled'] is True
             and type(receipt['pending_orders']) is int and receipt['pending_orders']==0,'unknown_or_open_reservation_retained')
        with self.tx() as c:
            row=self._row(c,intent_id);need(row and row['state'] in ('SUBMITTING','UNKNOWN','ORDER_KNOWN','SETTLED'),'no_original_intent')
            need(all(receipt[k]==row['body'][k] for k in ('intent_id','client_order_id','run_id','package_sha256'))
                 and type(receipt['order_id']) is str and receipt['order_id']
                 and row['order_id'] in (None,receipt['order_id']),'reconciliation_identity_changed')
            if row['state']=='SETTLED':return row
            c.execute("UPDATE account_gate_intents SET state='SETTLED',reason='ORIGINAL_TERMINAL_FLAT',order_id=?,receipt=? WHERE scope=? AND intent_id=?",
                      (receipt['order_id'],encoded(receipt),self.scope,intent_id))
            return self._row(c,intent_id)

    def settle_zero_fill_target_add(self,intent_id,proof):
        """Settle one proven venue order while the account still holds its Trade."""
        if self.incident is not None:self.incident.assert_mutable_intent(intent_id)
        fields={'source','scope','source_sha256','intent_id','client_order_id','run_id','package_sha256',
                'pair','order_id','trade_id','observed_at','held_quantity','terminal_status',
                'executed_quantity','fill_count','venue_receipt_sha256','native_snapshot_sha256','worker_wire_sha256'}
        need(self.mode=='LIVE' and type(proof) is dict and set(proof)==fields
             and proof['source']=='ORIGINAL_LIVE_ZERO_FILL_ADD' and proof['scope']==self.scope
             and proof['intent_id']==intent_id and type(proof['trade_id']) is int and proof['trade_id']>0
             and proof['terminal_status'] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')
             and proof['executed_quantity']=='0' and type(proof['fill_count']) is int and proof['fill_count']==0
             and all(sha(proof[k]) for k in ('source_sha256','venue_receipt_sha256','native_snapshot_sha256',
                                            'worker_wire_sha256')),
             'original_live_zero_fill_add_required')
        from executor.execution_environment import order_id_valid

        with self.tx() as c:
            row=self._row(c,intent_id)
            need(row and row['state'] in ('SUBMITTING','UNKNOWN','ORDER_KNOWN','SETTLED')
                 and all(proof[k]==row['body'][k] for k in ('client_order_id','run_id','package_sha256','pair')),
                 'zero_fill_add_intent_changed')
            target=(row['body'].get('position_plan') or {}).get('live_target_order') or {}
            quantity=number(proof['held_quantity'])
            prefix=row['body']['pair'].split('/')[0]+'USDT:'
            oid=proof['order_id']
            need(type(oid) is str and oid.startswith(prefix) and order_id_valid(oid[len(prefix):],'LIVE')
                 and row['order_id'] in (None,oid) and target.get('action')=='ADD'
                 and target.get('pair')==proof['pair'] and target.get('client_order_id')==proof['client_order_id']
                 and type(target.get('trade_id')) is int and target['trade_id']==proof['trade_id']
                 and target.get('reduce_only') is False and quantity!=0
                 and target.get('side')==('buy' if quantity>0 else 'sell'),
                 'zero_fill_add_original_order_trade_changed')
            if row['state']=='SETTLED':
                need(row['reason']=='VENUE_TERMINAL_ZERO_FILL_ADD' and row['receipt']==proof,
                     'zero_fill_add_already_settled_differently')
                return row
            obs=self._state(c)['observation']
            need(obs and obs['reconciled'] is True and obs['unknown_orders']==0
                 and obs['observed_at']==proof['observed_at'] and obs['source_sha256']==proof['source_sha256']
                 and obs['execution_version']==row['body']['execution_version']
                 and number(obs['pair_notionals'].get(proof['pair'],'0'))>0
                 and 0<=(self.clock()-utc(proof['observed_at'])).total_seconds()<=20,
                 'zero_fill_add_current_held_exposure_required')
            c.execute("UPDATE account_gate_intents SET state='SETTLED',reason='VENUE_TERMINAL_ZERO_FILL_ADD',order_id=?,receipt=? WHERE scope=? AND intent_id=?",
                      (oid,encoded(proof),self.scope,intent_id))
            return self._row(c,intent_id)

    def settle_confirmed_no_create(self,intent_id,proof):
        if self.incident is not None:self.incident.assert_mutable_intent(intent_id)
        """Root verified original local journals + native ledger; never timeout."""
        req={'source','source_sha256','scope','intent_id','client_order_id','run_id','package_sha256',
             'observed_at','worker_phase','native_dispatch_state','native_matching_orders'}
        need(type(proof) is dict and set(proof)==req
             and proof['source']=='ORIGINAL_NATIVE_CONFIRMED_NO_CREATE' and sha(proof['source_sha256'])
             and proof['scope']==self.scope and proof['worker_phase']=='ABORTED_BEFORE_CREATE'
             and proof['native_dispatch_state'] in ('ABSENT','NO_CREATE')
             and type(proof['native_matching_orders']) is int and proof['native_matching_orders']==0
             and 0<=(self.clock()-utc(proof['observed_at'])).total_seconds()<=20,
             'explicit_original_no_create_proof_required')
        with self.tx() as c:
            row=self._row(c,intent_id)
            need(row and row['state'] in ('RESERVED','SUBMITTING','UNKNOWN','NO_CREATE')
                 and row['order_id'] is None and all(proof[k]==row['body'][k] for k in
                 ('intent_id','client_order_id','run_id','package_sha256')),'no_create_identity_or_order_conflict')
            if row['state']=='NO_CREATE':return row
            c.execute("UPDATE account_gate_intents SET state='NO_CREATE',reason='ORIGINAL_CONFIRMED_NO_CREATE',receipt=? WHERE scope=? AND intent_id=?",
                      (encoded(proof),self.scope,intent_id))
            return self._row(c,intent_id)

    def reducing_allowed(self):
        # This gate never takes authority away from existing reduce/cancel/read
        # paths. They still validate position, original order and reduce-only.
        return True

    def settle_venue_no_order(self,intent_id,proof):
        """Root independent signed query, after the frozen request has expired."""
        need(self.mode=='LIVE'and type(proof)is dict,'live_no_order_scope')
        fields={'scope','intent_id','client_order_id','run_id','package_sha256','observed_at','source_sha256',
                'request_timestamp','recvWindow','venue_code','pair_flat','pair','native_order_absent'}
        held_add=proof.get('pair_flat') is False
        if held_add:
            fields|={'trade_id','held_quantity','native_snapshot_sha256','worker_wire_sha256','venue_query_sha256'}
        need(set(proof)==fields and proof['scope']==self.scope and proof['intent_id']==intent_id
             and sha(proof['source_sha256'])and proof['venue_code']==-2013
             and (proof['pair_flat'] is True or held_add) and proof['native_order_absent'] is True,
             'independent_venue_no_order_required')
        if held_add:
            need(type(proof['trade_id']) is int and proof['trade_id']>0 and number(proof['held_quantity'])!=0
                 and all(sha(proof[k]) for k in ('native_snapshot_sha256','worker_wire_sha256','venue_query_sha256')),
                 'independent_held_add_no_order_required')
        need(type(proof['request_timestamp'])is int and proof['recvWindow']==5000,'frozen_request_window_required')
        now=self.clock();age=int(now.timestamp()*1000)-proof['request_timestamp']
        need(2*proof['recvWindow']<=age<3*86400000
             and 0<=(now-utc(proof['observed_at'])).total_seconds()<=20,'expired_request_current_venue_query_required')
        with self.tx()as c:
            row=self._row(c,intent_id)
            need(row and row['order_id']is None and row['state']in('SUBMITTING','UNKNOWN','NO_CREATE')
                 and all(row['body'][k]==proof[k]for k in('client_order_id','run_id','package_sha256','pair')),'original_no_order_intent')
            if held_add:
                target=(row['body'].get('position_plan') or {}).get('live_target_order') or {}
                need(target.get('action')=='ADD' and target.get('trade_id')==proof['trade_id']
                     and target.get('client_order_id')==proof['client_order_id'] and target.get('pair')==proof['pair']
                     and target.get('side')==('buy' if number(proof['held_quantity'])>0 else 'sell')
                     and target.get('reduce_only') is False,'original_held_add_no_order_intent')
                if row['state']=='NO_CREATE':
                    need(row['receipt']==proof,'held_add_already_settled_differently')
                    return row
                obs=self._state(c)['observation']
                need(obs and obs['reconciled'] is True and obs['unknown_orders']==0
                     and obs['source_sha256']==proof['source_sha256']
                     and obs['execution_version']==row['body']['execution_version']
                     and number(obs['pair_notionals'].get(proof['pair'],'0'))>0
                     and 0<=(now-utc(obs['observed_at'])).total_seconds()<=20,
                     'held_add_no_order_current_exposure_required')
            if row['state']=='NO_CREATE':return row
            c.execute("UPDATE account_gate_intents SET state='NO_CREATE',reason='VENUE_CONFIRMED_NO_ORDER_AFTER_REQUEST_WINDOW',receipt=? WHERE scope=? AND intent_id=?",(encoded(proof),self.scope,intent_id))
            return self._row(c,intent_id)

    def set_live_enabled(self,enabled):
        """Protected runtime uses the Owner command's switch; never a package flag."""
        need(self.mode=='LIVE' and type(enabled)is bool,'live_switch_scope')
        with self.tx()as c:
            state=self._state(c);state['live_enabled']=enabled;self._save(c,state)

    def snapshot(self):
        with self.tx() as c:
            rows=c.execute('SELECT state,reason,COUNT(*) FROM account_gate_intents WHERE scope=? GROUP BY state,reason',(self.scope,)).fetchall()
            state=self._state(c)
            return {'scope':self.scope,'policy_sha256':self.policy_hash,'account':state,
                    'intent_counts':[{'state':r[0],'reason':r[1],'count':r[2]} for r in rows],
                    'live_enabled':self.mode=='LIVE' and state.get('live_enabled')is True,'deployment':'RUNTIME_STATE'if self.mode=='LIVE'else'NOT_INSTALLED'}
