"""Bounded permit client inside the existing native worker and EntryGuard DB.

No Root DB access, socket, scheduler, credential, new order client or second
writer. Request/permit files carry intent metadata for the prepared environment.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib,json,os,re,sqlite3,stat,tempfile
from pathlib import Path
from executor.daily_probe_ctl import Blocked,encoded,utc,stamp,dec
from executor.position_policy import is_dynamic, LEGACY_POLICY

MAX_MESSAGE_BYTES = 16384
RULE_SOURCE_BYTES = 1_000_000  # Original signed package member bound.

def need(ok,why):
    if not ok:raise Blocked(why)


def h(v):return hashlib.sha256(encoded(v).encode()).hexdigest()


def _live_target_order(body):
    position = body.get('position_plan')
    if type(position) is dict and 'live_target_order' in position:
        target = position['live_target_order']
        need(type(target) is dict, 'account_live_target_order_invalid')
        return target
    return None


def _without_signal_context(body):
    value = dict(body)
    if type(value.get('position_plan')) is dict:
        plan = value['position_plan'] = dict(value['position_plan'])
        if type(plan.get('signal_inputs')) is dict:
            plan['signal_inputs'] = {k: {n:x for n,x in v.items() if n not in
                ('signal_context_json','signal_context_sha256','signal_context_status')}
                for k,v in plan['signal_inputs'].items()}
    return value


def read_fixed_bytes(path,owner,limit=MAX_MESSAGE_BYTES):
    path=Path(path);need(path.is_absolute() and path.parent.resolve()==path.parent,'account_physical_parent')
    for attempt in range(2):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            if attempt:
                raise Blocked('account_protected_file') from None
            raise
        try:
            st = os.fstat(fd)
            need(stat.S_ISREG(st.st_mode) and st.st_uid == owner
                 and not st.st_mode & 0o022 and st.st_size <= limit, 'account_protected_file')
            # An atomic replacement can detach the inode between open and fstat.
            # Never read the detached inode. Validate the current file from scratch.
            if st.st_nlink == 0 and attempt == 0:
                continue
            need(st.st_nlink == 1, 'account_protected_file')
            raw = os.read(fd, limit + 1)
            need(len(raw) == st.st_size and len(raw) <= limit, 'account_file_bound')
            return raw
        finally:
            os.close(fd)


def read_fixed(path,owner,limit=MAX_MESSAGE_BYTES):
    return _protected_document(read_fixed_bytes(path,owner,limit))


def _protected_document(raw):
    def pairs(rows):
        value={}
        for k,v in rows:need(k not in value,'account_duplicate_key');value[k]=v
        return value
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(Blocked('account_nonfinite')))




def net_activation_enabled(control_path, owner, binding):
    try:
        activation = read_fixed(Path(control_path).with_name('live_rule_net_activation.json'),owner,2000)
    except FileNotFoundError:
        return False
    need(activation == dict(schema_version=1, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                            source_commit=binding['account_gate_scope']['source_commit']),
         'live_net_activation_binding')
    return True


def net_entry_deadline(binding, control, control_path, owner):
    """Return the lifetime of the protected signed-net publication."""
    from executor.execution_environment import entry_deadline

    if not net_activation_enabled(control_path, owner, binding):
        return entry_deadline(binding)
    pin = control.get('live_rule_revision_sha256')
    need(binding['mode'] == 'LIVE' and control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
         and type(pin) is str and re.fullmatch(r'[0-9a-f]{64}',pin)
         and type(control.get('live_rule_entry_until')) is str,
         'account_live_net_entry_authority_unavailable')
    return utc(control['live_rule_entry_until'])


def check_entry_control(binding,control,*,now):
    need(type(control) is dict and control.get('run_id')==binding['run_id']
         and control.get('package_sha256')==binding['package_sha256']
         and utc(control['observed_at'])<=utc(now)<utc(control['valid_until'])
         and (utc(now)-utc(control['observed_at'])).total_seconds()<=20,
         'account_current_entry_control_stale_or_unbound')
    return None




def atomic_bytes(path,raw,*,mode=0o600,maximum=MAX_MESSAGE_BYTES):
    need(type(raw)is bytes and len(raw)<=maximum,'account_message_bound')
    path=Path(path);need(path.parent.resolve()==path.parent,'account_physical_parent')
    fd,name=tempfile.mkstemp(prefix='.account-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        directory=os.open(path.parent,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(name):os.unlink(name)


def atomic(path,value,*,mode=0o600):
    atomic_bytes(path,encoded(value).encode(),mode=mode)


class WorkerPermit:
    def __init__(self,binding,guard,*,control_owner=0,clock=None):
        self.binding,self.guard=dict(binding),guard
        self.cfg=binding['account_gate_scope'];self.clock=clock or (lambda:datetime.now(timezone.utc))
        from executor.execution_environment import environment
        self.environment=environment(binding)
        need(self.cfg['environment']==self.environment
             and self.cfg['run_id']==binding['run_id'] and self.cfg['package_sha256']==binding['package_sha256']
             and self.cfg['adapter_status'] in (('LIVE_NATIVE_SHARED_BRIDGE_V1',) if self.environment=='LIVE' else ('TEST_DAILY_NATIVE_BRIDGE_V1','TEST_NATIVE_SHARED_BRIDGE_V2'))
             and (is_dynamic(self.cfg) or self.cfg['leverage']==LEGACY_POLICY['max_leverage']
                  and self.cfg['max_order_notional']==LEGACY_POLICY['max_order_notional'])
             and type(self.cfg['signal_ttl_seconds']) is int and 1<=self.cfg['signal_ttl_seconds']<=120,
             'account_TEST_bound_profile_required')
        self.scope=encoded([self.cfg[k] for k in ('environment','exchange','account_id')])
        self.owner=control_owner;self.db=Path(guard.db);self.request=Path(guard.state)/'account_request.json'
        self.permit=Path(guard.control).parent/'account_permit.json'
        profile=binding.get('execution_profile')
        self.retain_paper_permit=type(profile) is dict and profile.get('scope')==MINI_PAPER_PROFILE
        if self.retain_paper_permit:
            native_paper_engine(binding)
        need(self.db.name=='entry_attempts.sqlite3' and self.db.resolve()==self.db and self.db.is_file(),'account_existing_EntryGuard_DB_required')
        with closing(sqlite3.connect(self.db)) as c,c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            required={'signals','order_bindings'}
            if self.cfg.get('entry_mode','DAILY')=='DAILY':required.add('daily_native_intents')
            need(required<=tables,'account_original_daily_schema_required')
            order_constraint=''if self.environment=='LIVE'else' UNIQUE'
            c.execute('CREATE TABLE IF NOT EXISTS account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,phase TEXT NOT NULL,order_id TEXT'+order_constraint+',reason TEXT NOT NULL)')
            if self.environment=='LIVE':
                c.execute("CREATE UNIQUE INDEX IF NOT EXISTS live_request_pair_order ON account_native_requests(json_extract(body,'$.pair'),order_id)")
            c.execute('CREATE TABLE IF NOT EXISTS account_native_cancel_terminal(order_id TEXT PRIMARY KEY,client_id TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
            if self.retain_paper_permit:
                c.execute('CREATE TABLE IF NOT EXISTS account_native_paper_permits('
                          'client_id TEXT PRIMARY KEY,permit_sha256 TEXT NOT NULL,'
                          'permit_body BLOB NOT NULL,consumed_at TEXT NOT NULL)')
            if is_dynamic(self.cfg):
                c.execute('CREATE TABLE IF NOT EXISTS account_native_peer_inputs('
                          'client_id TEXT PRIMARY KEY,body_sha256 TEXT NOT NULL,observation TEXT NOT NULL)')
    def row(self,c,key):
        r=c.execute('SELECT body,phase,order_id,reason FROM account_native_requests WHERE client_id=?',(key,)).fetchone()
        return None if r is None else {'body':json.loads(r[0]),'phase':r[1],'order_id':r[2],'reason':r[3]}

    def live_rule_inputs(self, connection):
        """Read the Root-published rule inputs inside the original Worker transaction."""
        need(self.environment == 'LIVE' and connection.in_transaction, 'live_rule_worker_transaction_required')
        main = next(filename for _, name, filename in connection.execute('PRAGMA database_list') if name == 'main')
        need(main and Path(main) == self.db, 'live_rule_worker_original_db_required')
        path = Path(self.guard.control)
        try:
            control = read_fixed(path, self.owner, 50_000)
            check_entry_control(self.binding, control, now=self.clock())
            pin = control.get('live_rule_revision_sha256')
            revision = self._read_rule_revision(path.parent, pin)
        except Blocked:
            raise
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Blocked('live_rule_worker_revision_unreadable') from error
        connection.execute('''CREATE TABLE IF NOT EXISTS main.live_rule_cursor (
            run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, revision_sha256 TEXT NOT NULL)''')
        cursor = connection.execute('SELECT revision,revision_sha256 FROM main.live_rule_cursor WHERE run_id=?',
                                    (self.binding['run_id'],)).fetchone()
        if cursor:
            number, previous_pin = cursor
            need(revision['revision'] >= number, 'live_rule_worker_revision_regressed')
            ancestor, ancestor_pin = revision, pin
            while ancestor['revision'] > number:
                index, ancestor_pin = ancestor['revision'], ancestor.get('previous_revision_sha256')
                ancestor = self._read_rule_revision(path.parent, ancestor_pin)
                need(ancestor['revision'] == index - 1, 'live_rule_worker_revision_gap_changed')
            need(ancestor_pin == previous_pin, 'live_rule_worker_revision_conflict')
        now = self.clock()
        check_entry_control(self.binding,control,now=now)
        try:
            need(utc(revision['staged_at']) <= utc(now), 'live_rule_worker_revision_future')
            eligible = [source for source in revision['rules']
                        if utc(source['source_at']) <= utc(now) < utc(source['expires_at'])]
        except Blocked:
            raise
        except (ValueError, KeyError, TypeError) as error:
            raise Blocked('live_rule_worker_revision_unreadable') from error
        if not cursor or cursor != (revision['revision'], pin):
            connection.execute('''INSERT INTO main.live_rule_cursor VALUES (?,?,?)
                ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,revision_sha256=excluded.revision_sha256''',
                               (self.binding['run_id'], revision['revision'], pin))
        return revision, eligible

    def _read_rule_revision(self, directory, pin):
        need(type(pin) is str and re.fullmatch(r'[0-9a-f]{64}', pin), 'live_rule_worker_revision_missing')
        try:
            raw = read_fixed_bytes(directory / 'rule-revisions' / (pin + '.json'), self.owner, 4_000_000)
            need(hashlib.sha256(raw).hexdigest() == pin, 'live_rule_worker_revision_binding')
            revision = _protected_document(raw)
            need(type(revision) is dict and type(revision.get('schema_version')) is int
                 and revision['schema_version'] == 1 and type(revision.get('revision')) is int
                 and revision['revision'] > 0 and revision.get('writer_run_id') == self.binding['run_id']
                 and revision.get('writer_package_sha256') == self.binding['package_sha256']
                 and h(revision) == pin and type(revision.get('rules')) is list,
                 'live_rule_worker_revision_binding')
            return revision
        except Blocked:
            raise
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Blocked('live_rule_worker_revision_unreadable') from error

    def live_rule_payloads(self, connection):
        """Read the selected signed inputs as bytes for the rule evaluator."""
        revision, members = self.iter_live_rule_payloads(connection)
        return revision, list(members)

    def iter_live_rule_payloads(self, connection):
        """Stream one member at a time inside the original Worker transaction."""
        revision, eligible = self.live_rule_inputs(connection)
        return revision, self.verified_rule_members(eligible)

    def verified_rule_members(self, eligible):
        """Read immutable, content-addressed members selected by a verified revision."""
        directory = Path(self.guard.control).parent / 'rule-sources'
        try:
            for source in eligible:
                files = {}
                for name, field in (('strategy.py', 'strategy_sha256'), ('params.json', 'params_sha256'),
                                    ('config_fragment.json', 'config_fragment_sha256')):
                    pin = source.get(field)
                    need(type(pin) is str and re.fullmatch(r'[0-9a-f]{64}', pin), 'live_rule_worker_source_pin')
                    raw = read_fixed_bytes(directory / (pin + '.blob'), self.owner, RULE_SOURCE_BYTES)
                    need(hashlib.sha256(raw).hexdigest() == pin, 'live_rule_worker_source_changed')
                    files[name] = raw
                yield source, files
        except Blocked:
            raise
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Blocked('live_rule_worker_source_unreadable') from error

    def expected(self,client_id,slot,pair,*,notional=None,fee_rate=None,order_plan=None,position_plan=None,commission_quote=None):
        need(type(client_id) is str and re.fullmatch(r'qf-[A-Za-z0-9_-]{1,30}',client_id)
             and pair in self.binding['pairs'],'account_request_identity')
        if _live_target_order({'position_plan': position_plan}) is not None:
            need(self.environment == 'LIVE' and is_dynamic(self.cfg)
                 and self.cfg.get('entry_mode') == 'STRATEGY'
                 and self.binding.get('account_execution_role') == 'ORIGINAL_STRATEGY',
                 'account_live_target_writer_required')
        utc(slot)
        result={'intent_id':client_id,'client_order_id':client_id,'signal_id':'sig-'+h([client_id,slot]),
            'signal_at':slot,'run_id':self.binding['run_id'],'package_sha256':self.binding['package_sha256'],
            'execution_version':self.cfg['source_commit'],'strategy_id':self.binding['strategy_class'],
            'pair':pair,'notional':self.cfg.get('order_notional',LEGACY_POLICY['max_order_notional']),
            'leverage':LEGACY_POLICY['max_leverage']}
        if self.binding.get('execution_commission_read') is not None or commission_quote is not None:
            from executor.current_commission import check_quote
            need(fee_rate is not None,'account_commission_fee_rate_required')
            check_quote(self.binding,commission_quote,pair,slot,now=self.clock(),fee_rate=fee_rate)
            result['commission_quote']=json.loads(encoded(commission_quote))
        if is_dynamic(self.cfg):
            need(position_plan is not None,'account_dynamic_position_plan_required')
            result.update(position_plan={key:value for key,value in position_plan.items() if key!='nr_peer_input'},
                          leverage=position_plan['leverage'])
        if notional is not None:
            need(0<dec(notional) and (is_dynamic(self.cfg) or dec(notional)<=dec(self.cfg['max_order_notional'])),'account_planned_notional')
            result['notional']=str(notional)
        if fee_rate is not None:
            need(0<=dec(fee_rate)<=1,'account_entry_fee_rate')
            result['fee_rate']=str(fee_rate)
        if order_plan is not None:
            need(type(order_plan) is dict and set(order_plan)=={'amount','price','notional','fee_rate','ordertype'}
                 and order_plan['ordertype'] in ('limit','market')
                 and all(type(order_plan[k]) is str for k in ('amount','price','notional','fee_rate'))
                 and dec(order_plan['amount'])>0 and dec(order_plan['price'])>0
                 and dec(order_plan['amount'])*dec(order_plan['price'])==dec(order_plan['notional'])==dec(result['notional'])
                 and dec(order_plan['fee_rate'])==dec(result.get('fee_rate','0')), 'account_frozen_order_plan')
            result['order_plan']=dict(order_plan)
        # Evidence must fit the SAME original handoff, never enlarge its limit
        # or make an otherwise valid financial request fail serialization.
        if type(result.get('position_plan')) is dict and len(encoded({'schema_version':1,'intent':result}).encode()) > MAX_MESSAGE_BYTES:
            plan = dict(result.get('position_plan', {}))
            result['position_plan'] = plan
            inputs = {k:dict(v) for k,v in plan.get('signal_inputs', {}).items()}
            plan['signal_inputs'] = inputs
            for value in inputs.values():
                if value.pop('signal_context_json', None) is not None:
                    value['signal_context_status'] = 'UNKNOWN_MESSAGE_BUDGET'
            if len(encoded({'schema_version':1,'intent':result}).encode()) > MAX_MESSAGE_BYTES:
                result = _without_signal_context(result)
        return result

    def _check_live_target_control(self,body,target,control,*,now):
        """Check the original offer, separate from the permission to consume it."""
        from executor.execution_environment import order_id_valid

        try:
            need(self.environment == 'LIVE' and is_dynamic(self.cfg)
                 and self.cfg.get('entry_mode') == 'STRATEGY'
                 and self.binding.get('account_execution_role') == 'ORIGINAL_STRATEGY',
                 'account_live_target_writer_required')
            check_entry_control(self.binding,control,now=now)
            need(control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                 and control.get('reconciliation') == 'PASS' and control.get('new_entries_allowed') is True
                 and not any(control.get(key) for key in ('live_retirement','live_retirement_hold',
                                                         'live_retirement_error','live_maintenance_sha256')),
                 'account_current_entry_control_closed')
            need(encoded(target) == encoded(control.get('live_target_order'))
                 and body['run_id'] == target['run_id'] == self.binding['run_id']
                 and body['package_sha256'] == target['writer_package_sha256'] == self.binding['package_sha256']
                 and target['revision_sha256'] == control.get('live_rule_revision_sha256')
                 and all(type(target[key]) is str and re.fullmatch(r'[0-9a-f]{64}',target[key])
                         for key in ('revision_sha256','decision_sha256'))
                 and body['client_order_id'] == target['client_order_id'] and body['pair'] == target['pair']
                 and body['signal_at'] == target['signal_at'],
                 'account_live_target_offer_changed')
            signal = utc(body['signal_at'])
            need(signal <= now < min(utc(target['valid_until']),
                                     net_entry_deadline(self.binding,control,self.guard.control,self.owner),
                                     signal+timedelta(seconds=self.cfg['signal_ttl_seconds'])),
                 'account_live_target_offer_expired')

            action, side, ordertype = (target[k] for k in ('action','side','order_type'))
            amount, rate, leverage = (dec(target[k]) for k in ('amount','rate','leverage'))
            held, desired = (dec(target[k]) for k in ('position_quantity','target_quantity'))
            signed = amount if side == 'buy' else -amount
            order = body['order_plan']
            need(action in ('OPEN','ADD') and side in ('buy','sell') and ordertype in ('market','limit')
                 and target['reduce_only'] is False and not dec(target['in_flight_quantity'])
                 and amount > 0 and rate > 0 and leverage >= 1
                 and (desired-held)*signed > 0 and abs(signed) <= abs(desired-held)
                 and ((ordertype == 'market' and target['limit_price'] is None)
                      or (ordertype == 'limit' and dec(target['limit_price']) == rate))
                 and order['ordertype'] == ordertype and dec(order['amount']) == amount and dec(order['price']) == rate
                 and dec(body['leverage']) == leverage
                 and body['position_plan']['side'] == ('long' if side == 'buy' else 'short'),
                 'account_live_target_order_invalid')
            original = target['target_trade']
            if action == 'OPEN':
                need(not held and target['trade_id'] is None and original is None,
                     'account_live_target_original_trade_changed')
            else:
                need(held*signed > 0 and type(original) is dict
                     and type(target['trade_id']) is int and type(original['id']) is int
                     and original['id'] == target['trade_id'] > 0 and original['pair'] == body['pair']
                     and original['is_short'] is (side == 'sell') and dec(original['leverage']) == leverage
                     and order_id_valid(original['entry_order_id'], 'LIVE'),
                     'account_live_target_original_trade_changed')
        except Blocked:
            raise
        except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError) as error:
            raise Blocked('account_live_target_order_invalid') from error

    def _check_live_target_cursor(self,c,target):
        try:
            cursor = c.execute('SELECT revision_sha256 FROM main.live_rule_cursor WHERE run_id=?',
                               (self.binding['run_id'],)).fetchone()
        except sqlite3.OperationalError as error:
            raise Blocked('account_live_target_rule_cursor_changed') from error
        need(cursor == (target['revision_sha256'],),'account_live_target_rule_cursor_changed')

    def _permit(self,body,*,retain_original=False):
        if retain_original:
            raw=read_fixed_bytes(self.permit,self.owner)
            value=_protected_document(raw)
        else:
            value=read_fixed(self.permit,self.owner)
        need(type(value.get('schema_version')) is int and value.get('schema_version')==1 and value.get('scope')==self.scope
             and value.get('intent_sha256')==h(body) and value.get('intent_id')==body['intent_id']
             and value.get('run_id')==body['run_id'] and value.get('package_sha256')==body['package_sha256']
             and value.get('execution_version')==body['execution_version'],'account_permit_binding')
        need(value.get('commission_quote')==body.get('commission_quote'),'account_permit_commission_quote')
        if value.get('state')=='REJECTED':raise Blocked('account_rejected:'+str(value.get('reason','UNKNOWN')))
        need(value.get('state')=='AUTHORIZED','account_wait_authorization')
        now=utc(self.clock())
        if self.environment=='TEST' and 'entry_source' not in body and self.binding.get('expires_at'):
            need(now<utc(self.binding['expires_at']),'account_original_writer_expired')
        source_bound=self.environment=='TEST' and 'entry_source' in body
        commission_bound=self.binding.get('execution_commission_read') is not None or 'commission_quote' in body
        target = _live_target_order(body)
        if source_bound or commission_bound or target is not None:
            # Permits persist the decision made by Root. At consumption time the
            # projected source must still be selected, even before A expires.
            control=read_fixed(self.guard.control,self.owner,50_000)
            now=utc(self.clock())
            check_entry_control(self.binding,control,now=now)
            need(control.get('reconciliation')=='PASS' and control.get('new_entries_allowed')is True,
                 'account_current_entry_control_closed')
        if target is not None:
            self._check_live_target_control(body,target,control,now=now)
        if source_bound:
            source=body['entry_source']
            account=control.get('account_gate')
            authority=control.get('entry_authority')
            need(type(source) is dict and type(account) is dict
                 and source==account.get('entry_source')
                 and (authority==source or (authority is None and now<utc(self.binding['expires_at'])))
                 and source.get('writer_run_id')==self.binding['run_id']
                 and utc(source['selected_at'])<=utc(body['signal_at'])<=now<utc(source['expires_at']),
                 'account_entry_source_not_current')
        if commission_bound:
            from executor.current_commission import check_quote,base_quote
            check_quote(self.binding,body.get('commission_quote'),body['pair'],body['signal_at'],
                now=now,fee_rate=body.get('fee_rate'))
            need(control.get('commission_quotes',{}).get(body['pair'])==base_quote(body['commission_quote']),
                 'account_current_commission_quote_changed')
        at,end=utc(value['observed_at']),utc(value['valid_until'])
        deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        need(0<=(now-at).total_seconds()<=15 and now<end<=at+timedelta(seconds=15)
             and now<deadline and value.get('expires_at')==stamp(deadline)
             and value.get('risk_day')==now.date().isoformat(),'account_permit_stale_or_expired')
        if retain_original:
            return raw, stamp(now)
        return value
    def predispatch(self,c,*,client_id,slot,pair,notional=None,fee_rate=None,order_plan=None,position_plan=None,commission_quote=None,entry_source=None):
        """Called in Controller's SAME transaction before any daily dispatch."""
        body=self.expected(client_id,slot,pair,notional=notional,fee_rate=fee_rate,order_plan=order_plan,position_plan=position_plan,commission_quote=commission_quote);row=self.row(c,client_id)
        if row is None and entry_source is not None:
            need(self.environment=='TEST' and entry_source.get('writer_run_id')==self.binding['run_id']
                 and utc(entry_source['selected_at'])<=utc(slot)<utc(entry_source['expires_at']),
                 'account_entry_source_signal_window')
            body['entry_source']=entry_source
        if row is not None:
            # Price/fee changes never mutate an already requested order identity.
            current, original = _without_signal_context(body), _without_signal_context(row['body'])
            need(all(original[k]==current[k] for k in current if k not in ('notional','fee_rate','order_plan')),
                 'account_frozen_intent_changed')
            if _live_target_order(row['body']) is not None:
                need(all(original.get(k)==current.get(k) for k in ('notional','fee_rate','order_plan')),
                     'account_frozen_intent_changed')
            body=row['body']
        target = _live_target_order(body)
        if target is not None:
            if row is not None and row['phase'] != 'REQUESTED':
                raise Blocked('account_dispatch_already_consumed_no_retry')
            try:
                control = read_fixed(self.guard.control,self.owner,50_000)
            except FileNotFoundError:
                return False
            self._check_live_target_control(body,target,control,now=utc(self.clock()))
            self._check_live_target_cursor(c,target)
        if row is None:
            need(c.execute("SELECT COUNT(*) FROM account_native_requests WHERE phase IN ('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN')").fetchone()[0]<128,'account_local_pending_bound')
            original=encoded(body)
            c.execute("INSERT INTO account_native_requests VALUES(?,?,'REQUESTED',NULL,'WAIT_ROOT')",(client_id,original))
            peer=position_plan.get('nr_peer_input') if is_dynamic(self.cfg) else None
            # The observation and financial intent commit together. Only the
            # existing original body is sent to Root or used to identify a retry.
            if type(peer) is dict and type(peer.get('analysis_json')) is str:
                try:
                    raw=encoded(peer) if len(peer['analysis_json'].encode())<=4096 else ''
                except (TypeError,ValueError,UnicodeError,RecursionError):
                    raw=''
                if raw and len(raw.encode()) <= MAX_MESSAGE_BYTES:
                    c.execute('INSERT INTO account_native_peer_inputs VALUES(?,?,?)',
                              (client_id,hashlib.sha256(original.encode()).hexdigest(),raw))
            row=self.row(c,client_id)
        need(row['body']==body,'account_frozen_intent_changed')
        if row['phase']!='REQUESTED':raise Blocked('account_dispatch_already_consumed_no_retry')
        now=utc(self.clock())
        if now>=utc(slot)+timedelta(seconds=self.cfg['signal_ttl_seconds']):
            self.abort(c,client_id,'SIGNAL_EXPIRED_BEFORE_DISPATCH');raise Blocked('account_signal_expired')
        # Existing SQLite rows are the waiting requests. The one file is only
        # the current handoff; another symbol cannot overwrite or starve it.
        busy=c.execute("SELECT 1 FROM account_native_requests WHERE client_id<>? "
            "AND phase IN ('ARMED','CREATE_ATTEMPTED','UNKNOWN') LIMIT 1",(client_id,)).fetchone()
        first=c.execute("SELECT client_id FROM account_native_requests WHERE phase='REQUESTED' ORDER BY rowid LIMIT 1").fetchone()
        if busy or first!=(client_id,):return False
        atomic(self.request,{'schema_version':1,'intent':body})
        try:self._permit(body)
        except FileNotFoundError:return False
        except Blocked as e:
            if str(e) in ('account_wait_authorization','account_permit_binding','account_permit_stale_or_expired',
                          'account_current_entry_control_closed','account_current_entry_control_stale_or_unbound'):
                c.execute('UPDATE account_native_requests SET reason=? WHERE client_id=?',(str(e),client_id))
                return False
            raise
        c.execute("UPDATE account_native_requests SET phase='ARMED',reason='ROOT_PERMIT_CONSUMED_BEFORE_DAILY_DISPATCH' WHERE client_id=? AND phase='REQUESTED'",(client_id,))
        return True
    def abort(self,c,client_id,reason):
        row=self.row(c,client_id)
        if row is None:return False
        if row['phase'] in ('REQUESTED','ARMED') and row['order_id'] is None:
            c.execute("UPDATE account_native_requests SET phase='ABORTED_BEFORE_CREATE',reason=? WHERE client_id=?",(reason,client_id));return True
        return row['phase']=='ABORTED_BEFORE_CREATE'
    def abort_after_original_proof(self,client_id):
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            original=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(client_id,)).fetchone()
            need(original in (None,('NO_CREATE',None)),'account_original_no_create_required')
            return self.abort(c,client_id,'ORIGINAL_DAILY_NO_CREATE_PROOF')
    def before_create(self,client_id,kwargs,*,target_trade=None):
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            row=self.row(c,client_id)
            target = None if row is None else _live_target_order(row['body'])
            if kwargs.get('reduceOnly') is True and target is None and target_trade is None:return
            need(row and row['phase']=='ARMED' and row['order_id'] is None,'account_single_native_create_required')
            position=row['body'].get('position_plan')
            if target is None:
                need(target_trade is None and kwargs.get('initial_order') is not False,
                     'account_final_native_order_bound')
            else:
                self._check_live_target_cursor(c,target)
                opening = target['action'] == 'OPEN'
                need(kwargs.get('initial_order') is opening and kwargs.get('reduceOnly') is False
                     and kwargs.get('side') == target['side'] and kwargs.get('ordertype') == target['order_type']
                     and dec(kwargs['amount']) == dec(target['amount']) and dec(kwargs['rate']) == dec(target['rate'])
                     and dec(kwargs['leverage']) == dec(target['leverage']), 'account_live_target_final_order_changed')
                if opening:
                    need(target_trade is None, 'account_live_target_original_trade_changed')
                else:
                    need(type(target_trade) is dict and 'position_quantity' in target_trade
                         and encoded({k:v for k,v in target_trade.items() if k != 'position_quantity'})
                         == encoded(target['target_trade'])
                         and dec(target_trade['position_quantity']) == dec(target['position_quantity']),
                         'account_live_target_original_trade_changed')
            if self.retain_paper_permit:
                side={'long':'buy','short':'sell'}.get(position.get('side')) if type(position) is dict else None
                need(side is not None and kwargs.get('side')==side,'account_paper_order_direction_binding')
            else:
                need(kwargs.get('side') in (('buy','sell') if self.environment=='LIVE' else ('buy',)),
                     'account_final_native_order_bound')
            need(kwargs.get('pair')==row['body']['pair']
                 and dec(kwargs['leverage'])==dec(row['body']['leverage']) and 0<dec(kwargs['amount'])*dec(kwargs['rate'])<=dec(row['body']['notional']),
                 'account_final_native_order_bound')
            plan=row['body'].get('order_plan')
            if plan is not None:
                need(kwargs['ordertype']==plan['ordertype'] and dec(kwargs['amount'])==dec(plan['amount'])
                     and (dec(kwargs['rate'])==dec(plan['price']) if plan['ordertype']=='limit' else
                          0<dec(kwargs['amount'])*dec(kwargs['rate'])<=dec(plan['notional'])), 'account_final_frozen_plan_changed')
                if is_dynamic(self.cfg):
                    current=dec(kwargs['amount'])*dec(kwargs['rate'])
                    need(dec(kwargs['amount'])==dec(position['amount'])
                         and dec(kwargs['leverage'])==dec(position['leverage'])
                         and current<=dec(position['notional'])
                         and current/dec(kwargs['leverage'])<=dec(position['margin']),
                         'account_final_frozen_position_changed')
            if self.retain_paper_permit:
                # The mutable Root handoff can be overwritten after this call.
                # Keep the exact checked bytes in the original create transition.
                raw,consumed_at=self._permit(row['body'],retain_original=True)
                c.execute('INSERT INTO account_native_paper_permits VALUES(?,?,?,?)',
                          (client_id,hashlib.sha256(raw).hexdigest(),raw,consumed_at))
            else:
                self._permit(row['body'])
            c.execute("UPDATE account_native_requests SET phase='CREATE_ATTEMPTED',reason='BEFORE_ORIGINAL_CREATE' WHERE client_id=?",(client_id,))
    def returned(self,client_id,order,*,recovered=False):
        from executor.execution_environment import order_id_valid
        oid=str(order['id']);need(order_id_valid(oid,self.binding['mode']) and len(oid)<=128,'account_original_order_environment_required')
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE');row=self.row(c,client_id)
            if row and row['phase']=='ORDER_RETURNED' and row['order_id']==oid:return
            allowed=('CREATE_ATTEMPTED','UNKNOWN')if recovered and self.environment=='LIVE'else('CREATE_ATTEMPTED',)
            need(row and row['phase']in allowed and row['order_id'] in (None,oid),'account_order_return_binding')
            c.execute("UPDATE account_native_requests SET phase='ORDER_RETURNED',order_id=?,reason='AWAIT_ROOT_RECONCILIATION' WHERE client_id=?",(oid,client_id))
    def unknown(self,client_id):
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("UPDATE account_native_requests SET phase='UNKNOWN',reason='ORIGINAL_ORDER_UNKNOWN_NO_RESUBMIT' WHERE client_id=? AND phase='CREATE_ATTEMPTED'",(client_id,))

    def rejected(self,client_id):
        need(self.environment=='LIVE','live_no_order_scope')
        with closing(sqlite3.connect(self.db))as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            proof=c.execute('SELECT proof FROM live_wire_no_orders_v1 WHERE client_id=?',(client_id,)).fetchone()
            need(proof and json.loads(proof[0]).get('terminal')is True,'live_no_order_proof_missing')
            row=self.row(c,client_id)
            need(row and row['order_id']is None and row['phase']in('CREATE_ATTEMPTED','UNKNOWN','REJECTED_NO_ORDER'),'live_no_order_phase')
            c.execute("UPDATE account_native_requests SET phase='REJECTED_NO_ORDER',reason='WAIT_ROOT_INDEPENDENT_NO_ORDER_RECONCILIATION' WHERE client_id=?",(client_id,))

    def cancel_return(self,order_id,pair,before,after):
        lifecycle=getattr(self,'_model_delete_context',None)
        active=lifecycle.get() if lifecycle is not None else None
        if active is not None and active['order_id']==order_id and active['pair']==pair:
            need(active['cancel'] is None,'account_model_cancel_ambiguous')
            active['cancel']={'before':bounded_order_copy(before),'after':bounded_order_copy(after)}
        # A missing/partial/unknown return never creates proof or releases an intent.
        side = before.get('side') if type(before) is dict else None
        if not cancel_pair(before, after, order_id, pair, side=side):
            return False
        query = ("SELECT client_id,body,phase FROM account_native_requests "
                 "WHERE order_id=? AND json_extract(body,'$.pair')=?")
        key = (order_id, pair)
        if side == 'sell':
            if not self.retain_paper_permit:
                return False
            # An unrelated paper sell can be a long exit. It needs neither a
            # proof write nor a wait on the entry ledger.
            try:
                uri = self.db.as_uri() + '?mode=ro'
                with closing(sqlite3.connect(uri, uri=True, timeout=0)) as reader:
                    row = reader.execute(query, key).fetchone()
                if row is None or cancel_entry_side(self.binding, json.loads(row[1])) != side:
                    return False
            except (sqlite3.Error, ValueError):
                return False  # No evidence was obtained. The reservation stays unknown.
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            rows = c.execute(query, key).fetchall()
            if not rows:return False  # Exits and unrelated orders keep their original path.
            need(len(rows)==1,'account_cancel_client_ambiguous')
            client,raw,phase=rows[0];body=json.loads(raw)
            if side != cancel_entry_side(self.binding, body):
                return False
            need(phase in ('ORDER_RETURNED','UNKNOWN') and body['pair']==pair
                 and body['run_id']==self.binding['run_id']
                 and body['package_sha256']==self.binding['package_sha256'],
                 'account_cancel_original_identity')
            proof={'schema_version':1,'source':'ORIGINAL_TEST_CANCEL_WITH_PRE_FETCH',
                'scope':self.scope,'client_order_id':client,'order_id':order_id,
                'run_id':body['run_id'],'package_sha256':body['package_sha256'],
                'execution_version':body['execution_version'],'signal_at':body['signal_at'],
                'pair':pair,'side':side,'observed_at':stamp(self.clock()),
                'before':before,'after':after,'before_sha256':h(before),'after_sha256':h(after)}
            receipt=encoded(proof);need(len(receipt.encode())<=14000,'account_cancel_receipt_bound')
            old=c.execute('SELECT client_id,body FROM account_native_cancel_terminal WHERE client_id=?',(client,)).fetchone()
            if old:
                previous=json.loads(old[1])
                need(old[0]==client and all(previous[k]==proof[k] for k in (
                    'scope','client_order_id','order_id','run_id','package_sha256',
                    'execution_version','signal_at','pair','side'))
                    and cancel_pair(previous['before'], previous['after'], order_id, pair, side=side),
                    'account_cancel_receipt_conflict')
                return True  # Preserve original bytes and fact time on replay.
            key=pair.split('/')[0]+'USDT:'+order_id if self.environment=='LIVE' else order_id
            c.execute('INSERT INTO account_native_cancel_terminal VALUES(?,?,?)',(key,client,receipt))
        return True

    def model_delete_terminal(self,context,current,sdk_pins):
        """Durable model evidence BEFORE the same original Trade.delete.

        Raw prefetch values are preserved, including a nonzero value. This
        attests no economic posting in the pinned TEST model, never venue fill.
        """
        before=context['model_before'];cancel=context['cancel'];oid=context['order_id']
        need(self.cfg.get('terminal_model_delete_v2') is True
             and self.cfg['environment']=='TEST' and self.binding['mode']=='DRYRUN'
             and context['replacing'] is False and before==current
             and unposted_model(before,oid,context['pair'])
             and cancel is not None and cancel_model_pair(cancel['before'],cancel['after'],oid,context['pair'])
             and sdk_pins==model_sdk_files(self.binding),'account_original_model_delete_required')
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            rows=c.execute('SELECT client_id,body,phase FROM account_native_requests WHERE order_id=?',(oid,)).fetchall()
            need(len(rows)==1,'account_model_original_client_required')
            client,raw,phase=rows[0];body=json.loads(raw)
            bindings=c.execute("SELECT order_id FROM order_bindings WHERE pair=? AND signal_at=? AND kind='ENTRY' LIMIT 2",(body['pair'],body['signal_at'])).fetchall()
            need(phase in ('ORDER_RETURNED','UNKNOWN') and bindings==[(oid,)]
                 and body['pair']==context['pair'] and body['run_id']==self.binding['run_id']
                 and body['package_sha256']==self.binding['package_sha256'], 'account_model_original_binding')
            old=c.execute('SELECT client_id,body FROM account_native_cancel_terminal WHERE order_id=?',(oid,)).fetchone()
            if old:
                # Keep an already valid v1 or v2 fact byte-for-byte; never
                # rewrite history merely to upgrade this proof representation.
                previous=json.loads(old[1])
                need(old[0]==client and previous['order_id']==oid
                     and previous['client_order_id']==client and previous['run_id']==body['run_id']
                     and previous['package_sha256']==body['package_sha256'], 'account_model_proof_conflict')
                return True
            proof={'schema_version':2,'source':'ORIGINAL_TEST_MODEL_DELETE',
                'scope':self.scope,'client_order_id':client,'order_id':oid,
                'run_id':body['run_id'],'package_sha256':body['package_sha256'],
                'execution_version':body['execution_version'],'signal_at':body['signal_at'],
                'pair':body['pair'],'side':'buy','observed_at':stamp(self.clock()),
                'before':cancel['before'],'after':cancel['after'],
                'before_sha256':h(cancel['before']),'after_sha256':h(cancel['after']),
                'model_before':before,'model_delete':current,'model_sha256':h(current),
                'sdk_sha256':sdk_pins,'delete_route':'FreqtradeBot.handle_cancel_enter/Trade.delete',
                'phase':'BEFORE_ORIGINAL_DELETE'}
            raw=encoded(proof);need(len(raw.encode())<=14000,'account_model_proof_bound')
            c.execute('INSERT INTO account_native_cancel_terminal VALUES(?,?,?)',(oid,client,raw))
        return True

# Terminal receipts stay in the original EntryGuard SQLite. No new service or
# order client. A post-cancel dict alone is insufficient: 2026.9 overwrites
# filled and can fabricate a fallback in cancel_order_with_result.
def cancel_entry_side(binding, body):
    profile = binding.get('execution_profile')
    if type(profile) is not dict or profile.get('scope') != MINI_PAPER_PROFILE:
        return 'buy'
    position = body.get('position_plan')
    if type(position) is dict:
        return {'long': 'buy', 'short': 'sell'}.get(position.get('side'))
    return None


def cancel_pair(before, after, order_id, pair, *, side='buy'):
    if side not in ('buy', 'sell'):
        return False
    try:
        for row in (before,after):
            if (type(row) is not dict or row.get('id')!=order_id
                or row.get('symbol')!=pair or row.get('side')!=side
                or any(k not in row for k in ('filled','amount','remaining'))
                or dec(row['filled'])!=0 or dec(row['amount'])<=0
                or dec(row['remaining'])!=dec(row['amount'])):return False
        return (before.get('status')=='open' and after.get('status')=='canceled'
                and dec(before['amount'])==dec(after['amount']))
    except (ValueError,TypeError,ArithmeticError):return False


def bounded_order_copy(value):
    raw=encoded(value)
    need(len(raw.encode())<=6000,'account_cancel_order_bound')
    return json.loads(raw)


MODEL_DELETE_SDK_FILES={'exchange/binance.py': '22e7176a1edaae626fa818c9d295a0e01eaa10cc7f35f7c7a33e6c420f6907ea', 'exchange/exchange.py': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'freqtradebot.py': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294', 'persistence/trade_model.py': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6', 'persistence/wallet_history.py': '5973dbb7aa483015034b3a04a083b6b8ec553066d89bb23239b2315cf875d0a5', 'rpc/rpc_manager.py': 'c60e2178ace29ec3efaad057a30b75adaa057a74cd250f34b8bb09d02527d1fe', 'strategy/interface.py': '5d0faa6da85bd223bcea2281bd173c7ffc54c3a9647ae136e4ebc7d5685dea02', 'wallets.py': '6a4809524fbb3ed44afba98ba8bdc7f4d8b79627c25210585ef86165ae263370', 'worker.py': '9c5a046404f69e061ead72595f8a48f84eb19d9025331f8ff91f3bfebf767f65'}


# Official amd64 release metadata, not a machine identity or adoption receipt.
OFFICIAL_FT10_ENGINE = {'freqtrade_version': '2026.10', 'platform': 'linux/amd64', 'image': 'freqtradeorg/freqtrade@sha256:956c03780934eeb93734a1f352e7e150b73becdafa3767a947a25ad2422fba2e', 'image_id': 'sha256:54ea0bc1080f6d2fc970c5b40a7842318ace9924496bf84365938c7df9843bbd', 'rootfs': '/opt/quant-fabric/06_services/freqtrade/official-2026.10-linux-amd64-956c03780934eeb93734a1f352e7e150b73becdafa3767a947a25ad2422fba2e/rootfs', 'python_entry': '/usr/local/bin/python3.14', 'python_entry_sha256': '30a7def0b3e8d24a36d3829202717542bef124c0a40608b2232b7c837b271bc9', 'sdk_sha256': {'exchange/binance.py': '0ce3cb6e8a7a567546d4d06c460e5c2ba166c37768289ccdc83f6a6e838c8cc3', 'exchange/exchange.py': '78d0485b0ce4298e7ff9f2804362e7f421665eaadb25ac969f654a642d7bf9c0', 'freqtradebot.py': 'fccf601681620af409b6d5e76b0fb1cf60fd99b10f8661c3c95d68a7cc9b463f', 'persistence/trade_model.py': 'a011ca8686a205fd279ef665a2a3d5a1a4e3fb8cec9cbbac7f429eed0da85c2d', 'persistence/wallet_history.py': '5973dbb7aa483015034b3a04a083b6b8ec553066d89bb23239b2315cf875d0a5', 'rpc/rpc_manager.py': '4df51ad98738b537e2f25fc5c869be666516b0863e4aac6fada88c0c691e4157', 'strategy/interface.py': '87f06f0f2df0c3298949002a250d99cf801b9cee794f332deffcc875c2c6f4a1', 'wallets.py': '6a4809524fbb3ed44afba98ba8bdc7f4d8b79627c25210585ef86165ae263370', 'worker.py': '9c5a046404f69e061ead72595f8a48f84eb19d9025331f8ff91f3bfebf767f65'}, 'sdk_bytes': {'exchange/binance.py': 23376, 'exchange/exchange.py': 189663, 'freqtradebot.py': 122532, 'persistence/trade_model.py': 87483, 'persistence/wallet_history.py': 2083, 'rpc/rpc_manager.py': 9201, 'strategy/interface.py': 81629, 'wallets.py': 21612, 'worker.py': 8733}}
OFFICIAL_FT11_ENGINE = {
    **OFFICIAL_FT10_ENGINE,
    'freqtrade_version': '2026.11',
    'image': 'freqtradeorg/freqtrade@sha256:342adf39b52d753acd04a696c2c8f908c1457ef847457da9582bfe1f2c9e7365',
    'image_id': 'sha256:a84cfe2502f3ef0463e036da7eef3fd054791f0e1c805ca0df2967819b974129',
    'rootfs': '/opt/quant-fabric/06_services/freqtrade/official-2026.11-linux-amd64-342adf39b52d753acd04a696c2c8f908c1457ef847457da9582bfe1f2c9e7365/rootfs',
    'sdk_sha256': {
        **OFFICIAL_FT10_ENGINE['sdk_sha256'],
        'persistence/trade_model.py': '930ab12f6a7ae8e446ee38859cf5609fa25257c9971ff2ed2f7d940384d05491',
        'strategy/interface.py': 'be4c5d3eecc1e71ca279277de090dbf8a7236e7a5867a0f71834ccd5160a7513',
    },
    'sdk_bytes': {
        **OFFICIAL_FT10_ENGINE['sdk_bytes'],
        'persistence/trade_model.py': 86116,
        'strategy/interface.py': 81631,
    },
}
HUB_OFFICIAL_ENGINES = {engine['freqtrade_version']: engine
                        for engine in (OFFICIAL_FT10_ENGINE, OFFICIAL_FT11_ENGINE)}
HUB_LIVE_ENGINE_VERSIONS = (OFFICIAL_FT10_ENGINE['freqtrade_version'], OFFICIAL_FT11_ENGINE['freqtrade_version'])
MODEL_DELETE_SDK_FILES_2026_10 = dict(OFFICIAL_FT10_ENGINE['sdk_sha256'])


def hub_engine_for(version):
    return HUB_OFFICIAL_ENGINES.get(version) if type(version) is str else None

# Fixed Mini paper SDK and interpreter. The nine SDK sources are byte-identical
# to the official amd64 runtime. Hub preparation still requires its own profile.
MINI_TEST_FT10_ENGINE = {
    'freqtrade_version': '2026.10',
    'platform': 'linux/arm64',
    'image': 'freqtradeorg/freqtrade@sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c',
    'python_entry': '/usr/local/bin/python3.14',
    'python_entry_sha256': 'c73c526e9bfa0d217b548ce27c576f1628a55fa0f4b65b1f6f0a142e2cd530a1',
    'sdk_sha256': MODEL_DELETE_SDK_FILES_2026_10,
}
MINI_TEST_FT11_ENGINE = {
    **MINI_TEST_FT10_ENGINE,
    'freqtrade_version': '2026.11',
    'image': 'freqtradeorg/freqtrade@sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a',
    'sdk_sha256': {
        **MODEL_DELETE_SDK_FILES_2026_10,
        'persistence/trade_model.py': '930ab12f6a7ae8e446ee38859cf5609fa25257c9971ff2ed2f7d940384d05491',
        'strategy/interface.py': 'be4c5d3eecc1e71ca279277de090dbf8a7236e7a5867a0f71834ccd5160a7513',
    },
}
MINI_PAPER_ENGINES = {'2026.10': MINI_TEST_FT10_ENGINE, '2026.11': MINI_TEST_FT11_ENGINE}
MINI_PAPER_PROFILE = 'MINI_UNSIGNED_PAPER_TEST_V1'


def paper_run_id(package, version):
    if version == '2026.10':
        return 'paper-' + package[:32]
    return 'paper-' + h([MINI_PAPER_PROFILE, version, package])[:32]


def native_hub_engine(binding):
    """Resolve the official Hub engine by the immutable prepared binding."""
    profile = binding.get('execution_profile')
    engine = hub_engine_for(binding.get('freqtrade_version_required'))
    need(engine is not None and type(profile) is dict and profile.get('engine') == engine
         and binding.get('execution_profile_sha256') == h(profile), 'account_fixed_engine_profile_required')
    version = engine['freqtrade_version']
    need(binding.get('mode') != 'LIVE' or version in HUB_LIVE_ENGINE_VERSIONS,
         'account_hub_engine_test_only')
    scope = binding.get('account_gate_scope') or {}
    need(engine == OFFICIAL_FT10_ENGINE or not scope.get('terminal_model_delete_v2'),
         'account_hub_engine_delete_unverified')
    return engine


def native_paper_engine(binding):
    """Resolve a Mini TEST engine from the existing immutable run binding."""
    profile = binding.get('execution_profile')
    version = binding.get('freqtrade_version_required')
    engine = MINI_PAPER_ENGINES.get(version) if type(version) is str else None
    need(engine is not None and type(profile) is dict
         and binding.get('execution_profile_sha256') == h(profile),
         'account_fixed_engine_profile_required')
    scope = binding.get('account_gate_scope')
    run_id = binding.get('run_id')
    package = binding.get('package_sha256')
    need(profile.get('engine') == engine and profile.get('scope') == MINI_PAPER_PROFILE
         and binding.get('mode') == 'DRYRUN' and binding.get('account_execution_role') == 'ORIGINAL_STRATEGY'
         and type(run_id) is str and re.fullmatch(r'paper-[0-9a-f]{32}', run_id)
         and type(package) is str and re.fullmatch(r'[0-9a-f]{64}', package)
         and type(scope) is dict and scope.get('environment') == 'TEST' and scope.get('live_enabled') is False
         and scope.get('entry_mode') == 'STRATEGY' and scope.get('run_id') == run_id
         and scope.get('package_sha256') == package
         and scope.get('execution_profile_sha256') == binding['execution_profile_sha256']
         and (version == '2026.10' or (run_id == paper_run_id(package, version)
                                     and scope.get('legacy_run_ids') == []
                                     and not scope.get('terminal_model_delete_v2'))),
         'account_fixed_engine_profile_required')
    return engine


def model_sdk_files(binding=None):
    """Select by the immutable run, never by a worker's proof or current Main."""
    binding = binding or {}
    version = binding.get('freqtrade_version_required', '2026.9')
    if version == '2026.9':
        return dict(MODEL_DELETE_SDK_FILES)
    profile = binding.get('execution_profile')
    if type(profile) is dict and profile.get('scope') == MINI_PAPER_PROFILE:
        engine = native_paper_engine(binding)
    else:
        engine = native_hub_engine(binding)
    return dict(engine['sdk_sha256'])


def model_projection(trade,order):
    def val(v):return None if v is None else str(v)
    need(len(trade.orders)==1 and trade.orders[0] is order,'account_model_single_original_order')
    return {'trade_id':trade.id,'pair':trade.pair,'is_open':bool(trade.is_open),
        'is_short':bool(trade.is_short),'amount':val(trade.amount),
        'realized_profit':val(trade.realized_profit),'fee_open_cost':val(trade.fee_open_cost),
        'fee_close_cost':val(trade.fee_close_cost),'successful_entries':trade.nr_of_successful_entries,
        'order_id':order.order_id,'order_trade_id':order.ft_trade_id,'order_pair':order.ft_pair,
        'order_side':order.ft_order_side,'order_filled':val(order.filled),
        'order_is_open':bool(order.ft_is_open),'order_status':order.status}


def unposted_model(m,oid,pair):
    try:
        fields={'trade_id','pair','is_open','is_short','amount','realized_profit','fee_open_cost',
                'fee_close_cost','successful_entries','order_id','order_trade_id','order_pair',
                'order_side','order_filled','order_is_open','order_status'}
        return (type(m) is dict and set(m)==fields and m['order_id']==oid and m['pair']==m['order_pair']==pair
            and type(m['trade_id']) is int and type(m['order_trade_id']) is int
            and m['trade_id']>0 and m['trade_id']==m['order_trade_id'] and m['is_open'] is True and m['is_short'] is False
            and m['order_side']=='buy' and m['order_is_open'] is True and m['order_status']=='open'
            and type(m['successful_entries']) is int and m['successful_entries']==0
            and dec(m['amount'])==dec(m['order_filled'])==dec(m['realized_profit'])==0
            and m['fee_open_cost'] is None and m['fee_close_cost'] is None)
    except (KeyError,ValueError,TypeError,ArithmeticError):return False


def cancel_model_pair(before,after,oid,pair):
    try:
        return (type(before) is dict and type(after) is dict
            and all(x['id']==oid and x['symbol']==pair and x['side']=='buy' for x in (before,after))
            and before['status'] in ('open','closed') and after['status']=='canceled'
            and dec(before['amount'])==dec(after['amount'])>0
            and 0<=dec(before['filled'])<=dec(before['amount'])
            and dec(before['filled'])+dec(before['remaining'])==dec(before['amount'])
            and dec(after['filled'])==0 and dec(after['remaining'])==dec(after['amount']))
    except (KeyError,ValueError,TypeError,ArithmeticError):return False


def model_sdk_identity(bot_type,trade_type,binding=None):
    import inspect
    root=Path(inspect.getfile(bot_type)).resolve().parent
    need(Path(inspect.getfile(trade_type)).resolve()==root/'persistence/trade_model.py', 'account_model_SDK_class_source')
    expected=model_sdk_files(binding)
    pins={}
    for rel in expected:
        p=root/rel;need(p.is_file() and p.resolve()==p and p.stat().st_size<500000,'account_model_SDK_file')
        pins[rel]=hashlib.sha256(p.read_bytes()).hexdigest()
    need(pins==expected,'account_model_SDK_source_changed')
    return pins


def install_model_delete_terminal_hooks(bot_type,trade_type,account):
    """TEST opt-in; observe the exact model delete route without economic edits."""
    import inspect
    from contextvars import ContextVar
    from executor.execution_environment import environment
    if environment(account.binding)=='LIVE':
        return {}  # TEST model deletion is never evidence that a venue order did not fill.
    need(account.cfg.get('terminal_model_delete_v2') is True and account.cfg['environment']=='TEST'
         and account.binding['mode']=='DRYRUN','account_model_TEST_opt_in_required')
    original=bot_type.handle_cancel_enter;delete=trade_type.delete
    need(list(inspect.signature(original).parameters)==['self','trade','order','order_obj','reason','replacing']
         and list(inspect.signature(delete).parameters)==['self'],'account_model_original_signature_changed')
    pins=model_sdk_identity(bot_type,trade_type,account.binding)
    pending=ContextVar('qf_original_model_delete',default=None)
    need(not hasattr(account,'_model_delete_context'),'account_model_hooks_already_installed')
    account._model_delete_context=pending
    def observed_enter(bot,trade,order,order_obj,reason,replacing=False):
        need(bot.config.get('dry_run') is True and bot.exchange._config.get('dry_run') is True,'account_model_live_forbidden')
        if (replacing is not False or len(trade.orders)!=1 or trade.orders[0] is not order_obj
                or trade.pair not in account.binding['pairs']):
            return original(bot,trade,order,order_obj,reason,replacing)
        model=model_projection(trade,order_obj)
        if not unposted_model(model,order_obj.order_id,trade.pair):
            return original(bot,trade,order,order_obj,reason,replacing)
        context={'trade':trade,'order':order_obj,'order_id':order_obj.order_id,
                 'pair':trade.pair,'replacing':replacing,'model_before':model,'cancel':None}
        token=pending.set(context)
        try:return original(bot,trade,order,order_obj,reason,replacing)
        finally:pending.reset(token)
    def observed_delete(trade):
        context=pending.get()
        if context is not None and context['trade'] is trade:
            account.model_delete_terminal(context,model_projection(trade,context['order']),pins)
        return delete(trade)
    bot_type.handle_cancel_enter=observed_enter;trade_type.delete=observed_delete
    return {'handle_cancel_enter':observed_enter,'Trade.delete':observed_delete,'sdk_sha256':pins}


def install_cancel_terminal_hooks(exchange_type,account):
    from executor.execution_environment import environment
    if environment(account.binding)=='LIVE':
        return {}  # LIVE terminal receipts come from venue reconciliation.
    """Observe the same original fetch/cancel call, never make a second fetch.

    The fetch return is copied BEFORE cancel_order mutates that dict. A fake
    cancel_order_with_result fallback never passes through this receipt path.
    """
    import inspect
    from contextvars import ContextVar
    fetch=exchange_type.fetch_dry_run_order;cancel=exchange_type.cancel_order
    need(list(inspect.signature(fetch).parameters)==['self','order_id']
         and list(inspect.signature(cancel).parameters)==['self','order_id','pair','params'],
         'account_original_cancel_signature_changed')
    pending=ContextVar('qf_original_cancel_fetch',default=None)
    def observed_fetch(exchange,order_id):
        value=fetch(exchange,order_id)
        context=pending.get()
        if context is not None:
            need(context['order_id']==order_id and context['before'] is None,
                 'account_cancel_fetch_identity_or_count')
            sides = ('buy', 'sell') if getattr(account, 'retain_paper_permit', False) else ('buy',)
            if type(value) is dict and value.get('side') in sides:
                context['before']=bounded_order_copy(value)
        return value
    def observed_cancel(exchange,order_id,pair,params=None):
        if exchange._config.get('dry_run') is not True:
            raise Blocked('account_cancel_live_forbidden')
        context={'order_id':order_id,'before':None}
        token=pending.set(context)
        try:
            result=cancel(exchange,order_id,pair,params)
            if context['before'] is not None:
                account.cancel_return(order_id,pair,context['before'],bounded_order_copy(result))
            return result
        finally:pending.reset(token)
    exchange_type.fetch_dry_run_order=observed_fetch
    exchange_type.cancel_order=observed_cancel
    return {'fetch_dry_run_order':observed_fetch,'cancel_order':observed_cancel}
